"""`indexar` and `avaliar`: `dev` only."""
import json, math, os, time
from pathlib import Path
import numpy as np
import perguntas, busca, ram, embed, metas, rerank, gerar, resposta
from perguntas import PerguntasError
from stats import wilson
from relatorio import com_veredito, pct

CADEIA = "rodada-1"
MOTORES = ("bm25", "vetor", "hibrido")
AQUECIMENTO = 5


def _paginas_em_ordem(corpus):
    brutas = perguntas._paginas_brutas(corpus)
    return [(d, p, t) for (d, p), t in sorted(brutas.items())]


def percentil(xs, p):
    """Nearest rank."""
    s = sorted(xs)
    return s[max(1, math.ceil(p / 100 * len(s))) - 1]


def _caminhos(ferramenta, modo):
    ind = Path(ferramenta) / "indices"
    return ind / f"{modo}.json", ind / f"vetor-{modo}.npy", ind / f"vetor-{modo}.json"


def indexar(corpus, ferramenta, modo, motor="bm25"):
    if modo not in busca.MODOS + ("llm",):
        raise PerguntasError(f"--chunk precisa ser um de {', '.join(busca.MODOS)}")
    if motor not in MOTORES:
        raise PerguntasError(f"--busca precisa ser um de {', '.join(MOTORES)}")
    ram.checar_inicio()
    t0 = time.perf_counter()
    if modo == "llm":
        f = Path(ferramenta) / "indices" / "chunks-llm.jsonl"
        if not f.exists():
            raise PerguntasError("falta indices/chunks-llm.jsonl: rode `chunk-llm` antes")
        cs = perguntas._jsonl(f)
    else:
        cs = busca.chunks(_paginas_em_ordem(corpus), modo)
    cj, cn, cv = _caminhos(ferramenta, modo)
    busca.gravar_indice(cj, modo, cs)
    cj.with_suffix(".tempo").write_text(f"{time.perf_counter() - t0:.3f}", encoding="utf-8")
    if motor in ("vetor", "hibrido"):
        try:
            emb = embed.obter(Path(ferramenta) / "modelos")
        except embed.ModeloError as e:
            raise PerguntasError(str(e))
        t1 = time.perf_counter()
        m = emb.passagens([c["texto"] for c in cs])
        np.save(cn, np.asarray(m, dtype=np.float32))
        cv.write_text(json.dumps({"segundos": time.perf_counter() - t1}), encoding="utf-8")
        ram.checar_pico()
    return len(cs)


def _indice(corpus, ferramenta, modo):
    cj = _caminhos(ferramenta, modo)[0]
    if not cj.exists():
        indexar(corpus, ferramenta, modo)
    return busca.ler_indice(cj)


def _montar(corpus, ferramenta, modo, motor, emb, mat=None):
    cs = _indice(corpus, ferramenta, modo)
    bm = busca.BM25([c["tokens"].split() for c in cs])
    if motor in ("vetor", "hibrido") and mat is None:
        cn = _caminhos(ferramenta, modo)[1]
        if not cn.exists():
            raise PerguntasError(f"falta o índice vetorial de {modo}: rode `indexar --chunk {modo} --busca {motor}` antes")
        mat = np.load(cn)

    def lembrar(lista):
        for c in lista:
            for p in c["paginas"]:
                consulta.rep.setdefault((c["doc"], p), c)
        return busca.paginas_distintas(lista)

    def por_bm25(q):
        return lembrar([cs[i] for i in bm.ranking(busca.tokens(q), 50)])

    def por_vetor(q):
        s = mat @ emb.consulta(q)
        top = np.argsort(-s, kind="stable")[:50]
        return lembrar([cs[int(i)] for i in top])

    def consulta(q):
        """Pages in order; `consulta.rep` keeps the chunk that brought each page."""
        consulta.rep = {}
        if motor == "bm25":
            return por_bm25(q)
        if motor == "vetor":
            return por_vetor(q)
        return busca.rrf([por_bm25(q), por_vetor(q)])
    consulta.rep = {}
    return consulta


def _com_rerank(consulta, rr):
    def f(q):
        pags = consulta(q)
        rep = consulta.rep
        saida = rerank.reordenar(rr, q, pags, lambda p: rep[p]["texto"])
        f.rep = rep
        return saida
    f.rep = {}
    return f


