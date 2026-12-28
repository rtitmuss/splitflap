from typing import Callable, List, Tuple

from micropython import const
import gc
import select
import socket
import time


_CLIENT_TIMEOUT_S = const(2)
_CLIENT_IDLE_MS = const(5000)
_REQUEST_TIMEOUT_MS = const(5000)
_MAX_REQUEST_SIZE = const(16384)

# lwip allows 5 tcp connections in total by default; leave some for outgoing
# requests to the weather and timezone services
_MAX_CLIENTS = const(3)

_FILE_CHUNK_SIZE = const(1024)

_RESPONSE_200 = const("HTTP/1.1 200 OK\r\nContent-Type: {}\r\n\r\n")
_RESPONSE_400 = const("HTTP/1.1 400 Bad Request\r\nContent-Type: text/html\r\n\r\n")
_RESPONSE_404 = const("HTTP/1.1 404 Not Found\r\nContent-Type: text/html\r\n\r\n")
_RESPONSE_500 = const("HTTP/1.1 500 Server Error\r\nContent-Type: text/html\r\n\r\n")

_CONTENT_TYPE = {
    ".css": "text/css",
    ".js": "application/javascript",
    ".json": "application/json",
    ".ico": "image/vnd.microsoft.icon",
}

def decode_encoded_str(s: str) -> str:
    i = 0
    result = []
    while i < len(s):
        if s[i] == '+':
            result.append(' ')
            i += 1
        elif s[i] == '%':
            try:
                hex_value = int(s[i + 1:i + 3], 16)
                result.append(chr(hex_value))
                i += 3
            except ValueError:
                result.append(s[i])
                i += 1
        else:
            result.append(s[i])
            i += 1
    return ''.join(result)


def decode_url_encoded(url_encoded: str) -> {str: str}:
    data = {}
    pairs = url_encoded.split('&')

    for pair in pairs:
        key_value = pair.split('=')
        if len(key_value) == 2:
            key, value = key_value
            data[decode_encoded_str(key)] = decode_encoded_str(value)

    return data


def parse_headers(header_bytes):
    header_text = header_bytes.decode()
    lines = header_text.split('\r\n')
    if not lines[0]:
        raise ValueError("Empty request line")
    request_line = lines[0]
    parts = request_line.split(' ')
    if len(parts) != 3:
        raise ValueError(f"Invalid request line: {request_line}")
    method, url, _ = parts
    headers = {}
    for line in lines[1:]:
        if ': ' in line:
            k, v = line.split(': ', 1)
            headers[k.lower()] = v
    return method, url, headers


def _check_request(start: int, size: int):
    if size > _MAX_REQUEST_SIZE:
        raise ValueError("Request too large")
    if time.ticks_diff(time.ticks_ms(), start) > _REQUEST_TIMEOUT_MS:
        raise ValueError("Request too slow")


def _process_http_get(url: str, body: bytes, sock=None) -> Tuple[int, bytes, str]:
    # strip query string and reject path traversal outside www/
    url = url.split('?', 1)[0]
    if '..' in url or '\\' in url or '\x00' in url:
        print('rejected path:', url)
        return 404, b'', ''

    url_extension = url[url.rfind("."):]
    content_type = _CONTENT_TYPE.get(url_extension, "text/html")
    file_path = "www/index.html" if url == "/" else "www/" + url

    try:
        file = open(file_path, "rb")
    except OSError:
        print('not found:', url)
        return 404, b'', ''

    # send in small pieces: after running for a while there may be no free
    # block of memory large enough for the whole file
    with file:
        sock.sendall(_RESPONSE_200.format(content_type).encode('utf-8'))
        while True:
            chunk = file.read(_FILE_CHUNK_SIZE)
            if not chunk:
                break
            sock.sendall(chunk)
    gc.collect()
    return None, None, None


