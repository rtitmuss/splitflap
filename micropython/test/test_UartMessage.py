import unittest
from Message import Message, PioMessage
from UartFrame import UartFrame
from UartMessage import UartMessage


class UartFrameMock(UartFrame):
    def __init__(self, uart):
        super().__init__(uart)
        self.buffer = ''

    def uart(self) -> int:
        return 0

    def send_frame(self, frame: bytearray):
        self.buffer = frame

    def recv_frame(self) -> bytearray:
        return self.buffer


class UartMessageTest(unittest.TestCase):
    def setUp(self):
        self.uart_frame = UartFrameMock(0)
        self.uart_message = UartMessage(self.uart_frame)

    def test_seq_wraps_to_match_ack(self):
        for _ in range(600):
            seq = self.uart_message.next_seq()
            self.uart_message.send_ack(seq, True, [1])
            self.assertEqual(self.uart_message.recv_ack()[0], seq)

    def test_message(self):
        send_message = Message(15, [1, 2, 3], [7, 8, 9])
        self.uart_message.send_message(99, send_message)
        seq, recv_message = self.uart_message.recv_message()
        self.assertEqual(seq, 99)
        self.assertEqual(send_message, recv_message)

    def test_machine_reset(self):
        self.uart_message.send_machine_reset(99)
        seq, recv_message = self.uart_message.recv_message()
        self.assertEqual(seq, 99)
        self.assertEqual(UartMessage.MACHINE_RESET_MESSAGE, recv_message)
        self.assertTrue(recv_message)

    def test_message_timeout(self):
        self.uart_message.buffer = None
        result = self.uart_message.recv_message()
        self.assertIsNone(result)

    def test_pio_message(self):
        send_message = PioMessage([0, 1000, 105_000], [7, -8, 6200], [50, 60, 150], [150, 70, 150])
        self.uart_message.send_message(99, send_message)
        self.assertEqual(self.uart_message.recv_message(), (99, send_message))

    def test_pio_message_limits_speed(self):
        self.uart_message.send_message(1, PioMessage([0], [1], [0], [255]))
        self.assertEqual(self.uart_message.recv_message()[1], PioMessage([0], [1], [10], [150]))

    def test_pio_message_invalid(self):
        self.uart_frame.buffer = b'\xf4\x03\x01'
        self.assertIsNone(self.uart_message.recv_message())

    def test_message_format_is_unchanged(self):
        # panels with older firmware have to understand this
        self.uart_message.send_message(99, Message(15, [1, 2], [7, 8]))
        self.assertEqual(self.uart_frame.buffer, b'\xf1\x63\x0f\0\x01\0\x02\0\x07\0\x08')
        self.uart_message.send_ack(99, True, [5])
        self.assertEqual(self.uart_frame.buffer, b'\xf2\x63\x01\0\x05')

    def test_ack_pio_ready(self):
        for is_stopped in (True, False):
            for is_pio_ready in (True, False):
                self.uart_message.send_ack(1, is_stopped, [5], is_pio_ready)
                self.assertEqual(self.uart_message.recv_ack(), (1, is_stopped, [5], is_pio_ready))

    def test_ack(self):
        self.uart_message.send_ack(99, True, [1, 2, 3])
        seq, is_stopped, motor_position, is_pio_ready = self.uart_message.recv_ack()
        self.assertEqual(seq, 99)
        self.assertEqual(is_stopped, True)
        self.assertEqual(motor_position, [1, 2, 3])

    def test_ack_invalid(self):
        self.uart_frame.buffer = b'\xf1\x03\n\xfe/ \xb8'
        self.assertIsNone(self.uart_message.recv_ack())

    def test_ack_timeout(self):
        self.uart_message.buffer = None
        result = self.uart_message.recv_ack()
        self.assertIsNone(result)

    def test_next_seq(self):
        seq1 = self.uart_message.next_seq()
        seq2 = self.uart_message.next_seq()
        self.assertEqual(seq1 + 1, seq2)


if __name__ == '__main__':
    unittest.main()
