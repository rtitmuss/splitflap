from typing import Union

from micropython import const
try:
    from machine import UART
except ImportError:
    UART = None  # Error occurs during unit test

from crc16 import crc16

_SYNC = const(0x7e)
_ESC = const(0x7d)


def coroutine(func):
    def start(*args, **kwargs):
        cr = func(*args, **kwargs)
        next(cr)
        return cr

    return start


@coroutine
def _read_frame():
    frame = None
    while True:
        byte = yield frame
        frame = None

        if byte[0] == _SYNC:
            buf = bytearray()
            while True:
                byte = yield
                if byte[0] == _SYNC:
                    frame = bytes(buf)
                    break
                if byte[0] == _ESC:
                    byte = yield
                buf += byte


class UartFrame:
    def __init__(self, uart: UART):
        self.uart = uart

    def send_frame(self, frame: bytearray):
        crc = crc16(frame)
        frame = bytes(frame) + bytes([crc >> 8, crc & 0xff])

        esc_frame = [_SYNC]
        for byte in frame:
            if byte == _SYNC:
                esc_frame.extend([_ESC, _SYNC])
            elif byte == _ESC:
                esc_frame.extend([_ESC, _ESC])
            else:
                esc_frame.append(byte)
        esc_frame.append(_SYNC)
        self.uart.write(bytes(esc_frame))

    def recv_frame(self) -> Union[bytearray, None]:
        read_frame = _read_frame()

        while True:
            byte = self.uart.read(1)
            if not byte:
                return  # char timeout

            frame = read_frame.send(byte)
            if frame:
                if len(frame) < 2:
                    continue  # too short to contain a crc

                payload, crc = frame[:-2], (frame[-2] << 8) | frame[-1]
                if crc16(payload) != crc:
                    print('crc error, dropping frame')
                    continue

                return payload
