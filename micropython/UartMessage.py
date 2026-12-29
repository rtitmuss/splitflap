import struct
from typing import Union, Tuple, List

from micropython import const

from Message import Message, PioMessage, _MIN_SPEED, _MAX_SPEED
from UartFrame import UartFrame

_CMD_MSG = const(0xf1)
_CMD_ACK = const(0xf2)
_CMD_RST = const(0xf3)
_CMD_PIO = const(0xf4)

_PIO_DELAY_MS = const(4)  # unit for delays in a pio message

# flags in an ack
_ACK_STOPPED = const(0x01)
_ACK_PIO = const(0x02)  # this panel and all after it know pio messages


class UartMessage:
    MACHINE_RESET_MESSAGE = Message(0, [0], [0])

    def __init__(self, uart_frame: UartFrame):
        self.uart_frame = uart_frame
        self.send_seq = 0

    def uart(self):
        return self.uart_frame.uart

    def next_seq(self) -> int:
        # sent as a single byte, so wrap to match the seq in the ack
        self.send_seq = (self.send_seq + 1) & 0xff
        return self.send_seq

    def send_message(self, seq: int, message: Union[Message, PioMessage]):
        if message.is_pio:
            self._send_pio_message(seq, message)
            return

        n = len(message.get_element_position())
        frame = struct.pack('!BBB' + 'hh' * n, _CMD_MSG, seq,
                            message.get_rpm(), *message.get_element_delay(), *message.get_element_position())
        self.uart_frame.send_frame(frame)

    def _send_pio_message(self, seq: int, message: PioMessage):
        n = len(message)
        delay = [min(0xffff, delay // _PIO_DELAY_MS) for delay in message.element_delay]
        frame = struct.pack('!BB' + 'H' * n + 'h' * n + 'B' * 2 * n, _CMD_PIO, seq,
                            *delay, *message.element_position, *message.start_speed, *message.end_speed)
        self.uart_frame.send_frame(frame)

    def _parse_pio_message(self, frame: bytes) -> Union[Tuple[int, PioMessage], None]:
        if (len(frame) - 2) % 6:
            print('invalid message length:', len(frame))
            return None
        n = (len(frame) - 2) // 6
        data = struct.unpack('!BB' + 'H' * n + 'h' * n + 'B' * 2 * n, frame)[2:]
        speed = [max(_MIN_SPEED, min(_MAX_SPEED, speed)) for speed in data[2 * n:]]
        return frame[1], PioMessage([delay * _PIO_DELAY_MS for delay in data[:n]],
                                    list(data[n:2 * n]), speed[:n], speed[n:])

    def send_machine_reset(self, seq: int):
        frame = struct.pack('!BBB', _CMD_RST, seq, 0)
        self.uart_frame.send_frame(frame)

    def recv_message(self) -> Union[Tuple[int, Union[Message, PioMessage]], None]:
        frame = self.uart_frame.recv_frame()
        if not frame or len(frame) < 3:
            return None

        if frame[0] == _CMD_MSG:
            if (len(frame) - 3) % 4:
                print('invalid message length:', len(frame))
                return None
            n = (len(frame) - 3) // 4
            data = struct.unpack('!BBB' + 'hh' * n, frame)
            seq = data[1]
            rpm = data[2]
            element_delay = list(data[3:3+n])
            element_position = list(data[3+n:])
            return seq, Message(rpm, element_delay, element_position)

        if frame[0] == _CMD_PIO:
            return self._parse_pio_message(frame)

        if frame[0] == _CMD_RST:
            return frame[1], UartMessage.MACHINE_RESET_MESSAGE

        return None

    def send_ack(self, seq: int, is_stopped: bool, motor_position: [int], is_pio_ready: bool = False):
        n = len(motor_position)
        flags = (_ACK_STOPPED if is_stopped else 0) | (_ACK_PIO if is_pio_ready else 0)
        frame = struct.pack('!BBB' + 'h' * n, _CMD_ACK, seq, flags, *motor_position)
        self.uart_frame.send_frame(frame)

    def recv_ack(self) -> Union[Tuple[int, bool, List[int], bool], None]:
        frame = self.uart_frame.recv_frame()
        if not frame or len(frame) < 3:
            return None

        if frame[0] == _CMD_ACK:
            if (len(frame) - 3) % 2:
                print('invalid ack length:', len(frame))
                return None
            n = (len(frame) - 3) // 2
            data = struct.unpack('!BBB' + 'h' * n, frame)
            seq = data[1]
            is_stopped = bool(data[2] & _ACK_STOPPED)
            is_pio_ready = bool(data[2] & _ACK_PIO)
            motor_position = list(data[3:])
            return seq, is_stopped, motor_position, is_pio_ready

        return None