def _tamanho_e_tempo(ferramenta, modo, motor):
    cj, cn, cv = _caminhos(ferramenta, modo)
    tam = cj.stat().st_size
    seg = float(cj.with_suffix(".tempo").read_text()) if cj.with_suffix(".tempo").exists() else 0.0
    if motor in ("vetor", "hibrido"):
        tam += cn.stat().st_size
        seg += json.loads(cv.read_text())["segundos"]
    return tam, seg


def _carregar_lado(ev, nome="s4-dev.json"):
    p = Path(ev) / nome
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def avaliar(corpus, ev, ferramenta, base, split, motor, chunk=None, com_rerank=False):
    if split == "final":
        raise PerguntasError("avaliar não pontua o `final`; só `lab.py final` (uma vez)")
    if split != "dev":
        raise PerguntasError("--split precisa ser dev")
    if motor not in MOTORES:
        raise PerguntasError(f"--busca precisa ser um de {', '.join(MOTORES)}")
    if chunk is not None and chunk not in busca.MODOS:
        raise PerguntasError(f"--chunk precisa ser um de {', '.join(busca.MODOS)}")
    pj = Path(ev) / "perguntas" / "perguntas.jsonl"
    perguntas.exigir_sha(pj, Path(base) / "cadeias" / CADEIA / "STATE.md")
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    qs = [q for q in perguntas._jsonl(pj) if q["divisao"] == "dev"]
    emb = None
    if motor != "bm25":
        try:
            emb = embed.obter(Path(ferramenta) / "modelos")
        except embed.ModeloError as e:
            raise PerguntasError(str(e))
    rr = rerank.obter(Path(ferramenta) / "modelos") if com_rerank else None
    lado = _carregar_lado(ev, "s5-dev.json" if com_rerank else "s4-dev.json")
    for modo in ([chunk] if chunk else busca.MODOS):
        consulta = _montar(corpus, ferramenta, modo, motor, emb)
        if rr:
            consulta = _com_rerank(consulta, rr)
        for q in qs[:AQUECIMENTO]:
            consulta(q["pergunta"])
        linhas = []
        for q in qs:
            t0 = time.perf_counter()
            pags = consulta(q["pergunta"])
            dt = time.perf_counter() - t0
            ouro = perguntas.ouro(q["ancora"], paginas)
            h, m = busca.hit5(pags, ouro), busca.mrr10(pags, ouro)
            outro = 1 if (h == 0 and pags and pags[0][0] != q["doc"]) else 0
            linhas.append({"id": q["id"], "lingua": q["lingua"], "hit": h, "mrr": m, "outro": outro, "t": dt})
        tam, seg = _tamanho_e_tempo(ferramenta, modo, motor)
        lado[f"{modo}|{motor}"] = {"perguntas": linhas, "ram": ram.checar_pico(), "indexacao_s": seg, "tamanho": tam}
    Path(ev).mkdir(parents=True, exist_ok=True)
    if com_rerank:
        (Path(ev) / "s5-dev.json").write_text(json.dumps(lado, ensure_ascii=False, indent=1), encoding="utf-8")
        import s5
        return [s5.relatorio(ev)]
    (Path(ev) / "s4-dev.json").write_text(json.dumps(lado, ensure_ascii=False, indent=1), encoding="utf-8")
    saidas = [_relatorio_s4(ev, lado)]
    if motor == "bm25":
        saidas.append(_relatorio_s3(ev, lado))
    return saidas


def _soma(ls, k):
    return sum(l[k] for l in ls)


