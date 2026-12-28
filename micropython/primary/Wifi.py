import time

# ignore import errors with unit tests on laptop
try:
    import network
    import ntptime
except ImportError:
    pass

from secret import WIFI

# the pico rtc drifts, resync ntp daily; retry more often until first sync
_NTP_RESYNC_MS = 24 * 60 * 60 * 1000
_NTP_RETRY_MS = 10 * 60 * 1000
_NTP_INITIAL_RETRY_MS = 60 * 1000

# time to join and get an ip address before trying again
_CONNECT_RETRY_MS = 15 * 1000

# turn off power saving, which can make the pico w miss incoming connections;
# 0xa11140 is the value from the micropython docs (network.WLAN.PM_NONE is
# not available in older versions)
_PM_DISABLED = 0xa11140


class Wifi:
    def __init__(self):
        self.is_connected = False
        self.ntp_synced = False
        self.next_ntp_sync = None
        self.next_connect = None

        network.hostname("splitflap")
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)
        self.wlan.config(pm=_PM_DISABLED)

    def _sync_ntp(self):
        try:
            ntptime.settime()
            self.ntp_synced = True
            self.next_ntp_sync = time.ticks_add(time.ticks_ms(), _NTP_RESYNC_MS)
            print("ntp time set")
        except Exception as e:
            retry_ms = _NTP_RETRY_MS if self.ntp_synced else _NTP_INITIAL_RETRY_MS
            self.next_ntp_sync = time.ticks_add(time.ticks_ms(), retry_ms)
            print("ntp set time failed:", e)

    def connect(self):
        if self.wlan.isconnected():
            self.next_connect = None
            if not self.is_connected:
                self.is_connected = True

                self._sync_ntp()

                sta_if = network.WLAN(network.STA_IF)
                print("wifi connected {}".format(sta_if.ifconfig()[0]))

            elif time.ticks_diff(time.ticks_ms(), self.next_ntp_sync) >= 0:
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
