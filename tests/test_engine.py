"""Decision logic, tested with fake plugs, a fake gateway and a fake clock."""
import asyncio
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"))

from bandwatch import api, engine, gateway, sim  # noqa: E402


def device(key, delay=60, **extra):
    return {"key": key, "name": key.title(), "delay": delay, "enabled": True,
            "plugId": "id-" + key, "plugName": key.title(), "model": "EP10", "host": "h",
            **extra}


def settings(*devices, retries=1, recheck=5):
    chosen = list(devices) or [device("alpha", 200), device("bravo", 60),
                               device("charlie", 120)]
    return {"devices": chosen, "retries": retries, "recheck_minutes": recheck}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


class Backend:
    def __init__(self, clock, unreachable=(), fire=None, after=None, send_seconds=0):
        self.clock, self.unreachable = clock, set(unreachable)
        self.fire_results, self.after = fire or {}, after or {}
        self.send_seconds, self.log, self.closed = send_seconds, [], 0

    async def connect(self, d):
        if d["key"] in self.unreachable:
            raise RuntimeError("no route")
        return d

    async def prepare(self, d):
        self.log.append(("prepare", d["key"]))

    async def arm(self, d, delay):
        self.log.append(("arm", d["key"]))
        return delay

    async def fire(self, d, delay):
        self.log.append(("fire", d["key"], delay, self.clock()))
        self.clock.now += self.send_seconds
        result = self.fire_results.get(d["key"], "confirmed")
        if isinstance(result, Exception):
            raise result
        return result

    async def ensure_on(self, d):
        self.log.append(("verify", d["key"], self.clock()))
        return self.after.get(d["key"], "on")

    async def close(self):
        self.closed += 1

    def fired(self):
        return [e[1] for e in self.log if e[0] == "fire"]


def bands(*sequence):
    """A reader returning each item in turn, repeating the last. None = no answer."""
    remaining = list(sequence)

    def read():
        item = remaining.pop(0) if len(remaining) > 1 else remaining[0]
        if item is None:
            raise gateway.GatewayError("silent")
        return {"bands": [item], "good": item == "n41", "rsrp": -80, "sinr": 20}

    return read


def go(cfg, reader, **backend_args):
    clock, events = Clock(), []
    backend = Backend(clock, **backend_args)
    result = asyncio.run(engine.run(cfg, backend, reader, events.append,
                                    sleep=clock.sleep, clock=clock))
    return result, backend, events, clock


