import json
import os
import tempfile
import unittest

from PanelConfig import load_panel_config


class PanelConfigTest(unittest.TestCase):
    def _write(self, data) -> str:
        fd, path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w') as f:
            f.write(json.dumps(data) if not isinstance(data, str) else data)
        self.addCleanup(os.remove, path)
        return path

    def test_missing_file_defaults(self):
        config = load_panel_config(4, 'does_not_exist.json')
        self.assertEqual(config['reverse_direction'], [False] * 4)
        self.assertEqual(config['hall_sensor_active'], [0] * 4)

    def test_load(self):
        path = self._write({"reverse_direction": [True, False, False, True],
                            "hall_sensor_active": [1, 0, 0, 0]})
        config = load_panel_config(4, path)
        self.assertEqual(config['reverse_direction'], [True, False, False, True])
        self.assertEqual(config['hall_sensor_active'], [1, 0, 0, 0])

    def test_short_list_padded(self):
        path = self._write({"reverse_direction": [True]})
        config = load_panel_config(4, path)
        self.assertEqual(config['reverse_direction'], [True, False, False, False])

    def test_long_list_truncated(self):
        path = self._write({"reverse_direction": [True] * 8})
        config = load_panel_config(4, path)
        self.assertEqual(config['reverse_direction'], [True] * 4)

    def test_invalid_json_defaults(self):
        path = self._write("not json {")
        config = load_panel_config(4, path)
        self.assertEqual(config['reverse_direction'], [False] * 4)

    def test_wrong_type_defaults(self):
        path = self._write({"reverse_direction": "yes"})
        config = load_panel_config(4, path)
        self.assertEqual(config['reverse_direction'], [False] * 4)


if __name__ == '__main__':
    unittest.main()
