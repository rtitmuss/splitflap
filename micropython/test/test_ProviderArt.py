import unittest

from Message import LETTERS, _letter_position
from primary.Display import Display
from provider.ProviderArt import ProviderArt, _Bands


def band_widths(line):
    widths = [1]
    for a, b in zip(line, line[1:]):
        if a == b:
            widths[-1] += 1
        else:
            widths.append(1)
    return widths


class ProviderArtTest(unittest.TestCase):
    def setUp(self):
        self.display = Display(['vurqnmjifeba', 'xwtspolkhgdc'], [0] * 24)
        self.provider = ProviderArt()

    def get_message(self, args={}):
        return self.provider.get_message(args, self.display, [0] * 24)

    def test_message(self):
        message, interval_ms = self.get_message()
        self.assertEqual(interval_ms, 40000)
        self.assertEqual(len(message.element_position), 24)
        self.assertEqual(len(message.element_delay), 24)
        self.assertEqual(min(message.element_delay), 0)
        self.assertEqual(len(self.provider.last_word), 24)

    def test_uneven_solid_bands(self):
        for _ in range(300):
            bands = _Bands()
            for _ in range(20):
                word = bands.draw(2, 12)
                self.assertTrue(set(word) <= set('$&# '))
                for line in (word[:12], word[12:]):
                    widths = band_widths(line)
                    self.assertTrue(3 <= len(widths) <= 7)
                    # bands at the ends may be partly off the display
                    self.assertTrue(all(2 <= width <= 5 for width in widths[1:-1]))
                    self.assertTrue(max(widths) <= 5)
                bands.move()
            self.assertEqual(set(bands.strip), set('$&# '))
            widths = band_widths(bands.strip)
            self.assertTrue(all(a != b for a, b in zip(widths, widths[1:])))

    def test_rows_are_slanted(self):
        for _ in range(100):
            bands = _Bands()
            word = bands.draw(2, 12)
            top, bottom = word[:12], word[12:]
            self.assertNotEqual(top, bottom)
            shift = bands.slant if bands.to_left else -bands.slant
            for col in range(12):
                if 0 <= col + shift < 12:
                    self.assertEqual(bottom[col], top[col + shift])

    def test_flaps_stay_or_move_to_next_color(self):
        for _ in range(100):
            bands = _Bands()
            for _ in range(20):
                before = bands.draw(2, 12)
                bands.move()
                for old, new in zip(before, bands.draw(2, 12)):
                    self.assertTrue(('$&# '.index(new) - '$&# '.index(old)) % 4 <= 1)

    def test_colors_are_next_to_each_other_on_the_drum(self):
        self.assertTrue(LETTERS.endswith('$&#') and LETTERS.startswith(' '))

    def test_new_bands_after_a_while(self):
        seen = []
        for _ in range(40):
            self.get_message()
            if self.provider.bands not in seen:
                seen.append(self.provider.bands)
        self.assertTrue(4 <= len(seen) <= 8)

    def test_long_turns_slow_down_with_pio(self):
        self.provider.use_pio = True
        self.provider.get_message({}, self.display, [0] * 24)
        for _ in range(4):
            before = self.provider.last_word
            message, _ = self.provider.get_message({}, self.display, [_letter_position(c) for c in before])
            self.assertTrue(message.is_pio)
            self.assertEqual(message.start_speed, [150] * 24)
            for old, new, end_speed in zip(before, self.provider.last_word, message.end_speed):
                self.assertEqual(end_speed, 50 if old == ' ' and new == '$' else 150)

    def test_hold(self):
        for hold, expected in (('10', 10000), ('0', 5000), ('x', 40000), (20, 20000)):
            self.assertEqual(self.get_message({'hold': hold})[1], expected)


if __name__ == '__main__':
    unittest.main()
