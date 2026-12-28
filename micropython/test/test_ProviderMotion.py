import unittest

from Element import Element
from ElementUart import _calculate_steps
from StepperMotor import STEPS_PER_REVOLUTION
from provider.ProviderMotion import ProviderMotion, _MESSAGE_STEPS, _run_position, _schedule, _swell

_HOME_START = STEPS_PER_REVOLUTION - 60


class DisplayMock:
    def display_length(self) -> int:
        return 24


def turn(motor_position, element_position):
    element = Element()
    element.motor_position = motor_position
    element.element_position = element_position % STEPS_PER_REVOLUTION
    element.element_rotation = element_position // STEPS_PER_REVOLUTION
    # a drum that stopped on the magnet has already counted home steps
    element.count_home_steps = 1 if motor_position >= _HOME_START else 0
    drum = motor_position
    steps = 0
    while not element.is_stopped():
        element.set_home_pin(drum >= _HOME_START)
        element.step()
        drum = (drum + 1) % STEPS_PER_REVOLUTION
        steps += 1
    assert element.panic is None
    return steps


class ProviderMotionTest(unittest.TestCase):
    def setUp(self):
        self.provider = ProviderMotion()
        self.motor_position = [i * 80 for i in range(24)]

    def get_message(self, args):
        return self.provider.get_message(args, DisplayMock(), self.motor_position)

    def active(self, message):
        # number of flaps turning, sampled away from the start and end
        spans = []
        for motor, delay, position in zip(self.motor_position, message.element_delay, message.element_position):
            steps = _calculate_steps([motor], [0], [position % STEPS_PER_REVOLUTION],
                                     [position // STEPS_PER_REVOLUTION])
            spans.append((delay, delay + steps))
        return [sum(start <= step < end for start, end in spans)
                for step in range(100, _MESSAGE_STEPS - 100, 50)]

    def test_always_moving_with_a_varying_pace(self):
        averages = []
        for _ in range(50):
            message, interval_ms = self.get_message({})
            self.assertEqual(interval_ms, 1)
            self.assertTrue(7 <= message.rpm <= 13)
            active = self.active(message)
            self.assertTrue(1 <= max(active) <= 7)
            self.assertTrue(active.count(0) <= len(active) // 50)
            self.assertTrue(len(set(active)) > 1)
            averages.append(sum(active) / len(active))
        self.assertTrue(2 < sum(averages) / len(averages) < 3.5)

    def test_flaps_argument(self):
        for flaps in ('1', '8', 24, '99', '0', 'x'):
            for _ in range(20):
                message, _ = self.get_message({'flaps': flaps, 'rpm': '6'})
                self.assertTrue(max(self.active(message)) >= 1)
                # sent over the uart as signed 16 bit values
                self.assertTrue(max(message.element_position + message.element_delay) < 32768)

    def test_schedule_uses_each_element_once(self):
        for flaps in (1, 3, 8, 24):
            for _ in range(50):
                counts = _swell(flaps, 24)
                runs = _schedule(counts, 24)
                self.assertTrue(len(runs) <= 24)
                self.assertTrue(all(end > start for start, end in runs))
                # never silent
                for i in range(len(counts)):
                    self.assertTrue(any(start <= i < end for start, end in runs))

    def test_run_position(self):
        for motor in (0, 23, 1000, 2047):
            for steps in (1000, 2048, 5000, 24000):
                self.assertTrue(abs(turn(motor, _run_position(motor, steps)) - steps) <= 46)


if __name__ == '__main__':
    unittest.main()
