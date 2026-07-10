import unittest
from StepperMotor import stepper_add, stepper_sub, stepper_add_offset, stepper_sub_offset


class TestStepperMotor(unittest.TestCase):
    def test_stepper_add(self):
        self.assertEqual(stepper_add(0, 1), 1)
        self.assertEqual(stepper_add(2047, 1), 0)

    def test_stepper_sub(self):
        self.assertEqual(stepper_sub(0, 1), 2047)
        self.assertEqual(stepper_sub(2047, 1), 2046)

    def test_stepper_add_offset(self):
        self.assertEqual(stepper_add_offset(0, 1), 1)
        self.assertEqual(stepper_add_offset(2048, 1), 2049)

    def test_stepper_sub_offset(self):
        self.assertEqual(stepper_sub_offset(0, 1), 2047)
        self.assertEqual(stepper_sub_offset(2048, 1), 2048 + 2047)


if __name__ == '__main__':
    unittest.main()
