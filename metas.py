"""Quality, latency and RAM targets of the first round, fixed before measuring. Read only from here (the values live in `metas.json`, section `metas`)."""
import metas_arquivo

_M = metas_arquivo.carregar("metas")
HIT5 = _M["HIT5"]      # hit@5 on `final`
P95_S = _M["P95_S"]    # seconds per retrieval query
RAM_GIB = _M["RAM_GIB"]  # peak RAM


def situacao(valor, meta, maior_melhor):
    ok = valor >= meta if maior_melhor else valor <= meta
    return "atinge" if ok else "abaixo"
