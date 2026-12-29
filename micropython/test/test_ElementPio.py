import time
import unittest

from Element import Element
from ElementPio import ElementPio
from Message import PioMessage
from pio_fakes import Drum, FakePioMotor


class ElementPioTest(unittest.TestCase):
    def setUp(self):
        self.now_ms = 1000
        self.ticks_ms, self.sleep_ms = time.ticks_ms, time.sleep_ms
        time.ticks_ms = lambda: self.now_ms
        time.sleep_ms = self.advance

        self.drum = Drum(100)
        self.motor = FakePioMotor(self.drum)
        self.pio = ElementPio(self.motor)
        self.element = Element()
        self.element.motor_position = self.element.element_position = 100
        self.pio.take_over(self.element)

    def tearDown(self):
        time.ticks_ms, time.sleep_ms = self.ticks_ms, self.sleep_ms

    def advance(self, ms):
        for _ in range(int(ms)):
            self.now_ms += 1
            self.motor.advance(1)

    def run_until_stopped(self, interval_ms=5):
        start_ms = self.now_ms
        while not self.pio.is_stopped():
            self.pio.step()
            self.advance(interval_ms)
            self.assertLess(self.now_ms - start_ms, 60_000)
        return self.now_ms - start_ms

    def send(self, position, delay=0, start=150, end=150):
        self.pio.set_message(PioMessage([delay], [position], [start], [end]))

    def test_moves(self):
        self.send(612)
        self.assertFalse(self.pio.is_stopped())
        self.assertAlmostEqual(self.run_until_stopped(), 1000, delta=15)
        self.assertEqual(self.drum.angle, 612)
        self.assertEqual(self.pio.get_motor_position(), [612])
        self.assertTrue(self.motor.is_released)

    def test_same_letter(self):
        self.send(100)
        self.assertTrue(self.pio.is_stopped())
        self.send(100 + 2048)
        self.run_until_stopped()
        self.assertEqual(self.drum.steps, 2048)

    def test_delay(self):
        self.send(612, delay=700)
        self.advance(600)
        self.pio.step()
        self.assertEqual(self.drum.steps, 0)
        self.assertAlmostEqual(self.run_until_stopped(), 1100, delta=15)

    def test_no_gaps_when_python_is_busy(self):
        self.send(612 + 2 * 2048)
        self.run_until_stopped(interval_ms=900)
        self.assertEqual(self.drum.angle, 612)
        self.assertEqual(self.motor.gaps, 0)

    def test_speed_changes_evenly(self):
        self.send(100 + 2048, start=50, end=150)
        speeds = []
        elapsed_ms = 0
        while not self.pio.is_stopped():
            self.pio.step()
            speeds.append(self.motor.speed)
            self.advance(5)
            elapsed_ms += 5
        self.assertAlmostEqual(elapsed_ms, 6000, delta=60)  # 10 rpm on average
        self.assertEqual(speeds[0], 50)
        self.assertAlmostEqual(speeds[len(speeds) // 2], 100, delta=3)
        self.assertGreaterEqual(speeds[-1], 147)
        self.assertEqual(self.motor.gaps, 0)

    def test_corrects_turn_length(self):
        self.drum.turn_steps = 2038
        self.send(612 + 3 * 2048)
        self.run_until_stopped()
        self.assertEqual(self.drum.angle, 612)
        self.assertEqual(self.drum.steps, 512 + 2 * 2038)
        self.assertEqual(self.motor.gaps, 0)

    def test_new_message_while_moving(self):
        self.send(1500, start=50, end=50)
        self.advance(500)
        self.pio.step()
        self.assertLess(self.pio.get_motor_position()[0], 200)
        self.send(400)
        self.run_until_stopped()
        self.assertEqual(self.drum.steps, 300)
        self.assertEqual(self.motor.gaps, 0)

    def test_hand_back_while_moving(self):
        self.send(1500)
        self.advance(500)
        self.pio.hand_back(self.element)
        self.assertEqual(self.element.motor_position, self.drum.angle)
        self.assertLess(self.drum.steps, 270)
        self.assertTrue(self.element.is_stopped())
        self.assertFalse(self.motor.is_active)

    def test_unknown_position(self):
        self.pio.take_over(Element())
        self.assertEqual(self.pio.get_motor_position(), [-2048])
        self.send(612)
        self.run_until_stopped()
        self.assertEqual(self.drum.angle, 612)

    def test_fault(self):
        self.drum.magnet_steps = 0
        self.send(50)
        self.run_until_stopped()
        self.assertEqual(self.pio.get_motor_position(), [-1])
        self.assertTrue(self.motor.is_released or not self.motor.queue)
        self.pio.hand_back(self.element)
        self.assertEqual(self.element.panic, 'missed home')
        self.send(700)
        self.assertTrue(self.pio.is_stopped())


if __name__ == '__main__':
    unittest.main()
