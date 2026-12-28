import json

from typing import Tuple, Union

from Message import Message, _letter_position, _STEPS_PER_LETTER
from primary.Display import Display

_CALIBRATE_LETTER = '3'
_EXPECTED_TICK_IN = _letter_position(_CALIBRATE_LETTER) - _STEPS_PER_LETTER / 2
_START_POSITION = int(_EXPECTED_TICK_IN) - 30


class Calibration:
    def __init__(self, display: Display):
        self.display = display
        self.message = None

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
            "letter": _CALIBRATE_LETTER,
            "expected_tick_in": _EXPECTED_TICK_IN,
            "num_elements": self.display.display_length(),
            "start_position": _START_POSITION,
            "offsets": self.display.display_offsets,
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

    def is_pending(self) -> bool:
        return self.message is not None

    def pending_message(self) -> Union[Message, None]:
        message = self.message
        self.message = None
        return message
