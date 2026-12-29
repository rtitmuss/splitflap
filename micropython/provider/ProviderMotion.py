import random
import time
from math import ceil
from typing import List, Union, Tuple

from Message import Message, PioMessage, run_ms, _MIN_SPEED, _MAX_SPEED, SPEED_PER_RPM, _STEPS_PER_LETTER
from StepperMotor import STEPS_PER_REVOLUTION
from primary.Display import Display
from provider.Provider import Provider, parse_rpm

# The sound of a stream: a few flaps are always turning, and the number swells
# and fades over time. At least two are turning, so that it never sounds like
# one flap taking over from another. With pio the next message starts while the
# last flaps are still turning. Otherwise it can only start once every flap has
# stopped, so each message is long, and begins and ends with few flaps to make
# the join less noticeable.
_DEFAULT_RPM = 10
_DEFAULT_FLAPS = 3
_MIN_FLAPS = 2
_MESSAGE_STEPS = 12 * STEPS_PER_REVOLUTION  # 72s at 10 rpm

# the number of flaps turning is updated this often, 1.5s at 10 rpm
_SLICE_STEPS = STEPS_PER_REVOLUTION // 4
_SLICES = _MESSAGE_STEPS // _SLICE_STEPS
_SLICES_PER_SWELL = 8

# With pio the sound comes in waves: flaps speed up and more of them join in,
# until the peak, and then they slow down and stop until a few are left. Every
# message is one wave. Times are in seconds at 10 rpm, and longer when slower.
_MIN_RISE_S = 7
_MAX_RISE_S = 15
_MAX_SECOND_MS = 3000  # the longest delay that fits in a message is 262s
# percentages of the average speed
_MIN_TROUGH_PACE = 35
_MAX_TROUGH_PACE = 60
_MIN_PEAK_PACE = 120
_MAX_PEAK_PACE = 160
_PACE_VARIATION = 8  # between flaps, so that they don't fall in step

# the next message is sent this long before the end. a flap turns less than
# once in this time, so it only has to be told which letter to stop at
_JOIN_S = 3
_IDLE_MS = 500  # after a flap should have stopped
_MAX_RUN_STEPS = 14 * STEPS_PER_REVOLUTION  # to fit in 16 bits


def _parse_flaps(args: dict, num_elements: int) -> int:
    try:
        flaps = int(args.get('flaps', _DEFAULT_FLAPS))
    except ValueError:
        flaps = _DEFAULT_FLAPS
    return max(1, min(num_elements, flaps))


