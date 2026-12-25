"""Choice of the configuration from dev."""
import metas


def escolher(candidatos):
    """Highest hit@5 among those with p95 <= goal and RAM <= goal; tie: lowest p95."""
    ok = [c for c in candidatos if c["p95"] <= metas.P95_S and c["ram"] <= metas.RAM_GIB * 2**30]
    if not ok:
        return None
    return sorted(ok, key=lambda c: (-c["hit5"], c["p95"]))[0]
