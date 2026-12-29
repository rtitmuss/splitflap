import gc

# loading the code leaves gaps in the memory. collect often until that is done,
# so that the free memory stays in large pieces
gc.threshold(8192)

import math
import machine
import micropython
import time

from array import array
from random import randint
from machine import Pin, Timer, UART
from micropython import const

from Board import create_gpio_elements, create_pio_elements, reserve_pio_memory
from ElementUart import ElementUart
from InvertedNeoPixel import InvertedNeoPixel
from Panel import Panel
from Source import Source
from SourceUart import SourceUart
from UartFrame import UartFrame
from UartMessage import UartMessage

# primary or downstream panel
is_picow: bool = True
try:
    import network
except ImportError:
    is_picow = False

if is_picow:
    # before the rest of the code breaks up the free memory
    from provider import SpareMemory
    SpareMemory.hold()

    from primary.Settings import DRIVER_PIO, load_driver
    if load_driver() == DRIVER_PIO:
        reserve_pio_memory()

# leds
rp2040_led = Pin("LED", Pin.OUT)
timer = Timer(period=2000, mode=Timer.PERIODIC, callback=lambda t: rp2040_led.toggle())

panel_led = Pin(3, Pin.OUT, value=0)
NEOPIXEL_PIN = const(0)

# uart
UART_BAUD_RATE = const(19200)
UART_CHAR_TIMEOUT_MS = const(10)
UART_FRAME_TIMEOUT_MS = const(200)

uart_upstream = UartMessage(
    UartFrame(
        UART(1,
             baudrate=UART_BAUD_RATE,
             tx=Pin(4, Pin.IN, Pin.PULL_UP),
             rx=Pin(5, Pin.OUT, Pin.PULL_UP),
             timeout=UART_CHAR_TIMEOUT_MS)))

uart_downstream = UartMessage(
    UartFrame(
        UART(0,
             baudrate=UART_BAUD_RATE,
             tx=Pin(16, Pin.IN, Pin.PULL_UP),
             rx=Pin(17, Pin.OUT, Pin.PULL_UP),
             timeout=UART_CHAR_TIMEOUT_MS)))

# panel and element; pin map and per-unit wiring config in Board.py
gpio_elements = create_gpio_elements()
panel = Panel(gpio_elements + [ElementUart(uart_downstream)], create_pio_elements)

# some boards have a hall sensor rewired to the neopixel pin: leave the pin as
# an input there, driving it would fight the sensor output
neopixel = None
if all(element.hall_sensor_pin != NEOPIXEL_PIN for element in gpio_elements):
    neopixel = InvertedNeoPixel(Pin(NEOPIXEL_PIN), 2)


def downstream_machine_reset():
    seq = uart_downstream.next_seq()
    uart_downstream.send_machine_reset(seq)
    # TODO wait for ack

_POSITION_STEPS = const(200)
_PIO_POSITION_STEPS = const(10)  # 50ms
_PIO_GC_BYTES = const(8192)


@micropython.native
def main_loop(source: Source):
    # loop metrics
    loop_buffer_size = _POSITION_STEPS
    loop_buffer = array('i', [0] * loop_buffer_size)
    loop_buffer_index = 0

    interval_us = 0
    last_step_us = time.ticks_us()
    motor_position = []

    gc.collect()

    while True:
        t0_us = time.ticks_us()

        is_stopped = panel.is_stopped()
        panel_led.value(not is_stopped)

        # reading the positions is slow enough to delay the motors, so only do
        # it now and then while they turn
        position_steps = _PIO_POSITION_STEPS if panel.is_pio else _POSITION_STEPS
        if is_stopped or loop_buffer_index % position_steps == 0 or source.needs_motor_position():
            motor_position = panel.get_motor_position()

        message = source.load_message(is_stopped, motor_position)
        if message:
            if message == UartMessage.MACHINE_RESET_MESSAGE:
                downstream_machine_reset()
                print("machine reset")
                time.sleep_ms(500)
                machine.reset()

            panel.set_message(message)

            # Without this, memory is only collected when it runs out, and what
            # is still in use ends up spread out, with no large pieces between.
            # It takes some ms, which pio motors don't notice.
            gc.threshold(_PIO_GC_BYTES if panel.is_pio else -1)

            # loop metrics
            loop_average_time = sum(loop_buffer) / loop_buffer_size
            loop_variance = sum((x - loop_average_time) ** 2 for x in loop_buffer) / (loop_buffer_size - 1)
            loop_std_deviation = math.sqrt(loop_variance)
            print("loop: {:.2f}us +/-{:.2f}; interval {}us".format(loop_average_time, loop_std_deviation, interval_us))

            if neopixel:
                neopixel.fill((randint(0, 255), randint(0, 255), randint(0, 255)))
                neopixel.write()

            gc.collect()
            print('mem_free:', gc.mem_free())

        # Wait here, just before the step, for the time since the last one. If
        # something above was slow then this step is late, and the next must
        # not come early to make up for it: the motors would miss steps.
        t1_us = time.ticks_us()
        elapsed_us = time.ticks_diff(t1_us, t0_us)
        delay_us = interval_us - time.ticks_diff(t1_us, last_step_us)
        if delay_us > 0:
            time.sleep_us(delay_us)

        last_step_us = time.ticks_us()
        interval_us = panel.step()

        loop_buffer[loop_buffer_index] = elapsed_us
        loop_buffer_index = (loop_buffer_index + 1) % loop_buffer_size


if is_picow:
    import Config
    from primary.Display import Display
    from primary.SourceHttpd import SourceHttpd
    from provider.Clock import Clock
    from primary.Wifi import Wifi

    wifi = Wifi()
    wifi.connect()

    downstream_machine_reset()
    time.sleep_ms(1000)

    display = Display(Config.display_order, Config.display_offsets)
    clock = Clock.timezone(Config.default_timezone)
    board_source = SourceHttpd(wifi, display, Config.providers, clock, 80, panel.is_pio_ready)
else:
    board_source = SourceUart(uart_upstream, panel.is_pio_ready)

gc.threshold(-1)  # don't interrupt the motors

main_loop(board_source)
