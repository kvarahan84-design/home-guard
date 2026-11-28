"""Plug control against fake devices that behave as the real plugs did in testing.

Run with the installed python-kasa:  set PYTHONPATH=k
"""
import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "src" / "main" / "python"))

from bandwatch import engine, plugs  # noqa: E402

plugs.log = lambda *args: None


class Fake:
    """Common state. "dead_after_send" models a plug whose own Wi-Fi it powers."""

    def __init__(self, dead_after_send=False, timer_rejected=False, off_ignored=False):
        self.is_on, self.rules, self.protocol = True, [], self
        self.dead_after_send, self.timer_rejected = dead_after_send, timer_rejected
        self.off_ignored, self.dead, self.requests = off_ignored, False, []
        self.retries = []  # how often the library may repeat each request

    async def update(self):
        if self.dead:
            raise OSError("unreachable")

    async def turn_on(self):
        self.is_on = True


class Ep10(Fake):
    model = "EP10"

    async def query(self, request, retry_count=3):
        if self.dead:
            raise OSError("unreachable")
        self.requests.append(request)
        self.retries.append(retry_count)
        reply = {}
        for module, commands in request.items():  # processed in order, as sent
            for command, params in commands.items():
                result = {"err_code": 0}
                if command == "set_relay_state" and not self.off_ignored:
                    self.is_on = bool(params["state"])
                    self.rules = [{**r, "enable": 0, "remain": 0} for r in self.rules]
                elif command == "delete_all_rules":
                    self.rules = []
                elif command == "add_rule":
                    if self.timer_rejected or self.rules:
                        result = {"err_code": -10}
                    else:
                        self.rules = [{**params, "id": "A", "remain": params["delay"]}]
                elif command == "get_rules":
                    result["rule_list"] = list(self.rules)
                reply.setdefault(module, {})[command] = result
        if self.dead_after_send and "system" in request:
            self.dead = True
            raise OSError("reply lost")
        return reply


class Kp125m(Fake):
    model = "KP125M"

    async def query(self, request, retry_count=3):
        if self.dead:
            raise OSError("unreachable")
        self.requests.append(request)
        self.retries.append(retry_count)
        reply = {}
        for method, params in request.items():
            if method == "get_countdown_rules":
                reply[method] = {"rule_list": list(self.rules)}
            elif method in ("add_countdown_rule", "edit_countdown_rule"):
                if method == "add_countdown_rule" and self.rules:
                    raise RuntimeError("table full")
                if not self.timer_rejected:
                    self.rules = [{**params, "id": "C1"}]
            elif method == "set_device_info" and not self.off_ignored:
                self.is_on = params["device_on"]
        if self.dead_after_send and "set_device_info" in request:
            self.dead = True
            raise OSError("reply lost")
        return reply


def go(dev, delay=60):
    async def steps():
        await plugs.prepare(dev)
        return await plugs.fire(dev, await plugs.arm(dev, delay))

    return asyncio.run(steps())


