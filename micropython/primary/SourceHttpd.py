import gc
import time
import json

from typing import Union, Tuple, Dict, List

from Message import Message, PioMessage
from Source import Source
from provider.Clock import Clock
from provider import SpareMemory
from provider.Provider import Provider
from primary.Calibration import Calibration
from primary.Crontab import find_matching_crontab
from primary.Display import Display, reorder
from primary.Httpd import Httpd, decode_url_encoded
from primary.Settings import DRIVERS, DRIVER_PIO, load_driver, save_driver
from primary.Wifi import Wifi


SOURCE_CRONTAB = "CRONTAB"
SOURCE_OVERRIDE = "OVERRIDE"
SOURCE_CALIBRATE = "CALIBRATE"

# wait after a scheduled message fails before trying it again
_ERROR_RETRY_MS = 30_000

_MAX_OVERRIDE_MINUTES = 24 * 60

# shown instead of the schedule until the time is known
_LOADING_TEXT = 'CLOCK LOADING'


class SourceHttpd(Source):
    def __init__(self, wifi: Wifi, display: Display, providers: Dict[str, Provider], clock: Clock, port: int = 0,
                 is_pio_ready=lambda: False):
        self.wifi = wifi
        self.display = display
        self.providers = providers
        self.clock = clock
        self.default_provider = Provider()
        self.start_ticks = time.ticks_ms()
        self.last_motor_position = []

        # Motor driver for all panels. pio is only used once every panel has
        # said that it knows how
        self.driver = load_driver()
        self.is_panel_pio_ready = is_pio_ready
        self.is_pio_ready = False

        # Trackers for what to display
        self.current_data = None
        self.current_source = SOURCE_CRONTAB
        self.current_text = None
        self.scheduled_time = None
        self.interruptible = False
        self.continues = False
        self.time_critical = False

        # Crontab
        self.last_crontab_data = None
        self.crontab = self.load_crontab()
        self.is_loading = False

        # Override
        self.override_message = None
        self.override_expiry = None
        self.override_duration_ms = 30_000  # 30 seconds

        # Calibration
        self.calibration = Calibration(display)

        # HTTP server
        # ordered list: more specific routes must come before their prefixes
        self.httpd = Httpd([
            ("POST /display", lambda url, body, sock: self.process_post_display(body)),
            ("GET /status", lambda url, body, sock: self.process_get_status()),
            ("POST /driver", lambda url, body, sock: self.process_post_driver(body)),
            ("GET /crontab", lambda url, body, sock: self.process_get_crontab()),
            ("POST /crontab", lambda url, body, sock: self.process_post_crontab(body)),
            ("POST /calibrate/save", lambda url, body, sock: self.process_post_calibrate_save(body)),
            ("POST /calibrate/cancel", lambda url, body, sock: self.process_post_calibrate_cancel()),
            ("POST /calibrate", lambda url, body, sock: self.process_post_calibrate(body)),
            ("GET /calibrate", lambda url, body, sock: self.calibration.process_get()),
        ], port)

    def load_crontab(self) -> list:
        try:
            with open('crontab.txt', 'r') as f:
                return [line.rstrip('\n') for line in f.readlines()]
        except OSError:
            return []

    def process_post_display(self, body: bytes) -> Tuple[int, bytes, str]:
        form_data = decode_url_encoded(body.decode('utf-8'))
        if 'text' in form_data or 'format' in form_data:
            self.override_message = form_data
            print("[HTTP] Received override message:", form_data)
            return 200, b'', 'text/plain'
        return 400, b'', 'text/plain'

    def process_get_status(self) -> Tuple[int, bytes, str]:
        uptime_s = time.ticks_diff(time.ticks_ms(), self.start_ticks) // 1000
        # a panicked element reports motor position -1; report indices in
        # display order (row * cols + col) so the web ui can highlight the
        # affected flap. before the first downstream ack (and after a lost
        # ack) the reading is incomplete: health is unknown, not an error
        num_elements = self.display.display_length()
        if len(self.last_motor_position) == num_elements:
            display_position = reorder(self.last_motor_position, 0, self.display.virtual_indices)
            element_errors = [i for i, pos in enumerate(display_position) if pos == -1]
            # other negative positions are from flaps that have not moved since
            # they were turned on
            healthy = False if element_errors else None if min(display_position) < 0 else True
        else:
            element_errors = []
            healthy = None
        status = {
            "source": self.current_source,
            "text": self.current_text,
            "rows": self.display.rows,
            "cols": self.display.cols,
            "mem_free": gc.mem_free() + SpareMemory.size(),
            "uptime": uptime_s,
            "time_ms": time.time_ns() // 1_000_000,
            "wifi": self.wifi.is_connected,
            "elements": num_elements,
            "element_errors": element_errors,
            "healthy": healthy,
            "driver": self.driver,
            "pio_ready": self.is_pio_ready,
        }
        return 200, json.dumps(status).encode('utf-8'), 'application/json'

    def process_post_driver(self, body: bytes) -> Tuple[int, bytes, str]:
        # used from the next message
        driver = decode_url_encoded(body.decode('utf-8')).get('driver')
        if driver not in DRIVERS:
            return 400, b'unknown driver', 'text/plain'
        try:
            save_driver(driver)
        except OSError as e:
            print(f"Error writing settings: {e}")
            return 500, b'Error writing settings', 'text/plain'
        self.driver = driver
        print("[HTTP] Driver:", driver)
        return 200, b'', 'text/plain'

    def process_get_crontab(self) -> Tuple[int, bytes, str]:
        content = '\n'.join(self.crontab)
        return 200, content.encode('utf-8'), 'text/plain'

    def process_post_crontab(self, body: bytes) -> Tuple[int, bytes, str]:
        try:
            with open('crontab.txt', 'w') as f:
                f.write(body.decode('utf-8'))

            self.crontab = self.load_crontab() # Reload the crontab
            self.last_crontab_data = None  # Force a refresh of the current message
            return 200, b'Crontab updated', 'text/plain'
        except OSError as e:
            print(f"Error writing crontab: {e}")
            return 500, b'Error writing crontab', 'text/plain'

    def process_post_calibrate(self, body: bytes) -> Tuple[int, bytes, str]:
        self.current_source = SOURCE_CALIBRATE
        return self.calibration.process_post(body)

    def process_post_calibrate_cancel(self) -> Tuple[int, bytes, str]:
        self.current_source = SOURCE_CRONTAB
        self.last_crontab_data = None
        print("[CALIBRATE] Cancelled")
        return 200, b'', 'text/plain'

    def process_post_calibrate_save(self, body: bytes) -> Tuple[int, bytes, str]:
        result = self.calibration.process_post_save(body)
        self.current_source = SOURCE_CRONTAB
        self.last_crontab_data = None
        return result

    def display_data_to_message(self, args: Dict[str, str], physical_motor_position: List[int]) -> Tuple['Message', int]:
        motor_pos = self.display.physical_to_virtual(physical_motor_position)
        provider_name = args.get('format', '')
        provider = self.providers.get(provider_name, self.default_provider)

        provider.use_pio = self.use_pio()
        message, interval_ms = provider.get_message(args, self.display, motor_pos)
        self.current_text = provider.last_word
        self.interruptible = provider.interruptible
        self.continues = provider.continues
        self.time_critical = provider.time_critical
        return self.display.virtual_to_physical(message), interval_ms

    def load_loading_message(self):
        if not self.is_loading:
            self.is_loading = True
            self.current_data = {'text': self.display.format_string_left_justified(_LOADING_TEXT)[0]}
            self.scheduled_time = time.ticks_ms()

    def load_crontab_message(self):
        if not self.wifi.ntp_synced:
            # the clock starts in 2021, which would match the wrong lines
            self.load_loading_message()
            return

        if self.is_loading:
            # clear the text, in case nothing is scheduled now
            self.is_loading = False
            self.current_data = {'text': ''}
            self.scheduled_time = time.ticks_ms()

        current_time = self.clock.now()
        time_tuple = (current_time.minute, current_time.hour, current_time.day, current_time.month, current_time.weekday)
        crontab_data = find_matching_crontab(time_tuple, self.crontab)

        if crontab_data and crontab_data != self.last_crontab_data:
            try:
                self.current_source = SOURCE_CRONTAB
                self.current_data = json.loads(crontab_data)
                self.scheduled_time = time.ticks_ms()
                self.last_crontab_data = crontab_data
                print("[CRONTAB] New crontab data:", self.current_data)
            except ValueError as e:
                print("[CRONTAB] Invalid JSON:", e)

    def start_override(self):
        if self.override_message:
            self.current_source = SOURCE_OVERRIDE
            self.is_loading = False
            self.current_data = self.override_message
            self.scheduled_time = time.ticks_ms()
            self.override_message = None
            self.override_expiry = None
            print("[OVERRIDE] Starting new override:", self.current_data)

    def end_override(self):
        # clearing last_crontab_data makes the crontab message load again
        self.current_source = SOURCE_CRONTAB
        self.current_data = None
        self.current_text = None
        self.scheduled_time = None
        self.last_crontab_data = None
        self.override_expiry = None

    def update_override_expiry(self):
        # art and motion keep running for a set time from when they start.
        # other messages stay for a while after each page is shown
        provider = self.providers.get(self.current_data.get('format', ''), self.default_provider)
        minutes = provider.override_minutes
        try:
            minutes = max(1, min(_MAX_OVERRIDE_MINUTES, int(self.current_data['minutes'])))
        except (KeyError, TypeError, ValueError):
            pass

        if minutes is None:
            self.override_expiry = time.ticks_add(time.ticks_ms(), self.override_duration_ms)
        elif self.override_expiry is None:
            self.override_expiry = time.ticks_add(time.ticks_ms(), minutes * 60_000)

    def check_override_expiry(self):
        if self.current_source == SOURCE_OVERRIDE and self.override_expiry:
            if time.ticks_diff(self.override_expiry, time.ticks_ms()) <= 0:
                self.end_override()
                print("[OVERRIDE] Override expired")

    def poll_timeout(self) -> int:
        # don't wait past the time of the next message
        if self.current_source == SOURCE_CALIBRATE or not self.current_data or self.scheduled_time is None:
            return 1000
        return max(0, min(1000, time.ticks_diff(self.scheduled_time, time.ticks_ms())))

    def is_message_due(self) -> bool:
        return self.scheduled_time is not None and time.ticks_diff(time.ticks_ms(), self.scheduled_time) >= 0

    def needs_motor_position(self) -> bool:
        return self.continues and self.is_message_due()

    def use_pio(self) -> bool:
        return self.driver == DRIVER_PIO and self.is_pio_ready

    def load_message(self, is_stopped: bool, physical_motor_position: [int]) -> Union[Message, PioMessage, None]:
        if not self.is_pio_ready and len(physical_motor_position) == self.display.display_length():
            self.is_pio_ready = self.is_panel_pio_ready()

        message = self.load_step_message(is_stopped, physical_motor_position)
        if message and not message.is_pio and self.use_pio():
            return PioMessage.from_message(message)
        return message

    def load_step_message(self, is_stopped: bool, physical_motor_position: [int]) -> Union[Message, None]:
        self.last_motor_position = physical_motor_position
        self.calibration.is_stopped = is_stopped
        self.wifi.connect(is_stopped and not self.time_critical)
        self.httpd.poll(self.poll_timeout() if is_stopped else 0)

        if not is_stopped:
            is_next = self.needs_motor_position()
            if is_next and not self.interruptible:
                return self.load_next_message(physical_motor_position)

            # when interruptible, the next message is also the time to check
            # the schedule, as the flaps may never stop
            is_pending = self.override_message or self.calibration.is_pending()
            if not is_next and not (self.interruptible and is_pending):
                return None

        # Calibration bypasses all other sources
        calibrate_message = self.calibration.pending_message()
        if calibrate_message:
            self.interruptible = False
            self.continues = False
            return calibrate_message

        if self.current_source == SOURCE_CALIBRATE:
            return None

        self.check_override_expiry()

        if self.override_message:
            self.start_override()

        if self.current_source == SOURCE_CRONTAB:
            self.load_crontab_message()

        return self.load_next_message(physical_motor_position)

    def load_next_message(self, physical_motor_position: [int]) -> Union[Message, None]:
        if self.current_data and self.is_message_due():
            try:
                try:
                    message, interval = self.display_data_to_message(self.current_data, physical_motor_position)
                finally:
                    SpareMemory.hold()  # in case it was needed for a request
            except Exception as e:
                # never let bad provider data or a network error kill the main loop
                print(f"[{self.current_source}] Provider error: {e}, data: {self.current_data}")
                self.continues = False
                if self.current_source == SOURCE_OVERRIDE:
                    self.end_override()
                else:
                    self.scheduled_time = time.ticks_add(time.ticks_ms(), _ERROR_RETRY_MS)
                return None
            print(f"[{self.current_source}] Data: {self.current_data}, Next in: {interval or 0}ms")
            self.scheduled_time = time.ticks_add(time.ticks_ms(), interval) if interval else None

            if self.current_source == SOURCE_OVERRIDE:
                self.update_override_expiry()

            return message

        return None
