import json

# Per-unit hardware configuration, stored on the board in panel_config.json
# and never overwritten by flash.sh, so reflashing common code can't lose
# unit-specific wiring like reversed motors.
#
# Example panel_config.json:
#   {"reverse_direction": [true, false, false, true],
#    "hall_sensor_active": [0, 0, 0, 0],
#    "hall_sensor_pin": [null, null, null, null]}
#
# hall_sensor_pin is for boards where a sensor is rewired to another gpio;
# null uses the pin from the pcb layout in Board.py.

_DEFAULT_FILE = 'panel_config.json'


def _as_list(value, default, length):
    if not isinstance(value, list):
        return [default] * length
    value = value[:length]
    return value + [default] * (length - len(value))


def _as_gpio(value):
    # bool is an int in python, so true would otherwise mean GP1
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 28:
        return value
    if value is not None:
        print('[CONFIG] ignoring invalid hall_sensor_pin: {}'.format(value))
    return None


def load_panel_config(num_elements: int, filename: str = _DEFAULT_FILE) -> dict:
    data = {}
    try:
        with open(filename) as f:
            data = json.load(f)
        print('[CONFIG] loaded {}: {}'.format(filename, data))
    except OSError:
        print('[CONFIG] {} not found, using defaults'.format(filename))
    except ValueError as e:
        print('[CONFIG] invalid {}: {}'.format(filename, e))

    return {
        'reverse_direction': [bool(x) for x in _as_list(data.get('reverse_direction'), False, num_elements)],
        'hall_sensor_active': [int(x) for x in _as_list(data.get('hall_sensor_active'), 0, num_elements)],
        'hall_sensor_pin': [_as_gpio(x) for x in _as_list(data.get('hall_sensor_pin'), None, num_elements)],
    }
