import random
import unittest

from Element import Element
from LetterStop import LetterStop
from Message import Message
from pio_fakes import Drum


def run_element(drum, element, position):
    element.set_message(Message(15, [0], [position]))
    while not element.is_stopped():
        element.set_home_pin(drum.is_home())
        element.step()
        if element.get_motor_pins():
            drum.step()


def run_letter_stop(drum, stop, position):
    # returns the number of times it ran out of steps
    gaps = 0
    was_queued = False
    if not stop.set_target(position % 2048, position // 2048):
        return 0
    while not stop.is_stopped():
        steps = stop.next_steps()
        if stop.steps_ahead == 0 and was_queued:
            gaps += 1
        stop.queued(steps)
        was_queued = True
        while stop.steps_ahead > 4:
            for _ in range(min(200, stop.steps_ahead - 4)):
                drum.step()
                stop.add_reading(drum.is_home())
            if stop.is_queue_wrong():
                stop.cancelled(stop.steps_ahead - 5)
                stop.queued(stop.next_steps())
        if not stop.next_steps():
            while stop.steps_ahead:
                drum.step()
                stop.add_reading(drum.is_home())
    return gaps


class LetterStopTest(unittest.TestCase):
    def test_same_as_element(self):
        rng = random.Random(1)
        for turn_steps in (2048, 2046, 2050, 2038):
            for _ in range(12):
                angle, magnet_steps = rng.randrange(turn_steps), rng.randrange(20, 120)
                old_drum, new_drum = Drum(angle, turn_steps, magnet_steps), Drum(angle, turn_steps, magnet_steps)
                element, stop = Element(), LetterStop()
                target = None
                for i in range(8):
                    if i % 4 or target is None:
                        target = rng.randrange(1, turn_steps - 1)
                    # the same target again, or a new one
                    position = target + 2048 * rng.choice([0, 0, 1, 2, 3])
                    old_steps, new_steps = old_drum.steps, new_drum.steps
                    run_element(old_drum, element, position)
                    gaps = run_letter_stop(new_drum, stop, position)
                    self.assertIsNone(stop.panic)
                    error = (new_drum.angle - old_drum.angle + turn_steps // 2) % turn_steps - turn_steps // 2
                    self.assertLessEqual(abs(error), 13)
                    if i:  # the first one has to find the magnet
                        self.assertLessEqual(abs((new_drum.steps - new_steps) - (old_drum.steps - old_steps)), 26)
                    if i > 2:  # has measured a turn
                        self.assertLessEqual(gaps, 1)

    def test_already_there(self):
        stop = LetterStop()
        stop.position = 500
        self.assertFalse(stop.set_target(500))
        self.assertTrue(stop.is_stopped())
        self.assertTrue(stop.set_target(500, 1))
        self.assertEqual(stop.next_steps(), 2048)

    def test_new_target_while_moving(self):
        stop = LetterStop()
        stop.position = 100
        stop.set_target(900)
        stop.queued(stop.next_steps())
        stop.cancelled(795)
        stop.set_target(300)
        self.assertEqual(stop.next_steps(), 195)

    def test_no_magnet(self):
        stop = LetterStop()
        run_letter_stop(Drum(magnet_steps=0), stop, 900)
        self.assertEqual(stop.panic, 'missed home')

    def test_stuck_sensor(self):
        stop = LetterStop()
        run_letter_stop(Drum(magnet_steps=2048), stop, 900)
        self.assertEqual(stop.panic, 'dwell home')

    def test_lose_position(self):
        drum, stop = Drum(700), LetterStop()
        run_letter_stop(drum, stop, 300)
        stop.set_target(1500)
        stop.queued(stop.next_steps())
        for _ in range(1200):
            drum.step()
        stop.lose_position(1200)
        self.assertEqual(stop.steps_ahead, 0)
        while not stop.is_stopped():
            stop.queued(stop.next_steps())
            while stop.steps_ahead:
                drum.step()
                stop.add_reading(drum.is_home())
        self.assertEqual(drum.angle, 1500)


if __name__ == '__main__':
    unittest.main()
