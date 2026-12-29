import time
import unittest

from Element import Element
from Message import run_ms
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


def target_of(message, i):
    return message.element_position[i], message.start_speed[i], message.end_speed[i]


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
            self.assertTrue(1 <= max(active) <= 10)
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

    def test_pio_speeds(self):
        self.provider.use_pio = True
        changes = []
        for args in ({}, {'rpm': '1'}, {'rpm': '15', 'flaps': '24'}, {'flaps': '1'}, {'rpm': '99'}, {'rpm': '6'}):
            for _ in range(20):
                message, interval_ms = self.get_message(args)
                self.assertTrue(message.is_pio)
                self.provider.continues = False
                self.assertTrue(max(message.element_position) < 32768)
                self.assertTrue(0 <= min(message.element_delay) and max(message.element_delay) <= 4 * 0xffff)
                speeds = message.start_speed + message.end_speed
                self.assertTrue(10 <= min(speeds) and max(speeds) <= 150)
                changes += [end - start for start, end in zip(message.start_speed, message.end_speed) if start != end]
        # some speed up and some slow down
        self.assertTrue(0.35 < sum(change > 0 for change in changes) / len(changes) < 0.65)

    def test_pio_always_two_flaps_turning(self):
        self.provider.use_pio = True
        real_ticks_ms = time.ticks_ms
        time.ticks_ms = lambda: self.now_ms
        try:
            for args in ({}, {}, {'rpm': '15'}, {'rpm': '4'}, {'flaps': '2'}, {'flaps': '8'}):
                self.now_ms = 5000
                self.provider.continues = False
                position = list(self.motor_position)
                before = list(position)
                spans = [[] for _ in range(24)]
                for _ in range(12):
                    message, interval_ms = self.provider.get_message(args, DisplayMock(), position)
                    self.assertTrue(self.provider.continues)
                    for i in range(24):
                        # what a flap was still doing is replaced
                        if spans[i] and spans[i][-1][0] >= self.now_ms - 20:
                            # about to start, which doesn't change
                            start_ms, _, start, end, last = spans[i].pop()
                            self.assertTrue(abs(self.now_ms + message.element_delay[i] - start_ms) <= 20)
                            self.assertEqual(target_of(message, i), (last, start, end))
                            position[i] = before[i]
                        was_turning = bool(spans[i]) and spans[i][-1][1] > self.now_ms
                        target = message.element_position[i]
                        if was_turning:
                            start_ms, end_ms, start, end, last = spans[i][-1]
                            self.assertEqual((message.element_delay[i], target), (0, last % STEPS_PER_REVOLUTION))
                            part = (self.now_ms - start_ms) / (end_ms - start_ms)
                            self.assertTrue(abs(start + (end - start) * part - message.start_speed[i]) <= 3)
                            self.assertTrue(end_ms - self.now_ms < 60_000 / (end / 10) * 1.01 or end < start)
                            continue
                        steps = _calculate_steps([position[i]], [0], [target % STEPS_PER_REVOLUTION],
                                                 [target // STEPS_PER_REVOLUTION])
                        if steps:
                            start_ms = self.now_ms + message.element_delay[i]
                            start, end = message.start_speed[i], message.end_speed[i]
                            spans[i].append((start_ms, start_ms + run_ms(steps, start, end), start, end, target))
                        before[i], position[i] = position[i], target % STEPS_PER_REVOLUTION
                    self.now_ms += interval_ms + 20  # a little late

                everything = [span for element in spans for span in element]
                slice_ms = 15_000 // int(args.get('rpm', 10))
                active = [sum(span[0] <= ms < span[1] for span in everything)
                          for ms in range(5000 + slice_ms, self.now_ms, 97)]
                self.assertTrue(min(active) >= 2, (args, min(active)))
                if not args:
                    self.assertTrue(2.5 < sum(active) / len(active) < 5)
                    self.assertTrue(max(active) >= 4)
                    # flaps have about the same speed at any time, in waves
                    averages = []
                    for ms in range(5000 + slice_ms, self.now_ms - 5000, 500):
                        speeds = [start + (end - start) * (ms - start_ms) / (end_ms - start_ms)
                                  for start_ms, end_ms, start, end, _ in everything if start_ms <= ms < end_ms]
                        averages.append(sum(speeds) / len(speeds))
                    is_fast = None
                    changes = 0
                    for average in averages:
                        if average > 110 and not is_fast or average < 75 and is_fast:
                            is_fast = average > 110
                            changes += 1
                    self.assertTrue(20 <= changes <= 26, changes)
        finally:
            time.ticks_ms = real_ticks_ms

    def test_pio_every_flap_used(self):
        # a message for all flaps can't join the next one
        self.provider.use_pio = True
        for flaps in range(1, 25):
            self.provider.continues = False
            for _ in range(4):
                message, interval_ms = self.get_message({'flaps': str(flaps)})
                self.assertEqual(len(message), 24)
                self.assertTrue(interval_ms >= 1)
                self.provider.join_ticks = time.ticks_ms()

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
                self.assertTrue(abs(turn(motor, _run_position(motor, steps)[1]) - steps) <= 46)


if __name__ == '__main__':
    unittest.main()