class Reboot(unittest.TestCase):
    def test_ep10_request_is_the_verified_one(self):
        dev = Ep10()
        self.assertEqual(go(dev), "confirmed")
        sent = next(r for r in dev.requests if "system" in r)
        self.assertEqual(list(sent), ["system", "count_down"])  # off first, then timer
        self.assertEqual(sent["system"], {"set_relay_state": {"state": 0}})
        self.assertEqual(sent["count_down"]["add_rule"],
                         {"enable": 1, "delay": 60, "act": 1, "name": "turn on"})

    def test_ep10_old_timer_is_cleared(self):
        dev = Ep10()
        dev.rules = [{"id": "old", "enable": 0, "remain": 0, "act": 1}]
        self.assertEqual(go(dev), "confirmed")

    def test_kp125m_request_is_the_verified_one(self):
        dev = Kp125m()
        self.assertEqual(go(dev), "confirmed")
        sent = next(r for r in dev.requests if "set_device_info" in r)
        self.assertEqual(list(sent), ["add_countdown_rule", "set_device_info"])
        self.assertEqual(sent["set_device_info"], {"device_on": False})

    def test_kp125m_reuses_existing_timer(self):
        dev = Kp125m()
        dev.rules = [{"id": "C1", "enable": False, "remain": 0}]
        self.assertEqual(go(dev), "confirmed")
        sent = next(r for r in dev.requests if "set_device_info" in r)
        self.assertEqual(sent["edit_countdown_rule"]["id"], "C1")

    def test_plug_that_cuts_its_own_network(self):
        for dev in (Ep10(dead_after_send=True), Kp125m(dead_after_send=True)):
            self.assertEqual(go(dev), "unconfirmed")
            self.assertFalse(dev.is_on)
            self.assertTrue(plugs.timer_running(dev.rules))

    def test_rejected_timer_never_leaves_plug_off(self):
        for dev in (Ep10(timer_rejected=True), Kp125m(timer_rejected=True)):
            self.assertEqual(go(dev), "failed")
            self.assertTrue(dev.is_on)

    def test_ignored_off_is_a_failure(self):
        for dev in (Ep10(off_ignored=True), Kp125m(off_ignored=True)):
            self.assertEqual(go(dev), "failed")
            self.assertTrue(dev.is_on)

    def test_unsupported_model_is_refused_before_any_change(self):
        dev = Ep10()
        dev.model = "HS300"
        with self.assertRaises(plugs.PlugError):
            asyncio.run(plugs.prepare(dev))
        self.assertEqual(dev.requests, [])

    def test_prepare_never_switches_power(self):
        for dev in (Ep10(), Kp125m()):
            asyncio.run(plugs.prepare(dev))
            self.assertTrue(dev.is_on)

    def test_sending_needs_no_earlier_read(self):
        for dev in (Ep10(), Kp125m()):
            async def steps():
                await plugs.prepare(dev)
                command = await plugs.arm(dev, 60)
                before = len(dev.requests)
                await plugs.fire(dev, command)
                return command, dev.requests[before]

            command, first = asyncio.run(steps())
            self.assertEqual(first, command, dev.model)

    def test_reboot_command_is_never_repeated_by_the_library(self):
        for dev in (Ep10(), Kp125m()):
            go(dev)
            sent = [retries for request, retries in zip(dev.requests, dev.retries)
                    if "system" in request or "set_device_info" in request]
            self.assertEqual(sent, [0], dev.model)

    def test_families(self):
        self.assertEqual(plugs.family("EP10"), "iot")
        self.assertEqual(plugs.family("KP125M(US)"), "smart")
        self.assertIsNone(plugs.family("KP115"))


class SharedWifi(unittest.TestCase):
    """The real plug code and run logic, where switching one plug cuts off all of them."""

    def test_every_plug_gets_its_command_whichever_carries_the_wifi(self):
        for carrier in range(4):
            network = {"up": True}

            def build(base, number):
                class Wired(base):
                    async def query(self, request, retry_count=3):
                        if not network["up"]:
                            raise OSError("no Wi-Fi")
                        command = "system" in request or "set_device_info" in request
                        reply = await super().query(request, retry_count)
                        if command:
                            await asyncio.sleep(0.02)  # the plug is acting on it
                            if number == carrier:
                                network["up"] = False
                            if not network["up"]:
                                raise OSError("reply lost")
                        return reply

                    async def update(self):
                        if not network["up"]:
                            raise OSError("no Wi-Fi")

                dev = Wired()
                dev.device_id = str(number)
                return dev

            devices = [build(base, n) for n, base in enumerate((Kp125m, Ep10, Ep10, Kp125m))]

            class Backend(plugs.KasaBackend):
                async def connect(self, device):
                    return devices[int(device["plugId"])]

                async def ensure_on(self, device):
                    return "on"

            now = [0.0]

            async def sleep(seconds):
                now[0] += seconds

            config = {"retries": 0, "recheck_minutes": 1, "devices": [
                {"key": str(n), "name": f"Plug {n}", "delay": 30 + n * 10, "plugId": str(n)}
                for n in range(4)]}
            readings = iter([{"bands": ["n25"], "good": False},
                             {"bands": ["n41"], "good": True}])
            result = asyncio.run(engine.run(
                config, Backend("e", "p"), lambda: next(readings), lambda event: None,
                sleep=sleep, clock=lambda: now[0]))
            self.assertEqual(result["outcome"], "fixed", carrier)
            for number, dev in enumerate(devices):
                self.assertFalse(dev.is_on, (carrier, number))
                self.assertTrue(plugs.timer_running(dev.rules), (carrier, number))


