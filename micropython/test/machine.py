# CPython shim for the machine module, used when running unit tests on a laptop.


class Pin:
    IN = 0
    OUT = 1
    PULL_UP = 2

    def __init__(self, pin_id, mode=-1, pull=-1, value=0):
        self.pin_id = pin_id
        self._value = value

    def value(self, x=None):
        if x is None:
            return self._value
        self._value = 1 if x else 0

    def high(self):
        self._value = 1

    def low(self):
        self._value = 0

    def toggle(self):
        self._value = 0 if self._value else 1


class UART:
    def __init__(self, uart_id, baudrate=9600, tx=None, rx=None, timeout=0):
        pass

    def read(self, n=1):
        return None

    def write(self, buf):
        return len(buf)


def reset():
    raise RuntimeError('machine.reset() called in test shim')