class Decisions(unittest.TestCase):
    def test_good_band_touches_no_plug(self):
        result, backend, _, _ = go(settings(), bands("n41"))
        self.assertEqual(result["outcome"], "no_reboot_needed")
        self.assertEqual(backend.log, [])

    def test_silent_gateway_only_notifies(self):
        result, backend, _, clock = go(settings(), bands(None))
        self.assertEqual(result["outcome"], "gateway_unreachable")
        self.assertEqual(backend.log, [])
        self.assertEqual(clock.now - 1000, 20)  # three tries, ten seconds apart

    def test_gateway_that_answers_on_second_try(self):
        result, backend, _, _ = go(settings(), bands(None, "n41"))
        self.assertEqual(result["outcome"], "no_reboot_needed")

    def test_reboot_that_works(self):
        result, backend, _, _ = go(settings(), bands("n25", "n41"))
        self.assertEqual((result["outcome"], result["attempts"]), ("fixed", 1))
        self.assertEqual(backend.fired(), ["alpha", "bravo", "charlie"])

    def test_all_prepared_before_any_fire(self):
        _, backend, _, _ = go(settings(), bands("n25", "n41"))
        kinds = [e[0] for e in backend.log]
        self.assertLess(max(i for i, k in enumerate(kinds) if k == "prepare"),
                        kinds.index("fire"))

    def test_waits_for_longest_delay_plus_recheck(self):
        _, backend, _, _ = go(settings(recheck=5), bands("n25", "n41"))
        first_fire = next(e for e in backend.log if e[0] == "fire")[3]
        first_verify = next(e for e in backend.log if e[0] == "verify")[2]
        self.assertGreaterEqual(first_verify - first_fire, 200 + 300)
        self.assertLess(first_verify - first_fire, 200 + 300 + 6)

    def test_slow_sends_extend_the_wait(self):
        cfg = settings(device("a", 60), device("b", 60), recheck=1)
        _, backend, _, _ = go(cfg, bands("n25", "n41"), send_seconds=30)
        first_fire = next(e for e in backend.log if e[0] == "fire")[3]
        first_verify = next(e for e in backend.log if e[0] == "verify")[2]
        self.assertGreaterEqual(first_verify - first_fire, 30 + 60 + 60)

    def test_one_retry_then_success(self):
        result, backend, _, _ = go(settings(retries=1), bands("n25", "n25", "n41"))
        self.assertEqual((result["outcome"], result["attempts"]), ("fixed", 2))
        self.assertEqual(len(backend.fired()), 6)

    def test_retries_are_limited(self):
        for retries in (0, 1, 3):
            result, backend, _, _ = go(settings(retries=retries), bands("n25"))
            self.assertEqual(result["outcome"], "still_wrong_band")
            self.assertEqual(result["attempts"], retries + 1)
            self.assertEqual(len(backend.fired()), 3 * (retries + 1))

    def test_unreachable_plug_turns_nothing_off(self):
        for key in ("alpha", "bravo", "charlie"):
            result, backend, _, _ = go(settings(), bands("n25"), unreachable=[key])
            self.assertEqual(result["outcome"], "plugs_not_ready", key)
            self.assertEqual(backend.fired(), [])

    def test_all_commands_built_before_any_is_sent(self):
        _, backend, _, _ = go(settings(), bands("n25", "n41"))
        kinds = [e[0] for e in backend.log]
        self.assertEqual(kinds.count("arm"), 3)
        self.assertLess(max(i for i, k in enumerate(kinds) if k == "arm"),
                        kinds.index("fire"))

    def test_plug_failing_the_last_read_turns_nothing_off(self):
        class Dropped(Backend):
            async def arm(self, d, delay):
                if d["key"] == "charlie":
                    raise TimeoutError()
                return delay

        clock, events = Clock(), []
        backend = Dropped(clock)
        result = asyncio.run(engine.run(settings(), backend, bands("n25"), events.append,
                                        sleep=clock.sleep, clock=clock))
        self.assertEqual(result["outcome"], "plugs_not_ready")
        self.assertIn("Charlie", result["message"])
        self.assertEqual(backend.fired(), [])

    def test_failed_plug_does_not_hold_back_the_others(self):
        result, backend, events, _ = go(settings(retries=3), bands("n25"),
                                        fire={"bravo": "failed"})
        self.assertEqual(result["outcome"], "reboot_failed")
        self.assertEqual(backend.fired(), ["alpha", "bravo", "charlie"])  # no retry
        self.assertIn("Bravo did not accept", result["message"])
        self.assertIn("other plugs were sent", result["message"])
        checked = [e[1] for e in backend.log if e[0] == "verify"]
        self.assertEqual(sorted(checked), ["alpha", "bravo", "charlie"])
        last = [e["status"] for e in events if e.get("key") == "bravo"][-1]
        self.assertEqual(last, "failed")  # the screen keeps saying it was refused

    def test_exception_while_firing_counts_as_failed(self):
        result, backend, _, _ = go(settings(), bands("n25"),
                                   fire={"alpha": RuntimeError("boom")})
        self.assertEqual(result["outcome"], "reboot_failed")
        self.assertEqual(len(backend.fired()), 3)

    def test_every_plug_refusing_ends_at_once(self):
        result, backend, _, clock = go(
            settings(), bands("n25"),
            fire={key: "failed" for key in ("alpha", "bravo", "charlie")})
        self.assertEqual(result["outcome"], "reboot_failed")
        self.assertNotIn("other plugs", result["message"])
        self.assertEqual(clock.now, 1000)
        # Each is still looked at straight away, so that none is left off.
        self.assertEqual(len([e for e in backend.log if e[0] == "verify"]), 3)

    def test_refused_plug_left_off_is_switched_on_at_once(self):
        result, _, _, clock = go(settings(device("a")), bands("n25"),
                                 fire={"a": RuntimeError("lost")}, after={"a": "turned_on"})
        self.assertIn("A was off and was switched on", result["message"])
        self.assertEqual(clock.now, 1000)

    def test_refused_plug_that_cannot_be_checked_is_named(self):
        result, _, _, _ = go(settings(device("a")), bands("n25"),
                             fire={"a": "failed"}, after={"a": "unreachable"})
        self.assertIn("Check A: it could not be reached", result["message"])

    def test_unconfirmed_plug_does_not_stop_the_run(self):
        result, backend, _, _ = go(settings(), bands("n25", "n41"),
                                   fire={"alpha": "unconfirmed"})
        self.assertEqual(result["outcome"], "fixed")
        self.assertEqual(len(backend.fired()), 3)

    def test_plug_left_off_is_reported(self):
        result, _, _, _ = go(settings(), bands("n25", "n41"),
                             after={"charlie": "turned_on", "alpha": "unreachable"})
        self.assertIn("Charlie was still off", result["message"])
        self.assertIn("Alpha could not be reached", result["message"])

    def test_plug_that_never_switched_off_is_reported(self):
        result, _, _, _ = go(settings(), bands("n25", "n41"), after={"bravo": "not_rebooted"})
        self.assertIn("Bravo never switched off", result["message"])

    def test_retries_are_capped(self):
        result, backend, _, _ = go(settings(retries=99), bands("n25"))
        self.assertEqual(result["attempts"], 6)

    def test_recheck_wait_is_capped(self):
        _, backend, _, _ = go(settings(recheck=99), bands("n25", "n41"))
        first_fire = next(e for e in backend.log if e[0] == "fire")[3]
        first_verify = next(e for e in backend.log if e[0] == "verify")[2]
        self.assertLess(first_verify - first_fire, 200 + 30 * 60 + 6)

    def test_silent_timeout_still_explains(self):
        class Slow(Backend):
            async def connect(self, d):
                raise TimeoutError()

        clock, events = Clock(), []
        result = asyncio.run(engine.run(settings(), Slow(clock), bands("n25"), events.append,
                                        sleep=clock.sleep, clock=clock))
        self.assertIn("(no answer)", result["message"])

    def test_gateway_silent_after_reboot_does_not_retry(self):
        result, backend, _, _ = go(settings(retries=3), bands("n25", None))
        self.assertEqual(result["outcome"], "gateway_unreachable_after")
        self.assertEqual(len(backend.fired()), 3)

    def test_single_device(self):
        result, backend, _, _ = go(settings(device("lamp", 30)), bands("n25", "n41"))
        self.assertEqual(result["outcome"], "fixed")
        self.assertEqual(backend.fired(), ["lamp"])

    def test_disabled_device_is_left_alone(self):
        cfg = settings(device("a"), device("b", enabled=False, plugId=""))
        result, backend, _, _ = go(cfg, bands("n25", "n41"))
        self.assertEqual(backend.fired(), ["a"])

    def test_connections_always_closed(self):
        for args in ({}, {"unreachable": ["charlie"]}, {"fire": {"bravo": "failed"}}):
            _, backend, _, _ = go(settings(), bands("n25", "n41"), **args)
            self.assertGreaterEqual(backend.closed, 1)

    def test_done_is_the_last_event(self):
        for reader in (bands("n41"), bands(None), bands("n25", "n41"), bands("n25")):
            _, _, events, _ = go(settings(), reader)
            self.assertEqual(events[-1]["stage"], "done")
            self.assertEqual([e["stage"] for e in events].count("done"), 1)