class Httpd():
    def __init__(self, handlers: List[Tuple[str, Callable]], port: int = 0):
        # handlers is an ordered list of (route, handler) pairs: MicroPython
        # dicts are unordered and route matching uses startswith, so order
        # matters (e.g. "POST /calibrate/save" before "POST /calibrate")
        self.handlers = list(handlers.items() if isinstance(handlers, dict) else handlers)
        self.handlers.append(("GET /", _process_http_get))

        server_socket = socket.socket()
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        if port:
            server_socket.bind(('0.0.0.0', port))

        server_socket.listen(5)
        self.server_socket = server_socket
        self.clients = []  # (socket, accepted ticks), oldest first

        self.select_poll = select.poll()
        self.select_poll.register(server_socket, select.POLLIN)

    def process_http_request(self, method: str, url: str, body: bytes, sock=None) -> bytes:
        handler_key = f"{method} {url}"
        for url_prefix, handler in self.handlers:
            if handler_key.startswith(url_prefix):
                status, body, content_type = handler(url, body, sock)

                if status is None:
                    return None  # already sent to socket
                elif status == 200:
                    return _RESPONSE_200.format(content_type or "text/html").encode('utf-8') + body
                elif status == 404:
                    return _RESPONSE_404.encode('utf-8')
                else:
                    return _RESPONSE_400.encode('utf-8')

        return _RESPONSE_400.encode('utf-8')

    def poll(self, timeout: int) -> None:
        events = self.select_poll.poll(timeout)

        for sock, event in events:
            if sock == self.server_socket:
                self._accept()
            else:
                # without POLLIN the client has reset the connection, and there
                # is nothing to read
                if event & select.POLLIN:
                    self._handle_client(sock)
                self._close_client(sock)

        self._close_idle_clients()

    def _accept(self):
        client_socket = None
        try:
            client_socket, _ = self.server_socket.accept()
            # a slow or stalled client must not block the stepper loop
            client_socket.settimeout(_CLIENT_TIMEOUT_S)
        except OSError as e:
            # the client may already have gone, or no memory for the socket
            print("[HTTP] accept failed:", e)
            if client_socket:
                client_socket.close()
            return

        if len(self.clients) >= _MAX_CLIENTS:
            self._close_client(self.clients[0][0])

        self.clients.append((client_socket, time.ticks_ms()))
        self.select_poll.register(client_socket, select.POLLIN)

    def _close_client(self, sock):
        self.clients = [client for client in self.clients if client[0] is not sock]
        try:
            self.select_poll.unregister(sock)
        except (OSError, KeyError):
            pass  # already unregistered
        sock.close()

    def _close_idle_clients(self):
        # browsers open connections in advance, and a client that drops off
        # wifi never closes its connection
        now = time.ticks_ms()
        for sock, accepted in self.clients:
            if time.ticks_diff(now, accepted) >= _CLIENT_IDLE_MS:
                self._close_client(sock)

    def _handle_client(self, sock):
        try:
            start = time.ticks_ms()
            request_buffer = bytearray()
            # Read headers
            while True:
                chunk = sock.recv(1024)
                if not chunk:
                    break
                request_buffer.extend(chunk)

                if b'\r\n\r\n' in request_buffer:
                    break
                _check_request(start, len(request_buffer))

            if request_buffer:
                header_end = request_buffer.find(b'\r\n\r\n')
                header_bytes = request_buffer[:header_end]
                method, url, headers = parse_headers(header_bytes)

                content_length = int(headers.get('content-length', '0'))
                body_start = header_end + 4
                body = request_buffer[body_start:]
                _check_request(start, content_length)

                # Read remaining body data if needed
                remaining = content_length - len(body)
                while remaining > 0:
                    chunk = sock.recv(min(1024, remaining))
                    if not chunk:
                        break
                    body.extend(chunk)
                    remaining -= len(chunk)
                    _check_request(start, len(body))

                response = self.process_http_request(method, url, body, sock)
                if response:
                    sock.sendall(response)

        except Exception as e:
            print(f"Error handling request: {e}")
            try:
                sock.sendall(_RESPONSE_500.encode('utf-8'))
            except Exception:
                pass
