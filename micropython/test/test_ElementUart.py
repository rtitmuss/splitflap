from UartMessage import UartMessage
from typing import Union, Tuple, List

import time
import unittest
from ElementUart import ElementUart
from Message import Message, PioMessage


class UartMessageMock():
    def __init__(self):
        self.seq = None
        self.message = None
        self.ack = []
        self.is_pio_ready = False

    def uart(self):
        return 9876

    def next_seq(self) -> int:
        return 0

    def send_message(self, seq: int, message: Message):
        self.seq = seq
        self.message = message
        self.ack.append([seq, True, message.get_element_position()])

    def recv_ack(self) -> Union[Tuple[int, bool, List[int], bool], None]:
        ack = self.ack.pop(0) if self.ack else None
        return ack and ack + [self.is_pio_ready]


class ElementUartTest(unittest.TestCase):
    def setUp(self):
        self.uartMessageMock = UartMessageMock()
        self.elementUart = ElementUart(self.uartMessageMock)
        self.message = Message(15, [0], [1])

    def test_unknown_state(self):
        self.elementUart.step()
        self.assertTrue(self.elementUart.is_stopped())
        self.assertEqual(self.elementUart.get_motor_position(), [])

    def test_send_empty_message(self):
        self.elementUart.set_message(Message(15, [], []))
        self.assertTrue(self.elementUart.is_stopped())
        self.assertEqual(self.elementUart.get_motor_position(), [])

    def test_set_message_with_ack(self):
        self.elementUart.set_message(self.message)

        self.assertEqual(self.message, self.uartMessageMock.message)
        self.assertEqual(len(self.uartMessageMock.ack), 0)
        self.assertTrue(len(self.elementUart.get_motor_position()) > 0)

    def test_set_message_no_ack(self):
        self.uartMessageMock.ack.append(None)

        self.elementUart.set_message(self.message)

        self.assertEqual(self.message, self.uartMessageMock.message)
        self.assertEqual(len(self.uartMessageMock.ack), 1)
        self.assertEqual(self.elementUart.get_motor_position(), [])
        # a lost ack must not report stopped: the downstream panel may
        # have received the message and still be moving
        self.assertFalse(self.elementUart.is_stopped())
        self.assertEqual(self.elementUart.count, 2048)

    def test_set_message_no_ack_with_delay_and_rotation(self):
        self.uartMessageMock.ack.append(None)

        self.elementUart.set_message(Message(15, [100], [2048 + 1]))

        self.assertFalse(self.elementUart.is_stopped())
        self.assertEqual(self.elementUart.count, 2048 + 100 + 2048)

    def test_set_message_with_ack_wrong_seq(self):
        self.uartMessageMock.ack.append([-1, True, [0]])
        self.elementUart.set_message(self.message)

        self.assertEqual(self.message, self.uartMessageMock.message)
        self.assertEqual(len(self.uartMessageMock.ack), 0)
        self.assertTrue(len(self.elementUart.get_motor_position()) > 0)

    def test_step_preserves_panicked_element_marker(self):
        # a panicked downstream element reports -1; the step simulation
        # must not count it back up or /status never sees the error
        self.uartMessageMock.ack.append([0, False, [-1, 5]])
        self.elementUart.set_message(Message(15, [0, 0], [10, 10]))

        for _ in range(100):
            self.elementUart.step()

        self.assertEqual(self.elementUart.get_motor_position()[0], -1)

    def test_set_message_upstream_motor_position_unknown(self):
        self.uartMessageMock.ack.append([0, False, [-1]])
        self.elementUart.set_message(self.message)

        self.assertEqual(self.elementUart.count, 2048)

    def test_set_message_counts_extra_rotations(self):
        # one more rotation is only added if already at the target
        for start, position, expected in ((100, 2148, 2048), (100, 2149, 1), (100, 4197, 2049)):
            self.uartMessageMock.ack.append([0, True, [start]])
            self.elementUart.set_message(Message(15, [0], [position]))
            self.assertEqual(self.elementUart.count, expected)
            while not self.elementUart.is_stopped():
                self.elementUart.step()
            self.assertEqual(self.elementUart.get_motor_position(), [position % 2048])

    def test_position_while_moving(self):
        # delay 3, then a full rotation and 5 more steps
        self.uartMessageMock.ack.append([0, True, [10, -1]])
        self.elementUart.set_message(Message(15, [3, 0], [2 * 2048 + 15, 20]))
        self.assertEqual(self.elementUart.count, 3 + 2048 + 5)

        expected = [10] * 3 + [(10 + i) % 2048 for i in range(2048 + 6)]
        for i, position in enumerate(expected):
            if i % 7 == 0 or i == len(expected) - 1:
                self.assertEqual(self.elementUart.get_motor_position(), [position, -1])
            self.elementUart.step()
        self.assertTrue(self.elementUart.is_stopped())

    def test_set_message_long_message_while_running(self):
        self.uartMessageMock.ack.append([0, False, [0, -1]])
        self.elementUart.set_message(Message(15, [5000, 9000], [2048 * 3, 2048 * 9]))

        self.assertEqual(self.elementUart.count, 5000 + 2048 * 3)

    def test_set_message_upstream_is_running(self):
        self.uartMessageMock.ack.append([0, False, [0]])
        self.elementUart.set_message(self.message)

        self.assertEqual(self.elementUart.count, 2048)

    def test_set_message_upstream_forward_step(self):
        self.uartMessageMock.ack.append([0, True, [0]])
        self.elementUart.set_message(Message(15, [0], [1]))

        self.assertEqual(self.elementUart.count, 1)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_forward_step_with_delay(self):
        self.uartMessageMock.ack.append([0, True, [0]])
        self.elementUart.set_message(Message(15, [1], [1]))

        self.assertEqual(self.elementUart.count, 2)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_backward_step(self):
        self.uartMessageMock.ack.append([0, True, [2]])
        self.elementUart.set_message(Message(15, [0], [1]))

        self.assertEqual(self.elementUart.count, 2047)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_backward_step_with_delay(self):
        self.uartMessageMock.ack.append([0, True, [2]])
        self.elementUart.set_message(Message(15, [1], [1]))

        self.assertEqual(self.elementUart.count, 2048)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_no_step(self):
        self.uartMessageMock.ack.append([0, True, [1]])
        self.elementUart.set_message(Message(15, [0], [1]))

        self.assertEqual(self.elementUart.count, 0)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_no_step_with_delay(self):
        self.uartMessageMock.ack.append([0, True, [1]])
        self.elementUart.set_message(Message(15, [1], [1]))

        self.assertEqual(self.elementUart.count, 1)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_force_step(self):
        self.uartMessageMock.ack.append([0, True, [1]])
        self.elementUart.set_message(Message(15, [0], [2049]))

        self.assertEqual(self.elementUart.count, 2048)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])

    def test_set_message_upstream_force_step_with_delay(self):
        self.uartMessageMock.ack.append([0, True, [1]])
        self.elementUart.set_message(Message(15, [1], [2049]))

        self.assertEqual(self.elementUart.count, 2049)

        while not self.elementUart.is_stopped():
            self.elementUart.step()
        self.assertEqual(self.elementUart.get_motor_position(), [1])



