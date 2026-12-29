# Decides how many steps to queue so that a flap stops on a letter, when the
# steps are played by hardware and the sensor is only seen some time later.
# There is no hardware in here, see ElementPio.py.

from Element import _MAX_HOME_STEPS, _MAX_NON_HOME_STEPS
from StepperMotor import STEPS_PER_REVOLUTION

# All the steps to the letter are queued at once, from where the magnet is
# expected. It may pass a few steps early or late, but a letter is 45 steps
# wide so a small error is fine, and better than a visible correction. The
# position is still exact, so errors don't add up.
_MAX_OVERSHOOT_STEPS = 12
_MAX_UNDERSHOOT_STEPS = 8

# correct the queue if it is wrong by more than this, unless about to stop
_MAX_QUEUE_ERROR_STEPS = 3
_MIN_CORRECTION_STEPS = 64

# steps for a turn, learned each time the magnet passes. 2038 or 2048
# depending on the motor gearing
_MIN_TURN_STEPS = 2028
_MAX_TURN_STEPS = 2058
_TURN_VARIATION_STEPS = 6  # normal from one turn to the next

# when waiting for a late magnet, go in small pieces
_SMALL_STEPS = 4

# when looking for the magnet
_SEARCH_STEPS = STEPS_PER_REVOLUTION // 8


class LetterStop:
    def __init__(self):
        self.position = None  # steps since the magnet left the sensor, if known
        self.turn_steps = STEPS_PER_REVOLUTION
        self.average_turn = STEPS_PER_REVOLUTION
        self.target = None
        self.magnets_left = 0  # times to pass the magnet before stopping
        self.was_queued = False  # any steps for this target
        self.steps_ahead = 0  # queued, but no sensor reading yet
        self.home_steps = 0
        self.non_home_steps = 0
        self.panic = None

    def set_target(self, target: int, rotation: int = 0) -> bool:
        # same meaning as Element: the first pass of the target uses up a
        # rotation, if not already there. returns False if there is nothing to do
        rotation = max(0, rotation)
        position = self.position
        has_passed_magnet = False
        if position is None:
            self.magnets_left = max(0, rotation - 1)  # after finding it
        else:
            if self.target is not None and self.is_stopped():
                # close enough counts as being there. the magnet may be a few
                # steps early, just before a letter at the end of the turn
                has_passed_magnet = position < self.target - STEPS_PER_REVOLUTION // 2
                position = self.target

            if target == position:
                if rotation == 0:
                    self.target = target
                    return False
                self.magnets_left = rotation
            elif target > position:
                self.magnets_left = max(0, rotation - 1)
            else:
                self.magnets_left = max(1, rotation)
            if has_passed_magnet:
                self._found_magnet()

        self.target = target
        self.was_queued = False
        return True

    def lose_position(self, skipped_steps: int):
        # sensor readings were missed, so find the magnet again
        self.steps_ahead -= skipped_steps
        self.position = None
        self.magnets_left = 0
        self.home_steps = 0
        self.non_home_steps = 0

    def add_reading(self, is_home: bool):
        # call for each step, with the sensor at the end of it
        self.steps_ahead -= 1
        if self.position is not None:
            self.position += 1

        if is_home:
            self.home_steps += 1
            if self.home_steps > _MAX_HOME_STEPS:
                self.panic = 'dwell home'
        elif self.home_steps:
            # the magnet has just left the sensor
            if self.position is None:
                if self.target is not None and self.target < self.steps_ahead - _MAX_OVERSHOOT_STEPS:
                    self.magnets_left += 1  # too late to stop on this turn
            elif self.position > STEPS_PER_REVOLUTION // 2:
                # not a second edge right after the first
                self._measure_turn()
                self._found_magnet()
            self.home_steps = 0
            self.non_home_steps = 0
            self.position = 0
        else:
            self.non_home_steps += 1
            if self.non_home_steps > _MAX_NON_HOME_STEPS:
                self.panic = 'missed home'

    def _measure_turn(self):
        if _MIN_TURN_STEPS <= self.position <= _MAX_TURN_STEPS:
            difference = self.position - self.average_turn
            if abs(difference) <= _TURN_VARIATION_STEPS:
                difference /= 4
            self.average_turn += difference
            self.turn_steps = round(self.average_turn)

    def _found_magnet(self):
        self.magnets_left = max(0, self.magnets_left - 1)

    def steps_left(self) -> int:
        # to the target, when the position is known. includes queued steps
        if self.magnets_left == 0:
            return self.target - self.position
        return max(0, self.turn_steps - self.position) \
            + (self.magnets_left - 1) * self.turn_steps + self.target

    def next_steps(self) -> int:
        # how many more steps to queue now
        if self.panic or self.target is None:
            return 0

        if self.position is None:
            return max(0, _SEARCH_STEPS - self.steps_ahead)

        if self.magnets_left == 0:
            steps = self.steps_left() - self.steps_ahead
            if self.was_queued and steps >= self.turn_steps - _MAX_OVERSHOOT_STEPS:
                return 0  # just past the last letter, which is before the magnet
            if steps >= -_MAX_OVERSHOOT_STEPS:
                if self.steps_ahead or not self.was_queued or steps > _MAX_UNDERSHOOT_STEPS:
                    # more steps on the end of the ones that are queued
                    return max(0, steps)
                return 0
            # too far past it, so go round again
            self.magnets_left = 1

        steps = self.steps_left() - self.steps_ahead
        if steps <= 0 and self.steps_ahead == 0:
            steps = _SMALL_STEPS  # the magnet is late
        return max(0, steps)

    def is_queue_wrong(self) -> bool:
        # True if the magnet passed early or late, so it is better to cancel
        # and queue again. otherwise errors add up over several turns
        return self.position is not None and self.steps_ahead > _MIN_CORRECTION_STEPS \
            and self.steps_left() > _MIN_CORRECTION_STEPS \
            and abs(self.steps_left() - self.steps_ahead) > _MAX_QUEUE_ERROR_STEPS

    def is_stopped(self) -> bool:
        return self.steps_ahead == 0 and self.next_steps() == 0

    def queued(self, steps: int):
        self.steps_ahead += steps
        self.was_queued = True

    def cancelled(self, steps: int):
        # queued steps that will not be played
        self.steps_ahead -= steps