def _relatorio_s3(ev, lado):
    corpo = ["# S3 (dev, bm25): hit@5 e MRR@10 por chunking", ""]
    cfgs = [(m, lado[f"{m}|bm25"]) for m in busca.MODOS if f"{m}|bm25" in lado]
    n = len(cfgs[0][1]["perguntas"])
    corpo += [f"BM25 k1={busca.K1} b={busca.B}. n={n} perguntas do `dev`. Página = página física do PDF. `final` não foi tocado.", "",
              "| chunking | n | hit@5 | IC 95% Wilson | MRR@10 | falhas com top-1 do outro SRD |", "|---|---|---|---|---|---|"]
    ling, pico = [], 0
    for modo, c in cfgs:
        res = c["perguntas"]; k = _soma(res, "hit"); lo, hi = wilson(k, len(res))
        corpo.append(f"| {modo} | {len(res)} | {pct(k / len(res))} | [{pct(lo)}; {pct(hi)}] | {_soma(res, 'mrr') / len(res):.3f} | {_soma(res, 'outro')} |")
        pico = max(pico, c["ram"])
        for lg in ("en", "pt"):
            sub = [r for r in res if r["lingua"] == lg]
            ks = _soma(sub, "hit"); l2, h2 = wilson(ks, len(sub))
            ling.append(f"| {modo} | {lg} | {len(sub)} | {pct(ks / len(sub)) if sub else '-'} | [{pct(l2)}; {pct(h2)}] | {(_soma(sub, 'mrr') / len(sub)) if sub else 0:.3f} |")
    corpo += ["", "## `en` e `pt` à parte", "", "| chunking | língua | n | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|---|"] + ling
    corpo += ["", "Perguntas sem hit@5 cuja 1.ª página é do outro documento (5.1 vs 5.2.1):"]
    corpo += [f"- {m}: falhas com top-1 do outro SRD: {_soma(c['perguntas'], 'outro')}" for m, c in cfgs]
    corpo += ["", f"Pico de RAM: {pico / 2**20:.0f} MiB (teto 2,5 GiB). API não medida.", ""]
    out = Path(ev) / "s3-dev.md"
    out.write_text(com_veredito("\n".join(corpo)), encoding="utf-8")
    return out


def _relatorio_s4(ev, lado):
    corpo = ["# S4 (dev): chunking × busca, com tempo e memória", "",
             f"Limites da Q1 (só informação, valem no `final`): hit@5 ≥ {pct(metas.HIT5)}, p95 ≤ {str(metas.P95_S).replace('.', ',')} s, pico de RAM ≤ {str(metas.RAM_GIB).replace('.', ',')} GiB.",
             "Tempo por consulta = pergunta até o ranking de páginas (`time.perf_counter`, depois de 5 consultas de aquecimento não contadas), posto mais próximo. RAM = `ru_maxrss` do processo daquela configuração. RRF k = 60.", "",
             "| chunking | busca | n | hit@5 | IC 95% Wilson | MRR@10 | p50 (s) | p95 (s) | RAM (MiB) | indexação (s) | tamanho (MiB) | metas (hit@5 / p95 / RAM) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for chave in sorted(lado, key=lambda k: (busca.MODOS.index(k.split("|")[0]), MOTORES.index(k.split("|")[1]))):
        modo, motor = chave.split("|"); c = lado[chave]; res = c["perguntas"]
        n, k = len(res), _soma(res, "hit"); lo, hi = wilson(k, n)
        ts = [r["t"] for r in res]; p95 = percentil(ts, 95)
        sit = " / ".join([metas.situacao(k / n, metas.HIT5, True), metas.situacao(p95, metas.P95_S, False),
                          metas.situacao(c["ram"] / 2**30, metas.RAM_GIB, False)])
        corpo.append(f"| {modo} | {motor} | {n} | {pct(k / n)} | [{pct(lo)}; {pct(hi)}] | {_soma(res, 'mrr') / n:.3f} | "
                     f"{percentil(ts, 50):.4f} | {p95:.4f} | {c['ram'] / 2**20:.0f} | {c['indexacao_s']:.1f} | {c['tamanho'] / 2**20:.1f} | {sit} |")
    corpo += ["", "Modelo de vetor: multilingual-e5-small (118 M, MIT), ver `modelos/MODELOS.md`. API não medida.", ""]
    out = Path(ev) / "s4-dev.md"
    out.write_text(com_veredito("\n".join(corpo)), encoding="utf-8")
    return out


def ganho(ev, cfg_a, cfg_b, split):
    import ganho as g
    if split != "dev":
        raise PerguntasError("`ganho` só mede o dev")
    lado = _carregar_lado(ev)
    def chave(c):
        modo, _, motor = c.partition("+")
        k = f"{modo}|{motor}"
        if k not in lado:
            raise PerguntasError(f"configuração {c} não foi medida no dev (rode `avaliar --busca {motor} --chunk {modo}`)")
        return {r["id"]: r["hit"] for r in lado[k]["perguntas"]}
    a, b = chave(cfg_a), chave(cfg_b)
    ids = sorted(a)
    gan, lo, hi = g.bootstrap([a[i] for i in ids], [b[i] for i in ids])
    return (f"ganho hit@5 (B - A): {gan * 100:+.1f} pontos ({cfg_b} - {cfg_a})\n"
            f"IC 95%: [{lo * 100:+.1f}, {hi * 100:+.1f}] pontos, n={len(ids)}")
