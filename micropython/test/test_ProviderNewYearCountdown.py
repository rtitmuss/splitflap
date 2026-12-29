import calendar
import time
import unittest

from Message import LETTERS, _letter_position, run_ms
from StepperMotor import STEPS_PER_REVOLUTION
from primary.Display import Display
from provider.Clock import Clock
from provider.ProviderNewYearCountdown import (
    ProviderNewYearCountdown, _CHANGE_MS, _DRUMROLL_RPM, _SEND_MS, _STEP_US, _ms_for)

ORDER = ['vurqnmjifeba', 'xwtspolkhgdc']


def utc_ms(*args):
    return calendar.timegm(args + (0,) * (6 - len(args)) + (0, 0, 0)) * 1000


def run_steps(message, motor_position):
    # steps that each flap turns for, see Element.step
    steps = []
    for target, position in zip(message.element_position, motor_position):
        distance = (target - position) % STEPS_PER_REVOLUTION
        rotations = target // STEPS_PER_REVOLUTION
        if distance and rotations:
            rotations -= 1
        steps.append(distance + rotations * STEPS_PER_REVOLUTION)
    return steps


class NewYearCountdownTest(unittest.TestCase):
    def setUp(self):
        self.now_ms = 0
        self.display = Display(ORDER, [0] * 24)
        self.provider = ProviderNewYearCountdown(lambda: self.now_ms)
        self.motor_position = [_letter_position(' ')] * 24
        self.real_ticks_ms = time.ticks_ms
        time.ticks_ms = lambda: self.now_ms % (1 << 30)
        self.real_data = Clock.timezone_data
        Clock.timezone_data = {'UTC': {'current_offset': 0, 'last_updated': 1e12},
                               'Test/Zone': {'current_offset': 3600, 'last_updated': 1e12}}

    def tearDown(self):
        time.ticks_ms = self.real_ticks_ms
        Clock.timezone_data = self.real_data

    def rows(self, *date, args={}):
        self.now_ms = utc_ms(*date)
        _, interval_ms = self.provider.get_message(args, self.display, self.motor_position)
        word = self.provider.last_word
        return word[:12], word[12:], interval_ms

    def drumroll(self, message, interval_ms, change_ms, late_ms):
        # play messages that change the speed of moving flaps. returns when
        # each flap starts and stops, how far it turned and the speeds
        starts, stops, turned, rpms = [None] * 24, [None] * 24, [0] * 24, []
        position = list(self.motor_position)
        while message:
            rpms.append(message.rpm)
            delay, left = list(message.element_delay), run_steps(message, position)
            continues = self.provider.continues
            begin_ms = self.now_ms + change_ms
            steps = 100_000
            if continues:
                steps = 0
                while _ms_for(steps, message.rpm) < interval_ms + late_ms - change_ms:
                    steps += 1
            for i in range(24):
                run = max(0, min(left[i], steps - delay[i]))
                if run and starts[i] is None:
                    starts[i] = begin_ms + _ms_for(delay[i], message.rpm)
                if run and run == left[i]:
                    stops[i] = begin_ms + _ms_for(delay[i] + run, message.rpm)
                turned[i] += run
                position[i] = (position[i] + run) % STEPS_PER_REVOLUTION
            if not continues:
                break
            self.now_ms += interval_ms + late_ms
            message, interval_ms = self.provider.get_message(self.args, self.display, list(position))
        self.assertEqual(position, [_letter_position(c) for c in self.provider.last_word])
        self.motor_position = position
        self.now_ms += interval_ms
        return starts, stops, turned, rpms

    def test_drumroll(self):
        self.args = {}
        midnight = utc_ms(2027, 1, 1)
        after_tick = '  BYE 2026    23:59:50  '
        for change_ms, late_ms in ((_CHANGE_MS, 0), (_CHANGE_MS, 25), (80, 10), (170, 10)):
            for word in (after_tick, ' ' * 24, 'ABCDEFGHIJKLMNOPQRSTUVWX'):
                for before_ms in (9780, 9000, 7600):
                    self.provider.drumroll = None
                    self.provider.continues = False
                    self.motor_position = [_letter_position(c) for c in word]
                    self.now_ms = midnight - before_ms
                    message, interval_ms = self.provider.get_message({}, self.display, self.motor_position)
                    starts, stops, turned, rpms = self.drumroll(message, interval_ms, change_ms, late_ms)

                    self.assertEqual(rpms, _DRUMROLL_RPM)
                    # together, and on time
                    self.assertTrue(max(stops) - min(stops) <= 5)
                    self.assertTrue(abs(max(stops) - midnight) < 300)
                    self.assertTrue(min(turned) > 0)
                    if word == after_tick and before_ms == 9780:
                        # it builds up from a few flaps to all of them
                        self.assertTrue(min(starts) - (midnight - before_ms) < 300)
                        self.assertTrue(500 < midnight - max(starts) < 4000)

    def test_pio_drumroll(self):
        midnight = utc_ms(2027, 1, 1)
        self.provider.use_pio = True
        for word in ('  BYE 2026    23:59:50  ', ' ' * 24, ' HAPPY  NEW  YEAR  2027 ', 'ABCDEFGHIJKLMNOPQRSTUVWX'):
            for before_ms in (9780, 9000, 7600):
                self.motor_position = [_letter_position(c) for c in word]
                self.now_ms = midnight - before_ms
                message, interval_ms = self.provider.get_message({}, self.display, self.motor_position)
                self.assertTrue(message.is_pio)
                self.assertFalse(self.provider.continues)
                self.assertTrue(before_ms <= interval_ms < before_ms + 500)
                self.assertEqual([p % STEPS_PER_REVOLUTION for p in message.element_position],
                                 [_letter_position(c) for c in ' HAPPY  NEW  YEAR  2027 '])
                total_ms = before_ms - _SEND_MS
                for delay, steps, start, end in zip(message.element_delay, run_steps(message, self.motor_position),
                                                    message.start_speed, message.end_speed):
                    self.assertTrue(steps > 0)
                    self.assertTrue(abs(delay + run_ms(steps, start, end) - total_ms) <= 30)
                    # everything that turns has the same speed
                    self.assertTrue(abs(start - (50 + 100 * delay / total_ms)) <= 1)
                    self.assertEqual(end, 150)

    def test_finished_flaps_do_not_wait(self):
        # a slow panel can still be turning flaps that should have stopped. if
        # each tick made them wait, they would never reach their letters
        self.now_ms = utc_ms(2026, 12, 31, 23, 59, 6)
        self.motor_position = [_letter_position(c) for c in '  BYE 2026    23:59:06  ']
        message, _ = self.provider.get_message({}, self.display, self.motor_position)
        steps = run_steps(message, self.motor_position)
        self.assertEqual(sum(1 for step in steps if step), 2)
        for delay, step in zip(message.element_delay, steps):
            if not step:
                self.assertEqual(delay, 0)

    def play(self, start_ms, end_ms, args={}, late_ms=0):
        # (time, first flap starts, flaps stop, word, steps) for each message
        self.now_ms = start_ms
        shown = []
        while self.now_ms < end_ms:
            message, interval_ms = self.provider.get_message(args, self.display, self.motor_position)
            if self.provider.continues:
                self.args, now_ms = args, self.now_ms
                starts, stops, turned, _ = self.drumroll(message, interval_ms, _CHANGE_MS, late_ms)
                shown.append((now_ms, min(starts), max(stops), self.provider.last_word, turned))
                continue
            self.assertTrue(min(message.element_delay) >= 0)
            self.assertTrue(max(message.element_delay + message.element_position) < 32768)
            steps = run_steps(message, self.motor_position)
            moving = [(delay, delay + step) for delay, step in zip(message.element_delay, steps) if step]
            to_ms = _STEP_US / 1000
            begin, end = min(moving)[0] if moving else 0, max((m[1] for m in moving), default=0)
            stop_ms = self.now_ms + _SEND_MS + end * to_ms
            shown.append((self.now_ms, self.now_ms + _SEND_MS + begin * to_ms, stop_ms,
                          self.provider.last_word, steps))
            self.motor_position = [position % STEPS_PER_REVOLUTION for position in message.element_position]
            self.assertEqual(self.motor_position, [_letter_position(c) for c in self.provider.last_word])
            if interval_ms is None:
                break
            self.now_ms = int(max(stop_ms, self.now_ms + interval_ms)) + late_ms
        return shown

    def test_days(self):
        self.assertEqual(self.rows(2025, 1, 2, 1, 1), ('  2026 IN   ', '  363D 22H  ', 59 * 60000))
        self.assertEqual(self.rows(2028, 1, 2, 1, 1), ('  2029 IN   ', '  364D 22H  ', 59 * 60000))
        self.assertEqual(self.rows(2026, 12, 29, 14, 59, 30), ('  2027 IN   ', '   2D 09H   ', 30000))

    def test_last_day(self):
        self.assertEqual(self.rows(2026, 12, 31, 18, 4), ('  2027 IN   ', '   5H 56M   ', 60000))
        self.assertEqual(self.rows(2026, 12, 31, 18, 5, 20), ('NEW YEAR IN ', '   5H 55M   ', 40000))
        self.assertEqual(self.rows(2026, 12, 31, 23, 58), ('  2027 IN   ', '   0H 02M   ', 60000))

    def test_new_years_day(self):
        self.assertEqual(self.rows(2027, 1, 1, 0, 30), (' HAPPY  NEW ', ' YEAR  2027 ', None))
        self.assertEqual(self.rows(2027, 1, 1, 23, 59), (' HAPPY  NEW ', ' YEAR  2027 ', None))

    def test_timezone(self):
        args = {'timezone': 'Test/Zone'}
        self.assertEqual(self.rows(2026, 12, 31, 23, 30, args=args)[:2], (' HAPPY  NEW ', ' YEAR  2027 '))

    def test_midnight(self):
        midnight = utc_ms(2027, 1, 1)
        for late_ms in (0, 40):
            self.setUp_position()
            shown = self.play(midnight - 120_000, midnight + 60_000, late_ms=late_ms)
            ticks = [entry for entry in shown if entry[3].startswith('  BYE 2026')]
            seconds = []
            for _, _, stop_ms, word, _ in ticks:
                self.assertTrue(word[12:].startswith('  23:59:'))
                second = int(word[20:22])
                seconds.append(second)
                self.assertTrue(abs(stop_ms - (midnight - 60_000 + second * 1000)) < 5)
            # it can take a full turn to get to the first one
            self.assertTrue(seconds[0] <= 5)
            self.assertEqual(seconds, [s for s in range(seconds[0], 51) if s % 10 <= 6])

            now, begin, stop_ms, word, steps = [e for e in shown if ' HAPPY  NEW ' in e[3]][0]
            self.assertEqual(word, ' HAPPY  NEW  YEAR  2027 ')
            self.assertTrue(abs(stop_ms - midnight) < 100)
            self.assertTrue(min(steps) > 0)
            self.assertTrue(9000 < stop_ms - begin < 10_000)

    def setUp_position(self):
        self.motor_position = [_letter_position(' ')] * 24

    def test_start_at_any_time(self):
        # such as after a web message
        midnight = utc_ms(2027, 1, 1)
        for before_ms in range(100, 60_000, 700):
            self.motor_position = [_letter_position(LETTERS[(i * 7 + before_ms) % 45]) for i in range(24)]
            shown = self.play(midnight - before_ms, midnight + 1000)
            first = [entry for entry in shown if ' HAPPY  NEW ' in entry[3]][0]
            # a full turn takes 4 seconds
            self.assertTrue(first[2] - midnight <= max(200, 4400 - before_ms))

    def test_party(self):
        midnight = utc_ms(2027, 1, 1)
        self.motor_position = [_letter_position(c) for c in ' HAPPY  NEW  YEAR  2027 ']
        shown = self.play(midnight + 150, midnight + 40 * 60_000)
        self.assertFalse(any(shown[0][4]))  # already there
        words = [entry[3] for entry in shown]
        self.assertEqual(words.count(' HAPPY  NEW  YEAR  2027 '), 31)
        self.assertEqual(len(words), 30 * 6 + 1)
        self.assertEqual(words[-1], ' HAPPY  NEW  YEAR  2027 ')
        for word in words[1:6]:
            self.assertTrue(set(word) <= set('$&# '))

    def test_time_critical(self):
        for date, expected in (((2026, 12, 31, 23, 49), False), ((2026, 12, 31, 23, 50), True),
                               ((2026, 12, 31, 23, 59, 30), True), ((2027, 1, 1, 0, 29), True),
                               ((2027, 1, 1, 0, 30), False)):
            self.rows(*date)
            self.assertEqual(self.provider.time_critical, expected)

    def test_rehearsal(self):
        for start in (utc_ms(2026, 12, 28, 17, 45, 12), utc_ms(2027, 1, 1, 9), utc_ms(2028, 2, 29)):
            for _ in range(2):  # it starts again each time
                self.setUp_position()
                shown = self.play(start, start + 150_000, {'rehearse': '1'})
                self.assertEqual(self.provider.override_minutes, 4)
                self.assertEqual(shown[0][3][12:], '   0H 02M   ')
                greeting = [entry for entry in shown if ' HAPPY  NEW ' in entry[3]][0]
                self.assertTrue(abs(greeting[2] - (start + 120_000)) < 100)

        # and leaves the real countdown alone
        self.assertEqual(self.rows(2026, 12, 29, 14)[0], '  2027 IN   ')
        self.assertIsNone(self.provider.override_minutes)

    def test_other_display_sizes(self):
        for order in (['abcdefghij', 'klmnopqrst'], ['abcdefghijkl'], ['abcd', 'efgh']):
            display = Display(order, [0] * len(''.join(order)))
            size = display.display_length()
            for date in ((2026, 12, 29), (2026, 12, 31, 5, 1), (2026, 12, 31, 23, 59, 55), (2027, 1, 1, 0, 0, 30)):
                self.now_ms = utc_ms(*date)
                message, _ = self.provider.get_message({}, display, [0] * size)
                self.assertEqual(len(message), size)


if __name__ == '__main__':
    unittest.main()