class LosingWifiMidway(unittest.TestCase):
    """This device is on Wi-Fi that one of the plugs powers. Every command must still go."""

    def run_with_carrier(self, carrier):
        class Network(Backend):
            def __init__(self, clock):
                super().__init__(clock)
                self.up, self.delivered = True, []

            async def fire(self, d, delay):
                if not self.up:
                    return "unconfirmed"  # the command never left this device
                self.delivered.append(d["key"])
                await asyncio.sleep(0.02)  # the plug is acting on it
                if d["key"] == carrier:
                    self.up = False  # our Wi-Fi goes away
                await asyncio.sleep(0.02)  # replies from the others are due
                return "confirmed" if self.up else "unconfirmed"

        clock, events = Clock(), []
        backend = Network(clock)
        result = asyncio.run(engine.run(settings(), backend, bands("n25", "n41"),
                                        events.append, sleep=clock.sleep, clock=clock))
        return result, backend

    def test_whichever_plug_carries_our_wifi(self):
        for carrier in ("alpha", "bravo", "charlie"):
            result, backend = self.run_with_carrier(carrier)
            self.assertEqual(sorted(backend.delivered),
                             ["alpha", "bravo", "charlie"], carrier)
            self.assertEqual(result["outcome"], "fixed", carrier)

    def test_countdown_allows_for_a_slow_reply(self):
        _, _, events, _ = go(settings(device("a", 60)), bands("n25", "n41"), send_seconds=15)
        sent = next(e for e in events if e.get("status") == "confirmed")
        self.assertEqual(sent["delay"], 45)


