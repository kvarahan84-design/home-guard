"""Camera search and checks, against made-up replies and a pretend camera on this PC."""
import json
import socket
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"))

from bandwatch import api, cameras  # noqa: E402


def reply(group=b"ABCDEFG", number=1234, code=b"VWXYZ", kind=b"\xf1\x41"):
    return kind + b"\x00\x14" + group.ljust(8, b"\0") + number.to_bytes(4, "big") + code.ljust(
        8, b"\0")


def saved(*ids):
    return [{"key": f"k{n}", "name": f"Cam {n}", "cameraId": ident, "host": "old"}
            for n, ident in enumerate(ids, 1)]


class Reading(unittest.TestCase):
    def test_a_reply(self):
        self.assertEqual(cameras.parse(reply()), "ABCDEFG-001234-VWXYZ")

    def test_anything_else_is_ignored(self):
        for data in (b"", b"hello", reply()[:20], reply(kind=b"\xf1\x30"),
                     reply(group=b""), reply(code=b"\xff\xfe"), reply(group=b"AB CD")):
            self.assertIsNone(cameras.parse(data), data)


class Searching(unittest.TestCase):
    def setUp(self):
        self.saved = cameras.SUBNET, cameras.PORT
        self.camera = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.camera.bind(("127.0.0.7", 0))
        self.camera.settimeout(3)
        cameras.SUBNET, cameras.PORT = "127.0.0.", self.camera.getsockname()[1]
        self.heard = []

    def tearDown(self):
        cameras.SUBNET, cameras.PORT = self.saved
        self.camera.close()

    def answer(self, ignore=0):
        """Reply to the search message, after ignoring some as real cameras sometimes do."""
        def serve():
            try:
                while True:
                    data, sender = self.camera.recvfrom(64)
                    self.heard.append(data)
                    if len(self.heard) > ignore:
                        self.camera.sendto(reply(), sender)
            except OSError:
                pass

        threading.Thread(target=serve, daemon=True).start()

    def test_finds_a_camera_with_its_address(self):
        self.answer()
        self.assertEqual(cameras.search(rounds=2, wait=0.3),
                         {"ABCDEFG-001234-VWXYZ": "127.0.0.7"})
        self.assertEqual(self.heard[0], bytes.fromhex("f1300000"))

    def test_asks_again_when_a_message_is_missed(self):
        self.answer(ignore=2)
        self.assertIn("ABCDEFG-001234-VWXYZ", cameras.search(rounds=4, wait=0.3))

    def test_stops_once_the_wanted_camera_answered(self):
        self.answer()
        cameras.search(["ABCDEFG-001234-VWXYZ"], rounds=5, wait=0.3)
        self.assertEqual(len(self.heard), 1)

    def test_nobody_answers(self):
        self.assertEqual(cameras.search(rounds=1, wait=0.2), {})


class Checking(unittest.TestCase):
    def check(self, cams, answers, tries=1, held=(), settle=0):
        """answers: what each successive search returns. held: addresses still in use."""
        asked, naps, self.probed = [], [], []

        def find(wanted):
            asked.append(list(wanted))
            item = answers[min(len(asked), len(answers)) - 1]
            if isinstance(item, Exception):
                raise item
            return item

        def probe(host):
            self.probed.append((host, sum(naps)))
            return host in held

        result = cameras.check(cams, find, tries, 10, sleep=naps.append, probe=probe,
                               clock=lambda: sum(naps), settle=settle)
        return result, asked, naps

    def test_all_answering_and_addresses_updated(self):
        cams = saved("A", "B")
        result, asked, naps = self.check(cams, [{"A": "10", "B": "11"}], tries=3)
        self.assertEqual(result["message"], "All cameras are answering.")
        self.assertEqual(result["online"], ["A", "B"])
        self.assertEqual([c["host"] for c in cams], ["10", "11"])
        self.assertEqual((len(asked), naps), (1, []))

    def test_missing_camera_is_named_and_keeps_its_address(self):
        cams = saved("A", "B")
        result, _, _ = self.check(cams, [{"A": "10"}])
        self.assertEqual(result["message"], "Cameras not on the network: Cam 2.")
        self.assertEqual(cams[1]["host"], "old")

    def test_waits_for_a_camera_that_comes_back_late(self):
        result, asked, naps = self.check(
            saved("A", "B"), [{"A": "10"}, {}, {"B": "11"}], tries=12)
        self.assertEqual(result["missing"], [])
        self.assertEqual(asked, [["A", "B"], ["B"], ["B"]])
        self.assertEqual(naps, [10, 10])

    def test_gives_up_after_the_tries(self):
        result, asked, naps = self.check(saved("A"), [{}], tries=4)
        self.assertEqual((len(asked), len(naps), result["missing"]), (4, 3, ["Cam 1"]))

    def test_camera_not_found_yet_is_reported_without_waiting_for_it(self):
        result, asked, _ = self.check(saved("A", ""), [{"A": "10"}], tries=12)
        self.assertEqual(result["missing"], ["Cam 2 (not found yet)"])
        self.assertEqual(len(asked), 1)

    def test_only_unfound_cameras_needs_no_search(self):
        result, asked, _ = self.check(saved(""), [{}], tries=5)
        self.assertEqual((asked, result["missing"]), ([], ["Cam 1 (not found yet)"]))

    def test_no_network_for_a_while(self):
        result, _, _ = self.check(saved("A"), [OSError("down"), {"A": "10"}], tries=3)
        self.assertEqual(result["missing"], [])


