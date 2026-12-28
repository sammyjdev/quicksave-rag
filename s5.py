"""Round 1: reranker on dev, answers with citations, the choice and `final`."""
import gc, json, time
from pathlib import Path
import perguntas, busca, ram, embed, rerank, gerar, resposta, metas, avaliacao, gitcheck, ganho as g
from perguntas import PerguntasError
from stats import wilson
from relatorio import com_veredito, pct
from escolha import escolher

CADEIA = avaliacao.CADEIA
BRACOS = ("extrativo", "local")


def _num(x):
    return str(x).replace(".", ",")


def _medidas(res):
    n, k = len(res), sum(r["hit"] for r in res)
    ts = [r["t"] for r in res]
    return {"n": n, "k": k, "mrr": sum(r["mrr"] for r in res) / n,
            "p50": avaliacao.percentil(ts, 50), "p95": avaliacao.percentil(ts, 95)}


def _linha_busca(rotulo, c):
    m = _medidas(c["perguntas"]); lo, hi = wilson(m["k"], m["n"])
    return (f"| {rotulo} | {m['n']} | {pct(m['k'] / m['n'])} | [{pct(lo)}; {pct(hi)}] | {m['mrr']:.3f} | "
            f"{m['p50']:.4f} | {m['p95']:.4f} | {c['ram'] / 2**20:.0f} |")


def _stats_bracos(rows):
    saida = {}
    for b in BRACOS:
        rs = [r for r in rows if r["braco"] == b]
        saida[b] = {"n": len(rs), "certa": sum(r["certa"] for r in rs), "inventada": sum(r["inventada"] for r in rs),
                    "sem": sum(r["sem_citacao"] for r in rs), "t": [r["t"] for r in rs]}
    return saida


def _tabela_bracos(st, ram_por_braco):
    L = ["| braço | n | citação certa | citação inventada | sem citação | p50 (s) | p95 (s) | RAM (MiB) |", "|---|---|---|---|---|---|---|---|"]
    for b in BRACOS:
        s = st[b]
        L.append(f"| {b} | {s['n']} | {s['certa']} ({pct(s['certa'] / s['n'])}) | {s['inventada']} ({pct(s['inventada'] / s['n'])}) | "
                 f"{s['sem']} | {avaliacao.percentil(s['t'], 50):.3f} | {avaliacao.percentil(s['t'], 95):.3f} | {ram_por_braco[b] / 2**20:.0f} |")
    return L


def relatorio(ev):
    ev = Path(ev)
    l4, l5 = avaliacao._carregar_lado(ev, "s4-dev.json"), avaliacao._carregar_lado(ev, "s5-dev.json")
    rp = ev / "s5-resp.json"
    resp = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
    c = ["# S5 (dev): reranker e respostas com citação", "",
         "Tempo = pergunta até o resultado (`time.perf_counter`, depois de 5 consultas de aquecimento não contadas), posto mais próximo. RAM = `ru_maxrss` do processo. `final` não foi tocado.", ""]
    if l5:
        c += ["## Reranker bge-reranker-base nas 20 primeiras páginas (sem × com)", "",
              "| configuração | rerank | n | hit@5 | IC 95% Wilson | MRR@10 | p50 (s) | p95 (s) | RAM (MiB) |", "|---|---|---|---|---|---|---|---|---|"]
        for chave in sorted(l5):
            modo, motor = chave.split("|")
            if chave in l4:
                c.append(_linha_busca(f"{modo} {motor}", l4[chave]).replace("| ", "| ", 1).replace(" | ", " | sem | ", 1))
            else:
                c.append(f"| {modo} {motor} | sem | - | - | - | - | - | - | - |")
            c.append(_linha_busca(f"{modo} {motor}", l5[chave]).replace(" | ", " | com | ", 1))
        c.append("")
    if resp:
        c += ["## Respostas (até 80 palavras, citação `[doc p.n]`)", ""]
        for chave in sorted(resp):
            r = resp[chave]
            c += [f"Configuração `{chave}` (n={r['bracos']['extrativo']['n']}).", ""]
            c += _tabela_bracos(r["bracos"], r["ram"]) + [""]
        c += ["`citação certa`: cita uma página do ouro. `citação inventada`: cita página fora do contexto que o braço recebeu. A métrica é a página, não o conteúdo da resposta.", ""]
    c += ["API não medida.", ""]
    out = ev / "s5-dev.md"
    out.write_text(com_veredito("\n".join(c)), encoding="utf-8")
    return out


