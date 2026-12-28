import select
import unittest

from primary.Httpd import Httpd, decode_url_encoded


def raise_error(url, body, sock):
    raise ValueError


class MockSocket:
    def __init__(self):
        self.sent = bytearray()

    def sendall(self, data):
        self.sent.extend(data)


class HttpdTest(unittest.TestCase):
    def setUp(self):
        self.get_data_called = False
        self.display_post_called = False

        self.httpd = Httpd({
            "GET /data": lambda url, body, sock: setattr(self, "get_data_called", True) or (200, b'data', 'text/html'),
            "POST /display": lambda url, body, sock: setattr(self, "display_post_called", True) or (200, b'', 'text/html'),
            "POST /error": raise_error,
        })

    def test_decode_url_encoded_basic_pairs(self):
        self.assertEqual(decode_url_encoded("name=John&age=30&city=York"),
                         {'name': 'John', 'age': '30', 'city': 'York'})

    def test_decode_url_encoded_special_characters_in_keys(self):
        self.assertEqual(decode_url_encoded("first%20name=John&last+name=Doe"),
                         {'first name': 'John', 'last name': 'Doe'})

    def test_decode_url_encoded_special_characters_in_values(self):
        self.assertEqual(decode_url_encoded("name=John+Doe&comment=This+is+a+test%21&symbol=%24%25%5E"),
                         {'name': 'John Doe', 'comment': 'This is a test!', 'symbol': '$%^'})

    def test_decode_url_encoded_empty_values(self):
        self.assertEqual(decode_url_encoded("name=&age=&city="),
                         {'name': '', 'age': '', 'city': ''})

    def test_decode_url_encoded_missing_values(self):
        self.assertEqual(decode_url_encoded("name=John&city=&comment=Test"),
                         {'name': 'John', 'city': '', 'comment': 'Test'})

    def test_decode_url_encoded_duplicate_keys(self):
        self.assertEqual(decode_url_encoded("name=John&name=Doe&name=Smith"),
                         {'name': 'Smith'})

    def test_process_http_request_post_display(self):
        response = self.httpd.process_http_request('POST', '/display', b'text=foo')
        self.assertTrue(response.startswith(b"HTTP/1.1 200"))
        self.assertTrue(self.display_post_called)

    def test_process_http_request_get_index_html(self):
        # static files are streamed directly to the socket
        sock = MockSocket()
        response = self.httpd.process_http_request('GET', '/', b'', sock)
        self.assertIsNone(response)
        self.assertTrue(sock.sent.startswith(b"HTTP/1.1 200"))
        self.assertTrue(b"text/html" in sock.sent)

    def test_process_http_request_get_favicon_ico(self):
        sock = MockSocket()
        response = self.httpd.process_http_request('GET', '/favicon.ico', b'', sock)
        self.assertIsNone(response)
        self.assertTrue(sock.sent.startswith(b"HTTP/1.1 200"))
        self.assertTrue(b"image/vnd.microsoft.icon" in sock.sent)

    def test_process_http_request_get_data(self):
        response = self.httpd.process_http_request('GET', '/data', b'')
        self.assertTrue(response.startswith(b"HTTP/1.1 200"))
        self.assertTrue(response.endswith(b"data"))

    def test_process_http_request_bad_request(self):
        response = self.httpd.process_http_request('PUT', '/', b'')
        self.assertTrue(response.startswith(b"HTTP/1.1 400"))

    def test_process_http_request_not_found(self):
        response = self.httpd.process_http_request('GET', '/missing.html', b'')
        self.assertTrue(response.startswith(b"HTTP/1.1 404"))

    def test_process_http_request_path_traversal(self):
        response = self.httpd.process_http_request('GET', '/../secret.py', b'')
        self.assertTrue(response.startswith(b"HTTP/1.1 404"))

    def test_process_http_request_path_traversal_encoded(self):
        response = self.httpd.process_http_request('GET', '/..\\secret.py', b'')
        self.assertTrue(response.startswith(b"HTTP/1.1 404"))

    def test_process_http_request_server_error(self):
        with self.assertRaises(ValueError):
            self.httpd.process_http_request('POST', '/error', b'')


