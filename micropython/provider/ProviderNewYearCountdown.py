import math
import time
from typing import List, Union, Tuple

from Message import Message, PioMessage, SPEED_PER_RPM, _letter_position, run_ms
from StepperMotor import STEPS_PER_REVOLUTION, stepper_sub
from primary.Display import Display
from provider.Clock import Clock
from provider.Provider import Provider
from provider.ProviderArt import _Bands, _RIPPLE_STEPS

# Number of days in each month for a common year (non-leap year)
DAYS_IN_MONTHS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
DAYS_IN_MONTHS_LEAP_YEAR = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]

_MINUTE_MS = 60_000
_DAY_S = 24 * 60 * 60

_SHOW_RPM = 15
_STEP_US = 2010  # measured at 15 rpm, slightly more than the nominal 1953
_SEND_MS = 120  # for a message to reach the panels and the flaps to start

# leave time for the slowest panel to stop before the next message
_SETTLE_MS = 200

# the last minute stops here, and the flaps spin faster and faster until
# midnight
_LAST_TICK_S = 50
_DRUMROLL_RPM = [5, 10, 15]
_DRUMROLL_MIN_MS = 7_500  # needed for every flap to turn, or there is no drumroll
_NOMINAL_STEP_US = 60_000_000 // STEPS_PER_REVOLUTION  # at 1 rpm
_STEP_OVERHEAD_US = _STEP_US - _NOMINAL_STEP_US // _SHOW_RPM

# flaps stop for about this long when the speed changes
_CHANGE_MS = 120
_MIN_STAGE_MS = 300

# a flap that passes the greeting with a full turn left must not be told to
# go round again, so don't change speed close to that point
_PASS_MARGIN_STEPS = 150

# after midnight, each minute shows the greeting and then bands of color
_PARTY_MINUTES = 30
_GREETING_MS = 20_000
_BANDS_MS = 8_000

# no slow network requests from here until the party is over
_QUIET_MINUTES = 10

_REHEARSAL_START_S = 2 * 60  # before midnight
_REHEARSAL_MINUTES = 4


def _days_to_new_year(year: int, month: int, day: int) -> int:
    is_leap_year = (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0))
    days_in_months = DAYS_IN_MONTHS_LEAP_YEAR if is_leap_year else DAYS_IN_MONTHS

    days_passed = sum(days_in_months[:month - 1]) + day
    total_days_in_year = 366 if is_leap_year else 365

    return total_days_in_year - days_passed


def _layout(display: Display, *lines: str) -> str:
    # each line in the middle of its own row
    word = ''
    for line in lines:
        line = line[:display.cols]
        left = (display.cols - len(line)) // 2
        word += ' ' * left + line + ' ' * (display.cols - len(line) - left)
    return display.adjust_word(word)


def _greeting(display: Display, year: int) -> str:
    return _layout(display, 'HAPPY  NEW', f'YEAR  {year:04}')


def _is_tick(second: int) -> bool:
    # the last digit needs over 3s to go from 9 to 0, so it leaves after 6 to
    # be on time
    return second % 10 <= 6 and second <= _LAST_TICK_S


def _steps_in(ms: int, rpm: int) -> int:
    return max(0, ms) * 1000 // (_NOMINAL_STEP_US // rpm + _STEP_OVERHEAD_US)


