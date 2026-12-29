import gc

# An https request needs large blocks of memory. After running for a while the
# free memory is in small pieces, so keep a large block aside and let go of it
# only during a request.
_SPARE_BYTES = 32 * 1024

_block = None


def hold():
    global _block
    if _block is None:
        gc.collect()
        try:
            _block = bytearray(_SPARE_BYTES)
        except MemoryError:
            print('[MEMORY] no spare block, free: {}'.format(gc.mem_free()))


def release():
    # call before a request
    global _block
    _block = None
    gc.collect()


def size() -> int:
    return len(_block) if _block else 0
