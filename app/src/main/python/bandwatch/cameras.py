"""Find cameras on the home network and say which saved ones are missing. Look-only.

Eufy cameras answer a small local search message (UDP 32108) with their connection ID.
No account is needed and nothing on the camera changes. The ID is what identifies a
camera: its address can change, and extenders can hide its hardware address.

Battery and solar cameras sleep, and then ignore the search. Their address stays in use,
which a connection attempt shows (see probe), so they can be told apart from cameras
that have left the network.
"""
import socket
import time
from concurrent.futures import ThreadPoolExecutor

from . import network

SUBNET = None  # None: the network this device is on (see network.py)
PORT = 32108
SEARCH = bytes.fromhex("f1300000")
REPLY = bytes.fromhex("f141")
ROUNDS, WAIT = 5, 1.2  # cameras sometimes miss a message, so ask several times
PROBE_PORT, PROBE_WAIT = 9, 5
# The network remembers an address for a while after its owner has gone. A first attempt
# makes it check again; the one that counts comes at least this many seconds later.
SETTLE = 15


def parse(data):
    """The camera's ID, such as "ABCDEFG-001234-VWXYZ", or None for anything else."""
    if len(data) < 24 or data[:2] != REPLY:
        return None
    try:
        group = data[4:12].split(b"\0")[0].decode("ascii")
        code = data[16:24].split(b"\0")[0].decode("ascii")
    except UnicodeDecodeError:
        return None
    if not group.isalnum() or not code.isalnum():
        return None
    return f"{group}-{int.from_bytes(data[12:16], 'big'):06d}-{code}"


def search(wanted=(), rounds=ROUNDS, wait=WAIT):
    """{camera ID: address} for every camera that answers.

    Stops early once every ID in "wanted" has answered.
    """
    found = {}
    prefix = SUBNET or network.subnet()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(0.1)
        for _ in range(rounds):
            for last in range(2, 255):
                try:
                    s.sendto(SEARCH, (f"{prefix}{last}", PORT))
                except OSError:
                    pass
            end = time.monotonic() + wait
            while time.monotonic() < end:
                try:
                    data, (host, _) = s.recvfrom(256)
                except OSError:  # includes the timeout
                    continue
                camera = parse(data)
                if camera:
                    found[camera] = host
            if wanted and set(wanted) <= set(found):
                break
    return found


def probe(host):
    """Does anything on the home network hold this address?

    A sleeping camera ignores a connection (or refuses it), but the address still leads
    to it. For an address nobody holds, Android reports "no route to host" instead.
    """
    try:
        socket.create_connection((host, PROBE_PORT), PROBE_WAIT).close()
    except (ConnectionRefusedError, TimeoutError):
        return True
    except OSError:
        return False
    return True


def check(saved, find=search, tries=1, gap=0, sleep=time.sleep, probe=probe,
          clock=time.monotonic, settle=SETTLE):
    """Look for the saved cameras, trying again while any with an ID is missing.

    saved: [{"key", "name", "cameraId", "host"}]. Hosts are updated in place.
    Returns {"online": [IDs], "asleep": [IDs], "missing": [names], "message": text}.
    A camera is asleep if it does not answer but its last address is still in use.
    """
    wanted = [c["cameraId"] for c in saved if c.get("cameraId")]
    seen = {}

    def silent_hosts():
        """Last addresses of unanswered cameras, unless another camera answered there."""
        return {c["cameraId"]: c["host"] for c in saved
                if c.get("cameraId") and c["cameraId"] not in seen
                and c.get("host") and c["host"] not in seen.values()}

    def look(hosts):
        with ThreadPoolExecutor(max_workers=8) as pool:
            return dict(zip(hosts, pool.map(probe, hosts.values())))

    first_look = None
    for number in range(tries if wanted else 0):
        try:
            seen.update(find([w for w in wanted if w not in seen]))
        except OSError:
            pass  # no network just now; the next try may have one
        if all(w in seen for w in wanted):
            break
        if first_look is None and silent_hosts():
            look(silent_hosts())
            first_look = clock()
        if number < tries - 1:
            sleep(gap)

    held = {}
    if silent_hosts():
        if first_look is not None:
            remaining = settle - (clock() - first_look)
            if remaining > 0:
                sleep(remaining)
        held = look(silent_hosts())

    asleep, asleep_names, missing = [], [], []
    for camera in saved:
        ident = camera.get("cameraId")
        if ident in seen:
            camera["host"] = seen[ident]
        elif held.get(ident):
            asleep.append(ident)
            asleep_names.append(camera["name"])
        else:
            missing.append(camera["name"] + ("" if ident else " (not found yet)"))
    sleeping = f" Asleep: {', '.join(asleep_names)}." if asleep_names else ""
    if missing:
        message = f"Cameras not on the network: {', '.join(missing)}.{sleeping}"
    elif asleep:
        message = "All cameras are on the network." + sleeping
    else:
        message = "All cameras are answering."
    return {"online": [w for w in wanted if w in seen], "asleep": asleep,
            "missing": missing, "message": message}