def _ms_for(steps: int, rpm: int) -> int:
    return max(0, steps) * (_NOMINAL_STEP_US // rpm + _STEP_OVERHEAD_US) // 1000


def _add_turns(targets: List[int], motor_position: List[int], max_steps: int) -> List[int]:
    # as many turns as there is time for
    element_steps = []
    for target, position in zip(targets, motor_position):
        steps = stepper_sub(target, position)
        while steps + STEPS_PER_REVOLUTION <= max_steps:
            steps += STEPS_PER_REVOLUTION
        element_steps.append(steps)
    return element_steps


def _position_after(target: int, steps: int) -> int:
    # the first pass of the target uses up a rotation, if not already there
    rotations = steps // STEPS_PER_REVOLUTION
    if rotations and steps % STEPS_PER_REVOLUTION:
        rotations += 1
    return target + rotations * STEPS_PER_REVOLUTION


class _Drumroll:
    # Flaps join in one by one and stop together. All of them have the same
    # number of steps left once they are turning, so the speed can change
    # without changing where they stop. Every message ends on the word, even if
    # the next one is lost.
    def __init__(self, word: str, motor_position: List[int], available_ms: int):
        self.targets = [_letter_position(letter) for letter in word]
        self.stage = 0

        stages = len(_DRUMROLL_RPM)
        stage_ms = (available_ms - stages * _CHANGE_MS) // stages
        max_steps = sum(_steps_in(stage_ms, rpm) for rpm in _DRUMROLL_RPM)

        self.steps = _add_turns(self.targets, motor_position, max_steps)
        self.steps_left = max(self.steps)
        self.motor_position = motor_position

    def _stage_ms(self, available_ms: int) -> int:
        stages_left = len(_DRUMROLL_RPM) - self.stage
        rpm = _DRUMROLL_RPM[self.stage]
        turning_ms = available_ms - stages_left * _CHANGE_MS
        if stages_left == 1:
            return turning_ms

        stage_ms = turning_ms // stages_left
        if stages_left == 2:
            # change to the final speed at the right time to stop at midnight
            late_steps = _steps_in(turning_ms, _DRUMROLL_RPM[-1]) - self.steps_left
            steps_per_s = _steps_in(1000, _DRUMROLL_RPM[-1]) - _steps_in(1000, rpm)
            stage_ms = late_steps * 1000 // steps_per_s
        stage_ms = max(_MIN_STAGE_MS, min(turning_ms, stage_ms))

        after = self.steps_left - _steps_in(stage_ms, rpm) - STEPS_PER_REVOLUTION
        if 0 <= after < _PASS_MARGIN_STEPS:
            stage_ms -= _ms_for(_PASS_MARGIN_STEPS - after, rpm)
        elif -_PASS_MARGIN_STEPS < after < 0:
            stage_ms += _ms_for(after + _PASS_MARGIN_STEPS, rpm)
        return max(0, stage_ms)

    def next_message(self, motor_position: List[int], available_ms: int) -> Tuple[Message, int, bool]:
        # also returns the time to the next message, and whether there is one
        if self.stage > 0:
            # a flap with a fault doesn't move, so use the one that went furthest
            self.steps_left -= max(stepper_sub(position, before)
                                   for position, before in zip(motor_position, self.motor_position))
        self.motor_position = motor_position

        element_delay = []
        element_position = []
        for target, steps in zip(self.targets, self.steps):
            element_delay.append(max(0, self.steps_left - steps))
            element_position.append(_position_after(target, min(steps, self.steps_left)))

        rpm = _DRUMROLL_RPM[self.stage]
        stage_ms = self._stage_ms(available_ms)
        self.stage += 1
        return Message(rpm, element_delay, element_position), stage_ms + _CHANGE_MS, \
            self.stage < len(_DRUMROLL_RPM)


def _pio_drumroll(word: str, motor_position: List[int], available_ms: int) -> PioMessage:
    # The same in one message, with a speed that changes evenly. Flaps that
    # join in later start at the speed that the others have by then.
    first, last = _DRUMROLL_RPM[0] * SPEED_PER_RPM, _DRUMROLL_RPM[-1] * SPEED_PER_RPM
    total_ms = available_ms - _SEND_MS
    max_steps = total_ms * STEPS_PER_REVOLUTION * (first + last) // (2 * 60_000 * SPEED_PER_RPM)

    targets = [_letter_position(letter) for letter in word]
    element_steps = _add_turns(targets, motor_position, max_steps)
    # the square of the speed changes evenly with the steps
    start_speed = [round(math.sqrt(last ** 2 - (last ** 2 - first ** 2) * steps / max_steps))
                   for steps in element_steps]
    element_delay = [max(0, total_ms - run_ms(steps, speed, last))
                     for steps, speed in zip(element_steps, start_speed)]
    element_position = [_position_after(target, steps) for target, steps in zip(targets, element_steps)]
    return PioMessage(element_delay, element_position, start_speed, [last] * len(word))


def _land_at(word: str, motor_position: List[int], available_ms: int) \
        -> Tuple[Message, bool]:
    # all flaps stop on the word together, after this time. also returns
    # whether there is enough time
    available_steps = max(0, (available_ms - _SEND_MS) * 1000 // _STEP_US)
    element_delay = []
    element_position = []
    is_possible = True
    for letter, position in zip(word, motor_position):
        target = _letter_position(letter)
        steps = stepper_sub(target, position)
        is_possible = is_possible and steps <= available_steps
        # a slow panel may still be finishing the last message. a flap that is
        # nearly there must not wait, or it stays short with every message
        element_delay.append(max(0, available_steps - steps) if steps else 0)
        element_position.append(target)
    return Message(_SHOW_RPM, element_delay, element_position), is_possible


class ProviderNewYearCountdown(Provider):
    def __init__(self, time_ms=None):
        self.time_ms = time_ms or (lambda: time.time_ns() // 1_000_000)
        self.bands = None
        self.drumroll = None
        self.rehearsal_args = None
        self.rehearsal_ticks = 0
        self.rehearsal_ms = 0

    def _local_ms(self, args: dict[str, str]) -> int:
        now_ms = self.time_ms() + Clock.utc_offset(args.get('timezone', 'UTC'), False) * 1000

        if 'rehearse' not in args:
            self.rehearsal_args = None
            self.override_minutes = None
            return now_ms

        # each message from the web has its own args, and starts again
        if args is not self.rehearsal_args:
            self.rehearsal_args = args
            self.rehearsal_ticks = time.ticks_ms()
            t = time.gmtime(now_ms // 1000)
            today_s = now_ms // 1000 // _DAY_S * _DAY_S
            midnight_s = today_s + (_days_to_new_year(t[0], t[1], t[2]) + 1) * _DAY_S
            self.rehearsal_ms = (midnight_s - _REHEARSAL_START_S) * 1000
            self.override_minutes = _REHEARSAL_MINUTES
        return self.rehearsal_ms + time.ticks_diff(time.ticks_ms(), self.rehearsal_ticks)

    def get_message(self, args: dict[str, str], display: Display, motor_position: List[int]) \
            -> Tuple[Message, Union[int, None]]:
        now_ms = self._local_ms(args)
        year, month, day, hour, minute = time.gmtime(now_ms // 1000)[:5]
        is_last_hour = month == 12 and day == 31 and hour == 23
        is_party = month == 1 and day == 1 and hour == 0 and minute < _PARTY_MINUTES
        self.time_critical = is_party or (is_last_hour and minute >= 60 - _QUIET_MINUTES)

        is_drumroll = self.continues
        self.continues = False
        if not is_drumroll:
            self.drumroll = None

        if is_last_hour and minute == 59:
            return self._last_minute(display, motor_position, year, now_ms % _MINUTE_MS)
        if is_party:
            return self._party(display, year, now_ms % _MINUTE_MS)

        if not self.time_critical:
            # keep the offset fresh. this can take several seconds
            Clock.utc_offset(args.get('timezone', 'UTC'))

        self.now_ms = now_ms
        return super().get_message(args, display, motor_position)

    def _log(self, now_ms: int):
        print('[NEW_YEAR] {}.{:03} \'{}\''.format(now_ms // 1000, now_ms % 1000, self.last_word))

    def _last_minute(self, display: Display, motor_position: List[int], year: int, now_ms: int) \
            -> Tuple[Message, int]:
        # count up to midnight: the digits are in this order on the drum, so
        # most seconds are a single flip
        for second in range(now_ms // 1000 + 1, _LAST_TICK_S + 1):
            if _is_tick(second):
                word = _layout(display, f'BYE {year:04}', f'23:59:{second:02}')
                available_ms = second * 1000 - now_ms
                message, is_possible = _land_at(word, motor_position, available_ms)
                if is_possible:
                    self.last_word = word
                    self._log(now_ms)
                    return message, available_ms + _SETTLE_MS

        word = _greeting(display, year + 1)
        available_ms = _MINUTE_MS - now_ms
        self.last_word = word
        self._log(now_ms)
        if self.use_pio and self.drumroll is None and available_ms >= _DRUMROLL_MIN_MS:
            return _pio_drumroll(word, motor_position, available_ms), available_ms + _SETTLE_MS
        if self.drumroll is None and available_ms >= _DRUMROLL_MIN_MS:
            self.drumroll = _Drumroll(word, motor_position, available_ms)
        if self.drumroll:
            message, interval_ms, self.continues = self.drumroll.next_message(motor_position, available_ms)
            print('rpm: {} steps left: {}'.format(message.rpm, self.drumroll.steps_left))
            if self.continues:
                return message, interval_ms
        else:
            message, _ = _land_at(word, motor_position, available_ms)
        return message, available_ms + _SETTLE_MS

    def _party(self, display: Display, year: int, now_ms: int) -> Tuple[Message, int]:
        rows, cols = display.rows, display.cols
        if now_ms < _GREETING_MS:
            self.bands = None
            word = _greeting(display, year)
            interval_ms = _GREETING_MS - now_ms
        else:
            if self.bands is None:
                self.bands = _Bands()
            else:
                self.bands.move()
            word = self.bands.draw(rows, cols)
            interval_ms = _BANDS_MS - (now_ms - _GREETING_MS) % _BANDS_MS

        self.last_word = word
        self._log(now_ms)
        message = Message.word_start_in_sync(_SHOW_RPM, word)
        message.element_delay = [(row + col) * _RIPPLE_STEPS for row in range(rows) for col in range(cols)]
        return message, interval_ms

    def get_word(self, args: dict[str, str], display: Display) -> Tuple[str, Union[int, None]]:
        year, month, day, hour, minute, second = time.gmtime(self.now_ms // 1000)[:6]

        if month == 1 and day == 1:
            return _greeting(display, year), None

        next_minute_ms = _MINUTE_MS - self.now_ms % _MINUTE_MS

        if month == 12 and day == 31:
            minutes_left = 24 * 60 - (hour * 60 + minute)
            title = 'NEW YEAR IN' if minute % 2 and display.cols >= 11 else f'{year + 1:04} IN'
            return _layout(display, title, f'{minutes_left // 60:2}H {minutes_left % 60:02}M'), next_minute_ms

        days_left = _days_to_new_year(year, month, day)
        return _layout(display, f'{year + 1:04} IN', f'{days_left}D {23 - hour:02}H'), \
            (59 - minute) * _MINUTE_MS + next_minute_ms
