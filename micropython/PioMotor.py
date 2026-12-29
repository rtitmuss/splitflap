# Plays motor steps with the PIO hardware, so they stay on time while python is
# busy. One state machine per flap: a dma channel feeds it with a word for each
# step, and another stores the sensor reading at the end of each step.

import time
import uctypes

import rp2
from machine import Pin, mem32

from Element import _STEP_PATTERN
from Message import SPEED_PER_RPM
from StepperMotor import STEPS_PER_REVOLUTION

_PIO_HZ = 10_000_000
_LOOP_CYCLES = 5  # instructions for each step, not counting the wait
_CYCLES_PER_STEP = 60 * _PIO_HZ // STEPS_PER_REVOLUTION * SPEED_PER_RPM  # at a speed of 1

# the readings are written round and round. python has to look before they are
# overwritten, which takes 4s at 15 rpm
_READINGS_BITS = 11
_READINGS = 1 << _READINGS_BITS
_ENDLESS = 0x0fffffff

_WORDS_BITS = 4
_AL1_CTRL = 4  # dma register: control, without starting a transfer


@rp2.asm_pio(out_init=(rp2.PIO.OUT_LOW,) * 4, out_shiftdir=rp2.PIO.SHIFT_RIGHT,
             in_shiftdir=rp2.PIO.SHIFT_LEFT, autopush=True, push_thresh=1)
def _step_program():
    # each word is the 4 coils, and how long to wait
    pull()
    out(pins, 4)
    out(x, 28)
    label('wait')
    jmp(x_dec, 'wait')
    in_(pins, 1)


def _split_program(phases):
    # for a motor with one pin away from the others. each word is only the
    # wait, and the coils are in the program
    @rp2.asm_pio(set_init=(rp2.PIO.OUT_LOW,) * 3, sideset_init=rp2.PIO.OUT_LOW,
                 out_shiftdir=rp2.PIO.SHIFT_RIGHT, in_shiftdir=rp2.PIO.SHIFT_LEFT,
                 autopush=True, push_thresh=1)
    def program():
        for i, (coils, side_coil) in enumerate(phases):
            pull()
            out(x, 32)
            set(pins, coils).side(side_coil)
            label('wait{}'.format(i))
            jmp(x_dec, 'wait{}'.format(i))
            in_(pins, 1)
    return program


class PioBuffers:
    # the dma needs aligned memory, so share one block between all flaps
    def __init__(self, num_motors: int):
        self.block = bytearray((num_motors + 1) * _READINGS + num_motors * (1 << _WORDS_BITS))
        address = uctypes.addressof(self.block)
        self.readings_offset = -address % _READINGS
        self.words_address = address + self.readings_offset + num_motors * _READINGS

    def readings(self, index: int) -> (int, int):
        offset = self.readings_offset + index * _READINGS
        return offset, uctypes.addressof(self.block) + offset

    def words(self, index: int) -> int:
        return self.words_address + index * (1 << _WORDS_BITS)


class PioMotor:
    def __init__(self, index: int, buffers: PioBuffers, pins, hall_sensor: int,
                 hall_sensor_active: int, reverse_direction: bool):
        self.index = index
        self.pins = pins
        self.hall_sensor = hall_sensor
        self.hall_sensor_active = hall_sensor_active
        self.phase = 0
        self.speed = None

        motor = list(reversed(pins)) if reverse_direction else list(pins)
        coils = [[motor[i] for i in range(4) if pattern & (1 << i)] for pattern in _STEP_PATTERN]
        base = min(pins)
        if max(pins) - base == 3:
            self.base = base
            self.phases = [sum(1 << (pin - base) for pin in on) for on in coils]
            self.program = _step_program
            self.off = 'mov(pins, null)'
        else:
            self.base = min(pins[:3])
            self.phases = None
            self.program = _split_program(
                [(sum(1 << (pin - self.base) for pin in on if pin != pins[3]),
                  1 if pins[3] in on else 0) for on in coils])
            self.off = 'set(pins, 0).side(0)'

        # at a steady speed, the same four words are used over and over
        self.words_address = buffers.words(index)
        self.readings = buffers.block
        self.readings_offset, self.readings_address = buffers.readings(index)
        self.readings_seen = 0

        self.sm = None
        self.tx = rp2.DMA()
        self.rx = rp2.DMA()
        self.tx_ctrl = self.tx.pack_ctrl(size=2, inc_read=True, inc_write=False,
                                         ring_size=_WORDS_BITS, ring_sel=False, treq_sel=index)
        self.rx_ctrl = self.rx.pack_ctrl(size=0, inc_read=False, inc_write=True,
                                         ring_size=_READINGS_BITS, ring_sel=True, treq_sel=index + 4)

    def start(self, phase: int):
        # take over the pins
        sensor_pin = Pin(self.hall_sensor, Pin.IN, Pin.PULL_UP)
        if self.phases:
            self.sm = rp2.StateMachine(self.index, self.program, freq=_PIO_HZ,
                                       out_base=Pin(self.base), in_base=sensor_pin)
        else:
            self.sm = rp2.StateMachine(self.index, self.program, freq=_PIO_HZ,
                                       set_base=Pin(self.base), sideset_base=Pin(self.pins[3]),
                                       in_base=sensor_pin)
            phase = 0  # the program starts here
        self.phase = phase % 4
        self.restart_readings()
        self.sm.active(1)

    def stop(self):
        # give the pins back
        self.tx.active(0)
        self.rx.active(0)
        self.sm.active(0)
        for pin in self.pins:
            Pin(pin, Pin.OUT, value=0)

    def restart_readings(self):
        # only while no steps are playing, so that the count never runs out
        self.rx.active(0)
        self.readings_seen = 0
        self.rx.config(read=self.sm, write=self.readings_address, count=_ENDLESS,
                       ctrl=self.rx_ctrl, trigger=True)

    def set_speed(self, speed: int):
        # also changes the speed of steps that are playing
        if speed == self.speed:
            return
        self.speed = speed
        wait = _CYCLES_PER_STEP // speed - _LOOP_CYCLES
        for i in range(4):
            mem32[self.words_address + 4 * i] = wait << 4 | self.phases[i] if self.phases else wait

    def is_playing(self) -> bool:
        return self.tx.active()

    def play(self, steps: int):
        self.tx.config(read=self.words_address + 4 * self.phase, write=self.sm, count=steps,
                       ctrl=self.tx_ctrl, trigger=True)
        self.phase = (self.phase + steps) % 4

    def cancel(self) -> int:
        # returns the number of steps that will not be played. up to 5 more
        # have already been sent to the state machine
        if not self.tx.active():
            return 0
        self.tx.registers[_AL1_CTRL] = self.tx_ctrl & ~1  # pause, to read the count
        steps = self.tx.count
        self.tx.active(0)
        self.phase = (self.phase - steps) % 4
        return steps

    def read(self, letter_stop):
        end = _ENDLESS - self.rx.count
        missed = end - self.readings_seen - _READINGS
        if missed > 0:
            letter_stop.lose_position(missed)
            self.readings_seen += missed
        while self.readings_seen < end:
            reading = self.readings[self.readings_offset + self.readings_seen % _READINGS] & 1
            letter_stop.add_reading(reading == self.hall_sensor_active)
            self.readings_seen += 1

    def release(self):
        # turn off the coils
        self.sm.exec(self.off)
