"""RAM ceiling: 2.5 GiB per process and 2.5 GiB free in the agents' cgroup at start."""
import resource
from pathlib import Path

TETO = int(2.5 * 2**30)
CGROUP_DIR = None  # None = find out from /proc/self/cgroup (tests swap it)


class RamError(Exception):
    pass


def _dir_cgroup():
    try:
        for l in Path("/proc/self/cgroup").read_text().splitlines():
            if l.startswith("0::"):
                return Path("/sys/fs/cgroup" + l[3:])
    except OSError:
        pass
    return None


def _inativo(d):
    try:
        for l in (Path(d) / "memory.stat").read_text().splitlines():
            if l.startswith("inactive_file "):
                return int(l.split()[1])
    except (OSError, ValueError):
        pass
    return 0


def checar_inicio(d=None):
    d = d or CGROUP_DIR or _dir_cgroup()
    if d is None:
        return
    try:
        mx = (Path(d) / "memory.max").read_text().strip()
        atual = int((Path(d) / "memory.current").read_text().strip())
    except (OSError, ValueError):
        return
    if mx == "max":
        return
    livre = int(mx) - atual + _inativo(d)  # inactive file cache counts as free
    if livre < TETO:
        raise RamError(f"teto de RAM: só {livre / 2**30:.2f} GiB livres no cgroup dos agentes (mínimo 2,5 GiB)")


def rss_pico():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024  # Linux: KiB


def checar_pico(rss=None):
    rss = rss_pico() if rss is None else rss
    if rss > TETO:
        raise RamError(f"teto de RAM: processo com {rss / 2**30:.2f} GiB (máximo 2,5 GiB)")
    return rss