class PlugButtons(unittest.TestCase):
    """The Reboot button beside a plug, and Reboot all."""

    ALL = ["alpha", "bravo", "charlie"]

    def reboot(self, key="bravo", cfg=None, backend_class=Backend, **backend_args):
        keys = [key] if isinstance(key, str) else key
        clock, events = Clock(), []
        backend = backend_class(clock, **backend_args)
        result = asyncio.run(engine.reboot_plugs(
            cfg or settings(), keys, backend, events.append, sleep=clock.sleep, clock=clock))
        return result, backend, events, clock

    def test_reboot_all_prepares_every_plug_before_sending_any(self):
        result, backend, _, _ = self.reboot(self.ALL)
        self.assertEqual(result["message"], "3 plugs were rebooted and are back on.")
        kinds = [e[0] for e in backend.log]
        for kind in ("prepare", "arm"):
            self.assertEqual(kinds.count(kind), 3)
            self.assertLess(max(i for i, k in enumerate(kinds) if k == kind),
                            kinds.index("fire"))
        self.assertEqual(backend.fired(), self.ALL)

    def test_reboot_all_waits_for_the_longest_delay(self):
        _, backend, _, _ = self.reboot(self.ALL)
        fired = next(e for e in backend.log if e[0] == "fire")[3]
        checked = next(e for e in backend.log if e[0] == "verify")[2]
        self.assertGreaterEqual(checked - fired, 200 + 30)
        self.assertLess(checked - fired, 200 + 30 + 6)

    def test_reboot_all_with_one_plug_not_ready_switches_nothing(self):
        result, backend, _, _ = self.reboot(self.ALL, unreachable=["charlie"])
        self.assertEqual(result["outcome"], "plugs_not_ready")
        self.assertIn("Charlie", result["message"])
        self.assertEqual(backend.fired(), [])

    def test_reboot_all_sends_every_command_even_if_our_wifi_goes(self):
        for carrier in self.ALL:
            class Network(Backend):
                async def fire(self, d, delay):
                    if getattr(self, "down", False):
                        return "unconfirmed"
                    self.log.append(("delivered", d["key"]))
                    await asyncio.sleep(0.02)
                    if d["key"] == carrier:
                        self.down = True
                    return "unconfirmed"

            _, backend, _, _ = self.reboot(self.ALL, backend_class=Network)
            delivered = [e[1] for e in backend.log if e[0] == "delivered"]
            self.assertEqual(sorted(delivered), sorted(self.ALL), carrier)

    def test_reboot_all_reports_each_problem(self):
        result, backend, events, _ = self.reboot(
            self.ALL, fire={"bravo": "failed"}, after={"charlie": "turned_on"})
        self.assertEqual(result["outcome"], "reboot_failed")
        self.assertIn("Bravo did not accept", result["message"])
        self.assertIn("Charlie was still off", result["message"])
        self.assertEqual(len(backend.fired()), 3)
        last = [e["status"] for e in events if e.get("key") == "bravo"][-1]
        self.assertEqual(last, "failed")

    def test_reboot_all_leaves_unlisted_devices_alone(self):
        _, backend, _, _ = self.reboot(["alpha", "charlie"])
        self.assertEqual({e[1] for e in backend.log}, {"alpha", "charlie"})

    def test_only_the_chosen_plug_is_touched(self):
        result, backend, events, _ = self.reboot()
        self.assertEqual(result["outcome"], "plug_rebooted")
        self.assertEqual(result["message"], "Bravo was rebooted and is back on.")
        self.assertEqual({e[1] for e in backend.log}, {"bravo"})
        self.assertEqual(backend.fired(), ["bravo"])
        self.assertEqual(events[-1]["stage"], "done")
        self.assertNotIn("band", [e["stage"] for e in events])

    def test_first_check_is_soon_after_the_plug_turns_on(self):
        _, backend, _, _ = self.reboot()
        fired = next(e for e in backend.log if e[0] == "fire")[3]
        checked = next(e for e in backend.log if e[0] == "verify")[2]
        self.assertGreaterEqual(checked - fired, 60 + 30)
        self.assertLess(checked - fired, 60 + 30 + 6)

    def test_excluded_device_can_still_be_rebooted(self):
        cfg = settings(device("a", enabled=False), device("b"))
        result, backend, _, _ = self.reboot("a", cfg)
        self.assertEqual(result["outcome"], "plug_rebooted")
        self.assertEqual(backend.fired(), ["a"])

    def test_not_ready_switches_nothing(self):
        result, backend, _, _ = self.reboot(unreachable=["bravo"])
        self.assertEqual(result["outcome"], "plugs_not_ready")
        self.assertEqual(backend.fired(), [])

    def test_refused_command(self):
        for answer in ("failed", RuntimeError("boom")):
            result, backend, _, clock = self.reboot(fire={"bravo": answer})
            self.assertEqual(result["outcome"], "reboot_failed")
            self.assertEqual(clock.now, 1000)
            self.assertGreaterEqual(backend.closed, 1)

    def test_trouble_afterwards_is_reported(self):
        for state, words in (("turned_on", "still off"), ("not_rebooted", "never switched off"),
                             ("unreachable", "could not be reached")):
            result, _, _, _ = self.reboot(after={"bravo": state})
            self.assertEqual(result["outcome"], "plug_trouble", state)
            self.assertIn(words, result["message"])

    def test_waits_for_what_it_powers_to_start_again(self):
        class SlowToReturn(Backend):
            async def ensure_on(self, d):
                self.log.append(("verify", d["key"], self.clock()))
                tries = sum(e[0] == "verify" for e in self.log)
                return "on" if tries > 3 else "unreachable"

        result, backend, _, _ = self.reboot(backend_class=SlowToReturn)
        self.assertEqual(result["outcome"], "plug_rebooted")
        self.assertEqual(sum(e[0] == "verify" for e in backend.log), 4)

    def test_unknown_or_unassigned_device(self):
        for key, cfg in (("nobody", None), ("a", settings(device("a", plugId="")))):
            result, backend, _, _ = self.reboot(key, cfg)
            self.assertEqual(result["outcome"], "setup_needed")
            self.assertEqual(backend.log, [])


