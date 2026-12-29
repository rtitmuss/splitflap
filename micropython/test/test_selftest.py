import time
import unittest

import Board
import selftest
from Element import Element, _STEP_PATTERN
from ElementPio import ElementPio
from pio_fakes import Drum, FakePioMotor


class FakeTime:
    # no waiting; the clock moves on whenever it is read
    def __init__(self):
        self.now = 0

    def ticks_us(self):
        return 0

    def ticks_ms(self):
        self.now += 1
        return self.now

    def ticks_diff(self, a, b):
        return a - b

    def sleep_us(self, us):
        pass

    def sleep_ms(self, ms):
        pass


class FakePin:
    def __init__(self):
        self.state = 0

    def value(self, x=None):
        if x is None:
            return self.state
        self.state = x


class FakeElement:
    # drum that follows the coil pattern; sensor(position, steps) -> at home
    def __init__(self, sensor, moves=lambda steps: True, position=500, steps_per_revolution=2038):
        self.motor_pin = [FakePin() for _ in range(4)]
        self.sensor_pin = self
        self.hall_sensor_pin = 2
        self.hall_sensor_active = 0
        self.sensor = sensor
        self.moves = moves
        self.position = position
        self.steps_per_revolution = steps_per_revolution
        self.steps = 0
        self.phase = None

    def value(self):
        state = sum(pin.state << i for i, pin in enumerate(self.motor_pin))
        if state in list(_STEP_PATTERN):
            phase = list(_STEP_PATTERN).index(state)
            if phase != self.phase:
                self.phase = phase
                self.steps += 1
                if self.moves(self.steps):
                    self.position = (self.position + 1) % self.steps_per_revolution
        return 0 if self.sensor(self.position, self.steps) else 1


def magnet(position, steps):
    return position < 60


class SelftestTest(unittest.TestCase):
    def setUp(self):
        self.real_time = selftest.time
        self.real_create = selftest.create_gpio_elements
        self.real_test_pio = selftest._test_pio
        self.pio_results = {}
        selftest._test_pio = self.fake_test_pio
        selftest.time = FakeTime()

    def tearDown(self):
        selftest.time = self.real_time
        selftest.create_gpio_elements = self.real_create
        selftest._test_pio = self.real_test_pio

    def fake_test_pio(self, elements, indexes):
        self.pio_indexes = indexes
        return self.pio_results

    def check(self, element, expected):
        self.assertEqual(selftest._test_element(0, element), expected)
        # motor must not be left powered
        self.assertEqual([pin.state for pin in element.motor_pin], [0, 0, 0, 0])

    def test_ok(self):
        self.check(FakeElement(magnet), None)
        self.check(FakeElement(magnet, steps_per_revolution=2048), None)

    def test_ok_when_starting_at_home(self):
        self.check(FakeElement(magnet, position=30), None)

    def test_measures_revolution_and_width(self):
        pulses, error = selftest._turn(FakeElement(magnet), 15, 2)
        self.assertEqual(error, None)
        self.assertEqual(selftest._measure(pulses),
                         {'widths': [60, 60, 60], 'revolutions': [2038, 2038], 'bounces': 0})

    def test_bounce_is_one_pass(self):
        element = FakeElement(lambda position, steps: position < 60 and position != 5)
        pulses, error = selftest._turn(element, 15, 2)
        self.assertEqual(error, None)
        self.assertEqual(selftest._measure(pulses)['revolutions'], [2038, 2038])
        self.assertEqual(selftest._measure(pulses)['bounces'], 3)

    def test_missed_home(self):
        self.check(FakeElement(lambda position, steps: False), 'missed home')

    def test_motor_not_turning(self):
        self.check(FakeElement(magnet, moves=lambda steps: False), 'missed home')
        self.check(FakeElement(magnet, moves=lambda steps: False, position=30), 'dwell home')

    def test_dwell_home(self):
        self.check(FakeElement(lambda position, steps: True), 'dwell home')

    def test_stray_home(self):
        self.check(FakeElement(lambda position, steps: position < 60 or position == 1000), 'stray home')

    def test_constant_flicker_ends(self):
        self.check(FakeElement(lambda position, steps: steps % 10 == 0), 'stray home')

    def test_lost_steps(self):
        self.check(FakeElement(magnet, moves=lambda steps: steps % 10), 'lost steps')

    def test_unreachable_offsets(self):
        self.assertEqual(selftest._unreachable_offsets(2038), list(range(13, 22)))
        self.assertEqual(selftest._unreachable_offsets(2048), [])

    def test_run(self):
        good = FakeElement(magnet)
        bad = FakeElement(lambda position, steps: False)
        selftest.create_gpio_elements = lambda: [good, bad]
        self.assertFalse(selftest.run())
        self.assertEqual(self.pio_indexes, [0])  # only those that passed
        self.assertTrue(selftest.run(0))
        self.pio_results = {0: 'pio missed home'}
        self.assertFalse(selftest.run(0))
        with self.assertRaises(ValueError):
            selftest.run(2)

    def test_watch(self):
        selftest.create_gpio_elements = lambda: [FakeElement(magnet)]
        selftest.watch(0, seconds=1)



class SelftestPioTest(unittest.TestCase):
    def setUp(self):
        self.real = time.ticks_ms, time.sleep_ms, Board.create_pio_elements
        self.now_ms = 0
        self.drums = [Drum(100), Drum(900), Drum(1700)]
        self.motors = [FakePioMotor(drum) for drum in self.drums]
        self.elements = [FakeElement(lambda position, steps: False) for _ in self.drums]
        for element in self.elements:
            element.element = Element()
        time.ticks_ms = lambda: self.now_ms
        time.sleep_ms = self.advance
        Board.create_pio_elements = lambda elements: [ElementPio(motor) for motor in self.motors]

    def tearDown(self):
        time.ticks_ms, time.sleep_ms, Board.create_pio_elements = self.real

    def advance(self, ms):
        for _ in range(ms):
            self.now_ms += 1
            for motor in self.motors:
                motor.advance(1)

    def test_pass(self):
        self.assertEqual(selftest._test_pio(self.elements, [0, 2]), {})
        self.assertEqual([drum.angle for drum in self.drums], [69, 900, 69])
        self.assertFalse(any(motor.is_active for motor in self.motors))

    def test_fault(self):
        self.drums[1].magnet_steps = 0
        self.assertEqual(selftest._test_pio(self.elements, [0, 1, 2]), {1: 'pio missed home'})
        self.assertFalse(any(motor.is_active for motor in self.motors))

    def test_motor_never_plays(self):
        self.motors[0].advance = lambda ms: None
        self.assertEqual(selftest._test_pio(self.elements, [0, 1]), {0: 'pio did not stop'})

    def test_cannot_start(self):
        def fail(elements):
            raise MemoryError()

        Board.create_pio_elements = fail
        self.assertEqual(selftest._test_pio(self.elements, [0, 1]), {0: 'pio start', 1: 'pio start'})

    def test_old_firmware(self):
        del Board.create_pio_elements
        self.assertEqual(selftest._test_pio(self.elements, [0]), {})


if __name__ == '__main__':
    unittest.main()