class AfterTheTimers(unittest.TestCase):
    """ensure_on must tell a rebooted plug from one the command never reached."""

    def judge(self, is_on, on_time, sent=True, waited=300):
        now = [1000.0]

        class Dev:
            device_id = "p"

            def __init__(self):
                self.is_on, self.sys_info = is_on, {"on_time": on_time}

            async def turn_on(self):
                self.is_on = True

        class Backend(plugs.KasaBackend):
            async def connect(self, device):
                return Dev()

        backend = Backend("e", "p", clock=lambda: now[0])
        if sent:
            backend._sent["p"] = now[0]
        now[0] += waited
        return asyncio.run(backend.ensure_on({"plugId": "p"}))

    def test_rebooted_plug(self):
        self.assertEqual(self.judge(True, 240), "on")

    def test_command_never_arrived(self):
        self.assertEqual(self.judge(True, 5000), "not_rebooted")

    def test_small_clock_differences_are_forgiven(self):
        self.assertEqual(self.judge(True, 315), "on")

    def test_plug_left_off_is_switched_on(self):
        self.assertEqual(self.judge(False, 0), "turned_on")

    def test_no_judgement_without_information(self):
        self.assertEqual(self.judge(True, None), "on")
        self.assertEqual(self.judge(True, 5000, sent=False), "on")


class Finding(unittest.TestCase):
    def setUp(self):
        self.saved = plugs.describe, plugs.connect_host

    def tearDown(self):
        plugs.describe, plugs.connect_host = self.saved

    def test_wrong_password_tries_one_plug_only(self):
        tried = []

        async def refuse(host, creds):
            tried.append(host)
            raise plugs.AuthenticationError("no")

        plugs.describe = refuse
        with self.assertRaises(plugs.AuthenticationError):
            asyncio.run(plugs.discover(None, ["a", "b", "c"]))
        self.assertEqual(tried, ["a"])

    def test_unreadable_plug_is_skipped(self):
        async def some(host, creds):
            if host != "b":
                raise OSError("x")
            return {"host": host, "name": "B", "id": "1"}

        plugs.describe = some
        found = asyncio.run(plugs.discover(None, ["a", "b", "c"]))
        self.assertEqual([p["host"] for p in found], ["b"])

    def test_backend_follows_a_changed_address(self):
        class Dev:
            def __init__(self, ident):
                self.device_id = ident

            async def disconnect(self):
                pass

        async def connect(host, creds):
            return Dev("mine" if host == "new" else "other")

        async def describe(host, creds):
            dev = await connect(host, creds)
            return {"host": host, "id": dev.device_id, "name": host}

        plugs.connect_host, plugs.describe = connect, describe
        saved = plugs.sweep
        plugs.sweep = lambda: ["old", "new"]
        try:
            device = {"plugId": "mine", "host": "old"}
            dev = asyncio.run(plugs.KasaBackend("e", "p").connect(device))
        finally:
            plugs.sweep = saved
        self.assertEqual((dev.device_id, device["host"]), ("mine", "new"))


if __name__ == "__main__":
    unittest.main()
