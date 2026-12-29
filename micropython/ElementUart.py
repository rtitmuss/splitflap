import select

from micropython import const

from StepperMotor import STEPS_PER_REVOLUTION, stepper_sub
from typing import Callable

from Message import Message
from UartMessage import UartMessage


# poll factory to allow for unit testing
def _poll_factory(uart_message: UartMessage):
    poll = select.poll()
    poll.register(uart_message.uart(), select.POLLIN)

    def poll_func(timeout_ms: int) -> bool:
        return poll.poll(timeout_ms)

    return poll_func


def _run_steps(motor_position: int, element_position: int, rotation: int) -> int:
    steps = stepper_sub(element_position, motor_position)
    if steps and rotation > 0:
        rotation -= 1  # used up by the first pass of the target, see Element.step
    return steps + max(rotation, 0) * STEPS_PER_REVOLUTION


def _calculate_steps(motor_position: [int], element_delay: [int], element_position: [int], element_rotation: [int]) \
        -> int:
    max_steps = 0
    for i in range(len(motor_position)):
        if motor_position[i] == -1:
            continue  # panicked element, won't move

        steps = _run_steps(motor_position[i], element_position[i], element_rotation[i])
        max_steps = max(max_steps, element_delay[i] + steps)
    return max_steps


class ElementUart:
    def __init__(self, uart_message: UartMessage, poll_factory: Callable = _poll_factory):
        self.poll = poll_factory(uart_message)
        self.uart_message = uart_message

        self.element_delay = []
        self.element_position = []
        self.element_rotation = []
        self.motor_position = []
        self.count = 0
        self.pending_steps = 0

    def __str__(self):
        self._apply_pending_steps()

        def _element_str_(i: int):
            state = ['motor={}'.format(self.motor_position[i])]
            if self.element_delay[i] > 0:
                state.append('delay={}'.format(self.element_delay[i]))
            if self.element_rotation[i] > 0:
                state.append('rotation={}'.format(self.element_rotation[i]))
            if self.element_position[i] != self.motor_position[i]:
                state.append('position={}'.format(self.element_position[i]))
            return ' '.join(state)

        return 'ElementUart: count={}\n{}'.format(
            self.count,
            '\n'.join('  {}'.format(_element_str_(i)) for i in range(len(self.motor_position)))
        )

    def set_message(self, message: Message):
        if not message:
            return

        self.pending_steps = 0
        self.element_delay = message.get_element_delay()
        element_position = message.get_element_position()
        self.element_position = [pos % STEPS_PER_REVOLUTION for pos in element_position]
        self.element_rotation = [pos // STEPS_PER_REVOLUTION for pos in element_position]

        send_seq = self.uart_message.next_seq()
        self.uart_message.send_message(send_seq, message)

        while self.poll(100):
            recv = self.uart_message.recv_ack()
            if not recv:
                break  # corrupt or incomplete ack

            recv_seq, is_stopped, motor_position = recv
            if recv_seq != send_seq:
                print('wrong seq:', recv_seq, send_seq)
                continue

            self.motor_position = motor_position
            self.count = _calculate_steps(motor_position, self.element_delay, self.element_position,
                                          self.element_rotation)
            if not is_stopped or any(pos < 0 for pos in motor_position):
                # Allow at least a full rotation if exact motor position is not known
                self.count = max(self.count, STEPS_PER_REVOLUTION)
            return

        # Ack lost or corrupt: the downstream panel may still have received the
        # message, so assume the worst case (a full rotation plus any delay and
        # extra rotations) instead of immediately reporting stopped, which
        # would let the next message be sent mid-motion.
        print('no ack:', send_seq)
        self.motor_position = []
        worst_extra = 0
        for delay, rotation in zip(self.element_delay, self.element_rotation):
            worst_extra = max(worst_extra, delay + max(rotation, 0) * STEPS_PER_REVOLUTION)
        self.count = STEPS_PER_REVOLUTION + worst_extra

    def get_motor_position(self) -> [int]:
        self._apply_pending_steps()
        return self.motor_position

    def is_stopped(self) -> bool:
        return self.count == 0

    def step(self):
        # this runs for every motor step, so only count here. the positions
        # are worked out when they are needed
        if self.count > 0:
            self.count -= 1
            self.pending_steps += 1

    def _apply_pending_steps(self):
        pending_steps = self.pending_steps
        self.pending_steps = 0
        if not pending_steps:
            return

        for i in range(len(self.motor_position)):
            if self.motor_position[i] < 0:
                continue  # panicked element, preserve the -1 marker

            delay = min(pending_steps, self.element_delay[i])
            self.element_delay[i] -= delay

            has_rotation = self.element_rotation[i] > 0
            remaining = _run_steps(self.motor_position[i], self.element_position[i], self.element_rotation[i])
            steps = min(pending_steps - delay, remaining)
            if steps:
                remaining -= steps
                self.motor_position[i] = (self.motor_position[i] + steps) % STEPS_PER_REVOLUTION
                self.element_rotation[i] = remaining // STEPS_PER_REVOLUTION
                if has_rotation and remaining % STEPS_PER_REVOLUTION:
                    self.element_rotation[i] += 1


# ignore micropython.native with unit tests on laptop
try:
    from micropython import native
    ElementUart.get_motor_position = native(ElementUart.get_motor_position)
    ElementUart.is_stopped = native(ElementUart.is_stopped)
    ElementUart.step = native(ElementUart.step)
except ImportError:
    pass
