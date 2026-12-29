# Hardware self test for a single panel: turns each element in turn, measures
# what the hall sensor sees and suggests a likely cause for any fault. The
# elements that pass are then turned together with the pio driver.
#
# Flash the board, then run from the command line:
#
#   mpremote run selftest.py
#   mpremote reset              # resume normal operation
#
# To test one element (0-3), or to check a sensor with the motor off while
# turning the drum by hand (needs this file on the board, see flash.sh):
#
#   mpremote exec "import selftest; selftest.run(2)"
#   mpremote exec "import selftest; selftest.watch(2)"
#
# Failure reasons:
#   missed home - the sensor did not fire within 1.2 revolutions
#   dwell home  - the sensor was active for more than 0.2 revolutions
#   stray home  - the sensor fired more than once per revolution
#   lost steps  - a revolution took more steps than the motor should need
#   pio ...     - passed at first, but not with the pio driver
#
# missed home and dwell home use the same limits as the panics in Element.py.
#
# Note: the sensor can't tell which way the drum turns. A motor wired in
# reverse but not configured as such in panel_config.json may still pass, so
# check the drum turns the right way during the test.

import time

from Board import ELEMENT_PINS, create_gpio_elements
from Element import _MAX_HOME_STEPS, _MAX_NON_HOME_STEPS, _STEP_PATTERN
from Message import LETTERS, _letter_position
from StepperMotor import STEPS_PER_REVOLUTION

_RPM = 15
_SLOW_RPM = 5
_REVOLUTIONS = 2

# 28BYJ-48 motors need 2038 or 2048 steps per revolution, depending on gearing
_MIN_REVOLUTION = 2038 - 20
_MAX_REVOLUTION = 2048 + 20

# sensor pulses closer together than this are one noisy pass of the magnet
_BOUNCE_STEPS = 100

# for the test of the pio driver. different speeds, as python can't do that
_PIO_LETTER = 'A'
_PIO_RPM = (15, 13, 11, 9)
_PIO_REVOLUTIONS = 2
_PIO_TIMEOUT_MS = 40_000
_PIO_MAX_ERROR = 12

# home position variation that is a visible part of a letter (~45 steps)
_MAX_SPREAD = 10

_HINTS = {
    'missed home': (
        'drum did not turn: check motor plug, driver chip, 5V supply, jammed flaps',
        'drum turned: check magnet is fitted and right way round, sensor plug and gap,',
        '  and hall_sensor_active and hall_sensor_pin in panel_config.json',
        'use watch({}) to check the sensor without the motor',
    ),
    'dwell home': (
        'drum did not turn: magnet may be parked at the sensor, check the motor',
        'drum turned: sensor shorted, or wrong hall_sensor_active in panel_config.json',
        'use watch({}) to check the sensor without the motor',
    ),
    'stray home': (
        'the flap will stop at wrong letters: check for sensor noise, a loose',
        'sensor wire or a second magnet',
    ),
    'lost steps': (
        'the flap will stop at wrong letters: check for rubbing flaps, a loose',
        'drum or a weak 5V supply',
    ),
}


def _release(element):
    for pin in element.motor_pin:
        pin.value(0)


def _is_home(element) -> bool:
    return element.sensor_pin.value() == element.hall_sensor_active


def _turn(element, rpm: int, revolutions: int) -> ([int], str):
    # Turn until home has been passed revolutions + 1 times. Returns the
    # sensor pulses as [start, end] steps, and the reason if stopped early.
    interval_us = 60 * 1000000 // (rpm * STEPS_PER_REVOLUTION)
    pulses = []
    start = 0 if _is_home(element) else None
    last_change = 0
    passes = 0
    step = 0
    # a sensor that flickers all the time never completes a clean pass
    max_steps = (revolutions + 2) * _MAX_NON_HOME_STEPS

    try:
        while True:
            t0_us = time.ticks_us()

            state = _STEP_PATTERN[step % len(_STEP_PATTERN)]
            for i, pin in enumerate(element.motor_pin):
                pin.value(1 if state & (1 << i) else 0)
            step += 1

            delay_us = interval_us - time.ticks_diff(time.ticks_us(), t0_us)
            if delay_us > 0:
                time.sleep_us(delay_us)

            home = _is_home(element)
            if home and start is None:
                start = step
                last_change = step
            elif not home and start is not None:
                pulses.append([start, step])
                start = None
                last_change = step
                passes = len(_merge(pulses))

            elapsed = step - last_change
            if start is not None:
                if elapsed > _MAX_HOME_STEPS:
                    return pulses, 'dwell home'
            elif elapsed > _MAX_NON_HOME_STEPS:
                return pulses, 'missed home'
            elif passes > revolutions and elapsed > _BOUNCE_STEPS:
                return pulses, None
            if step >= max_steps:
                return pulses, 'stray home'
    finally:
        _release(element)


def _merge(pulses: [int]) -> [int]:
    # combine the pulses of one noisy pass of the magnet
    merged = []
    for start, end in pulses:
        if merged and start - merged[-1][1] <= _BOUNCE_STEPS:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    return merged


def _measure(pulses: [int]) -> dict:
    # the firmware takes the end of the pulse as the home position
    homes = _merge(pulses)
    ends = [end for _, end in homes]
    # the first pulse is cut short if the test started on the magnet
    return {
        'widths': [end - start for start, end in homes if start > 0],
        'revolutions': [ends[i + 1] - ends[i] for i in range(len(ends) - 1)],
        'bounces': len(pulses) - len(homes),
    }


def _unreachable_offsets(steps: int) -> [int]:
    # The firmware assumes 2048 steps. The last letter plus its calibration
    # offset can be a step that the drum never reaches before homing again.
    last = _letter_position(LETTERS[-1])
    return [offset for offset in range(STEPS_PER_REVOLUTION - last) if last + offset > steps]


