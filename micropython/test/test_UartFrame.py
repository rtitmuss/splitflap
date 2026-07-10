import unittest
from UartFrame import UartFrame
from crc16 import crc16


class UartMock():
    def __init__(self):
        self.pos = None
        self.buffer = None

    def any(self):
        return len(self.buffer) - self.pos

    def read(self, n):
        byte = self.buffer[self.pos:self.pos + n]
        self.pos += n
        return byte

    def write(self, buffer):
        self.buffer = buffer
        self.pos = 0


def _escape(data: bytes) -> bytes:
    out = bytearray()
    for byte in data:
        if byte in (0x7e, 0x7d):
            out.append(0x7d)
        out.append(byte)
    return bytes(out)


class UartFrameTest(unittest.TestCase):
    def setUp(self):
        self.uartMock = UartMock()
        self.uartFrame = UartFrame(self.uartMock)

    def test_send_frame(self):
        payload = b'ab\x7E\x7Dcd'
        crc = crc16(payload)
        expected = b'\x7E' + _escape(payload + bytes([crc >> 8, crc & 0xff])) + b'\x7E'

        self.uartFrame.send_frame(payload)
        self.assertEqual(self.uartMock.buffer, expected)

    def test_roundtrip(self):
        self.uartFrame.send_frame(b'ab\x7E\x7Dcd')
        frame = self.uartFrame.recv_frame()
        self.assertEqual(frame, b'ab\x7E\x7Dcd')

    def test_recv_frame_bad_crc_dropped(self):
        self.uartFrame.send_frame(b'ab\x7E\x7Dcd')
        corrupt = bytearray(self.uartMock.buffer)
        corrupt[1] ^= 0x01  # flip a payload bit
        self.uartMock.write(bytes(corrupt))

        self.assertIsNone(self.uartFrame.recv_frame())

    def test_recv_frame_too_short_dropped(self):
        self.uartMock.write(b'\x7Ea\x7E')
        self.assertIsNone(self.uartFrame.recv_frame())


if __name__ == '__main__':
    unittest.main()
