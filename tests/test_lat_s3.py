"""Latency round: local first stage without embedding. Fake sender, no network."""

RR06 = "Qwen/Qwen3-Reranker-0.6B"


def entrada(hits, p95, ram=2**30, usd=0.01, pos1=None, cache="não"):
    qs = []
    for i in range(83):
        lg = "pt" if i < 50 else "en"
        qs.append({"id": f"q{i}", "lingua": lg, "hit": int(i < hits), "mrr": 0.5, "t": p95, "t_emb": 0.0, "t_1o": 0.0, "t_rr": p95, "chamadas": 1,
                   "tokens": 10, "usd": usd / 83, "reuso": "não", "hedge": "não", "cache": cache,
                   "pos1": (pos1(i) if pos1 else 1)})
    return {"perguntas": qs, "ram": ram, "usd_est": usd, "usd_real": usd}


