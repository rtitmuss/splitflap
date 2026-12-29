import unittest
from Message import Message, PioMessage


class TestMessage(unittest.TestCase):
    def setUp(self):
        self.message = Message(rpm=5, element_delay=[1, 2, 3], element_position=[5, 6, 7])

    def test_get_rpm(self):
        self.assertEqual(self.message.get_rpm(), 5)

    def test_get_element_delay(self):
        self.assertEqual(self.message.get_element_delay(), [1, 2, 3])

    def test_get_element_position(self):
        self.assertEqual(self.message.get_element_position(), [5, 6, 7])

    def test_equal(self):
        self.assertEqual(self.message, Message(5, [1, 2, 3], [5, 6, 7]))
        self.assertNotEqual(self.message, Message(15, [1, 2, 3], [5, 6, 7]))
        self.assertNotEqual(self.message, Message(5, [11, 2, 3], [5, 6, 7]))
        self.assertNotEqual(self.message, Message(5, [1, 2, 3], [15, 6, 7]))

    def test_index(self):
        self.assertEqual(self.message[1], Message(5, [2], [6]))

    def test_slice(self):
        self.assertEqual(self.message[1:], Message(5, [2, 3], [6, 7]))

    def test_slice_out_of_range(self):
        self.assertTrue(not self.message[5:])

    def test_word_start_in_sync(self):
        self.assertEqual(Message.word_start_in_sync(15, "hello"),
                         Message(15, [0, 0, 0, 0, 0], [387, 251, 569, 569, 706]))

    def test_word_sweep(self):
        self.assertEqual(Message.word_sweep(15, "hello", 2),
                         Message(15, [0, 91, 182, 273, 364], [387, 251, 569, 569, 706]))

    def test_word_diagonal_sweep(self):
        self.assertEqual(Message.word_diagonal_sweep(15, "hello", 2, 2, 3),
                         Message(15, [0, 91, 182, 91, 182, 273], [387, 251, 569, 569, 706]))

    def test_word_end_in_sync(self):
        self.assertEqual(Message.word_end_in_sync(15, "hello", [0, 0, 0, 0, 0]),
                         Message(15, [319, 455, 137, 137, 0], [387, 251, 569, 569, 706]))

    def test_word_end_in_sync_stopped_letter(self):
        self.assertEqual(Message.word_end_in_sync(15, "hello", [0, 0, 0, 0, 706]),
                         Message(15, [1661, 1797, 1479, 1479, 0], [387, 251, 569, 569, 2048 + 706]))



class PioMessageTest(unittest.TestCase):
    def test_from_message(self):
        message = PioMessage.from_message(Message(10, [0, 2048], [5, 6]))
        self.assertEqual(message, PioMessage([0, 6000], [5, 6], [100, 100], [100, 100]))
        self.assertEqual(message.to_message(), Message(10, [0, 2048], [5, 6]))

    def test_limits_speed(self):
        self.assertEqual(PioMessage.from_message(Message(99, [0], [5])).start_speed, [150])
        self.assertEqual(PioMessage.from_message(Message(0, [0], [5])).start_speed, [10])

    def test_slice(self):
        message = PioMessage([1, 2], [3, 4], [50, 60], [70, 80])
        self.assertEqual(message[1:], PioMessage([2], [4], [60], [80]))
        self.assertFalse(message[2:])

    def test_not_equal(self):
        self.assertNotEqual(PioMessage([0], [5], [100], [100]), Message(10, [0], [5]))
        self.assertNotEqual(Message(0, [0], [0]), PioMessage([0], [0], [10], [10]))


if __name__ == '__main__':
    unittest.main()
