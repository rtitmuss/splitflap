from Message import Message
from typing import Union


class Source:
    def needs_motor_position(self) -> bool:
        # True if load_message needs the exact position of moving motors
        return False

    def load_message(self, is_stopped: bool, motor_position: [int]) -> Union[Message, None]:
        pass
