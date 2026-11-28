"""Kasa plug control. The reboot commands are the ones verified on real EP10 and KP125M plugs.

EP10   : one request = relay off, THEN add countdown (turning off cancels an older timer).
KP125M : one request = set countdown, THEN device off.
In both cases the plug runs the "turn on" timer itself, with or without a network.
"""
import asyncio
import socket
import time

from kasa import AuthenticationError, Credentials, Discover

from . import network

SEND_TIMEOUT = 10
VERIFY_TIMEOUT = 5
CONNECT_TIMEOUT = 15
ON_TIME_MARGIN = 20  # seconds of slack when judging whether a plug really switched off
DISCOVERY_PORT = 20002
DISCOVERY_PACKET = bytes.fromhex("020000010000000000000000463cb5d3")


log = print  # reaches Android's log


class PlugError(Exception):
    pass


def family(model):
    name = str(model).upper()
    if name.startswith("EP10"):
        return "iot"
    if name.startswith("KP125M"):
        return "smart"
    return None


def timer_running(listing):
    """Is an enabled 'turn on' countdown ticking? Covers both plug families."""
    return any(r.get("enable") and r.get("remain", 0) > 0
               and (r.get("act") == 1 or r.get("desired_states", {}).get("on") is True)
               for r in listing)


async def _query(dev, request, timeout, **options):
    return await asyncio.wait_for(dev.protocol.query(request, **options), timeout)


async def _disconnect(dev):
    """Never let tidying up hang a run, for example after the network has gone."""
    try:
        await asyncio.wait_for(dev.disconnect(), VERIFY_TIMEOUT)
    except Exception:
        pass


async def _iot_countdown(dev, command, params=None):
    reply = await _query(dev, {"count_down": {command: params or {}}}, VERIFY_TIMEOUT)
    result = reply["count_down"][command]
    if result.get("err_code", 0) != 0:
        raise PlugError(f"plug refused {command}: {result}")
    return result


async def timer_rules(dev):
    if family(dev.model) == "iot":
        return (await _iot_countdown(dev, "get_rules")).get("rule_list", [])
    reply = await _query(dev, {"get_countdown_rules": {"start_index": 0}}, VERIFY_TIMEOUT)
    return reply.get("get_countdown_rules", reply)["rule_list"]


async def prepare(dev):
    """Everything that must succeed before ANY plug is turned off."""
    kind = family(dev.model)
    if kind is None:
        raise PlugError(f"unsupported plug model {dev.model}")
    if kind == "iot":
        await _iot_countdown(dev, "delete_all_rules")
        if await timer_rules(dev):
            raise PlugError("old timer could not be cleared")
    else:
        await timer_rules(dev)  # must be readable


async def arm(dev, delay):
    """Build the reboot command, after one more read from the plug.

    This is done for all plugs before any is sent, so that sending is a single message
    over a connection that has just been used.
    """
    old = await timer_rules(dev)
    if family(dev.model) == "iot":
        return {
            "system": {"set_relay_state": {"state": 0}},
            "count_down": {"add_rule": {
                "enable": 1, "delay": delay, "act": 1, "name": "turn on"}},
        }
    rule = {"delay": delay, "desired_states": {"on": True}, "enable": True, "remain": delay}
    if old:  # the KP125M holds only one timer, so reuse it
        timer = {"edit_countdown_rule": {"id": old[0]["id"], **rule}}
    else:
        timer = {"add_countdown_rule": rule}
    return {**timer, "set_device_info": {"device_on": False}}


async def fire(dev, request):
    """Send a command built by arm() and check the result.

    "confirmed"   : plug is off and its timer is ticking
    "unconfirmed" : plug can no longer be reached (expected when it powers its own Wi-Fi)
    "failed"      : plug is reachable and not in the expected state
    """
    sent, reply = time.time(), "answered"
    try:
        # Sent once only. The library would otherwise repeat it, and a repeated "off"
        # can cancel the timer that the first one started.
        await _query(dev, request, SEND_TIMEOUT, retry_count=0)
    except Exception:  # the reply can be lost; the read-back below decides
        reply = "no answer"
    log(f"bandwatch: {dev.model} sent at {sent:.3f}, "
        f"{reply} after {(time.time() - sent) * 1000:.0f} ms")
    try:
        await asyncio.wait_for(dev.update(), VERIFY_TIMEOUT)
        listing = await timer_rules(dev)
    except Exception:
        return "unconfirmed"
    if dev.is_on:
        return "failed"
    if timer_running(listing):
        return "confirmed"
    await asyncio.wait_for(dev.turn_on(), SEND_TIMEOUT)  # never leave it off without a timer
    return "failed"