class Setup(unittest.TestCase):
    def problem(self, *devices):
        result, backend, _, _ = go({"devices": list(devices)}, bands("n25"))
        self.assertEqual(result["outcome"], "setup_needed")
        self.assertEqual(backend.log, [])
        return result["message"]

    def test_no_devices(self):
        self.assertIn("at least one", self.problem())

    def test_all_disabled(self):
        self.assertIn("at least one", self.problem(device("a", enabled=False)))

    def test_missing_plug(self):
        self.assertIn("Choose a plug for: A", self.problem(device("a", plugId="")))

    def test_same_plug_twice(self):
        self.assertIn("own plug", self.problem(device("a"), device("b", plugId="id-a")))

    def test_delay_limits(self):
        self.assertIn("30 to 900", self.problem(device("a", 29)))
        self.assertIn("30 to 900", self.problem(device("a", 901)))
        self.assertIsNone(engine.validate(settings(device("a", 30), device("b", 900))))


class Gateway(unittest.TestCase):
    def read(self, body):
        return gateway.read_status(opener=lambda url, timeout: io.BytesIO(body))

    def test_real_reply_shape(self):
        # The layout of the gateway's reply, with made-up values.
        body = json.dumps({
            "device": {"model": "TEST-MODEL", "softwareVersion": "0.0.1"},
            "signal": {
                "5g": {"antennaUsed": "Internal_omni", "bands": ["n41"], "bars": 3.0,
                       "cid": 7, "gNBID": 1000, "rsrp": -90, "rsrq": -11,
                       "rssi": -75, "sinr": 15},
                "generic": {"apn": "EXAMPLE", "registration": "registered"}},
            "time": {"upTime": 1000}})
        self.assertEqual(self.read(body.encode()), {
            "bands": ["n41"], "good": True, "bars": 3.0, "rsrp": -90, "rsrq": -11,
            "rssi": -75, "sinr": 15, "antenna": "Internal_omni", "cell": 7,
            "tower": 1000, "lte_bands": [], "registration": "registered",
            "uptime": 1000, "model": "TEST-MODEL", "firmware": "0.0.1"})

    def test_missing_measurements_are_none(self):
        status = gateway.parse_status({"signal": {"5g": {"bands": ["n41"]}}})
        self.assertTrue(status["good"])
        for key in ("bars", "rsrp", "rsrq", "rssi", "sinr", "uptime", "firmware"):
            self.assertIsNone(status[key], key)

    def test_n25_and_carrier_aggregation(self):
        self.assertFalse(gateway.parse_status({"signal": {"5g": {"bands": ["n25"]}}})["good"])
        self.assertTrue(gateway.parse_status(
            {"signal": {"5g": {"bands": ["n25", "N41"]}}})["good"])

    def test_no_5g_counts_as_wrong_band(self):
        self.assertFalse(gateway.parse_status({"signal": {"4g": {}}})["good"])

    def test_bad_replies(self):
        for body in (b"<html>", b"{}", b"[]", b""):
            with self.assertRaises(gateway.GatewayError):
                self.read(body)

    def test_network_error(self):
        def refuse(url, timeout):
            raise OSError("unreachable")

        with self.assertRaises(gateway.GatewayError):
            gateway.read_status(opener=refuse)

    def test_modes(self):
        fix = gateway.band_reader("fix")
        self.assertEqual([fix()["good"] for _ in range(3)], [False, True, True])
        stuck = gateway.band_reader("stuck")
        self.assertEqual([stuck()["good"] for _ in range(3)], [False] * 3)
        with self.assertRaises(gateway.GatewayError):
            gateway.band_reader("silent")()
        with self.assertRaises(ValueError):
            gateway.band_reader("nonsense")