def _test_element(index: int, element) -> str:
    pulses, error = _turn(element, _RPM, _REVOLUTIONS)
    measured = _measure(pulses)
    revolutions = measured['revolutions']

    print('  home seen {} times, width {} steps'.format(len(_merge(pulses)), measured['widths']))
    print('  steps per revolution {}'.format(revolutions))

    if error is None:
        if min(revolutions) < _MIN_REVOLUTION:
            error = 'stray home'
        elif max(revolutions) > _MAX_REVOLUTION:
            error = 'lost steps'

    if error:
        print('  FAIL: {}'.format(error))
        for hint in _HINTS[error]:
            print('    - ' + hint.format(index))

        if error == 'missed home':
            print('  trying again at {} rpm...'.format(_SLOW_RPM))
            _, slow_error = _turn(element, _SLOW_RPM, 0)
            if slow_error:
                print('  still fails: {}'.format(slow_error))
            else:
                print('  home found this time: intermittent, or the motor stalls at full')
                print('  speed. Check for friction and a weak 5V supply')
        return error

    if measured['bounces']:
        print('  WARNING: sensor flickered {} times near home, check its gap and wiring'.format(
            measured['bounces']))
    if max(revolutions) - min(revolutions) > _MAX_SPREAD:
        print('  WARNING: home position varies, letters may be slightly off')
    unreachable = _unreachable_offsets(min(revolutions))
    if unreachable:
        print("  note: '{}' never stops if this flap's calibration offset is {} to {}".format(
            LETTERS[-1], unreachable[0], unreachable[-1]))
    print('  OK')
    return None


def _test_pio(elements, indexes) -> dict:
    # returns the reason for each element that failed
    try:
        from Board import create_pio_elements
        from Message import PioMessage
    except ImportError:
        print('  skipped: the firmware on this board is too old')
        return {}

    try:
        pio_elements = create_pio_elements(elements)
    except Exception as e:
        print('  FAIL: could not start: {}'.format(repr(e)))
        return {i: 'pio start' for i in indexes}

    target = _letter_position(_PIO_LETTER)
    started = []
    results = {}
    try:
        for i in indexes:
            pio_elements[i].take_over(elements[i].element)
            started.append(i)
            speed = _PIO_RPM[i % len(_PIO_RPM)] * 10
            pio_elements[i].set_message(PioMessage(
                [0], [target + _PIO_REVOLUTIONS * STEPS_PER_REVOLUTION], [speed], [speed]))

        start_ms = time.ticks_ms()
        while not all([pio_elements[i].is_stopped() for i in indexes]):
            if time.ticks_diff(time.ticks_ms(), start_ms) > _PIO_TIMEOUT_MS:
                break
            for i in indexes:
                pio_elements[i].step()
            time.sleep_ms(5)

        for i in indexes:
            stop = pio_elements[i].letter_stop
            if stop.panic:
                error = stop.panic
            elif not pio_elements[i].is_stopped():
                error = 'did not stop'
            elif abs(stop.position - target) > _PIO_MAX_ERROR:
                error = 'wrong position'
            else:
                error = None
            print('  element {}: {} rpm, {}'.format(
                i, _PIO_RPM[i % len(_PIO_RPM)],
                'FAIL: {}'.format(error) if error else
                'stopped {} steps from {}'.format(stop.position - target, _PIO_LETTER)))
            if error:
                results[i] = 'pio ' + error
    finally:
        for i in started:
            pio_elements[i].hand_back(elements[i].element)

    if results:
        print('    - these passed with the original driver, so check for a weak 5V supply')
        print('      as all motors turn at once. Or use the original driver')
    else:
        print("  check these all show '{}', or are close to it".format(_PIO_LETTER))
    return results


def _select(elements, only):
    if only is None:
        return list(range(len(elements)))
    if not 0 <= only < len(elements):
        raise ValueError('element must be 0 to {}'.format(len(elements) - 1))
    return [only]


def run(only: int = None) -> bool:
    print('splitflap self test')

    elements = create_gpio_elements()
    results = {}
    for i in _select(elements, only):
        element = elements[i]
        pins = ELEMENT_PINS[i]
        print('element {}: sensor pin {}, motor pins {}'.format(
            i, element.hall_sensor_pin, pins[1:]))
        print('  sensor reads {} ({})'.format(
            element.sensor_pin.value(), 'at home' if _is_home(element) else 'not at home'))
        results[i] = _test_element(i, element)

    passed = [i for i in sorted(results) if not results[i]]
    if passed:
        print('pio driver: elements {}'.format(passed))
        results.update(_test_pio(elements, passed))

    ok = not any(results.values())
    print('self test {}'.format('PASSED' if ok else 'FAILED'))
    for i in sorted(results):
        print('  element {}: {}'.format(i, results[i] or 'OK'))
    print('run "mpremote reset" to resume normal operation')
    return ok


def watch(only: int = None, seconds: int = 30):
    # motors are off, so the drum can be turned by hand
    elements = create_gpio_elements()
    selected = _select(elements, only)
    print('watching sensors for {}s, turn the drum by hand'.format(seconds))

    last = {}
    changes = {i: 0 for i in selected}
    start_ms = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start_ms) < seconds * 1000:
        for i in selected:
            home = _is_home(elements[i])
            if home != last.get(i):
                if i in last:
                    changes[i] += 1
                last[i] = home
                print('element {}: {}'.format(i, 'HOME' if home else 'not home'))
        time.sleep_ms(1)

    for i in selected:
        print('element {}: {} changes{}'.format(
            i, changes[i], '' if changes[i] else ', sensor never changed'))


if __name__ == '__main__':
    run()