def _preparar(corpus, ev, ferramenta, base, split, motor, chunk, com_rerank):
    if split == "final":
        raise PerguntasError("só `lab.py final` pontua o `final` (uma vez)")
    if split != "dev":
        raise PerguntasError("--split precisa ser dev")
    if motor not in avaliacao.MOTORES or chunk not in busca.MODOS:
        raise PerguntasError("responder precisa de --chunk pagina|fixo|secao e --busca bm25|vetor|hibrido")
    pj = Path(ev) / "perguntas" / "perguntas.jsonl"
    perguntas.exigir_sha(pj, Path(base) / "cadeias" / CADEIA / "STATE.md")
    ram.checar_inicio()
    return pj


def _consulta(corpus, ferramenta, chunk, motor, com_rerank):
    emb = embed.obter(Path(ferramenta) / "modelos") if motor != "bm25" else None
    c = avaliacao._montar(corpus, ferramenta, chunk, motor, emb)
    if com_rerank:
        c = avaliacao._com_rerank(c, rerank.obter(Path(ferramenta) / "modelos"))
    return c


def _contextos(qs, consulta):
    for q in qs[:avaliacao.AQUECIMENTO]:
        consulta(q["pergunta"])
    saida = []
    for q in qs:
        t0 = time.perf_counter()
        pags = consulta(q["pergunta"])
        dt = time.perf_counter() - t0
        saida.append({"q": q, "pags": pags, "rep": dict(getattr(consulta, "rep", {})), "t_ret": dt})
    return saida


def _bracos(ctxs, paginas, modelos):
    """Generates the answers of both arms. Returns (rows, RAM of the extractive arm, RAM of the local arm)."""
    rows = []
    def linha(c, braco, resp, ctx_pags, dt):
        ouro = perguntas.ouro(c["q"]["ancora"], paginas)
        r = {"id": c["q"]["id"], "braco": braco, "resposta": resp, "t": c["t_ret"] + dt}
        r.update(resposta.avaliar_citacoes(resp, ctx_pags, ouro))
        rows.append(r)
    for c in ctxs:
        t0 = time.perf_counter()
        if c["pags"]:
            ch = c["rep"][c["pags"][0]]
            resp = resposta.extrativo([ch], c["q"]["pergunta"])
            ctx = [(ch["doc"], p) for p in ch["paginas"]]
        else:
            resp, ctx = "sem resultado", []
        linha(c, "extrativo", resp, ctx, time.perf_counter() - t0)
    ram_ext = ram.checar_pico()
    gc.collect()
    gen = gerar.obter(Path(modelos))
    for c in ctxs:
        top = c["pags"][:5]
        t0 = time.perf_counter()
        resp = resposta.limitar(gen.gerar(resposta.prompt_local(c["q"]["pergunta"], [(p, c["rep"][p]["texto"]) for p in top]))) if top else "sem resultado"
        linha(c, "local", resp, top, time.perf_counter() - t0)
    return rows, ram_ext, ram.checar_pico()


