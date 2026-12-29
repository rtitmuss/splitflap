import math
import time

from Element import Element
from LetterStop import LetterStop
from Message import PioMessage
from StepperMotor import STEPS_PER_REVOLUTION

# for the steps that are already in the hardware to finish
_FINISH_MS = 500


class ElementPio:
    # A flap driven by PioMotor, with the same methods as ElementGpio. step()
    # only has to be called now and then.
    def __init__(self, motor):
        self.motor = motor
        self.letter_stop = LetterStop()
        self.is_moving = False
        self.is_waiting = False
        self.start_ms = 0
        self.start_speed = 0
        self.end_speed = 0
        self.ramp_steps = 0

    def __str__(self):
        stop = self.letter_stop
        return 'ElementPio: motor={} position={}{}{}'.format(
            stop.position, stop.target, ' moving' if self.is_moving else '',
            ' panic={}'.format(stop.panic) if stop.panic else '')

    def take_over(self, element: Element):
        # continue from where the other driver stopped
        stop = self.letter_stop
        stop.position = element.motor_position if element.motor_position >= 0 else None
        stop.target = None
        stop.magnets_left = 0
        stop.steps_ahead = 0
        stop.home_steps = element.count_home_steps
        stop.non_home_steps = element.count_non_home_steps
        stop.panic = element.panic
        self.is_moving = False
        self.motor.start(element.motor_position)

    def hand_back(self, element: Element):
        stop = self.letter_stop
        stop.cancelled(self.motor.cancel())
        start_ms = time.ticks_ms()
        while stop.steps_ahead > 0 and time.ticks_diff(time.ticks_ms(), start_ms) < _FINISH_MS:
            time.sleep_ms(1)
            self.motor.read(stop)
        self.motor.stop()
        self.is_moving = False

        element.motor_position = -STEPS_PER_REVOLUTION if stop.position is None \
            else stop.position % STEPS_PER_REVOLUTION
        element.element_position = element.motor_position
        element.element_rotation = 0
        element.element_delay = 0
        element.motor_pins = 0
        element.count_home_steps = stop.home_steps
        element.count_non_home_steps = stop.non_home_steps
        element.panic = stop.panic

    def set_message(self, message: PioMessage):
        stop = self.letter_stop
        if not message or stop.panic:
            return

        if self.is_moving:
            stop.cancelled(self.motor.cancel())
            self.motor.read(stop)
        else:
            self.motor.restart_readings()

        position = message.element_position[0]
        self.start_speed = message.start_speed[0]
        self.end_speed = message.end_speed[0]
        self.ramp_steps = 0
        self.start_ms = time.ticks_add(time.ticks_ms(), message.element_delay[0])
        if stop.set_target(position % STEPS_PER_REVOLUTION, position // STEPS_PER_REVOLUTION):
            self.is_moving = True
            self.is_waiting = True
            self.step()

    def get_motor_position(self) -> [int]:
        stop = self.letter_stop
        if stop.panic:
            return [-1]
        if stop.position is None:
            return [-STEPS_PER_REVOLUTION]
        if not self.is_moving and stop.target is not None:
            return [stop.target]  # close enough
        return [stop.position % STEPS_PER_REVOLUTION]

    def is_stopped(self) -> bool:
        return not self.is_moving

    def step(self):
        if not self.is_moving:
            return

        stop = self.letter_stop
        motor = self.motor
        motor.read(stop)

        if stop.panic:
            stop.cancelled(motor.cancel())
            if stop.steps_ahead <= 0:  # the last few can't be cancelled
                print('panic: {}'.format(stop.panic))
                motor.release()
                self.is_moving = False
            return

        if self.is_waiting:
            if time.ticks_diff(time.ticks_ms(), self.start_ms) < 0:
                return
            self.is_waiting = False

        self._set_speed()
        if stop.is_queue_wrong():
            stop.cancelled(motor.cancel())
        if not motor.is_playing():
            steps = stop.next_steps()
            if steps:
                motor.play(steps)
                stop.queued(steps)
            elif stop.steps_ahead <= 0:
                motor.release()
                self.is_moving = False

    def _set_speed(self):
        # the speed changes evenly over time, from the first step to the last
        speed = self.start_speed
        if speed != self.end_speed and self.letter_stop.position is not None:
            steps_left = max(0, self.letter_stop.steps_left())
            self.ramp_steps = max(self.ramp_steps, steps_left)
            if self.ramp_steps:
                done = 1 - steps_left / self.ramp_steps
                speed = int(math.sqrt(speed ** 2 + (self.end_speed ** 2 - speed ** 2) * done) + 0.5)
        self.motor.set_speed(speed)
