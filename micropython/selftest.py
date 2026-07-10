# Hardware self test for a single panel: homes each element in turn and
# reports whether the motor turns and the hall sensor fires.
#
# Flash the board, then run from the command line:
#
#   mpremote run selftest.py
#   mpremote reset              # resume normal operation
#
# or from the repl: import selftest; selftest.run()
#
# Each element is driven up to ~1.2 revolutions looking for the home
# sensor. Failure reasons:
#   missed home - motor not turning (stalled, jammed, unplugged) or the
#                 magnet/sensor never triggers
#   dwell home  - sensor permanently active (magnet parked over it, short,
#                 or wrong hall_sensor_active polarity)
#
# Note: a motor wired in reverse but not configured as such in
# panel_config.json may still pass homing while turning the wrong way;
# if the mechanism only allows one direction it will jam and report
# missed home. Check the drum turns the right way during the test.

from Board import ELEMENT_PINS, create_gpio_elements
from Panel import Panel


def run() -> bool:
    print('splitflap self test')

    elements = create_gpio_elements()

    for i, element in enumerate(elements):
        print('element {}: hall sensor pin {} reads {}'.format(
            i, ELEMENT_PINS[i][0], element.sensor_pin.value()))

    results = []
    for i, element in enumerate(elements):
        print('testing element {} (up to ~1.2 revolutions)...'.format(i))
        Panel([element]).home()

        panic = element.element.panic
        if panic:
            print('element {}: FAIL ({})'.format(i, panic))
            results.append(panic)
        else:
            print('element {}: OK'.format(i))
            results.append(None)

    ok = not any(results)
    print('self test {}'.format('PASSED' if ok else 'FAILED'))
    if not ok:
        for i, panic in enumerate(results):
            if panic:
                print('  element {}: {}'.format(i, panic))
    print('run "mpremote reset" to resume normal operation')
    return ok


if __name__ == '__main__':
    run()
