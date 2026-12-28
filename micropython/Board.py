# Panel hardware definition shared by main.py and selftest.py.
#
# (hall_sensor, motor_a, motor_b, motor_c, motor_d) per element; fixed by
# the pcb layout. Unit-specific wiring (e.g. reversed motors or a rewired
# sensor) lives in panel_config.json on each board, see PanelConfig.py.

from ElementGpio import ElementGpio
from PanelConfig import load_panel_config

ELEMENT_PINS = [
    (2, 28, 27, 26, 22),
    (14, 18, 19, 20, 21),
    (1, 9, 8, 7, 6),
    (15, 10, 11, 12, 13),
]


def create_gpio_elements() -> [ElementGpio]:
    config = load_panel_config(len(ELEMENT_PINS))
    sensor_pins = config['hall_sensor_pin']
    return [
        ElementGpio(pins[0] if sensor_pins[i] is None else sensor_pins[i],
                    *pins[1:],
                    hall_sensor_active=config['hall_sensor_active'][i],
                    reverse_direction=config['reverse_direction'][i])
        for i, pins in enumerate(ELEMENT_PINS)
    ]
