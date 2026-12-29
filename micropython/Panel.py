import math
import time

from micropython import const

from StepperMotor import STEPS_PER_REVOLUTION
from typing import Union
from Element import Element
from ElementGpio import ElementGpio
from Message import Message


class Panel:
    MAX_28BYJ_48_RPM: int = const(15)

    # how often to step with the pio driver, which only has to be topped up
    PIO_INTERVAL_US: int = const(5000)

    def __init__(self, element_list: [Element], create_pio_elements=None):
        # create_pio_elements makes a pio version of the gpio elements, when it
        # is first needed
        self.create_pio_elements = create_pio_elements
        self.gpio_element_list = element_list
        self.pio_element_list = None
        self.is_pio = False
        self.step_interval_us = None
        self.element_list = element_list
        self.set_rpm(Panel.MAX_28BYJ_48_RPM)
        return

    def __str__(self):
        state = '\n'.join(str(element) for element in self.element_list)
        return ('Panel: is_stopped={}\n{}'
                .format(self.is_stopped(), '\n'.join(['  ' + line for line in state.split('\n')])))

    def set_message(self, message: Message):
        if message.is_pio != self.is_pio:
            self._switch_driver(message.is_pio)
        if message.is_pio and not self.is_pio:
            message = message.to_message()

        if self.is_pio:
            self.step_interval_us = Panel.PIO_INTERVAL_US
        else:
            self.set_rpm(message.rpm)

        for index, element in enumerate(self.element_list):
            element.set_message(message[index:])

    def _switch_driver(self, is_pio: bool):
        if is_pio and self.pio_element_list is None:
            try:
                self.pio_element_list = self.create_pio_elements(self.gpio_element_list)
            except Exception as e:
                # e.g. out of memory. keep going with the other driver
                print('pio driver failed: {}'.format(repr(e)))
                return

        for gpio, pio in zip(self.gpio_element_list, self.pio_element_list):
            if gpio is pio:
                continue  # panels after this one
            if is_pio:
                pio.take_over(gpio.element)
            else:
                pio.hand_back(gpio.element)
        self.element_list = self.pio_element_list if is_pio else self.gpio_element_list
        self.is_pio = is_pio
        print('driver: {}'.format('pio' if is_pio else 'gpio'))

    def is_pio_ready(self) -> bool:
        # True if this panel and all after it know pio messages
        return self.create_pio_elements is not None \
            and all(getattr(element, 'is_pio_ready', True) for element in self.gpio_element_list)

    def set_rpm(self, rpm):
        # clamp to 1..MAX; rpm <= 0 would divide by zero or busy-loop
        rpm = max(1, min(Panel.MAX_28BYJ_48_RPM, rpm))
        # 1 / (15 max_rpm / 60 sec * 2048 steps) = ~1953us
        self.step_interval_us = math.floor(
            (1 / (rpm / 60 * STEPS_PER_REVOLUTION)) * 1000000)

    def get_motor_position(self) -> [int]:
        # return reduce(lambda x, y: x + y, map(lambda element: element.get_motor_position(), self.element_list))
        # optimized:
        return [item for element in self.element_list for item in element.get_motor_position()]

    def is_stopped(self) -> bool:
        # return all(map(lambda element: element.is_stopped(), self.element_list))
        # optimized:
        is_stopped = True
        for element in self.element_list:
            is_stopped = is_stopped and element.is_stopped()
        return is_stopped

    def step(self) -> Union[int, None]:
        for element in self.element_list:
            element.step()

        return self.step_interval_us

    def home(self) -> [int]:
        num_elements = sum(isinstance(e, ElementGpio) for e in self.element_list)
        m = Message(15, [0] * num_elements, [STEPS_PER_REVOLUTION + 1] * num_elements)
        self.set_message(m)
        while not self.is_stopped():
            delay_us = self.step()
            time.sleep_us(delay_us)
        return self.get_motor_position()


# ignore micropython.native with unit tests on laptop
try:
    from micropython import native
    Panel.get_motor_position = native(Panel.get_motor_position)
    Panel.is_stopped = native(Panel.is_stopped)
    Panel.step = native(Panel.step)
except ImportError:
    pass
