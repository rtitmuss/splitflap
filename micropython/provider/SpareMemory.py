import gc

# An https request needs large blocks of memory. After running for a while the
# free memory is in small pieces, so keep a large block aside and let go of it
# only during a request.
# use a smaller block if there is no room for the largest. https needs 17 KB
# in one piece
_SPARE_BYTES = (32 * 1024, 24 * 1024, 20 * 1024)

_block = None


def hold():
    global _block
    if _block is None:
        gc.collect()
        for size_bytes in _SPARE_BYTES:
            try:
                _block = bytearray(size_bytes)
                return
            except MemoryError:
                print('[MEMORY] no spare {} bytes, free: {}'.format(size_bytes, gc.mem_free()))


def release():
    # call before a request
    global _block
    _block = None
    gc.collect()


def size() -> int:
    return len(_block) if _block else 0
