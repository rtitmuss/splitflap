import random
from math import ceil

from StepperMotor import STEPS_PER_REVOLUTION, stepper_sub_offset

LETTERS = ' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789:.-?!$&#'
_STEPS_PER_LETTER = STEPS_PER_REVOLUTION / len(LETTERS)

# PioMessage has speeds in tenths of an rpm
SPEED_PER_RPM = 10
_MIN_SPEED = 1 * SPEED_PER_RPM
_MAX_SPEED = 15 * SPEED_PER_RPM
_MAX_PIO_DELAY_MS = 4 * 0xffff


def _fisher_yates_shuffle(arr):
    for i in range(len(arr) - 1, 0, -1):
        j = random.randint(0, i)
        arr[i], arr[j] = arr[j], arr[i]
    return arr


def _letter_position(letter):
    index = LETTERS.find(letter.upper())
    if index == -1:
        raise ValueError('invalid letter')

    return ceil((index + 0.5) * _STEPS_PER_LETTER)


def run_ms(steps: int, start_speed: int, end_speed: int) -> int:
    # time to turn, when the speed changes evenly over time
    return steps * 2 * 60_000 * SPEED_PER_RPM // (STEPS_PER_REVOLUTION * (start_speed + end_speed))


class Message:
    # driven by python, see ElementGpio.py
    is_pio = False

    def __init__(self, rpm: int, element_delay: [int], element_position: [int]):
        self.rpm = rpm
        self.element_delay = element_delay
        self.element_position = element_position

    def __str__(self):
        return 'rpm: {}, delay: {}, position: {}'.format(self.rpm, self.element_delay, self.element_position)

    def __eq__(self, other):
        return self.is_pio == other.is_pio \
            and self.rpm == other.rpm \
            and self.element_delay == other.element_delay \
            and self.element_position == other.element_position

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.start, key.stop, key.step
            return Message(self.rpm, self.element_delay[start:stop:step], self.element_position[start:stop:step])
        else:
            return Message(self.rpm, [self.element_delay[key]], [self.element_position[key]])

    def __len__(self):
        return len(self.element_position)

    def get_rpm(self) -> int:
        return self.rpm

    def get_element_delay(self) -> [int]:
        return self.element_delay

    def get_element_position(self) -> [int]:
        return self.element_position

    @classmethod
    def word_start_in_sync(cls, rpm: int, word: str):
        element_position = list(map(_letter_position, word))
        return Message(rpm, [0] * len(element_position), element_position)

    @classmethod
    def word_sweep(cls, rpm: int, word: str, sweep_offset: int):
        element_position = list(map(_letter_position, word))
        elements_delay = [int(i * _STEPS_PER_LETTER * sweep_offset) for i in range(len(element_position))]
        return Message(rpm, elements_delay, element_position)

    @classmethod
    def word_diagonal_sweep(cls, rpm: int, word: str, sweep_offset: int, num_rows: int, num_cols: int):
        element_position = list(map(_letter_position, word))
        elements_delay = []
        for i in range(num_rows):
            for j in range(i, i + num_cols):
                elements_delay.append(int(j * _STEPS_PER_LETTER * sweep_offset))
        return Message(rpm, elements_delay, element_position)

    @classmethod
    def word_random(cls, rpm: int, word: str, sweep_offset: int):
        element_position = list(map(_letter_position, word))
        random_delay = _fisher_yates_shuffle(list(range(len(element_position))))
        elements_delay = [int(i * _STEPS_PER_LETTER * sweep_offset) for i in random_delay]
        return Message(rpm, elements_delay, element_position)

    @classmethod
    def word_end_in_sync(cls, rpm: int, word: str, motor_position: [int]):
        element_position = list(map(_letter_position, word))
        len_element_position = len(element_position)

        padded_motor_position = motor_position + [0] * (len_element_position - len(motor_position))

        for i, position in enumerate(element_position):
            if padded_motor_position[i] == position:
                element_position[i] += STEPS_PER_REVOLUTION

        element_steps = \
            [stepper_sub_offset(element_position[i], padded_motor_position[i]) for i in range(len_element_position)]

        max_steps = max(element_steps)

        elements_delay = [max_steps - step for step in element_steps]

        return Message(rpm, elements_delay, element_position)


class PioMessage:
    # Driven by hardware, see ElementPio.py. Each flap has its own delay in ms,
    # and its own speed that can change evenly from the first step to the last.
    is_pio = True

    def __init__(self, element_delay: [int], element_position: [int], start_speed: [int], end_speed: [int]):
        self.element_delay = element_delay
        self.element_position = element_position
        self.start_speed = start_speed
        self.end_speed = end_speed

    def __str__(self):
        return 'pio delay: {}, position: {}, speed: {} to {}'.format(
            self.element_delay, self.element_position, self.start_speed, self.end_speed)

    def __eq__(self, other):
        return isinstance(other, PioMessage) \
            and self.element_delay == other.element_delay \
            and self.element_position == other.element_position \
            and self.start_speed == other.start_speed \
            and self.end_speed == other.end_speed

    def __getitem__(self, key: slice):
        return PioMessage(self.element_delay[key], self.element_position[key],
                          self.start_speed[key], self.end_speed[key])

    def __len__(self):
        return len(self.element_position)

    def get_element_delay(self) -> [int]:
        return self.element_delay

    def get_element_position(self) -> [int]:
        return self.element_position

    @classmethod
    def from_message(cls, message: Message):
        n = len(message)
        speed = max(_MIN_SPEED, min(_MAX_SPEED, message.rpm * SPEED_PER_RPM))
        return PioMessage([min(_MAX_PIO_DELAY_MS, run_ms(delay, speed, speed)) for delay in message.element_delay],
                          message.element_position, [speed] * n, [speed] * n)

    def to_message(self) -> Message:
        # the nearest that the other driver can do: one speed for all flaps
        speed = max(self.start_speed + self.end_speed + [_MIN_SPEED])
        rpm = min(_MAX_SPEED, speed) // SPEED_PER_RPM
        return Message(rpm, [delay * rpm * STEPS_PER_REVOLUTION // 60_000 for delay in self.element_delay],
                       self.element_position)
