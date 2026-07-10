# CPython shim for the micropython module, used when running unit tests on a laptop.

def const(x):
    return x


def native(f):
    return f


def viper(f):
    return f