class ElementUartPioTest(unittest.TestCase):
    def setUp(self):
        self.now_ms = 1000
        self.ticks_ms = time.ticks_ms
        time.ticks_ms = lambda: self.now_ms
        self.uart = UartMessageMock()
        self.element = ElementUart(self.uart)

    def tearDown(self):
        time.ticks_ms = self.ticks_ms

    def at(self, ms):
        self.now_ms = 1000 + ms
        self.element.step()
        return self.element.is_stopped(), self.element.get_motor_position()

    def test_tracks_by_time(self):
        self.uart.ack.append([0, True, [0, 2000, -1]])
        # half a turn at 15 rpm, and 512 steps at 5 rpm after 1s
        self.element.set_message(PioMessage([0, 1000, 0], [1024, 464, 5], [150, 50, 150], [150, 50, 150]))
        self.assertEqual(self.at(0), (False, [0, 2000, -1]))
        self.assertEqual(self.at(1000), (False, [512, 2000, -1]))
        self.assertEqual(self.at(2500), (False, [1024, 208, -1]))
        self.assertEqual(self.at(3990)[0], False)
        self.assertEqual(self.at(4000), (True, [1024, 464, -1]))

    def test_speed_change(self):
        self.uart.ack.append([0, True, [0]])
        self.element.set_message(PioMessage([0], [2048], [50], [150]))
        # 6s for a turn. half way in time is at 10 rpm, after 3/8 of the steps
        self.assertEqual(self.at(3000), (False, [768]))
        self.assertEqual(self.at(6000), (True, [0]))

    def test_unknown_position(self):
        self.uart.ack.append([0, True, [-2048]])
        self.element.set_message(PioMessage([0], [100], [150], [150]))
        self.assertEqual(self.at(7900), (False, [-2048]))
        self.assertTrue(self.at(8000)[0])

    def test_no_ack(self):
        self.uart.ack.append(None)
        self.element.set_message(PioMessage([0], [100], [150], [150]))
        self.assertEqual(self.at(7900), (False, []))
        self.assertTrue(self.at(8000)[0])

    def test_is_pio_ready(self):
        self.assertTrue(self.element.is_pio_ready)
        self.element.set_message(Message(15, [0], [1]))
        self.assertFalse(self.element.is_pio_ready)
        self.uart.is_pio_ready = True
        self.element.set_message(Message(15, [0], [1]))
        self.assertTrue(self.element.is_pio_ready)


if __name__ == '__main__':
    unittest.main()
