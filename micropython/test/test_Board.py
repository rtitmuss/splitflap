import unittest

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


if __name__ == '__main__':
    unittest.main()
