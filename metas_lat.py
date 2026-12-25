"""Targets and limits of the latency round. Every `*-lat` command reads them from here and only here (the values live in `metas.json`, section `metas_lat`)."""
import metas_arquivo

_M = metas_arquivo.carregar("metas_lat")
P95_S = _M["P95_S"]  # cold p95 target
P95_DEV_S = _M["P95_DEV_S"]  # `dev` rule: margin over the target
HIT5_FINAL = _M["HIT5_FINAL"]  # out of 100
PT_FINAL = _M["PT_FINAL"]  # out of 33 (85% of 33, rounded up)
HIT5_DEV = _M["HIT5_DEV"]  # out of 83
PT_DEV = _M["PT_DEV"]  # out of 50
RAM_GIB = _M["RAM_GIB"]  # peak RSS
GASTO_DEV_USD = _M["GASTO_DEV_USD"]  # limit for the `dev` commands
GASTO_PARADA_USD = _M["GASTO_PARADA_USD"]  # stop point for extra spend (the final run reserves 1.5 ×)
TETO_USD = _M["TETO_USD"]  # human-set ceiling
HEDGE_S = _M["HEDGE_S"]  # wait before the duplicate request
EM_VOO_MAX = _M["EM_VOO_MAX"]  # requests in flight per process
PREVISAO_BRACO_USD = _M["PREVISAO_BRACO_USD"]  # an arm forecast above this: the command stops and warns the round owner