class Simulation(unittest.TestCase):
    """The whole path the app calls, with simulated plugs and a test band."""

    def run_api(self, plug_name, band="fix"):
        events = []

        class Listener:
            def onEvent(self, text):
                events.append(json.loads(text))

        cfg = {"simulate": True, "test_band": band, "retries": 0, "recheck_minutes": 1,
               "devices": [device("a", 30, plugId="sim-1", plugName=plug_name)]}
        original = engine.asyncio.sleep
        clock = Clock()
        run = engine.run

        async def fast(*args, **kwargs):
            return await run(*args, **kwargs, sleep=clock.sleep, clock=clock)

        engine.run = fast
        try:
            result = json.loads(api.run(json.dumps(cfg), "", "", Listener()))
        finally:
            engine.run, engine.asyncio.sleep = run, original
        return result["outcome"], events

    def test_outcomes(self):
        self.assertEqual(self.run_api("Sim plug A")[0], "fixed")
        self.assertEqual(self.run_api("Sim plug A", "stuck")[0], "still_wrong_band")
        self.assertEqual(self.run_api("Sim plug A", "silent")[0], "gateway_unreachable")
        self.assertEqual(self.run_api("Sim broken plug")[0], "reboot_failed")
        self.assertEqual(self.run_api("Sim missing plug")[0], "plugs_not_ready")

    def test_one_plug_through_the_app_entry_point(self):
        original, clock = engine.reboot_plugs, Clock()

        async def fast(*args):
            return await original(*args, sleep=clock.sleep, clock=clock)

        engine.reboot_plugs = fast
        try:
            cfg = {"simulate": True, "only": ["a"], "test_band": "silent",
                   "devices": [device("a", 30, plugId="sim-1", plugName="Sim plug A")]}
            listener = type("Listener", (), {"onEvent": lambda self, text: None})()
            result = json.loads(api.run(json.dumps(cfg), "", "", listener))
        finally:
            engine.reboot_plugs = original
        self.assertEqual(result["outcome"], "plug_rebooted")

    def test_find_simulated(self):
        reply = json.loads(api.find_plugs("", "", True))
        self.assertEqual(len(reply["plugs"]), len(sim.PLUGS))


if __name__ == "__main__":
    unittest.main()
