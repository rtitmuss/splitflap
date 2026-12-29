import unittest
from Message import Message, PioMessage
from Panel import Panel


class MockElement:
    def __init__(self):
        self.message = None
        self.motor_position = None
        self.stopped = True
        self.step_called = 0

    def set_message(self, message: Message):
        self.message = message

    def get_motor_position(self) -> str:
        return [self.motor_position]

    def is_stopped(self) -> bool:
        return self.stopped

    def step(self):
        self.step_called += 1


class TestPanel(unittest.TestCase):
    def setUp(self):
        self.elementList = [MockElement(), MockElement()]
        self.panel = Panel(self.elementList)
        self.message = Message(rpm=5, element_delay=[], element_position=[])

    def test_frame(self):
        self.assertIsNone(self.elementList[0].message)
        self.assertIsNone(self.elementList[0].message)

        self.panel.set_message(self.message)

        self.assertEqual(self.elementList[0].message, self.message)
        self.assertEqual(self.elementList[0].message, self.message)

    def test_default_rpm(self):
        self.assertEqual(self.panel.step(), 1953)

    def test_default_set_rpm(self):
        self.panel.set_message(self.message)
        self.assertEqual(self.panel.step(), 5859)

    def test_get_motor_position(self):
        self.elementList[0].motor_position = 1
        self.elementList[1].motor_position = 2
        self.assertEqual(self.panel.get_motor_position(), [1, 2])

    def test_is_stopped(self):
        self.elementList[0].stopped = True
        self.elementList[1].stopped = True
        self.assertTrue(self.panel.is_stopped())

    def test_is_not_stopped(self):
        self.elementList[0].stopped = True
        self.elementList[1].stopped = False
        self.assertFalse(self.panel.is_stopped())

    def test_step(self):
        self.panel.step()
        self.assertEqual(self.elementList[0].step_called, 1)
        self.assertEqual(self.elementList[1].step_called, 1)



class MockGpio(MockElement):
    element = 'element'


class MockPio(MockElement):
    def take_over(self, element):
        self.is_active = True

    def hand_back(self, element):
        self.is_active = False


class PanelDriverTest(unittest.TestCase):
    def setUp(self):
        self.gpio, self.pio, self.remote = MockGpio(), MockPio(), MockElement()
        self.created = 0

    def create(self, elements):
        self.created += 1
        return [self.pio, elements[1]]

    def test_switch_and_back(self):
        panel = Panel([self.gpio, self.remote], self.create)
        message = Message(10, [0, 0], [5, 6])
        pio_message = PioMessage.from_message(message)
        for _ in range(2):
            panel.set_message(pio_message)
            self.assertEqual(self.pio.message, pio_message)
            self.assertEqual(self.remote.message, pio_message[1:])
            self.assertIsNone(self.gpio.message)
            self.assertTrue(self.pio.is_active)
            self.assertEqual(panel.step(), 5000)

            panel.set_message(message)
            self.assertEqual(self.gpio.message, message)
            self.assertEqual(self.remote.message, message[1:])
            self.assertFalse(self.pio.is_active)
            self.assertEqual(panel.step(), 2929)
            self.gpio.message = None
        self.assertEqual(self.created, 1)

    def test_keeps_going_if_pio_fails(self):
        def fail(elements):
            raise MemoryError()

        panel = Panel([self.gpio, self.remote], fail)
        panel.set_message(PioMessage([0, 0], [5, 6], [50, 100], [50, 100]))
        self.assertEqual(self.gpio.message, Message(10, [0, 0], [5, 6]))

    def test_is_pio_ready(self):
        self.assertFalse(Panel([self.gpio, self.remote]).is_pio_ready())
        panel = Panel([self.gpio, self.remote], self.create)
        self.assertTrue(panel.is_pio_ready())
        self.remote.is_pio_ready = False
        self.assertFalse(panel.is_pio_ready())


if __name__ == '__main__':
    unittest.main()