def _swell(flaps: int, max_flaps: int) -> List[int]:
    # number of flaps turning in each slice, moving smoothly between random
    # levels around the average
    min_flaps = min(_MIN_FLAPS, flaps, max_flaps)
    levels = [random.randint(20, 180) * flaps / 100 for _ in range(_SLICES // _SLICES_PER_SWELL + 1)]
    levels[0] = levels[-1] = min_flaps

    counts = []
    for i in range(_SLICES):
        level = i // _SLICES_PER_SWELL
        part = (i % _SLICES_PER_SWELL) / _SLICES_PER_SWELL
        count = levels[level] * (1 - part) + levels[level + 1] * part
        counts.append(max(min_flaps, min(max_flaps, int(count + 0.5))))
    return counts


def _shuffled(elements) -> List[int]:
    order = list(elements)
    for i in range(len(order) - 1, 0, -1):
        j = random.randint(0, i)
        order[i], order[j] = order[j], order[i]
    return order


def _schedule(counts: List[int], num_elements: int) -> List[Tuple[int, int]]:
    # (start, end) slice for each run. each element can only run once, so
    # runs are just long enough for the elements to last
    max_slices = max(2, -(-sum(counts) // num_elements) + 1)
    active = []
    runs = []
    for i, count in enumerate(counts):
        # oldest first: swap flaps that have had their turn, then fade
        unused = num_elements - len(runs) - len(active)
        while active and i - active[0] >= max_slices and unused > 0:
            runs.append((active.pop(0), i))
            unused -= 1
        while len(active) > count:
            runs.append((active.pop(0), i))
        while len(active) < count and len(runs) + len(active) < num_elements:
            active.append(i)
    return runs + [(start, len(counts)) for start in active]


def _overlap(slice_length: int) -> int:
    # start this long before another flap stops. different each time, so that
    # flaps don't fall in step
    return slice_length // 3 + random.randint(0, slice_length // 4)


def _run_position(motor_position: int, steps: int) -> Tuple[int, int]:
    # steps and element position to turn for about this many steps, ending with
    # a letter showing
    end = (motor_position + steps) % STEPS_PER_REVOLUTION
    target = ceil((int(end / _STEPS_PER_LETTER) + 0.5) * _STEPS_PER_LETTER)
    steps += target - end

    # the first pass of the target uses up a rotation, if not already there
    rotations = steps // STEPS_PER_REVOLUTION
    if steps % STEPS_PER_REVOLUTION:
        rotations += 1
    return steps, rotations * STEPS_PER_REVOLUTION + target


def _between(start: int, end: int, part: float) -> int:
    return int(start + (end - start) * part)


def _wave(num_flaps: int, num_elements: int, second_ms: int, trough_pace: int, next_trough_pace: int) \
        -> List[Tuple[int, int, int, int]]:
    # (start ms, end ms, start pace, end pace) for each run, in time order. the
    # first ones overlap with the end of the previous wave
    peak_pace = random.randint(_MIN_PEAK_PACE, _MAX_PEAK_PACE)
    rise_ms = random.randint(_MIN_RISE_S * second_ms, _MAX_RISE_S * second_ms)
    fall_ms = random.randint(_MIN_RISE_S * second_ms, _MAX_RISE_S * second_ms)

    # the average is about half way between the trough and the peak
    peak_flaps = (2 * num_flaps - _MIN_FLAPS) * random.randint(75, 175) // 100
    peak_flaps = max(1, min(num_elements // 2, max(_MIN_FLAPS + 1, peak_flaps)))
    extra_flaps = peak_flaps - _MIN_FLAPS

    rising, falling = [], []
    for i in range(peak_flaps):
        # a run can only speed up or slow down, so all are replaced at the peak
        if i < _MIN_FLAPS:
            joins = leaves = 0
        else:
            # spread out evenly, but not exactly
            joins = (i - _MIN_FLAPS + random.randint(30, 100) / 100) / (extra_flaps + 1)
            leaves = (i - _MIN_FLAPS + random.randint(30, 100) / 100) / (extra_flaps + 1)
        start_ms = int(rise_ms * joins) - (_overlap(second_ms) if not joins else 0)
        rising.append((start_ms, rise_ms, _between(trough_pace, peak_pace, joins), peak_pace))
        # only the first ones overlap, or there would be twice as many
        swap_ms = -_overlap(second_ms) if i < _MIN_FLAPS else random.randint(0, second_ms // 4)
        falling.append((rise_ms + swap_ms, rise_ms + int(fall_ms * (1 - leaves)),
                        peak_pace, _between(next_trough_pace, peak_pace, leaves)))
    return rising + falling


class _PioRun:
    def __init__(self, start_ms: int, duration_ms: int, position: int, start_speed: int, end_speed: int):
        self.start_ms = start_ms
        self.duration_ms = duration_ms
        self.end_ms = start_ms + duration_ms
        self.position = position
        self.start_speed = start_speed
        self.end_speed = end_speed

    def continue_from(self, ms: int):
        # change to the part that is left at this time
        if self.start_ms >= ms:
            self.start_ms -= ms
            self.end_ms -= ms
            return
        left_ms = max(0, self.end_ms - ms)
        self.start_speed = self.end_speed \
            - (self.end_speed - self.start_speed) * left_ms // max(1, self.duration_ms)
        self.duration_ms = self.end_ms = left_ms
        self.start_ms = 0
        self.position %= STEPS_PER_REVOLUTION


def _to_speed(rpm: int, pace: int) -> int:
    pace += random.randint(-_PACE_VARIATION, _PACE_VARIATION)
    return max(_MIN_SPEED, min(_MAX_SPEED, rpm * SPEED_PER_RPM * pace // 100))


def _new_run(start_ms: int, end_ms: int, start_speed: int, end_speed: int, motor_position: int) -> _PioRun:
    steps = (end_ms - start_ms) * (start_speed + end_speed) * STEPS_PER_REVOLUTION // (2 * 60_000 * SPEED_PER_RPM)
    steps, position = _run_position(motor_position, min(_MAX_RUN_STEPS, steps))
    return _PioRun(start_ms, run_ms(steps, start_speed, end_speed), position, start_speed, end_speed)


class ProviderMotion(Provider):
    # a new web message doesn't have to wait for the motion to end
    interruptible = True
    override_minutes = 10

    def __init__(self):
        self.args = None
        self.runs = {}  # the last run of each element, with pio
        self.join_ms = 0
        self.join_ticks = 0
        self.trough_pace = _MIN_TROUGH_PACE

    def get_message(self, args: dict[str, str], display: Display, motor_position: List[int]) \
            -> Tuple[Message, Union[int, None]]:
        num_elements = display.display_length()
        flaps = _parse_flaps(args, num_elements)
        average_rpm = min(_MAX_SPEED // SPEED_PER_RPM, parse_rpm(args, _DEFAULT_RPM))
        if self.use_pio:
            return self._pio_message(args, flaps, average_rpm, motor_position)
        self.continues = False

        element_delay = [0] * num_elements
        element_position = [position % STEPS_PER_REVOLUTION for position in motor_position]

        schedule = _schedule(_swell(flaps, num_elements), num_elements)
        for element, (start, end) in zip(_shuffled(range(num_elements)), schedule):
            offset = random.randint(0, int(_STEPS_PER_LETTER))
            if start:
                offset = -_overlap(_SLICE_STEPS)
            element_delay[element] = start * _SLICE_STEPS + offset
            _, element_position[element] = _run_position(
                motor_position[element], (end - start) * _SLICE_STEPS - offset)

        # all flaps turn at the same speed, so this can only vary by message
        rpm = max(1, average_rpm * random.randint(70, 130) // 100)
        return Message(rpm, element_delay, element_position), 1

    def _pio_message(self, args: dict[str, str], flaps: int, rpm: int, motor_position: List[int]) \
            -> Tuple[PioMessage, int]:
        num_elements = len(motor_position)
        second_ms = min(_MAX_SECOND_MS, 10_000 // rpm)
        first_ms = second_ms  # time for the first flaps to start
        idle = range(num_elements)

        is_join = self.continues and args is self.args and len(self.runs) == num_elements \
            and abs(time.ticks_diff(time.ticks_ms(), self.join_ticks)) < second_ms
        if is_join:
            # some flaps are still turning. leave them to finish
            idle = [i for i, run in self.runs.items() if run.end_ms + _IDLE_MS < self.join_ms]
            for run in self.runs.values():
                run.continue_from(self.join_ms)
            first_ms = _JOIN_S * second_ms
        else:
            # flaps without a run stay where they are
            speed = rpm * SPEED_PER_RPM
            self.runs = {i: _PioRun(0, 0, position % STEPS_PER_REVOLUTION, speed, speed)
                         for i, position in enumerate(motor_position)}

        if not is_join or len(idle) >= 2 * _MIN_FLAPS:
            next_trough_pace = random.randint(_MIN_TROUGH_PACE, _MAX_TROUGH_PACE)
            wave = _wave(flaps, len(idle), second_ms, self.trough_pace, next_trough_pace)
            self.trough_pace = next_trough_pace
            for element, (start_ms, end_ms, start_pace, end_pace) in zip(_shuffled(idle), wave):
                self.runs[element] = _new_run(
                    first_ms + start_ms, first_ms + end_ms, _to_speed(rpm, start_pace), _to_speed(rpm, end_pace),
                    self.runs[element].position)
            wave_ms = max(end_ms for _, end_ms, _, _ in wave)
            self.join_ms = first_ms + wave_ms - _JOIN_S * second_ms
            self.continues = True
        else:
            # not enough flaps to join another message, so let them all stop
            self.join_ms = 1
            self.continues = False

        self.args = args
        self.join_ticks = time.ticks_add(time.ticks_ms(), self.join_ms)
        runs = [self.runs[i] for i in range(num_elements)]
        return PioMessage([run.start_ms for run in runs], [run.position for run in runs],
                          [run.start_speed for run in runs], [run.end_speed for run in runs]), self.join_ms
