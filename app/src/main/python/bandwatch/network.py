"""Where the home gateway is, and so which addresses to search.

By default the gateway is taken to be the first address (ending .1) of the network this
device is on, which is how T-Mobile home gateways are set up. To fix it instead, add a
file "network_local.py" beside this one containing  GATEWAY = "<address>"  (it is
ignored by Git).
"""
import socket

try:
    from .network_local import GATEWAY
except ImportError:
    GATEWAY = None


def gateway():
    """The gateway's address. Raises OSError if this device is on no network."""
    if GATEWAY:
        return GATEWAY
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        # Nothing is sent: this only asks which of our own addresses would be used.
        s.connect(("192.0.2.1", 9))
        mine = s.getsockname()[0]
    return mine.rsplit(".", 1)[0] + ".1"


def subnet():
    """The first three parts of the home network's addresses, ending with a dot."""
    return gateway().rsplit(".", 1)[0] + "."
