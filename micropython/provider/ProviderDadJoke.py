import requests
import time
from micropython import const

from Message import LETTERS
from typing import Union, Tuple, List

from primary.Display import Display
from provider import SpareMemory
from provider.Provider import Provider

_URL = const("https://icanhazdadjoke.com")
_HEADERS = {"Accept": "text/plain",
            "User-Agent": "Splitflap (https://github.com/rtitmuss/splitflap)"}
# the display and http server wait during requests, so limit the time spent
_REQUEST_TIMEOUT = const(5)
_MAX_RETRIES = const(3)
_MAX_FETCH_MS = const(5000)  # no more retries after this


class ProviderDadJoke(Provider):
    def __init__(self, requestsFactory=requests):
        self.requests = requestsFactory
        self.lines = []

    def get_dad_joke(self) -> Union[str, None]:
        start = time.ticks_ms()
        for attempt in range(_MAX_RETRIES):
            response = None
            try:
                SpareMemory.release()
                response = self.requests.get(_URL, headers=_HEADERS, timeout=_REQUEST_TIMEOUT)
                if response.status_code == 200:
                    joke = response.text.replace('\n', ' ').strip()

                    # filter characters using LETTERS
                    return ''.join(char for char in joke.upper() if char in LETTERS)
                else:
                    return f"ERR: {response.status_code}!"
            except Exception as e:
                print(f"[DADJOKE] Request error (attempt {attempt + 1}/{_MAX_RETRIES}): {e}")
            finally:
                if response:
                    response.close()
                response = None
                SpareMemory.hold()

            if time.ticks_diff(time.ticks_ms(), start) >= _MAX_FETCH_MS:
                break
        return None

    def get_word(self, args: dict[str, str], display: Display) -> Tuple[str, Union[int, None]]:
        if not self.lines:
            joke = self.get_dad_joke()
            if joke:
                self.lines = display.format_string_left_justified(joke)
            if "text" in args:
                self.lines.insert(0, args["text"].upper())

        joke_line = self.lines.pop(0) if self.lines else ''
        return joke_line, 14000 if self.lines else None