def sweep(prefix=None, rounds=3, wait=1.0):
    """Ask every address on the subnet whether it is a Kasa plug. No sign-in needed.

    Asking each address directly also works where broadcast does not (emulators,
    some access points).
    """
    prefix = prefix or network.subnet()
    found = set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(0.1)
        for _ in range(rounds):
            for last in range(2, 255):
                try:
                    s.sendto(DISCOVERY_PACKET, (f"{prefix}{last}", DISCOVERY_PORT))
                except OSError:
                    pass
            end = time.monotonic() + wait
            while time.monotonic() < end:
                try:
                    data, (host, _) = s.recvfrom(8192)
                except socket.timeout:
                    continue
                except OSError:
                    continue
                if len(data) > 16:
                    found.add(host)
    return sorted(found, key=lambda h: int(h.rsplit(".", 1)[-1]))


async def connect_host(host, creds):
    dev = await asyncio.wait_for(
        Discover.discover_single(host, credentials=creds), CONNECT_TIMEOUT)
    if dev is None:
        raise PlugError(f"no plug at {host}")
    try:
        await asyncio.wait_for(dev.update(), CONNECT_TIMEOUT)
    except BaseException:
        await _disconnect(dev)
        raise
    return dev


async def describe(host, creds):
    dev = await connect_host(host, creds)
    try:
        return {"host": host, "id": dev.device_id, "name": dev.alias or host,
                "model": dev.model, "supported": family(dev.model) is not None,
                "on": bool(dev.is_on)}
    finally:
        await _disconnect(dev)


async def discover(creds, hosts=None):
    """Names and models of the plugs on the network. Read-only.

    One plug is tried first, so a wrong password costs a single failed sign-in.
    """
    if hosts is None:
        hosts = await asyncio.to_thread(sweep)
    plugs = []
    verified = False
    waiting = list(hosts)
    while waiting and not verified:
        try:
            plugs.append(await describe(waiting.pop(0), creds))
            verified = True
        except AuthenticationError:
            raise
        except Exception:
            pass  # a plug that cannot be read is simply not listed
    limit = asyncio.Semaphore(4)

    async def one(host):
        async with limit:
            try:
                return await describe(host, creds)
            except Exception:
                return None

    plugs += [p for p in await asyncio.gather(*map(one, waiting)) if p]
    return sorted(plugs, key=lambda p: p["name"].lower())


class KasaBackend:
    """What the engine needs from the plugs."""

    def __init__(self, email, password, clock=time.monotonic):
        self.creds = Credentials(email, password)
        self._open = []
        self._clock = clock
        self._sent = {}  # plug ID -> when its reboot command was sent

    async def connect(self, device):
        """Find a configured plug by its ID, even if its IP address changed."""
        if device.get("host"):
            try:
                dev = await connect_host(device["host"], self.creds)
                if dev.device_id == device["plugId"]:
                    self._open.append(dev)
                    return dev
                await _disconnect(dev)
            except AuthenticationError:
                raise PlugError("TP-Link sign-in was not accepted") from None
            except Exception:
                pass
        for found in await discover(self.creds):
            if found["id"] == device["plugId"]:
                dev = await connect_host(found["host"], self.creds)
                device["host"] = found["host"]
                self._open.append(dev)
                return dev
        raise PlugError("it was not found on the network")

    async def prepare(self, dev):
        await prepare(dev)

    async def arm(self, dev, delay):
        return await arm(dev, delay)

    async def fire(self, dev, command):
        self._sent[dev.device_id] = self._clock()
        return await fire(dev, command)

    async def ensure_on(self, device):
        """After the timers have run: report each plug, and switch on any left off.

        A plug that has been powered since before its command was sent never rebooted
        (the command did not reach it), which "unconfirmed" alone cannot tell.
        """
        try:
            dev = await self.connect(device)
            if dev.is_on:
                sent = self._sent.get(device["plugId"])
                on_time = dev.sys_info.get("on_time")
                if (sent is not None and on_time is not None
                        and on_time > self._clock() - sent + ON_TIME_MARGIN):
                    return "not_rebooted"
                return "on"
            await asyncio.wait_for(dev.turn_on(), SEND_TIMEOUT)
            return "turned_on"
        except Exception:
            return "unreachable"

    async def close(self):
        while self._open:
            await _disconnect(self._open.pop())
