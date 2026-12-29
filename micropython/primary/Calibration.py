import json

from typing import Tuple, Union

from Message import Message, _letter_position, _STEPS_PER_LETTER
from primary.Display import Display

# Letters are not evenly spaced on the drum, so one letter is not enough to
# find the offset that suits them all. These are spread out over the drum, and
# A shows how far blank can go, which is where the magnet is.
_CALIBRATE_LETTERS = 'AFS1'


def _expected_position(letter: str) -> float:
    # where the letter should appear, when a flap stops in the middle of it
    return _letter_position(letter) - _STEPS_PER_LETTER / 2


class Calibration:
    def __init__(self, display: Display):
        self.display = display
        self.message = None
        self.is_stopped = True  # updated by the main loop

    def process_post(self, body: bytes) -> Tuple[int, bytes, str]:
        try:
            data = json.loads(body.decode('utf-8'))
            position = int(data.get('position', 0))
            num_elements = self.display.display_length()
            raw = Message(15, [0] * num_elements, [position] * num_elements)
            self.message = self.display.virtual_to_physical(raw)
            print(f"[CALIBRATE] Position: {position}")
            return 200, b'', 'text/plain'
        except Exception as e:
            print(f"[CALIBRATE] Error: {e}")
            return 400, b'', 'text/plain'

    def process_get(self) -> Tuple[int, bytes, str]:
        data = {
            "letters": [{"letter": letter, "expected": _expected_position(letter)} for letter in _CALIBRATE_LETTERS],
            "num_elements": self.display.display_length(),
            "offsets": self.display.display_offsets,
            "is_ready": self.is_ready(),
        }
        return 200, json.dumps(data).encode('utf-8'), 'application/json'

    def process_post_save(self, body: bytes) -> Tuple[int, bytes, str]:
        try:
            offsets = json.loads(body.decode('utf-8'))
            with open('calibration.json', 'w') as f:
                f.write(json.dumps(offsets))
            self.display.display_offsets = offsets
            print(f"[CALIBRATE] Saved offsets: {offsets}")
            return 200, b'', 'text/plain'
        except Exception as e:
            print(f"[CALIBRATE] Save error: {e}")
            return 500, b'', 'text/plain'

    def is_ready(self) -> bool:
        # False until the flaps have stopped at the last position. a new one
        # would replace it if it is still waiting
        return self.is_stopped and not self.is_pending()

    def is_pending(self) -> bool:
        return self.message is not None

    def pending_message(self) -> Union[Message, None]:
        message = self.message
        self.message = None
        return message
