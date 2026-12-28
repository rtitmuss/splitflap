import random
from typing import List, Union, Tuple

from Message import Message
from primary.Display import Display
from provider.Provider import Provider, parse_rpm

# Slanted bands of color that flow across the display. $ & # are solid color
# flaps, next to each other on the drum and followed by blank, which is black.
# The bands are in the same order and always move the way that takes a flap to
# the next color, which is a single flip. Only going from black to the first
# color takes most of a turn.
_COLORS = '$&# '

_DEFAULT_HOLD_S = 40
_MIN_HOLD_S = 5

# bands of different widths, repeated when they run out
_BANDS = 2 * len(_COLORS)
_MIN_WIDTH = 2
_MAX_WIDTH = 5

# how far the bands move along each time
_SHIFT_COLS = 2

# number of times the bands move before new ones are made
_MIN_FRAMES = 5
_MAX_FRAMES = 9

# delay between neighbouring flaps, so that changes wipe over the display
_RIPPLE_STEPS = 130


def _parse_hold(args: dict) -> int:
    try:
        return max(_MIN_HOLD_S, int(args.get('hold', _DEFAULT_HOLD_S)))
    except ValueError:
        return _DEFAULT_HOLD_S


class _Bands:
    def __init__(self):
        self.strip = ''
        previous = 0
        for i in range(_BANDS):
            # neighbours have different widths, so the bands look uneven
            width = random.choice([w for w in range(_MIN_WIDTH, _MAX_WIDTH + 1) if w != previous])
            self.strip += _COLORS[i % len(_COLORS)] * width
            previous = width

        self.slant = random.choice([-2, -1, 1, 2])
        self.to_left = random.choice([True, False])
        self.offset = random.randint(0, len(self.strip) - 1)

    def move(self):
        self.offset += _SHIFT_COLS

    def draw(self, rows: int, cols: int) -> str:
        word = ''
        for row in range(rows):
            for col in range(cols):
                position = col if self.to_left else cols - 1 - col
                word += self.strip[(position + self.slant * row + self.offset) % len(self.strip)]
        return word


class ProviderArt(Provider):
    override_minutes = 10

    def __init__(self):
        self.bands = None
        self.frames_left = 0

    def get_message(self, args: dict[str, str], display: Display, motor_position: List[int]) \
            -> Tuple[Message, Union[int, None]]:
        if self.frames_left == 0:
            self.bands = _Bands()
            self.frames_left = random.randint(_MIN_FRAMES, _MAX_FRAMES)
        else:
            self.bands.move()
        self.frames_left -= 1

        rows, cols = display.rows, display.cols
        word = self.bands.draw(rows, cols)
        self.last_word = word

        message = Message.word_start_in_sync(parse_rpm(args), word)
        # wipe in the direction that the bands move
        message.element_delay = [((cols - 1 - col if self.bands.to_left else col) + row) * _RIPPLE_STEPS
                                 for row in range(rows) for col in range(cols)]
        return message, _parse_hold(args) * 1000
