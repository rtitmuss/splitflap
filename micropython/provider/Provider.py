from typing import Union, Tuple, Dict

from Message import Message, LETTERS
from primary.Display import Display


def parse_rpm(args: Dict[str, str], default: int = 15) -> int:
    # args come from HTTP or crontab; never let bad input raise
    try:
        rpm = int(args.get('rpm', default))
    except ValueError:
        rpm = default
    return max(1, rpm)


class Provider:
    last_word = None

    # True if a web message may replace this one while flaps are turning
    interruptible = False

    # True if the next message changes this one while flaps are turning,
    # instead of waiting for them to stop
    continues = False

    # how long to keep running when sent from the web. None shows the message
    # once, for the usual time
    override_minutes = None

    # True while a late message would be noticed, to put off slow work
    time_critical = False

    # set to True before get_message if the panels can play a PioMessage
    use_pio = False

    def get_message(self, args: Dict[str, str], display: Display, motor_position: [int])\
            -> Tuple[Message, Union[int, None]]:
        rpm = parse_rpm(args)
        order = args.get('order', None)

        word, interval_ms = self.get_word(args, display)
        # filter characters using LETTERS
        clean_word = ''.join(char for char in word.upper() if char in LETTERS)
        display_word = display.adjust_word(clean_word)
        self.last_word = display_word
        print('word: \'{}\' rpm: {}'.format(display_word, rpm))

        if order == "random":
            message = Message.word_random(rpm, display_word, 2)
        elif order == "sweep":
            message = Message.word_sweep(rpm, display_word, 2)
        elif order == "diagonal_sweep":
            message = Message.word_diagonal_sweep(rpm, display_word, 2, display.rows, display.cols)
        elif order == "end_in_sync":
            message = Message.word_end_in_sync(rpm, display_word, motor_position)
        else:
            message = Message.word_start_in_sync(rpm, display_word)

        return message, interval_ms

    def get_word(self, args: Dict[str, str], display: Display) -> Tuple[str, Union[int, None]]:
        return args.get('text', ''), None
