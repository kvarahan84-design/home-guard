"""Finding the gateway: a fixed local setting, or the device's own network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"))

from bandwatch import gateway, network  # noqa: E402


class Finding(unittest.TestCase):
    def setUp(self):
        self.saved = network.GATEWAY, network.socket.socket

    def tearDown(self):
        network.GATEWAY, network.socket.socket = self.saved

    def pretend_own_address(self, address):
        class Socket:
            def __init__(self, *args):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def connect(self, target):
                if address is None:
                    raise OSError("no network")

            def getsockname(self):
                return address, 5000

        network.socket.socket = Socket

    def test_taken_from_our_own_network(self):
        network.GATEWAY = None
        self.pretend_own_address("198.51.100.37")
        self.assertEqual(network.gateway(), "198.51.100.1")
        self.assertEqual(network.subnet(), "198.51.100.")

    def test_a_local_setting_wins(self):
        network.GATEWAY = "203.0.113.254"
        self.pretend_own_address(None)
        self.assertEqual(network.gateway(), "203.0.113.254")
        self.assertEqual(network.subnet(), "203.0.113.")

    def test_without_a_network_the_gateway_is_reported_silent(self):
        network.GATEWAY = None
        self.pretend_own_address(None)
        with self.assertRaises(gateway.GatewayError):
            gateway.read_status()

    def test_status_page_address(self):
        network.GATEWAY = "203.0.113.1"
        asked = []

        def opener(url, timeout):
            asked.append(url)
            raise OSError("stop here")

        with self.assertRaises(gateway.GatewayError):
            gateway.read_status(opener=opener)
        self.assertEqual(asked, ["http://203.0.113.1/TMI/v1/gateway?get=all"])


if __name__ == "__main__":
    unittest.main()
