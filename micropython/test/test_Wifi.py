import sys
import time
import unittest


class FakeWlan:
    def __init__(self, interface):
        self.connected = False
        self.connects = 0
        self.settings = {}

    def active(self, active):
        pass

    def config(self, **kwargs):
        self.settings.update(kwargs)

    def isconnected(self):
        return self.connected

    def connect(self, ssid, password):
        self.connects += 1

    def ifconfig(self):
        return ['0.0.0.0']


class FakeNetwork:
    STA_IF = 0
    WLAN = FakeWlan

    @staticmethod
    def hostname(name):
        pass


class FakeNtptime:
    @staticmethod
    def settime():
        pass


class FakeSecret:
    WIFI = {'SSID': 'test', 'PASSWORD': 'test'}


class WifiTest(unittest.TestCase):
    def setUp(self):
        real_secret = sys.modules.get('secret')
        sys.modules['secret'] = FakeSecret
        try:
            import primary.Wifi as wifi_module
        finally:
            if real_secret:
                sys.modules['secret'] = real_secret
            else:
                del sys.modules['secret']
        wifi_module.network = FakeNetwork
        wifi_module.ntptime = FakeNtptime

        self.now = 0
        self.real_ticks_ms = time.ticks_ms
        time.ticks_ms = lambda: self.now
        self.wifi = wifi_module.Wifi()

    def tearDown(self):
        time.ticks_ms = self.real_ticks_ms

    def test_power_saving_disabled(self):
        self.assertEqual(self.wifi.wlan.settings, {'pm': 0xa11140})

    def test_connect_attempt_is_not_interrupted(self):
        self.wifi.connect()
        self.now = 14999
        self.wifi.connect()
        self.assertEqual(self.wifi.wlan.connects, 1)
        self.now = 15000
        self.wifi.connect()
        self.assertEqual(self.wifi.wlan.connects, 2)

    def test_reconnects_at_once_when_connection_lost(self):
        self.wifi.connect()
        self.wifi.wlan.connected = True
        self.wifi.connect()
        self.assertTrue(self.wifi.is_connected)
        self.wifi.wlan.connected = False
        self.wifi.connect()
        self.assertFalse(self.wifi.is_connected)
        self.assertEqual(self.wifi.wlan.connects, 2)


if __name__ == '__main__':
    unittest.main()