class FakePoll:
    def __init__(self):
        self.registered = []
        self.events = []

    def register(self, sock, flags):
        self.registered.append(sock)

    def unregister(self, sock):
        self.registered.remove(sock)

    def poll(self, timeout):
        events, self.events = self.events, []
        return events


class FakeClient(MockSocket):
    def __init__(self, chunks=()):
        super().__init__()
        self.chunks = list(chunks)
        self.closed = False

    def settimeout(self, timeout):
        pass

    def recv(self, size):
        return self.chunks.pop(0) if self.chunks else b''

    def close(self):
        self.closed = True


class FakeServer:
    def __init__(self):
        self.pending = []

    def accept(self):
        if not self.pending:
            raise OSError('ECONNABORTED')
        return self.pending.pop(0), None


class HttpdConnectionTest(unittest.TestCase):
    def setUp(self):
        self.httpd = Httpd([("GET /data", lambda url, body, sock: (200, b'data', 'text/html')),
                            ("POST /echo", lambda url, body, sock: (200, bytes(body), 'text/html'))])
        self.httpd.server_socket.close()
        self.server = self.httpd.server_socket = FakeServer()
        self.poll = self.httpd.select_poll = FakePoll()

    def connect(self, *chunks):
        client = FakeClient(chunks)
        self.server.pending.append(client)
        self.poll.events = [(self.server, select.POLLIN)]
        self.httpd.poll(0)
        return client

    def event(self, client, event):
        self.poll.events = [(client, event)]
        self.httpd.poll(0)

    def assert_closed(self, client):
        self.assertTrue(client.closed)
        self.assertFalse(client in self.poll.registered)

    def test_request(self):
        client = self.connect(b'GET /data HTTP/1.1\r\n', b'\r\n')
        self.event(client, select.POLLIN)
        self.assertTrue(client.sent.endswith(b'data'))
        self.assert_closed(client)
        self.assertEqual(self.httpd.clients, [])

    def test_request_body_in_pieces(self):
        client = self.connect(b'POST /echo HTTP/1.1\r\nContent-Length: 6\r\n\r\nabc', b'def')
        self.event(client, select.POLLIN)
        self.assertTrue(client.sent.endswith(b'abcdef'))

    def test_request_too_large(self):
        client = self.connect(b'POST /echo HTTP/1.1\r\nContent-Length: 999999\r\n\r\n')
        self.event(client, select.POLLIN)
        self.assertTrue(client.sent.startswith(b'HTTP/1.1 500'))
        self.assert_closed(client)

    def test_idle_client_closed(self):
        client = self.connect()
        self.httpd.poll(0)
        self.assertFalse(client.closed)
        self.httpd.clients = [(client, self.httpd.clients[0][1] - 5000)]
        self.httpd.poll(0)
        self.assert_closed(client)

    def test_reset_client_closed(self):
        client = self.connect()
        self.event(client, select.POLLHUP)
        self.assert_closed(client)

    def test_oldest_client_closed_when_full(self):
        clients = [self.connect() for _ in range(4)]
        self.assertEqual([client.closed for client in clients], [True, False, False, False])

    def test_client_gone_when_accepted(self):
        client = FakeClient()

        def settimeout(timeout):
            raise OSError('EINVAL')

        client.settimeout = settimeout
        self.server.pending.append(client)
        self.poll.events = [(self.server, select.POLLIN)]
        self.httpd.poll(0)
        self.assert_closed(client)
        self.assertEqual(self.httpd.clients, [])

    def test_accept_error(self):
        self.poll.events = [(self.server, select.POLLIN)]
        self.httpd.poll(0)
        self.assertEqual(self.httpd.clients, [])


if __name__ == '__main__':
    unittest.main()
