import json
import os
import time
import unittest
from typing import Union, Tuple, Dict, List

from Message import Message, PioMessage, _letter_position
from provider.Provider import Provider
from provider.Clock import Clock
from primary.Display import Display
from primary.SourceHttpd import SourceHttpd


class MockDisplay:
    def __init__(self):
        self.rows = 1
        self.cols = 3
        self.physical_indices = [0, 1, 2]
        self.virtual_indices = [0, 1, 2]
        self.display_offsets = [0, 0, 0]

    def display_length(self) -> int:
        return len(self.physical_indices)

    def adjust_word(self, s):
        return s[:3].ljust(3)

    def virtual_to_physical(self, message):
        return message

    def physical_to_virtual(self, motor_position):
        return motor_position

    def format_string_left_justified(self, input_str):
        return [input_str[:3].ljust(3)]


class MockWifi:
    is_connected = True
    ntp_synced = True

    def connect(self, can_sync=True):
        self.can_sync = can_sync


class MockClock(Clock):
    def __init__(self, year=2024, month=1, day=1, hour=0, minute=0, second=0):
        super().__init__(year, month, day, hour, minute, second)

    @staticmethod
    def now(timezone: str = None):
        return MockClock()


class MockProvider(Provider):
    def __init__(self, message: Message, interval_ms: Union[int, None]):
        self.message = message
        self.interval_ms = interval_ms

    def get_message(self, args: Dict[str, str], display: Display, motor_position: List[int])\
            -> Tuple[Message, Union[int, None]]:
        return self.message, self.interval_ms


