import unittest

import Board
from Board import ELEMENT_PINS, create_gpio_elements
from ElementGpio import ElementGpio


class BoardTest(unittest.TestCase):
    def test_create_gpio_elements(self):
        # no panel_config.json in cwd: defaults apply (no reversal)
        elements = create_gpio_elements()
        self.assertEqual(len(elements), len(ELEMENT_PINS))
        for i, element in enumerate(elements):
            self.assertIsInstance(element, ElementGpio)
            self.assertEqual(element.sensor_pin.pin_id, ELEMENT_PINS[i][0])
            # default direction: motor_a first
            self.assertEqual(element.motor_pin[0].pin_id, ELEMENT_PINS[i][1])

    def test_rewired_hall_sensor(self):
        real = Board.load_panel_config
        Board.load_panel_config = lambda n: {
            'reverse_direction': [False] * n,
            'hall_sensor_active': [0] * n,
            'hall_sensor_pin': [0] + [None] * (n - 1),
        }
        try:
            elements = create_gpio_elements()
        finally:
            Board.load_panel_config = real
        self.assertEqual([e.sensor_pin.pin_id for e in elements], [0, 14, 1, 15])
        self.assertEqual(elements[0].motor_pin[0].pin_id, 28)


if __name__ == '__main__':
    unittest.main()
