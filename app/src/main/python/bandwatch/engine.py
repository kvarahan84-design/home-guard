"""The decision logic: check the band, reboot only if needed, check again, retry.

settings = {"retries": 1, "recheck_minutes": 5, "devices": [
    {"key", "name", "delay", "enabled", "plugId", "plugName", "model", "host"}, ...]}
Every plug is checked first, then all commands are sent together. Each plug switches
off at once and turns itself on after its own delay.
"""
import asyncio
import time

from .gateway import GatewayError

MIN_DELAY, MAX_DELAY = 30, 900
MAX_RETRIES = 5
MAX_RECHECK = 30  # minutes
FIRST_CHECKS, FIRST_GAP = 3, 10
AFTER_CHECKS, AFTER_GAP = 12, 15
SINGLE_SETTLE = 30  # seconds after a single plug turns on before it is first checked


def active_devices(settings):
    return [d for d in settings.get("devices") or [] if d.get("enabled", True)]


def label(device):
    """The plug's own name, which is what the app shows; otherwise the typed label."""
    return device.get("plugName") or device.get("name") or "A device"


def validate(settings):
    """Return a plain-language problem, or None if a reboot can start."""
    devices = active_devices(settings)
    if not devices:
        return "Add at least one device and include it in the reboot."
    missing = [label(d) for d in devices if not d.get("plugId")]
    if missing:
        return "Choose a plug for: " + ", ".join(missing) + "."
    if len({d["plugId"] for d in devices}) != len(devices):
        return "Each device needs its own plug."
    for d in devices:
        if not MIN_DELAY <= int(d["delay"]) <= MAX_DELAY:
            return f"{label(d)} delay must be {MIN_DELAY} to {MAX_DELAY} seconds."
    return None


class NotReady(Exception):
    def __init__(self, device, error):
        super().__init__(str(error) or "no answer")  # timeouts carry no text
        self.device = device


async def ready_all(devices, backend, emit):
    """Check every plug and build its command. Raises NotReady before anything switches."""
    handles = []
    for device in devices:
        try:
            handles.append(await backend.connect(device))
            await backend.prepare(handles[-1])
        except Exception as error:
            raise NotReady(device, error) from error
        emit({"stage": "plug", "key": device["key"], "status": "ready"})
    # One last look at every plug, all at once, while building its command.
    commands = await asyncio.gather(
        *(backend.arm(handle, int(d["delay"])) for handle, d in zip(handles, devices)),
        return_exceptions=True)
    for device, command in zip(devices, commands):
        if isinstance(command, BaseException):
            raise NotReady(device, command)
    return handles, commands


async def send_all(devices, handles, commands, backend, emit, clock):
    """Send every command together. This device may be on Wi-Fi that one of these plugs
    powers, so no command may wait for another to finish.

    Returns the devices that refused, and when the last timer should have fired.
    """
    emit({"stage": "sending"})
    first_send = clock()
    longest = 0

    async def send(device, handle, command):
        nonlocal longest
        delay = int(device["delay"])
        try:
            outcome = await backend.fire(handle, command)
        except Exception:
            outcome = "failed"
        spent = clock() - first_send
        longest = max(longest, spent + delay)
        emit({"stage": "plug", "key": device["key"], "status": outcome,
              "delay": max(0, round(delay - spent))})
        return outcome

    outcomes = await asyncio.gather(*map(send, devices, handles, commands))
    refused = [d for d, outcome in zip(devices, outcomes) if outcome == "failed"]
    return refused, first_send + longest


async def rescue(refused, backend, emit):
    """When no plug accepted there is nothing to wait for, but none may be left off."""
    notes = []
    for device in refused:
        state = await backend.ensure_on(device)
        if state == "turned_on":
            emit({"stage": "plug", "key": device["key"], "status": state})
            notes.append(f"{label(device)} was off and was switched on.")
        elif state == "unreachable":
            notes.append(f"Check {label(device)}: it could not be reached.")
    return notes


async def wait_until(end, emit, sleep, clock):
    while clock() < end:
        left = int(end - clock())
        emit({"stage": "waiting", "seconds_left": left})
        await sleep(min(5, max(1, left)))


