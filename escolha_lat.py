"""Choice rules for the latency round. They only read `dev-lat.json`."""
import math
import metas_lat

N_DEV = 83


def hit(d, lingua=None):
    return sum(r["hit"] for r in d["perguntas"] if lingua is None or r["lingua"] == lingua)


def p95(d):
    ts = sorted(r["t"] for r in d["perguntas"])
    return ts[max(1, math.ceil(0.95 * len(ts))) - 1]


def usd_pergunta(d):
    return d.get("usd_real", 0.0) / max(1, len(d["perguntas"]))


def a_frio(d):
    return all(r.get("cache") == "não" for r in d["perguntas"])


def passa_qualidade(d):
    return len(d["perguntas"]) == N_DEV and hit(d) >= metas_lat.HIT5_DEV and hit(d, "pt") >= metas_lat.PT_DEV


def candidatos(todos, prefixo="rr:"):
    return {n: d for n, d in todos.items() if n.startswith(prefixo) and len(d["perguntas"]) == N_DEV and a_frio(d)}


def passa_regra_dev(d):
    return passa_qualidade(d) and p95(d) <= metas_lat.P95_DEV_S and d["ram"] <= metas_lat.RAM_GIB * 2**30


def escolher(todos):
    """Among the cold arms that pass the dev rule, the lowest p95 (tie: lowest US$ per question)."""
    ok = [(p95(d), usd_pergunta(d), n) for n, d in candidatos(todos).items() if passa_regra_dev(d)]
    return min(ok)[2] if ok else None


def melhores_por_p95(todos, quantos=1, so=None):
    """Cold `rr:` arms with hit@5 ≥ 79/83 and `pt` ≥ 46/50, from lowest to highest p95."""
    c = [(p95(d), usd_pergunta(d), n) for n, d in candidatos(todos).items() if passa_qualidade(d) and (so is None or so(n))]
    return [x[2] for x in sorted(c)][:quantos]


def recall(d, k, lingua=None):
    """How many questions have the gold page among the first K of the first stage (`pos1`)."""
    return sum(1 for r in d["perguntas"] if (lingua is None or r["lingua"] == lingua) and r.get("pos1") is not None and r["pos1"] <= k)


def k_local(d):
    """The smallest K in {10, 20, 30, 40} with recall at K ≥ 79/83 and `pt` ≥ 46/50; None if there is none."""
    for k in (10, 20, 30, 40):
        if recall(d, k) >= metas_lat.HIT5_DEV and recall(d, k, "pt") >= metas_lat.PT_DEV:
            return k
    return None
