# Simulated drums and hardware for testing the pio driver on a laptop.
from StepperMotor import STEPS_PER_REVOLUTION
from Message import SPEED_PER_RPM

_FIFO_STEPS = 5


class Drum:
    def __init__(self, angle=0, turn_steps=STEPS_PER_REVOLUTION, magnet_steps=60):
        self.angle = angle  # 0 is where the magnet leaves the sensor
        self.turn_steps = turn_steps
        self.magnet_steps = magnet_steps
        self.steps = 0

    def step(self):
        self.steps += 1
        self.angle = (self.angle + 1) % self.turn_steps

    def is_home(self):
        return self.angle >= self.turn_steps - self.magnet_steps


class FakePioMotor:
    def __init__(self, drum: Drum):
        self.drum = drum
        self.queue = 0
        self.speed = None
        self.readings = []
        self.part_step = 0
        self.gaps = 0  # ran out of steps, then got more
        self.is_active = False
        self.is_released = True

    def start(self, phase):
        self.is_active = True

    def stop(self):
        self.is_active = False
        self.is_released = True

    def restart_readings(self):
        assert not self.readings and not self.queue

    def set_speed(self, speed):
        self.speed = speed

    def is_playing(self):
        return self.queue > _FIFO_STEPS

    def play(self, steps):
        assert self.is_active
        if not self.queue and not self.is_released:
            self.gaps += 1
        self.is_released = False
        self.queue += steps

    def cancel(self):
        steps = max(0, self.queue - _FIFO_STEPS)
        self.queue -= steps
        return steps

    def read(self, letter_stop):
        for reading in self.readings:
            letter_stop.add_reading(reading)
        self.readings = []

    def release(self):
        assert not self.queue
        self.is_released = True

    def advance(self, ms):
        if not self.queue:
            self.part_step = 0
            return
        self.part_step += ms * self.speed * STEPS_PER_REVOLUTION / (60_000 * SPEED_PER_RPM)
        while self.part_step >= 1 and self.queue:
            self.part_step -= 1
            self.queue -= 1
            self.drum.step()
            self.readings.append(self.drum.is_home())