class SourceHttpdTest(unittest.TestCase):
    def setUp(self):
        self.mock_display = MockDisplay()
        self.mock_provider = MockProvider(Message(15, [0], [0]), 60)
        self.mock_clock = MockClock()
        self.source_httpd = SourceHttpd(MockWifi(), self.mock_display, {
            "MESSAGE": self.mock_provider,
        }, self.mock_clock)

    def test_process_post_display_with_text(self):
        status = self.source_httpd.process_post_display(b'text=foo')
        self.assertEqual(status, (200, b'', 'text/plain'))
        self.assertEqual(self.source_httpd.override_message, {"text": "foo"})

    def test_process_post_display_with_format(self):
        status = self.source_httpd.process_post_display(b'format=ART')
        self.assertEqual(status, (200, b'', 'text/plain'))
        self.assertEqual(self.source_httpd.override_message, {"format": "ART"})

    def test_process_post_display_bad_request(self):
        status = self.source_httpd.process_post_display(b'')
        self.assertEqual(status, (400, b'', 'text/plain'))
        self.assertIsNone(self.source_httpd.override_message)

    def test_display_data_to_message(self):
        message, interval_ms = self.source_httpd.display_data_to_message({"text": "foo"}, [0, 0, 0])
        self.assertIsInstance(message, Message)
        self.assertIsNone(interval_ms)

    def test_display_data_to_message_with_provider(self):
        message, interval_ms = self.source_httpd.display_data_to_message({"format": "MESSAGE"}, [0, 0, 0])
        self.assertEqual(message, self.mock_provider.message)
        self.assertEqual(interval_ms, 60)

    def test_get_status_element_errors(self):
        self.source_httpd.last_motor_position = [0, -1, 5]
        status_code, body, content_type = self.source_httpd.process_get_status()
        self.assertEqual(status_code, 200)
        status = json.loads(body)
        self.assertEqual(status["elements"], 3)
        self.assertEqual(status["element_errors"], [1])
        self.assertFalse(status["healthy"])

    def test_get_status_healthy(self):
        self.source_httpd.last_motor_position = [0, 1, 5]
        status_code, body, content_type = self.source_httpd.process_get_status()
        status = json.loads(body)
        self.assertEqual(status["element_errors"], [])
        self.assertTrue(status["healthy"])

    def test_get_status_incomplete_reading_is_unknown_not_error(self):
        # before the first downstream ack only the primary's own elements
        # report a position; that must not show as element errors
        self.source_httpd.last_motor_position = [0, 1]  # display has 3
        status_code, body, content_type = self.source_httpd.process_get_status()
        status = json.loads(body)
        self.assertEqual(status["element_errors"], [])
        self.assertIsNone(status["healthy"])

    def test_get_status_no_reading_is_unknown(self):
        status_code, body, content_type = self.source_httpd.process_get_status()
        status = json.loads(body)
        self.assertEqual(status["element_errors"], [])
        self.assertIsNone(status["healthy"])

    def test_endless_motion_follows_the_schedule(self):
        now = [0]
        real_ticks_ms = time.ticks_ms
        time.ticks_ms = lambda: now[0]
        try:
            class Endless(MockProvider):
                interruptible = True
                continues = True
                override_minutes = 1

            source = SourceHttpd(MockWifi(), self.mock_display, {
                'ENDLESS': Endless(Message(1, [0] * 3, [1] * 3), 10_000)}, self.mock_clock)
            source.crontab = ['* * * * * {"text": "foo"}']
            source.process_post_display(b'format=ENDLESS')
            sent = []
            for now[0] in range(0, 65_000, 1000):
                if source.load_message(now[0] == 0, [0, 0, 0]):
                    sent.append((now[0], source.current_source))
            self.assertEqual(sent, [(t, 'OVERRIDE') for t in range(0, 60_000, 10_000)] + [(60_000, 'CRONTAB')])
        finally:
            time.ticks_ms = real_ticks_ms

    def test_loading_until_the_time_is_known(self):
        source = self.source_httpd
        shown = []
        source.display_data_to_message = lambda data, position: (shown.append(data), None)
        source.crontab = ['* * * * * {"text": "foo"}']
        source.wifi.ntp_synced = False
        for _ in range(3):
            source.load_message(True, [0, 0, 0])
        self.assertEqual(shown, [{'text': 'CLO'}])  # once

        # web messages still work
        source.process_post_display(b'text=bar')
        source.load_message(True, [0, 0, 0])
        self.assertEqual(shown[1:], [{'text': 'bar'}])
        source.end_override()
        source.load_message(True, [0, 0, 0])
        self.assertEqual(shown[2:], [{'text': 'CLO'}])

        source.wifi.ntp_synced = True
        source.load_message(True, [0, 0, 0])
        self.assertEqual(shown[3:], [{'text': 'foo'}])

    def test_loading_is_cleared_without_a_schedule(self):
        source = self.source_httpd
        shown = []
        source.display_data_to_message = lambda data, position: (shown.append(data), None)
        source.crontab = []
        for source.wifi.ntp_synced in (False, True, True):
            source.load_message(True, [0, 0, 0])
        self.assertEqual(shown, [{'text': 'CLO'}, {'text': ''}])

    def use_failing_provider(self):
        class FlakyProvider(Provider):
            failing = True

            def get_message(self, args, display, motor_position):
                if self.failing:
                    raise ValueError("boom")
                return Message(15, [0], [0]), None

        provider = FlakyProvider()
        self.source_httpd.providers["BAD"] = provider

        self.now = 1000
        self.addCleanup(setattr, time, 'ticks_ms', time.ticks_ms)
        time.ticks_ms = lambda: self.now
        return provider

    def test_schedule_resumes_after_failed_override(self):
        self.use_failing_provider()
        self.source_httpd.crontab = ['* * * * * {"format": "MESSAGE"}']
        self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))

        self.source_httpd.process_post_display(b'format=BAD')
        self.assertIsNone(self.source_httpd.load_message(True, [0, 0, 0]))
        self.assertEqual(self.source_httpd.current_source, "CRONTAB")
        self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))

    def test_failed_scheduled_message_is_retried(self):
        provider = self.use_failing_provider()
        self.source_httpd.crontab = ['* * * * * {"format": "BAD"}']
        self.assertIsNone(self.source_httpd.load_message(True, [0, 0, 0]))

        provider.failing = False
        self.now += 29_999
        self.assertIsNone(self.source_httpd.load_message(True, [0, 0, 0]))
        self.now += 1
        self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))

    def test_web_message_interrupts_motion(self):
        self.source_httpd.crontab = ['* * * * * {"format": "MESSAGE"}']
        self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))
        self.source_httpd.process_post_display(b'text=foo')
        # other messages finish first
        self.assertIsNone(self.source_httpd.load_message(False, [0, 0, 0]))

        self.source_httpd.interruptible = True
        self.assertIsNotNone(self.source_httpd.load_message(False, [0, 0, 0]))
        self.assertEqual(self.source_httpd.current_text, 'FOO')
        self.assertFalse(self.source_httpd.interruptible)
        self.source_httpd.process_post_display(b'text=bar')
        self.assertIsNone(self.source_httpd.load_message(False, [0, 0, 0]))

    def test_motion_is_not_interrupted_without_a_web_message(self):
        self.source_httpd.interruptible = True
        self.source_httpd.crontab = ['* * * * * {"format": "MESSAGE"}']
        self.assertIsNone(self.source_httpd.load_message(False, [0, 0, 0]))

    def test_calibration_interrupts_motion(self):
        self.source_httpd.interruptible = True
        self.source_httpd.process_post_calibrate(b'{"position": 5}')
        self.assertIsNotNone(self.source_httpd.load_message(False, [0, 0, 0]))
        self.assertFalse(self.source_httpd.interruptible)

    def test_calibration_is_ready_when_flaps_stop(self):
        def is_ready():
            return json.loads(self.source_httpd.calibration.process_get()[1])["is_ready"]

        self.source_httpd.httpd.poll = lambda timeout: None  # don't wait
        self.assertTrue(is_ready())
        self.source_httpd.process_post_calibrate(b'{"position": 5}')
        self.assertFalse(is_ready())  # not started yet
        self.assertEqual(self.source_httpd.load_message(True, [0, 0, 0]).get_element_position(), [5, 5, 5])
        self.source_httpd.load_message(False, [0, 0, 0])
        self.assertFalse(is_ready())
        self.source_httpd.load_message(True, [5, 5, 5])
        self.assertTrue(is_ready())

    def test_calibration_letters(self):
        data = json.loads(self.source_httpd.calibration.process_get()[1])
        self.assertEqual([letter["letter"] for letter in data["letters"]], ['A', 'F', 'S', '1'])
        for letter in data["letters"]:
            # a flap stops half a letter after it appears
            self.assertAlmostEqual(letter["expected"] + 2048 / 45 / 2, _letter_position(letter["letter"]))
        self.assertEqual(data["num_elements"], 3)
        self.assertEqual(data["offsets"], [0, 0, 0])

    def test_poll_does_not_wait_past_next_message(self):
        self.use_failing_provider()
        self.assertEqual(self.source_httpd.poll_timeout(), 1000)
        self.source_httpd.current_data = {"text": "foo"}
        for scheduled, expected in ((self.now + 5000, 1000), (self.now + 200, 200), (self.now - 5, 0)):
            self.source_httpd.scheduled_time = scheduled
            self.assertEqual(self.source_httpd.poll_timeout(), expected)

    def run_override(self, body, page_ms, limit_ms):
        # returns how long a web message lasts before the schedule returns
        self.use_failing_provider()
        self.mock_provider.interval_ms = page_ms
        self.source_httpd.httpd.poll = lambda timeout: None  # don't wait
        self.source_httpd.crontab = []
        self.source_httpd.process_post_display(body)
        self.source_httpd.load_message(True, [0, 0, 0])
        start = self.now
        while self.source_httpd.current_source == "OVERRIDE" and self.now - start < limit_ms:
            self.now += 1000
            self.source_httpd.load_message(True, [0, 0, 0])
        return self.now - start

    def test_web_message_lasts_30_seconds(self):
        self.assertEqual(self.run_override(b'format=MESSAGE', None, 100_000), 30_000)

    def test_art_lasts_10_minutes(self):
        self.mock_provider.override_minutes = 10
        self.assertEqual(self.run_override(b'format=MESSAGE', 40_000, 2_000_000), 600_000)

    def test_minutes_argument(self):
        self.mock_provider.override_minutes = 10
        self.assertEqual(self.run_override(b'format=MESSAGE&minutes=2', 8000, 2_000_000), 120_000)
        # each message has its own time
        self.assertEqual(self.run_override(b'format=MESSAGE&minutes=x', 8000, 2_000_000), 600_000)

    def test_flaps_not_moved_yet_are_not_errors(self):
        for position, errors, healthy in ((-2048, [], None), (-1, [1], False), (5, [], True)):
            self.source_httpd.last_motor_position = [5, position, 5]
            status = json.loads(self.source_httpd.process_get_status()[1])
            self.assertEqual((status['element_errors'], status['healthy']), (errors, healthy))

    def test_next_message_while_moving(self):
        self.source_httpd.httpd.poll = lambda timeout: None
        ticks, now = time.ticks_ms, [1000]
        time.ticks_ms = lambda: now[0]
        try:
            self.source_httpd.process_post_display(b'format=MESSAGE')
            self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))
            now[0] += 100
            self.assertFalse(self.source_httpd.needs_motor_position())
            self.assertIsNone(self.source_httpd.load_message(False, [0, 0, 0]))

            self.mock_provider.continues = True
            self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))
            now[0] += 59
            self.assertIsNone(self.source_httpd.load_message(False, [0, 0, 0]))
            now[0] += 1
            # a new web message waits
            self.source_httpd.process_post_display(b'text=foo')
            self.assertTrue(self.source_httpd.needs_motor_position())
            self.assertIsNotNone(self.source_httpd.load_message(False, [0, 0, 0]))
            self.assertIsNotNone(self.source_httpd.override_message)
        finally:
            time.ticks_ms = ticks

    def test_time_sync_waits(self):
        wifi = self.source_httpd.wifi
        self.source_httpd.httpd.poll = lambda timeout: None
        self.source_httpd.process_post_display(b'format=MESSAGE')
        self.source_httpd.load_message(True, [0, 0, 0])
        self.assertTrue(wifi.can_sync)
        self.source_httpd.load_message(False, [0, 0, 0])
        self.assertFalse(wifi.can_sync)

        self.mock_provider.time_critical = True
        self.source_httpd.process_post_display(b'format=MESSAGE')
        self.source_httpd.load_message(True, [0, 0, 0])
        self.source_httpd.load_message(True, [0, 0, 0])
        self.assertFalse(wifi.can_sync)

    def test_schedule_change_does_not_wait_for_retry(self):
        self.use_failing_provider()
        self.source_httpd.crontab = ['* * * * * {"format": "BAD"}']
        self.assertIsNone(self.source_httpd.load_message(True, [0, 0, 0]))
        self.source_httpd.crontab = ['* * * * * {"format": "MESSAGE"}']
        self.assertIsNotNone(self.source_httpd.load_message(True, [0, 0, 0]))



