"""Last step of round 2: `escolher-r2` and `final-r2`."""
import hashlib, json
from pathlib import Path
import perguntas, gasto, ram, rodada2, api_r2, escolha_r2, rerank_r2, gitcheck, metas, metas_r2, estimar
from ganho import bootstrap
from perguntas import PerguntasError
from relatorio import com_veredito, pct
from stats import wilson

FINAL_MD_SHA = "d549b294237047999365bf75d16766c74406fd5a31ffec10b67e6363c229afd5"
RELATORIOS = ("s2-r2-base.md", "s3-r2-embed.md", "s4-r2-chunker.md", "s5-r2-rerank.md")


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def escolher(ev2, ferramenta):
    f = Path(ev2) / "dev-r2.json"
    if not f.exists():
        raise PerguntasError("nada medido no dev r2: rode `avaliar-r2 --braco base` antes")
    todos = json.loads(f.read_text(encoding="utf-8"))
    nome = escolha_r2.melhor(todos)
    if nome is None:
        raise PerguntasError("nenhum braço do dev r2 cabe nos limites (83 perguntas, p95 e RSS)")
    d = todos[nome]
    instr = {}
    if nome.startswith("emb:") or (nome.startswith("llm:") and not nome.startswith("llm:local:")):
        instr["emb"] = _sha(api_r2._ab().INSTR_EMB.encode("utf-8"))
    if nome.startswith("rr:"):
        instr["rerank"] = _sha(api_r2._ab().INSTR_RERANK.encode("utf-8"))
    partes = nome.split(":")
    dados = {"braco": nome, "primeiro_estagio": d.get("primeiro"), "modelo": ":".join(partes[1:-1]) or None, "K": int(partes[-1]) if nome.startswith("rr:") else None,
             "pontuacao_dev": escolha_r2.pontuacao(d), "hit5_dev": escolha_r2.hit(d["perguntas"]), "hit5_dev_pt": escolha_r2.hit(d["perguntas"], "pt"),
             "regra": "maior 0,67 × hit@5 en + 0,33 × hit@5 pt entre os braços medidos nas 83 perguntas com p95 e RSS dentro dos limites; empate: menor p95, depois menor US$ por pergunta",
             "sha256_instrucao": instr, "sha256_relatorios": {n: _sha((Path(ev2) / n).read_bytes()) for n in RELATORIOS if (Path(ev2) / n).exists()}}
    Path(ferramenta).mkdir(parents=True, exist_ok=True)
    (Path(ferramenta) / "escolha-r2.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return dados


def _construir(e, corpus, ev1, ev2, ferramenta, cl):
    braco = e["braco"]
    if braco.startswith("rr:"):
        c1 = rerank_r2.construir(e["primeiro_estagio"], corpus, ev1, ev2, ferramenta, cl)
        return rerank_r2.com_rerank(c1, cl, corpus, e["modelo"], e["K"])
    return rerank_r2.construir(braco, corpus, ev1, ev2, ferramenta, cl)


def _estimativa(e, corpus, qs, guarda):
    n = len(qs) + rodada2.AQUECIMENTO
    qq = qs + qs[:rodada2.AQUECIMENTO]
    braco = e["braco"]
    if braco.startswith("rr:"):
        return rerank_r2.estimativa_rerank(corpus, e["modelo"], e["K"], n, guarda) + rerank_r2.estimativa_primeiro(e["primeiro_estagio"], qq, guarda)
    return rerank_r2.estimativa_primeiro(braco, qq, guarda)


def _precisa_api(e):
    return rerank_r2.precisa_api(e["primeiro_estagio"] if e["braco"].startswith("rr:") else e["braco"]) or e["braco"].startswith("rr:")


def final_r2(corpus, ev1, ev2, ferramenta, base):
    ev1, ev2, ferramenta = Path(ev1), Path(ev2), Path(ferramenta)
    saida = ev2 / "final-r2.md"
    if saida.exists():
        raise PerguntasError("final-r2.md já existe: o `final` da rodada 2 se pontua uma vez só; nada foi alterado")
    esc = ferramenta / "escolha-r2.json"
    if not esc.exists():
        raise PerguntasError("falta escolha-r2.json: rode `escolher-r2` e faça o commit antes")
    ab = ev2 / "final-r2-abortada.md"
    estado = Path(base) / "cadeias" / rodada2.CADEIA_R2 / "STATE.md"
    if ab.exists() and not (estado.exists() and "final-r2 nova tentativa:" in estado.read_text(encoding="utf-8")):
        raise PerguntasError("final-r2 abortou antes; só roda de novo com a linha `final-r2 nova tentativa:` escrita por um humano no STATE da rodada")
    try:
        sujo = gitcheck.alteracoes(ferramenta)
        no_commit = not sujo and gitcheck.no_ultimo_commit(ferramenta, "escolha-r2.json")
    except (gitcheck.GitError, OSError) as x:
        raise PerguntasError(f"não consegui ler o git da ferramenta: {x}")
    if sujo:
        raise PerguntasError("há alterações não commitadas na ferramenta: " + ", ".join(sujo[:10]))
    if not no_commit:
        raise PerguntasError("escolha-r2.json não está no último commit")
    perguntas.exigir_sha(rodada2._pj1(ev1), Path(base) / "cadeias" / rodada2.CADEIA_R1 / "STATE.md")
    fm = ev1 / "final.md"
    if not fm.exists() or _sha(fm.read_bytes()) != FINAL_MD_SHA:
        raise PerguntasError("o sha256 de final.md da rodada 1 não é o esperado; nada foi pontuado")
    e = json.loads(esc.read_text(encoding="utf-8"))
    usa_api = _precisa_api(e)
    qs = [q for q in perguntas._jsonl(rodada2._pj1(ev1)) if q["divisao"] == "final"]
    cl = None
    if usa_api:
        cl = api_r2.contexto(corpus, ev1, ev2, ferramenta, "final-r2", "S6", dev=False)
        est = _estimativa(e, corpus, qs, cl.guarda)
        print(f"estimativa do final-r2: US$ {est:.5f}")
        cl.guarda.pode_final(est)
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    try:
        esc_res = rodada2.medir(_construir(e, corpus, ev1, ev2, ferramenta, cl), qs, paginas)
        if e["braco"] == "base":
            base_res = esc_res
        else:
            base_res = rodada2.medir(rerank_r2.construir("base", corpus, ev1, ev2, ferramenta, cl), qs, paginas)
        pico = ram.checar_pico()
    except Exception as x:
        gasto_txt = "0,00000"
        try:
            gasto_txt = f"{gasto.Livro(ev2 / 'gasto.jsonl').gasto():.5f}"
        except Exception:
            pass
        ab.write_text(com_veredito(f"# final-r2 abortada\n\nMotivo: {type(x).__name__}: {x}\n\nUS$ gasto no livro da rodada: {gasto_txt}. Nenhuma pontuação foi impressa."), encoding="utf-8")
        raise
    texto = _texto(e, qs, base_res, esc_res, pico, ev2, cl)
    with open(saida, "x", encoding="utf-8") as f:
        f.write(com_veredito(texto))
    return saida


def _linha_ling(res, lg):
    sub = [r for r in res if r["lingua"] == lg]
    k = sum(r["hit"] for r in sub); lo, hi = wilson(k, len(sub))
    return f"| {lg} | {len(sub)} | {pct(k / len(sub))} | [{pct(lo)}; {pct(hi)}] | {sum(r['mrr'] for r in sub) / len(sub):.3f} |"


def _texto(e, qs, base_res, res, pico, ev2, cl):
    n = len(res); k = sum(r["hit"] for r in res); lo, hi = wilson(k, n)
    ts = [r["t"] for r in res]
    p50, p95 = rodada2._p(ts, 50), rodada2._p(ts, 95)
    pt_e = [r["hit"] for r in res if r["lingua"] == "pt"]
    pt_b = [r["hit"] for r in base_res if r["lingua"] == "pt"]
    g_all = bootstrap([r["hit"] for r in base_res], [r["hit"] for r in res])
    g_pt = bootstrap(pt_b, pt_e)
    kb = sum(r["hit"] for r in base_res)
    livro = gasto.Livro(Path(ev2) / "gasto.jsonl")
    est, real = rodada2.arm_gasto(livro, "final-r2")
    v = lambda g: "vence" if g[1] > 0 else "não separa"
    sit = metas_r2.situacao
    c = ["# final-r2: pontuação única das 100 perguntas do `final` (rodada 2)", "",
         f"Braço escolhido no `dev` (`escolha-r2.json`, no último commit): **{e['braco']}**" + (f" (1.º estágio `{e['primeiro_estagio']}`)" if e["braco"].startswith("rr:") else "") + ". Linha de base: `base` (pagina + hibrido, e5-small local).",
         "", "| medida | valor |", "|---|---|", f"| n | {n} |", f"| hit@5 | {pct(k / n)} ({k}/{n}) |", f"| IC 95% Wilson | [{pct(lo)}; {pct(hi)}] |",
         f"| MRR@10 | {sum(r['mrr'] for r in res) / n:.3f} |", f"| p50 (s), com toda ida e volta da API | {p50:.4f} |", f"| p95 (s), com toda ida e volta da API | {p95:.4f} |",
         f"| pico de RSS (MiB) | {pico / 2**20:.0f} |", f"| US$ real do `final-r2` (estimado {est:.5f}) | {real:.5f} |", f"| US$ da rodada (livro de gasto) | {livro.gasto():.5f} |",
         "", "## `en` e `pt` à parte", "", "| língua | n | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|", _linha_ling(res, "en"), _linha_ling(res, "pt"),
         "", "## Ganho sobre `base` (pareado, 10 000 reamostras, semente 20261221)", "",
         f"- geral: {g_all[0] * 100:+.1f} pontos, IC 95% [{g_all[1] * 100:+.1f}; {g_all[2] * 100:+.1f}]: {v(g_all)}",
         f"- `pt`: {g_pt[0] * 100:+.1f} pontos, IC 95% [{g_pt[1] * 100:+.1f}; {g_pt[2] * 100:+.1f}]: {v(g_pt)}",
         "`vence` só quando o limite inferior do IC é maior que 0.", "",
         "## Metas da Q1 (`metas_r2.py`)", "",
         f"- hit@5 ≥ {pct(metas_r2.HIT5)}: {sit(k / n, metas_r2.HIT5, True)}",
         f"- hit@5 `pt` ≥ {pct(metas_r2.PT_HIT5)}: {sit(sum(pt_e) / len(pt_e), metas_r2.PT_HIT5, True)}",
         f"- p95 ≤ {metas_r2.P95_S} s: {sit(p95, metas_r2.P95_S, False)}{' (p95 fora da meta)' if p95 > metas_r2.P95_S else ''}",
         f"- pico de RSS ≤ {metas_r2.RAM_GIB} GiB: {sit(pico / 2**30, metas_r2.RAM_GIB, False)}"]
    if kb != 67:
        c += ["", f"linha de base difere da rodada 1: {kb}/100"]
    c += ["", f"`base` neste `final`: {kb}/100 (rodada 1: 67/100)."]
    return "\n".join(c)
