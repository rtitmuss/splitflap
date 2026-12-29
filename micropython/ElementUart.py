import select
import time

from micropython import const

from StepperMotor import STEPS_PER_REVOLUTION, stepper_sub
from typing import Callable

from Message import Message, run_ms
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


def _pio_steps(motor_position: int, element_position: int, rotation: int) -> int:
    if motor_position == -1:
        return 0  # panicked element, won't move
    if motor_position < 0:
        # up to a turn to find the magnet, and another to the target
        return 2 * STEPS_PER_REVOLUTION + max(rotation - 1, 0) * STEPS_PER_REVOLUTION
    return _run_steps(motor_position, element_position, rotation)


def _pio_steps_done(ms: int, total_ms: int, start_speed: int, end_speed: int, steps: int) -> int:
    # the speed changes evenly over time, see ElementPio
    if ms >= total_ms:
        return steps
    average_speed = start_speed + (end_speed - start_speed) * ms / total_ms / 2
    return int(steps * (average_speed * ms) / ((start_speed + end_speed) / 2 * total_ms))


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

        # True if all the panels after this one know pio messages. also when
        # there are none
        self.is_pio_ready = True

        # pio messages are tracked by time instead of steps
        self.pio_message = None
        self.start_ms = 0
        self.duration_ms = 0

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
        self.pio_message = message if message.is_pio else None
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

            recv_seq, is_stopped, motor_position, is_pio_ready = recv
            if recv_seq != send_seq:
                print('wrong seq:', recv_seq, send_seq)
                continue

            self.motor_position = motor_position
            self.is_pio_ready = is_pio_ready
            if self.pio_message:
                self._start_pio(motor_position)
                return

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
        if self.pio_message:
            self._start_pio([-STEPS_PER_REVOLUTION] * len(message))
            return

        worst_extra = 0
        for delay, rotation in zip(self.element_delay, self.element_rotation):
            worst_extra = max(worst_extra, delay + max(rotation, 0) * STEPS_PER_REVOLUTION)
        self.count = STEPS_PER_REVOLUTION + worst_extra

    def _start_pio(self, motor_position: [int]):
        message = self.pio_message
        self.start_ms = time.ticks_ms()
        self.duration_ms = 0
        for i in range(min(len(message), len(motor_position))):
            steps = _pio_steps(motor_position[i], self.element_position[i], self.element_rotation[i])
            if steps:
                self.duration_ms = max(self.duration_ms, message.element_delay[i]
                                       + run_ms(steps, message.start_speed[i], message.end_speed[i]))
        self.count = 1 if self.duration_ms else 0  # until the time is up

    def _get_pio_position(self) -> [int]:
        message = self.pio_message
        elapsed_ms = time.ticks_diff(time.ticks_ms(), self.start_ms) if self.count else self.duration_ms
        positions = []
        for i, position in enumerate(self.motor_position):
            if position >= 0 and i < len(message):
                start_speed, end_speed = message.start_speed[i], message.end_speed[i]
                steps = _pio_steps(position, self.element_position[i], self.element_rotation[i])
                ms = elapsed_ms - message.element_delay[i]
                if steps and ms > 0:
                    done = _pio_steps_done(ms, run_ms(steps, start_speed, end_speed), start_speed, end_speed, steps)
                    position = (position + done) % STEPS_PER_REVOLUTION
            positions.append(position)
        return positions

    def get_motor_position(self) -> [int]:
        if self.pio_message:
            return self._get_pio_position()
        self._apply_pending_steps()
        return self.motor_position

    def is_stopped(self) -> bool:
        return self.count == 0

    def step(self):
        # this runs for every motor step, so only count here. the positions
        # are worked out when they are needed
        if self.count > 0:
            if self.pio_message:
                if time.ticks_diff(time.ticks_ms(), self.start_ms) >= self.duration_ms:
                    self.count = 0
                return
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
