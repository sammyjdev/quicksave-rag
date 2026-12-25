"""Targets and spend limits of round 2 (fixed before measuring). Every r2 command reads them from here and only here (the values live in `metas.json`, section `metas_r2`)."""
import metas_arquivo

_M = metas_arquivo.carregar("metas_r2")
HIT5 = _M["HIT5"]                      # hit@5 on `final`
P95_S = _M["P95_S"]                    # seconds per query, including the API round trip
RAM_GIB = _M["RAM_GIB"]                # peak RAM
PT_HIT5 = _M["PT_HIT5"]                # hit@5 on `pt` questions in `final`
GASTO_PARADA_USD = _M["GASTO_PARADA_USD"]  # round spend stop point (80% of the ceiling)
GASTO_DEV_USD = _M["GASTO_DEV_USD"]    # limit for the `dev` commands (leaves 1.5 × the final run)
P95_ELIMINA = _M["P95_ELIMINA"]        # p95 above the target marks `"p95 fora da meta"`, it neither eliminates nor blocks
TETO_USD = _M["TETO_USD"]              # human-set ceiling


def situacao(valor, meta, maior_melhor):
    ok = valor >= meta if maior_melhor else valor <= meta
    return "atinge" if ok else "abaixo"