def responder(corpus, ev, ferramenta, base, split, motor, chunk, com_rerank=False):
    pj = _preparar(corpus, ev, ferramenta, base, split, motor, chunk, com_rerank)
    paginas = perguntas.carregar_paginas(corpus)
    qs = [q for q in perguntas._jsonl(pj) if q["divisao"] == "dev"]
    consulta = _consulta(corpus, ferramenta, chunk, motor, com_rerank)
    ctxs = _contextos(qs, consulta)
    del consulta
    gc.collect()
    rows, r1, r2 = _bracos(ctxs, paginas, Path(ferramenta) / "modelos")
    ev = Path(ev); ev.mkdir(parents=True, exist_ok=True)
    (ev / "s5-respostas-dev.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    rp = ev / "s5-resp.json"
    resp = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
    resp[f"{chunk}|{motor}|{'com' if com_rerank else 'sem'} rerank"] = {"bracos": _stats_bracos(rows), "ram": {"extrativo": r1, "local": r2}}
    rp.write_text(json.dumps(resp, ensure_ascii=False, indent=1), encoding="utf-8")
    return [relatorio(ev)]


def escolher_cmd(ev, ferramenta):
    ev = Path(ev)
    cands = []
    for arq, rr in (("s4-dev.json", False), ("s5-dev.json", True)):
        for chave, c in avaliacao._carregar_lado(ev, arq).items():
            modo, motor = chave.split("|"); m = _medidas(c["perguntas"])
            cands.append({"chunk": modo, "busca": motor, "rerank": rr, "hit5": m["k"] / m["n"], "p95": m["p95"], "ram": c["ram"]})
    if not cands:
        raise PerguntasError("nada medido no dev: rode `avaliar` antes")
    e = escolher(cands)
    if e is None:
        raise PerguntasError(f"nenhuma configuração do dev cabe nos limites (p95 ≤ {metas.P95_S} s, RAM ≤ {metas.RAM_GIB} GiB)")
    import hashlib
    sha = {n: hashlib.sha256((ev / n).read_bytes()).hexdigest() for n in ("s3-dev.md", "s4-dev.md", "s5-dev.md") if (ev / n).exists()}
    dados = {"chunk": e["chunk"], "busca": e["busca"], "rerank": e["rerank"], "hit5_dev": e["hit5"], "p95_dev_s": e["p95"],
             "ram_dev_bytes": e["ram"], "regra": "maior hit@5 do dev com p95 e RAM dentro da Q1; empate: menor p95", "sha256": sha}
    Path(ferramenta).mkdir(parents=True, exist_ok=True)
    (Path(ferramenta) / "escolha.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return e


def _rodar(qs, consulta, paginas):
    for q in qs[:avaliacao.AQUECIMENTO]:
        consulta(q["pergunta"])
    res = []
    for q in qs:
        t0 = time.perf_counter()
        pags = consulta(q["pergunta"])
        dt = time.perf_counter() - t0
        ouro = perguntas.ouro(q["ancora"], paginas)
        res.append({"id": q["id"], "lingua": q["lingua"], "hit": busca.hit5(pags, ouro), "mrr": busca.mrr10(pags, ouro), "t": dt})
    return res


def final(corpus, ev, ferramenta, base):
    ev, ferramenta = Path(ev), Path(ferramenta)
    saida = ev / "final.md"
    if saida.exists():
        raise PerguntasError("final.md já existe: o `final` se pontua uma vez só; nada foi alterado")
    esc = ferramenta / "escolha.json"
    if not esc.exists():
        raise PerguntasError("falta escolha.json: rode `escolher` e faça o commit antes")
    try:
        sujo = gitcheck.alteracoes(ferramenta)
        no_commit = not sujo and gitcheck.no_ultimo_commit(ferramenta, "escolha.json")
    except (gitcheck.GitError, OSError) as e:
        raise PerguntasError(f"não consegui ler o git da ferramenta: {e}")
    if sujo:
        raise PerguntasError("há alterações não commitadas na ferramenta: " + ", ".join(sujo[:10]))
    if not no_commit:
        raise PerguntasError("escolha.json não está no último commit")
    e = json.loads(esc.read_text(encoding="utf-8"))
    pj = ev / "perguntas" / "perguntas.jsonl"
    perguntas.exigir_sha(pj, Path(base) / "cadeias" / CADEIA / "STATE.md")
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    qs = [q for q in perguntas._jsonl(pj) if q["divisao"] == "final"]
    base_res = _rodar(qs, _consulta(corpus, ferramenta, "pagina", "bm25", False), paginas)
    cons = _consulta(corpus, ferramenta, e["chunk"], e["busca"], e["rerank"])
    esc_res = _rodar(qs, cons, paginas)
    ram_busca = ram.checar_pico()
    ctxs = _contextos(qs, cons)
    del cons
    gc.collect()
    rows, r1, r2 = _bracos(ctxs, paginas, ferramenta / "modelos")
    c = _texto_final(e, qs, base_res, esc_res, ram_busca, rows, {"extrativo": r1, "local": r2})
    ev.mkdir(parents=True, exist_ok=True)
    with open(saida, "x", encoding="utf-8") as f:
        f.write(com_veredito(c))
    (ev / "s5-respostas-final.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return saida


def _texto_final(e, qs, base_res, esc_res, ram_busca, rows, rams):
    n = len(esc_res); m = _medidas(esc_res); lo, hi = wilson(m["k"], n)
    cfg = f"{e['chunk']}+{e['busca']}" + (" + rerank" if e["rerank"] else "")
    gan, glo, ghi = g.bootstrap([r["hit"] for r in base_res], [r["hit"] for r in esc_res])
    sit_h = metas.situacao(m["k"] / n, metas.HIT5, True)
    sit_p = metas.situacao(m["p95"], metas.P95_S, False)
    sit_r = metas.situacao(ram_busca / 2**30, metas.RAM_GIB, False)
    L = ["# Final: pontuação única das 100 perguntas do `final`", "",
         f"Configuração escolhida no dev (`escolha.json`, no último commit): **{cfg}**. Linha de base: pagina+bm25. Sementes e regras como no plano; página = página física do PDF.", "",
         "| medida | valor |", "|---|---|",
         f"| hit@5 | {pct(m['k'] / n)} ({m['k']}/{n}) |",
         f"| IC 95% Wilson | [{pct(lo)}; {pct(hi)}] |",
         f"| MRR@10 | {m['mrr']:.3f} |",
         f"| p50 de recuperação (s) | {m['p50']:.4f} |",
         f"| p95 de recuperação (s) | {m['p95']:.4f} |",
         f"| pico de RAM da recuperação (MiB) | {ram_busca / 2**20:.0f} (medido antes de carregar o gerador) |", "",
         "## `en` e `pt` à parte", "", "| língua | n | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|"]
    for lg in ("en", "pt"):
        sub = [r for r in esc_res if r["lingua"] == lg]
        if sub:
            ms = _medidas(sub); l2, h2 = wilson(ms["k"], len(sub))
            L.append(f"| {lg} | {len(sub)} | {pct(ms['k'] / len(sub))} | [{pct(l2)}; {pct(h2)}] | {ms['mrr']:.3f} |")
    L += ["", "## Ganho sobre a linha de base (pareado, 10.000 reamostras, semente 20261221)", "",
          f"ganho hit@5 (B - A): {gan * 100:+.1f} pontos (B = {cfg}, A = pagina+bm25)".replace(".", ","),
          f"IC 95%: [{glo * 100:+.1f}, {ghi * 100:+.1f}] pontos, n={n}".replace(".", ","), "",
          f"Situação do ganho: {'vence' if glo > 0 else 'não separa'} (`vence` só se o limite inferior do IC for maior que 0).", "",
          "## Metas da Q1 (lidas de `metas.py`)", "",
          f"- hit@5 ≥ {pct(metas.HIT5)}: {sit_h}",
          f"- p95 ≤ {_num(metas.P95_S)} s: {sit_p}",
          f"- pico de RAM ≤ {_num(metas.RAM_GIB)} GiB: {sit_r}", "",
          "## Respostas com citação (dois braços)", ""]
    L += _tabela_bracos(_stats_bracos(rows), rams)
    L += ["", "`citação certa`: cita uma página do ouro. `citação inventada`: cita página fora do contexto que o braço recebeu. A métrica é a página, não o conteúdo da resposta. API não medida.", ""]
    return "\n".join(L)
