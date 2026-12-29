import unittest

from provider import SpareMemory
from provider.ProviderDadJoke import ProviderDadJoke
from test_SourceHttpd import MockClock, MockDisplay, MockWifi
from primary.SourceHttpd import SourceHttpd


class SpareMemoryTest(unittest.TestCase):
    def tearDown(self):
        SpareMemory.release()

    def test_released_only_for_the_request(self):
        sizes = []

        class Requests:
            @staticmethod
            def get(*args, **kwargs):
                sizes.append(SpareMemory.size())
                raise OSError('no network')

        SpareMemory.hold()
        self.assertEqual(SpareMemory.size(), 32 * 1024)
        source = SourceHttpd(MockWifi(), MockDisplay(), {'DAD_JOKE': ProviderDadJoke(Requests)}, MockClock())
        source.process_post_display(b'format=DAD_JOKE&text=foo')
        self.assertIsNotNone(source.load_message(True, [0, 0, 0]))
        self.assertEqual(sizes, [0, 0, 0])
        self.assertEqual(SpareMemory.size(), 32 * 1024)


if __name__ == '__main__':
    unittest.main()
