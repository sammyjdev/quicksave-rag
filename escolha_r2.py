"""Scoring and choice among the `dev` r2 arms."""
import metas, metas_r2

N_DEV = 83


def hit(res, lingua=None):
    sub = [r for r in res if lingua is None or r["lingua"] == lingua]
    return sum(r["hit"] for r in sub) / len(sub) if sub else 0.0


def pontuar(en, pt):
    return 0.67 * en + 0.33 * pt


def pontuacao(d):
    return pontuar(hit(d["perguntas"], "en"), hit(d["perguntas"], "pt"))


def _p95(d):
    ts = sorted(r["t"] for r in d["perguntas"])
    import math
    return ts[max(1, math.ceil(0.95 * len(ts))) - 1]


def elegiveis(todos, so_prefixo=None, sem_prefixo=None):
    """Arms measured on the 83 questions, with p95 and RSS within the limits; sorted from best to worst."""
    saida = []
    for nome, d in todos.items():
        if so_prefixo and not nome.startswith(so_prefixo) and nome != "base":
            continue
        if sem_prefixo and nome.startswith(sem_prefixo):
            continue
        if len(d["perguntas"]) != N_DEV or (metas_r2.P95_ELIMINA and _p95(d) > metas_r2.P95_S) or d["ram"] > metas_r2.RAM_GIB * 2**30:
            continue
        usd_pq = d.get("usd_real", 0.0) / N_DEV
        saida.append((-pontuacao(d), _p95(d), usd_pq, nome))
    return [x[3] for x in sorted(saida)]


def melhor(todos, sem_prefixo=None):
    e = elegiveis(todos, sem_prefixo=sem_prefixo)
    return e[0] if e else None