class Sleeping(Checking):
    def cams(self):
        cams = saved("A", "B")
        cams[0]["host"], cams[1]["host"] = "host-1", "host-2"
        return cams

    def test_silent_camera_holding_its_address_is_asleep_not_missing(self):
        result, _, _ = self.check(self.cams(), [{"A": "host-1"}], held=["host-2"])
        self.assertEqual((result["asleep"], result["missing"]), (["B"], []))
        self.assertEqual(result["message"], "All cameras are on the network. Asleep: Cam 2.")

    def test_gone_and_asleep_are_told_apart(self):
        result, _, _ = self.check(self.cams(), [{}], held=["host-1"])
        self.assertEqual((result["asleep"], result["missing"]), (["A"], ["Cam 2"]))
        self.assertEqual(result["message"],
                         "Cameras not on the network: Cam 2. Asleep: Cam 1.")

    def test_the_answer_that_counts_comes_after_the_wait(self):
        self.check(self.cams(), [{}], settle=15)
        times = [when for host, when in self.probed if host == "host-1"]
        self.assertEqual(len(times), 2)
        self.assertGreaterEqual(times[1] - times[0], 15)

    def test_no_extra_wait_when_the_tries_took_long_enough(self):
        _, _, naps = self.check(self.cams(), [{}], tries=3, settle=15)
        self.assertEqual(naps, [10, 10])

    def test_answering_cameras_are_not_probed(self):
        self.check(self.cams(), [{"A": "host-1", "B": "host-2"}])
        self.assertEqual(self.probed, [])

    def test_address_taken_over_by_another_camera_does_not_count(self):
        result, _, _ = self.check(self.cams(), [{"A": "host-2"}], held=["host-2"])
        self.assertEqual((result["asleep"], result["missing"]), ([], ["Cam 2"]))

    def test_camera_without_an_address_cannot_be_asleep(self):
        cams = self.cams()
        cams[1]["host"] = ""
        result, _, _ = self.check(cams, [{"A": "host-1"}], held=[""])
        self.assertEqual(result["missing"], ["Cam 2"])


class Probing(unittest.TestCase):
    def outcome(self, error):
        original = cameras.socket.create_connection

        def connect(address, timeout):
            if error:
                raise error
            return type("Connection", (), {"close": lambda self: None})()

        cameras.socket.create_connection = connect
        try:
            return cameras.probe("host-9")
        finally:
            cameras.socket.create_connection = original

    def test_silent_refusing_or_open_means_in_use(self):
        for error in (TimeoutError(), socket.timeout(), ConnectionRefusedError(), None):
            self.assertTrue(self.outcome(error), error)

    def test_no_route_means_nobody_there(self):
        for error in (OSError(113, "No route to host"), OSError(101, "Network is unreachable")):
            self.assertFalse(self.outcome(error), error)


class ThroughTheApp(unittest.TestCase):
    def test_pretend_sleeping_camera(self):
        cams = saved("SIMCAM-000009-ZZZZZ")
        cams[0]["host"] = "sim-asleep"
        report = json.loads(api.check_cameras(json.dumps({"simulate": True, "cameras": cams})))
        self.assertEqual((report["asleep"], report["missing"]),
                         (["SIMCAM-000009-ZZZZZ"], []))

    def test_pretend_search_and_check(self):
        found = json.loads(api.find_cameras(True))
        self.assertEqual(len(found["cameras"]), 2)
        settings = {"simulate": True,
                    "cameras": saved(found["cameras"][0]["id"], "SIMCAM-000009-ZZZZZ")}
        report = json.loads(api.check_cameras(json.dumps(settings)))
        self.assertEqual(report["missing"], ["Cam 2"])
        self.assertEqual(report["cameras"][0]["host"], "sim-cam-1")

    def test_no_cameras(self):
        report = json.loads(api.check_cameras(json.dumps({"simulate": True})))
        self.assertEqual((report["missing"], report["cameras"]), ([], []))


if __name__ == "__main__":
    unittest.main()
