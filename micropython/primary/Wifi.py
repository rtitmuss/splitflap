import socket
import struct
import time

# ignore import errors with unit tests on laptop
try:
    import network
    from machine import RTC
except ImportError:
    pass

from secret import WIFI

# the pico clock drifts, so resync ntp every hour; retry more often until
# first sync
_NTP_RESYNC_MS = 60 * 60 * 1000
_NTP_RETRY_MS = 10 * 60 * 1000
_NTP_INITIAL_RETRY_MS = 5 * 1000  # doubles each time, up to a minute
_NTP_MAX_INITIAL_RETRY_MS = 60 * 1000

# time to join and get an ip address before trying again
_CONNECT_RETRY_MS = 15 * 1000

# turn off power saving, which can make the pico w miss incoming connections;
# 0xa11140 is the value from the micropython docs (network.WLAN.PM_NONE is
# not available in older versions)
_PM_DISABLED = 0xa11140


# seconds from 1900 (ntp) to 1970
_NTP_EPOCH = 2208988800
_NTP_TIMEOUT_S = 1

# the next one is used after a failure, as a single server can stop answering
_NTP_HOSTS = ('pool.ntp.org', 'time.cloudflare.com', '1.pool.ntp.org')


def _ntp_time_ms(host: str) -> int:
    query = bytearray(48)
    query[0] = 0x1b
    address = socket.getaddrinfo(host, 123)[0][-1]
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(_NTP_TIMEOUT_S)
        start = time.ticks_ms()
        s.sendto(query, address)
        reply = s.recv(48)
        round_trip_ms = time.ticks_diff(time.ticks_ms(), start)
    finally:
        s.close()

    seconds, fraction = struct.unpack('!II', reply[40:48])
    if seconds < _NTP_EPOCH:
        seconds += 1 << 32  # ntp time starts again in 2036
    return (seconds - _NTP_EPOCH) * 1000 + (fraction >> 16) * 1000 // 65536 + round_trip_ms // 2


def _set_rtc(seconds: int):
    t = time.gmtime(seconds)
    RTC().datetime((t[0], t[1], t[2], t[6] + 1, t[3], t[4], t[5], 0))


def _set_time(host: str):
    # ntptime.settime() ignores the fraction, which leaves the clock up to 1s
    # behind. set the clock as the next second starts instead
    now_ms = _ntp_time_ms(host)
    time.sleep_ms(1000 - now_ms % 1000)
    now_s = now_ms // 1000 + 1
    _set_rtc(now_s)
    if time.time() > now_s:
        # the pico w adds a second straight away when the clock is set
        _set_rtc(now_s - 1)


class Wifi:
    def __init__(self):
        self.is_connected = False
        self.ntp_synced = False
        self.next_ntp_sync = None
        self.ntp_host = 0
        self.initial_retry_ms = _NTP_INITIAL_RETRY_MS
        self.next_connect = None

        network.hostname("splitflap")
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)
        self.wlan.config(pm=_PM_DISABLED)

    def _sync_ntp(self):
        host = _NTP_HOSTS[self.ntp_host]
        try:
            _set_time(host)
            self.ntp_synced = True
            self.next_ntp_sync = time.ticks_add(time.ticks_ms(), _NTP_RESYNC_MS)
            print("ntp time set:", host)
        except Exception as e:
            retry_ms = _NTP_RETRY_MS
            if not self.ntp_synced:
                retry_ms = self.initial_retry_ms
                self.initial_retry_ms = min(2 * retry_ms, _NTP_MAX_INITIAL_RETRY_MS)
            self.next_ntp_sync = time.ticks_add(time.ticks_ms(), retry_ms)
            self.ntp_host = (self.ntp_host + 1) % len(_NTP_HOSTS)
            print("ntp set time failed:", host, e)

    def connect(self, can_sync: bool = True):
        # setting the time can take a few seconds, can_sync puts it off
        if self.wlan.isconnected():
            self.next_connect = None
            if not self.is_connected:
                self.is_connected = True
                self.next_ntp_sync = None

                sta_if = network.WLAN(network.STA_IF)
                print("wifi connected {}".format(sta_if.ifconfig()[0]))

            is_due = self.next_ntp_sync is None or time.ticks_diff(time.ticks_ms(), self.next_ntp_sync) >= 0
            if is_due and (can_sync or not self.ntp_synced):
                self._sync_ntp()

        else:
            if self.is_connected:
                self.is_connected = False
                print("wifi disconnected")

            # connecting again too soon would interrupt the attempt in progress
            now = time.ticks_ms()
            if self.next_connect is None or time.ticks_diff(now, self.next_connect) >= 0:
                self.next_connect = time.ticks_add(now, _CONNECT_RETRY_MS)
                self.wlan.connect(WIFI["SSID"], WIFI["PASSWORD"])
