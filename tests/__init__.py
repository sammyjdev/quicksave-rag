"""Gate without network: socket.connect raises an error."""
import socket

def _sem_rede(self, *a, **k):
    raise OSError("sem rede no Gate")

socket.socket.connect = _sem_rede


# The Gate does not depend on the real free memory of the host (that has its own tests, T-35 and T-41).
import tempfile as _tf
from pathlib import Path as _P
import ram as _ram
_d = _P(_tf.mkdtemp())
(_d / "memory.max").write_text(str(64 * 2**30)); (_d / "memory.current").write_text("0")
_ram.CGROUP_DIR = _d
