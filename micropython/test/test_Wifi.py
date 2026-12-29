import struct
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


class FakeSocket:
    AF_INET = SOCK_DGRAM = 0
    reply = None

    @staticmethod
    def getaddrinfo(host, port):
        return [(0, 0, 0, '', (host, port))]

    @staticmethod
    def socket(family, kind):
        return FakeSocket()

    def settimeout(self, timeout):
        pass

    def sendto(self, query, address):
        pass

    def recv(self, length):
        return self.reply

    def close(self):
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
        self.syncs = 0
        self.real_set_time = wifi_module._set_time
        wifi_module._set_time = self.count_sync
        self.wifi_module = wifi_module

        self.now = 0
        self.real_ticks_ms = time.ticks_ms
        time.ticks_ms = lambda: self.now
        self.wifi = wifi_module.Wifi()

    def tearDown(self):
        time.ticks_ms = self.real_ticks_ms
        self.wifi_module._set_time = self.real_set_time

    def count_sync(self, host):
        self.syncs += 1

    def test_ntp_time_keeps_the_fraction(self):
        real_socket = self.wifi_module.socket
        self.wifi_module.socket = FakeSocket
        try:
            for seconds in (2208988800 + 1798761599, 2208988800 + 3000000000):
                FakeSocket.reply = bytes(40) + struct.pack('!II', seconds % (1 << 32), 1 << 31)
                self.assertEqual(self.wifi_module._ntp_time_ms('ntp.test'), (seconds - 2208988800) * 1000 + 500)
        finally:
            self.wifi_module.socket = real_socket

    def test_time_sync_every_hour(self):
        self.wifi.wlan.connected = True
        self.wifi.connect()
        self.wifi.connect()
        self.assertEqual(self.syncs, 1)
        self.now = 60 * 60 * 1000
        self.wifi.connect(False)
        self.assertEqual(self.syncs, 1)
        self.wifi.connect()
        self.assertEqual(self.syncs, 2)

    def test_first_time_sync_is_not_put_off(self):
        self.wifi.wlan.connected = True
        self.wifi.connect(False)
        self.assertEqual(self.syncs, 1)
        # but it is when connecting again
        self.wifi.wlan.connected = False
        self.wifi.connect(False)
        self.wifi.wlan.connected = True
        self.wifi.connect(False)
        self.assertEqual(self.syncs, 1)
        self.wifi.connect()
        self.assertEqual(self.syncs, 2)

    def test_first_time_sync_is_tried_again_soon(self):
        hosts = []

        def fail(host):
            self.syncs += 1
            hosts.append(host)
            raise OSError('timeout')

        self.wifi_module._set_time = fail
        self.wifi.wlan.connected = True
        times = []
        for self.now in range(0, 200_000, 1000):
            before = self.syncs
            self.wifi.connect()
            if self.syncs > before:
                times.append(self.now // 1000)
        self.assertEqual(times, [0, 5, 15, 35, 75, 135, 195])
        self.assertFalse(self.wifi.ntp_synced)
        # a different server each time
        self.assertEqual(len(set(hosts[:3])), 3)
        self.assertEqual(hosts[3], hosts[0])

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
