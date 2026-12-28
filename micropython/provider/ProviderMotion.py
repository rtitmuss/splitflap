import random
from math import ceil
from typing import List, Union, Tuple

from Message import Message, _STEPS_PER_LETTER
from StepperMotor import STEPS_PER_REVOLUTION
from primary.Display import Display
from provider.Provider import Provider, parse_rpm

# The sound of a stream: a few flaps are always turning, and the number swells
# and fades over time. A new message can only start once every flap has
# stopped, so each message is long, and begins and ends with a single flap to
# make the join less noticeable.
_DEFAULT_RPM = 10
_DEFAULT_FLAPS = 3
_MESSAGE_STEPS = 12 * STEPS_PER_REVOLUTION  # 72s at 10 rpm

# the number of flaps turning is updated this often, 1.5s at 10 rpm
_SLICE_STEPS = STEPS_PER_REVOLUTION // 4
_SLICES = _MESSAGE_STEPS // _SLICE_STEPS
_SLICES_PER_SWELL = 8


def _parse_flaps(args: dict, num_elements: int) -> int:
    try:
        flaps = int(args.get('flaps', _DEFAULT_FLAPS))
    except ValueError:
        flaps = _DEFAULT_FLAPS
    return max(1, min(num_elements, flaps))


def _swell(flaps: int, max_flaps: int) -> List[int]:
    # number of flaps turning in each slice, moving smoothly between random
    # levels around the average
    levels = [random.randint(20, 180) * flaps / 100 for _ in range(_SLICES // _SLICES_PER_SWELL + 1)]
    levels[0] = levels[-1] = 1

    counts = []
    for i in range(_SLICES):
        level = i // _SLICES_PER_SWELL
        part = (i % _SLICES_PER_SWELL) / _SLICES_PER_SWELL
        count = levels[level] * (1 - part) + levels[level + 1] * part
        counts.append(max(1, min(max_flaps, int(count + 0.5))))
    return counts


def _schedule(counts: List[int], num_elements: int) -> List[Tuple[int, int]]:
    # (start, end) slice for each run. each element can only run once, so
    # runs are just long enough for the elements to last
    max_slices = max(2, -(-sum(counts) // num_elements) + 1)
    active = []
    runs = []
    for i, count in enumerate(counts):
        # oldest first: swap flaps that have had their turn, then fade
        while active and i - active[0] >= max_slices and len(runs) + len(active) < num_elements:
            runs.append((active.pop(0), i))
        while len(active) > count:
            runs.append((active.pop(0), i))
        while len(active) < count and len(runs) + len(active) < num_elements:
            active.append(i)
    return runs + [(start, len(counts)) for start in active]


def _run_position(motor_position: int, steps: int) -> int:
    # element position that turns for about this many steps, ending with a
    # letter showing
    end = (motor_position + steps) % STEPS_PER_REVOLUTION
    target = ceil((int(end / _STEPS_PER_LETTER) + 0.5) * _STEPS_PER_LETTER)
    steps += target - end

    # the first pass of the target uses up a rotation, if not already there
    rotations = steps // STEPS_PER_REVOLUTION
    if steps % STEPS_PER_REVOLUTION:
        rotations += 1
    return rotations * STEPS_PER_REVOLUTION + target


class ProviderMotion(Provider):
    # a new web message doesn't have to wait for the motion to end
    interruptible = True
    override_minutes = 10

    def get_message(self, args: dict[str, str], display: Display, motor_position: List[int]) \
            -> Tuple[Message, Union[int, None]]:
        num_elements = display.display_length()
        flaps = _parse_flaps(args, num_elements)

        order = list(range(num_elements))
        for i in range(num_elements - 1, 0, -1):
            j = random.randint(0, i)
            order[i], order[j] = order[j], order[i]

        element_delay = [0] * num_elements
        element_position = [position % STEPS_PER_REVOLUTION for position in motor_position]

        for element, (start, end) in zip(order, _schedule(_swell(flaps, num_elements), num_elements)):
            # starting part way through a letter stops flaps falling in step
            offset = random.randint(0, int(_STEPS_PER_LETTER))
            element_delay[element] = start * _SLICE_STEPS + offset
            element_position[element] = _run_position(
                motor_position[element], (end - start) * _SLICE_STEPS - offset)

        # all flaps turn at the same speed, so this can only vary by message
        rpm = max(1, parse_rpm(args, _DEFAULT_RPM) * random.randint(70, 130) // 100)
        return Message(rpm, element_delay, element_position), 1
