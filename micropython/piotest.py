# Check the pio driver on the four flaps of one panel, running the code from the
# laptop so that nothing is installed. From the micropython folder:
#
#   mpremote mount . run piotest.py
#   mpremote reset              # resume normal operation

import gc
import os
import random
import sys
import time

sys.path.insert(0, '/remote')
os.chdir('/')  # for the config files on the board

import rp2
from machine import mem32

from Board import create_gpio_elements, create_pio_elements
from Message import Message, PioMessage, _letter_position
from Panel import Panel

_PIO0_FDEBUG = 0x50200008  # tx stall flags in bits 24-27
_LAYOUT = (1, 0, 3, 2)  # top left, top right, bottom left, bottom right


class Check:
    def __init__(self):
        self.panel = Panel(create_gpio_elements(), create_pio_elements)
        self.failures = 0

    def positions(self, word, turns=0):
        positions = [0] * 4
        for letter, i in zip(word, _LAYOUT):
            positions[i] = _letter_position(letter) + 2048 * turns
        return positions

    def count_stutters(self):
        # watch for a motor that ran out of steps and then got more
        self.stutters = [0] * 4
        self.played = [False] * 4
        for i, element in enumerate(self.panel.pio_element_list):
            motor = element.motor
            if hasattr(motor, 'original_play'):
                continue
            motor.original_play = motor.play

            def play(steps, i=i, motor=motor):
                mask = 1 << (24 + i)
                if self.played[i] and mem32[_PIO0_FDEBUG] & mask:
                    self.stutters[i] += 1
                motor.original_play(steps)
                mem32[_PIO0_FDEBUG] = mask
                self.played[i] = True
            motor.play = play

    def show(self, name, message, busy_ms=0, then=None, then_ms=0):
        panel = self.panel
        if panel.pio_element_list:
            self.count_stutters()
        start = time.ticks_ms()
        panel.set_message(message)
        sent_ms = time.ticks_diff(time.ticks_ms(), start)
        while not panel.is_stopped():
            time.sleep_us(max(0, panel.step() - (0 if panel.is_pio else 150)))
            if busy_ms:
                time.sleep_ms(random.randint(0, busy_ms))
            elapsed = time.ticks_diff(time.ticks_ms(), start)
            if then and elapsed >= then_ms:
                panel.set_message(then)
                message, then = then, None
            if elapsed > 30_000:
                raise RuntimeError('flaps did not stop')
        elapsed = time.ticks_diff(time.ticks_ms(), start)
        if panel.is_pio:
            actual = [element.letter_stop.position for element in panel.element_list]
        else:
            actual = panel.get_motor_position()
        off = [None if a is None else (a - p + 1024) % 2048 - 1024
               for a, p in zip(actual, message.get_element_position())]
        faults = [i for i, p in enumerate(panel.get_motor_position()) if p == -1]
        is_ok = not faults and all(o is not None and abs(o) <= 12 for o in off)
        self.failures += not is_ok
        print('{:4} {:28} {:5}ms  off {}  stutters {}  start {}ms{}'.format(
            'pio' if panel.is_pio else 'gpio', name, elapsed, off,
            self.stutters if panel.is_pio and panel.pio_element_list and hasattr(self, 'stutters') else '-',
            sent_ms, '' if is_ok else '  FAILED {}'.format(faults)))
        time.sleep_ms(700)

    def run(self):
        def gpio(word, rpm=15, turns=0):
            return Message(rpm, [0] * 4, self.positions(word, turns))

        def pio(word, start=(150,) * 4, end=None, delay=(0,) * 4, turns=0):
            return PioMessage(list(delay), self.positions(word, turns), list(start), list(end or start))

        gc.collect()
        before = gc.mem_free()
        self.show('today: find magnets', gpio('AAAA', turns=1))
        self.show('switch', pio('PIO '))
        gc.collect()
        print('memory used by pio: {}'.format(before - gc.mem_free()))
        self.show('blank', pio('    '))
        self.show('four speeds', pio('4567', (60, 80, 110, 140)))
        self.show('speed up 5 to 15', pio('RAMP', (50,) * 4, (150,) * 4, turns=1))
        self.show('slow down 15 to 5', pio('SLOW', (150,) * 4, (50,) * 4))
        self.show('one after another', pio('WAVE', delay=(0, 400, 800, 1200)))
        self.show('busy python', pio('BUSY', turns=2), busy_ms=900)
        self.show('change letters while turning', pio('ZZZZ', (70,) * 4),
                  then=pio('NEW '), then_ms=900)
        self.show('back out while turning', pio('9999'), then=gpio('BACK'), then_ms=700)
        self.show('today', gpio('GPIO'))
        self.show('and pio again', pio('PIO '))
        self.show('today', gpio('DONE'))
        print('failures: {}'.format(self.failures))


rp2.PIO(0).remove_program()  # left from an earlier run
Check().run()
