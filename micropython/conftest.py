# Make the project modules importable when running pytest from anywhere.
# This runs after pytest has started, so the stdlib typing module is already
# cached in sys.modules and is not shadowed by the local MicroPython stub.
import gc
import os
import sys
import time

# Shim MicroPython gc.mem_free when running on CPython
if not hasattr(gc, 'mem_free'):
    gc.mem_free = lambda: 0

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# on the board the firmware runs with cwd=/ next to www/ and crontab.txt;
# run tests from the equivalent directory so relative paths resolve
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# Shim MicroPython time.ticks_* functions when running on CPython
if not hasattr(time, 'ticks_ms'):
    time.ticks_ms = lambda: int(time.monotonic() * 1000)
    time.ticks_us = lambda: int(time.monotonic() * 1000000)
    time.ticks_add = lambda t, delta: t + delta
    time.ticks_diff = lambda a, b: a - b
    time.sleep_ms = lambda ms: time.sleep(ms / 1000)
    time.sleep_us = lambda us: time.sleep(us / 1000000)
