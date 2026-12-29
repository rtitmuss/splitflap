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


_pio_buffers = None


def reserve_pio_memory():
    # needs one large block, which can be hard to find later on. imported here
    # so the memory is only used if needed
    global _pio_buffers
    if _pio_buffers is None:
        import gc
        import ElementPio  # so that it is loaded early too
        from PioMotor import PioBuffers
        gc.collect()
        _pio_buffers = PioBuffers(len(ELEMENT_PINS))


def create_pio_elements(elements: list) -> list:
    # a pio version of each gpio element. others, like ElementUart, work with
    # both drivers
    from ElementPio import ElementPio
    from PioMotor import PioMotor

    reserve_pio_memory()
    config = load_panel_config(len(ELEMENT_PINS))
    return [
        ElementPio(PioMotor(i, _pio_buffers, ELEMENT_PINS[i][1:], element.hall_sensor_pin,
                            element.hall_sensor_active, config['reverse_direction'][i]))
        if isinstance(element, ElementGpio) else element
        for i, element in enumerate(elements)
    ]