class DriverSettingTest(unittest.TestCase):
    def setUp(self):
        self.assertFalse(os.path.exists('settings.json'))
        self.is_ready = True
        self.source = self.create()

    def tearDown(self):
        if os.path.exists('settings.json'):
            os.remove('settings.json')

    def create(self):
        return SourceHttpd(MockWifi(), MockDisplay(), {}, MockClock(), is_pio_ready=lambda: self.is_ready)

    def show(self, motor_position):
        self.source.process_post_display(b'text=foo')
        return self.source.load_message(True, motor_position)

    def status(self):
        status = json.loads(self.source.process_get_status()[1])
        return status['driver'], status['pio_ready']

    def test_default(self):
        self.assertIsInstance(self.show([0, 0, 0]), Message)
        self.assertEqual(self.status(), ('gpio', True))

    def test_change_and_back(self):
        self.assertEqual(self.source.process_post_driver(b'driver=pio')[0], 200)
        self.assertIsInstance(self.show([0, 0, 0]), PioMessage)
        self.assertEqual(self.status(), ('pio', True))
        self.assertEqual(self.create().driver, 'pio')

        self.assertEqual(self.source.process_post_driver(b'driver=gpio')[0], 200)
        self.assertIsInstance(self.show([0, 0, 0]), Message)
        self.assertEqual(self.create().driver, 'gpio')

    def test_provider_message_with_speeds(self):
        pio_message = PioMessage([0] * 3, [1] * 3, [50] * 3, [150] * 3)

        class PioProvider(MockProvider):
            def get_message(self, args, display, motor_position):
                return (pio_message if self.use_pio else Message(5, [0] * 3, [1] * 3)), None

        self.source.providers = {'PIO': PioProvider(None, None)}
        for driver, expected in ((b'driver=gpio', Message(5, [0] * 3, [1] * 3)), (b'driver=pio', pio_message)):
            self.source.process_post_driver(driver)
            self.source.process_post_display(b'format=PIO')
            self.assertEqual(self.source.load_message(True, [0, 0, 0]), expected)

    def test_waits_for_every_panel(self):
        self.source.process_post_driver(b'driver=pio')
        self.assertIsInstance(self.show([0, 0]), Message)
        self.is_ready = False
        self.assertIsInstance(self.show([0, 0, 0]), Message)
        self.assertEqual(self.status(), ('pio', False))
        self.is_ready = True
        self.assertIsInstance(self.show([0, 0, 0]), PioMessage)
        # a lost ack doesn't change it back
        self.assertIsInstance(self.show([]), PioMessage)

    def test_unknown(self):
        self.assertEqual(self.source.process_post_driver(b'driver=foo')[0], 400)
        self.assertEqual(self.source.process_post_driver(b'')[0], 400)
        self.assertEqual(self.source.driver, 'gpio')

    def test_invalid_file(self):
        for content in ('{', '[]', '{"driver": "foo"}'):
            with open('settings.json', 'w') as f:
                f.write(content)
            self.assertEqual(self.create().driver, 'gpio')


if __name__ == '__main__':
    unittest.main()
