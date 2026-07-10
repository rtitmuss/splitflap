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


class Wifi:
    def __init__(self):
        self.is_connected = False
        self.ntp_synced = False
        self.next_ntp_sync = None

        network.hostname("splitflap")
        self.wlan = network.WLAN(network.STA_IF)
        self.wlan.active(True)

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
            if not self.is_connected:
                self.is_connected = True

                self._sync_ntp()

                sta_if = network.WLAN(network.STA_IF)
                print("wifi connected {}".format(sta_if.ifconfig()[0]))

            elif time.ticks_diff(time.ticks_ms(), self.next_ntp_sync) >= 0:
                self._sync_ntp()

        else:
            status = self.wlan.status()
            if status != network.STAT_CONNECTING:
                if self.is_connected:
                    self.is_connected = False
                    print("wifi disconnected")

                self.wlan.connect(WIFI["SSID"], WIFI["PASSWORD"])