async def reboot_plugs(settings, keys, backend, emit, sleep=asyncio.sleep, clock=time.monotonic):
    """Power-cycle the plugs the user chose, together. The band is not read or judged.

    Works for a device excluded from the full reboot too. Same return shape as run().
    """
    attempts = 0

    def done(outcome, message):
        result = {"outcome": outcome, "message": message, "bands": [], "attempts": attempts}
        emit({"stage": "done", **result})
        return result

    devices = [d for d in settings.get("devices") or [] if d.get("key") in keys]
    if not devices or len(devices) != len(set(keys)):
        return done("setup_needed", "That device is no longer in the list. Nothing was rebooted.")
    problem = validate({"devices": [{**d, "enabled": True} for d in devices]})
    if problem:
        return done("setup_needed", problem + " Nothing was rebooted.")

    try:
        emit({"stage": "preparing", "attempt": 1, "of": 1})
        try:
            handles, commands = await ready_all(devices, backend, emit)
        except NotReady as problem:
            emit({"stage": "plug", "key": problem.device["key"], "status": "unreachable"})
            return done("plugs_not_ready",
                        f"{label(problem.device)} is not ready ({problem}). "
                        "Nothing was turned off.")
        attempts = 1
        refused, due = await send_all(devices, handles, commands, backend, emit, clock)
        trouble = [f"{label(d)} did not accept the reboot." for d in refused]
        if len(refused) == len(devices):
            trouble += await rescue(refused, backend, emit)
            return done("reboot_failed", " ".join(trouble))

        await backend.close()
        await wait_until(due + SINGLE_SETTLE, emit, sleep, clock)

        emit({"stage": "verifying"})
        states = {}
        waiting = list(reversed(devices))
        for number in range(AFTER_CHECKS):  # what a plug powers may still be starting up
            for device in list(waiting):
                state = await backend.ensure_on(device)
                states[device["key"]] = state
                if state != "unreachable":
                    waiting.remove(device)
            if not waiting or number == AFTER_CHECKS - 1:
                break
            await sleep(AFTER_GAP)
    finally:
        await backend.close()

    for device in devices:
        state = states[device["key"]]
        if device in refused and state in ("on", "not_rebooted"):
            continue  # keep showing that it did not accept
        emit({"stage": "plug", "key": device["key"], "status": state})
        if state == "turned_on":
            trouble.append(f"{label(device)} was still off and was switched on.")
        elif state == "not_rebooted":
            trouble.append(f"{label(device)} never switched off.")
        elif state != "on":
            trouble.append(f"{label(device)} could not be reached after the reboot. "
                           "Its own timer turns it on.")
    if trouble:
        return done("reboot_failed" if refused else "plug_trouble", " ".join(trouble))
    if len(devices) == 1:
        return done("plug_rebooted", f"{label(devices[0])} was rebooted and is back on.")
    return done("plug_rebooted", f"{len(devices)} plugs were rebooted and are back on.")


async def run(settings, backend, read_band, emit, sleep=asyncio.sleep, clock=time.monotonic):
    """Return {"outcome", "message", "bands", "attempts"}."""
    attempts = 0
    bands = []

    def done(outcome, message):
        result = {"outcome": outcome, "message": message,
                  "bands": bands, "attempts": attempts}
        emit({"stage": "done", **result})
        return result

    async def check(tries, gap):
        for number in range(tries):
            try:
                return await asyncio.to_thread(read_band)
            except GatewayError:
                if number < tries - 1:
                    await sleep(gap)
        return None

    emit({"stage": "checking"})
    status = await check(FIRST_CHECKS, FIRST_GAP)
    if status is None:
        return done("gateway_unreachable", "The gateway did not answer. Nothing was rebooted.")
    bands = status["bands"]
    emit({"stage": "band", **status})
    if status["good"]:
        return done("no_reboot_needed", "n41 is active. No reboot needed.")

    problem = validate(settings)
    if problem:
        return done("setup_needed", problem + " Nothing was rebooted.")
    devices = active_devices(settings)
    retries = min(MAX_RETRIES, max(0, int(settings.get("retries", 1))))
    recheck = min(MAX_RECHECK, max(1, int(settings.get("recheck_minutes", 5)))) * 60
    note = ""

    try:
        for attempts in range(1, retries + 2):
            emit({"stage": "preparing", "attempt": attempts, "of": retries + 1})
            try:
                handles, commands = await ready_all(devices, backend, emit)
            except NotReady as problem:
                emit({"stage": "plug", "key": problem.device["key"], "status": "unreachable"})
                return done("plugs_not_ready",
                            f"{label(problem.device)} is not ready ({problem}). "
                            "Nothing was turned off in this attempt.")
            refused, due = await send_all(devices, handles, commands, backend, emit, clock)
            refusal = ""
            if refused:
                names = ", ".join(map(label, refused))
                refusal = f"{names} did not accept the reboot."
                if len(refused) == len(devices):
                    notes = await rescue(refused, backend, emit)
                    return done("reboot_failed", " ".join([refusal, *notes]))
                refusal += " The other plugs were sent their commands."

            await backend.close()
            await wait_until(due + recheck, emit, sleep, clock)

            emit({"stage": "verifying"})
            trouble = []
            for device in reversed(devices):
                state = await backend.ensure_on(device)
                if device in refused and state in ("on", "not_rebooted"):
                    continue  # keep showing that it did not accept
                emit({"stage": "plug", "key": device["key"], "status": state})
                if state == "turned_on":
                    trouble.append(f"{label(device)} was still off and was switched on")
                elif state == "not_rebooted":
                    trouble.append(f"{label(device)} never switched off")
                elif state != "on":
                    trouble.append(f"{label(device)} could not be reached")
            note = (" Check: " + "; ".join(trouble) + ".") if trouble else ""
            if refused:
                return done("reboot_failed", refusal + note)
            status = await check(AFTER_CHECKS, AFTER_GAP)
            if status is None:
                return done("gateway_unreachable_after",
                            "The gateway has not answered since the reboot." + note)
            bands = status["bands"]
            emit({"stage": "band", **status})
            if status["good"]:
                return done("fixed", "n41 is active after the reboot." + note)
    finally:
        await backend.close()
    return done("still_wrong_band",
                f"n41 is still missing after {attempts} reboot(s)." + note)
