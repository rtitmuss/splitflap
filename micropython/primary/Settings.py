import json

# Settings changed from the web page, stored on the board and not overwritten by
# flash.sh.

_DEFAULT_FILE = 'settings.json'

DRIVER_GPIO = 'gpio'  # python times each step, see ElementGpio.py
DRIVER_PIO = 'pio'  # hardware times each step, see ElementPio.py
DRIVERS = (DRIVER_GPIO, DRIVER_PIO)


def load_driver(filename: str = _DEFAULT_FILE) -> str:
    try:
        with open(filename) as f:
            driver = json.load(f).get('driver')
        if driver in DRIVERS:
            return driver
        print('[SETTINGS] unknown driver:', driver)
    except OSError:
        pass  # not changed from the default
    except (ValueError, AttributeError) as e:
        print('[SETTINGS] invalid {}: {}'.format(filename, e))
    return DRIVER_GPIO


def save_driver(driver: str, filename: str = _DEFAULT_FILE):
    with open(filename, 'w') as f:
        json.dump({'driver': driver}, f)
