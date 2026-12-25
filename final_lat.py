"""Last step of the latency round: `escolher-lat` and `final-lat`."""
import hashlib, json, re, subprocess
from pathlib import Path
import perguntas, gasto, ram, avaliacao, rodada2, rodada_lat, escolha_lat, gitcheck, metas_lat, embed
from ganho import bootstrap
from perguntas import PerguntasError
from relatorio import com_veredito, pct
from stats import wilson

PERGUNTAS_SHA = "5109fc236b00cfa175e41b5530b5f4d49144998825a20f13eb72a30a724eaf7a"
FINAL_R2_SHA = "c1002ac55bbae7cc909ac86108a990c1e23b67eaa1bf14c8e0e964841a50430e"
SEM_BRACO = "nenhum braço passa a regra do dev"


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout


def escolher_lat(base):
    """Reads only `dev-lat.json`, chooses, writes and commits `escolha-lat.json`."""
    ev1, ev2, evl = rodada_lat.pastas(base)
    ferramenta = Path(base) / "tools" / "lab-rag"
    todos = rodada_lat.ler_dev(evl)
    if not todos:
        raise PerguntasError("nada medido no dev-lat.json: rode `lat-s1` antes")
    nome = escolha_lat.escolher(todos)
    alvo = ferramenta / "escolha-lat.json"
    if nome is None:
        alvo.write_text(json.dumps({"braco": None, "mensagem": SEM_BRACO}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(SEM_BRACO)
        _comitar(ferramenta, "escolha-lat.json", "escolha-lat.json: nenhum braço passa a regra do dev")
        return None
    d = todos[nome]
    dados = {"braco": nome, "conexao": d.get("conexao", "persistente"), "hit5_dev": escolha_lat.hit(d), "hit5_dev_pt": escolha_lat.hit(d, "pt"),
             "p95_dev_s": escolha_lat.p95(d), "ram_dev_mib": d["ram"] / 2**20, "usd_por_pergunta": escolha_lat.usd_pergunta(d),
             "regra": f"menor p95 entre os braços a frio com hit@5 ≥ {metas_lat.HIT5_DEV}/83, `pt` ≥ {metas_lat.PT_DEV}/50, p95 ≤ {metas_lat.P95_DEV_S} s e RSS ≤ {metas_lat.RAM_GIB} GiB; empate: menor US$ por pergunta",
             "sha256_dev_lat": _sha(Path(evl) / "dev-lat.json")}
    alvo.write_text(json.dumps(dados, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"escolha: {nome} (p95 do dev {dados['p95_dev_s']:.4f} s)")
    _comitar(ferramenta, "escolha-lat.json", f"escolha-lat.json: {nome} (dev: hit {dados['hit5_dev']}/83, p95 {dados['p95_dev_s']:.3f} s)")
    return dados


def _comitar(ferramenta, arq, msg):
    try:
        _git(ferramenta, "add", arq)
        _git(ferramenta, "commit", "-q", "-m", msg)
    except (subprocess.CalledProcessError, OSError) as x:
        raise PerguntasError(f"não consegui comitar {arq}: {getattr(x, 'stderr', x)}")


def _estado(base):
    return Path(base) / "cadeias" / rodada_lat.CADEIA / "STATE.md"


def _f01(ev2):
    """Round 2 numbers, for reference only: not paired."""
    t = (Path(ev2) / "final-r2.md").read_text(encoding="utf-8")
    g = lambda r: (re.search(r, t) or [None, "?"])[1]
    return {"hit5": g(r"\| hit@5 \| (.+?) \|"), "p50": g(r"\| p50 \(s\)[^|]*\| (.+?) \|"), "p95": g(r"\| p95 \(s\)[^|]*\| (.+?) \|")}


def final_lat(base):
    base = Path(base)
    ev1, ev2, evl = rodada_lat.pastas(base)
    ferramenta, corpus = base / "tools" / "lab-rag", base / "corpus-rpg"
    saida, ab = Path(evl) / "final-lat.md", Path(evl) / "final-lat-abortada.md"
    if saida.exists():
        raise PerguntasError("final-lat.md já existe: o `final` se pontua uma vez só; nada foi alterado")
    if ab.exists():
        st = _estado(base)
        if not (st.exists() and re.search(r"^final-lat nova tentativa:", st.read_text(encoding="utf-8"), re.M)):
            raise PerguntasError("final-lat abortou antes; só roda de novo com a linha `final-lat nova tentativa:` escrita por um humano no STATE da rodada")
    esc = ferramenta / "escolha-lat.json"
    if not esc.exists():
        raise PerguntasError("falta escolha-lat.json: rode `escolher-lat` antes")
    try:
        sujo = gitcheck.alteracoes(ferramenta)
        no_commit = not sujo and gitcheck.no_ultimo_commit(ferramenta, "escolha-lat.json")
    except (gitcheck.GitError, OSError) as x:
        raise PerguntasError(f"não consegui ler o git da ferramenta: {x}")
    if sujo:
        raise PerguntasError("há alterações não commitadas na ferramenta: " + ", ".join(sujo[:10]))
    if not no_commit:
        raise PerguntasError("escolha-lat.json não está no último commit")
    pj = rodada2._pj1(ev1)
    if not Path(pj).exists() or _sha(pj) != PERGUNTAS_SHA:
        raise PerguntasError("o sha256 de perguntas.jsonl não é o esperado; nada foi pontuado")
    fr2 = Path(ev2) / "final-r2.md"
    if not fr2.exists() or _sha(fr2) != FINAL_R2_SHA:
        raise PerguntasError("o sha256 de final-r2.md não é o esperado; nada foi pontuado")
    import api_braco
    try:
        api_braco.ambiente()
    except api_braco.ApiError as x:
        raise PerguntasError(str(x))
    e = json.loads(esc.read_text(encoding="utf-8"))
    if not e.get("braco"):
        raise PerguntasError(SEM_BRACO)
    spec = rodada_lat.ler_braco(e["braco"])
    c = rodada_lat.contexto(base, "final-lat", "S6", rodada_lat._modelos([e["braco"]]), dev=False, persistente=e.get("conexao") != "nova")
    qs = [q for q in perguntas._jsonl(pj) if q["divisao"] == "final"]
    paginas = perguntas.carregar_paginas(corpus)
    n_chamadas = len(qs) + rodada2.AQUECIMENTO
    est = rodada_lat.estimar_braco(spec, c.guarda.precos, n_chamadas)
    with rodada_lat.trava_paga(evl):
        rodada_lat.abrir_cliente(c, e.get("conexao") != "nova")
        rodada_lat.anunciar(c, "S6", est, dev=False)
        try:
            ram.checar_inicio()
            f = rodada_lat.consulta_lat(c, e["braco"], spec)
            c.cl.sender = c.sender_nova if e.get("conexao") == "nova" else c.sender_pers
            c.guarda.comando = "final-lat"
            res = rodada_lat.medir_lat(f, c.cl, qs, paginas, "não")
            base_res = _medir_base(c, qs, paginas)
            pico = ram.checar_pico()
        except Exception as x:
            try:
                gasto_txt = f"{c.guarda.livro.gasto():.5f}"
            except Exception:
                gasto_txt = "?"
            ab.write_text(com_veredito(f"# final-lat abortada\n\nMotivo: {type(x).__name__}: {x}\n\nUS$ gasto no livro da cadeia: {gasto_txt}. Nenhuma pontuação foi impressa."), encoding="utf-8")
            raise
        est_real = rodada2.arm_gasto(c.guarda.livro, "final-lat")
        texto = _texto(e, spec, res, base_res, pico, est_real, c.guarda.livro, _f01(ev2))
        print(f"real S6: US$ {rodada_lat.real_slice(c, 'S6'):.4f}")
    with open(saida, "x", encoding="utf-8") as fh:
        fh.write(com_veredito(texto))
    with open(Path(evl) / "final-lat.jsonl", "w", encoding="utf-8") as fh:
        for r in res:
            fh.write(json.dumps({k: v for k, v in r.items() if k != "pos1"}, ensure_ascii=False) + "\n")
    return saida


def _medir_base(c, qs, paginas):
    """`base` (`pagina` + `hibrido`, local e5-small), for the paired gain; US$ 0."""
    emb = embed.FACTORY(None) if embed.FACTORY else embed.obter(Path(c.ferramenta) / "modelos")
    c1 = avaliacao._montar(c.corpus, c.ferramenta, "pagina", "hibrido", emb)
    g = lambda q: (c1(q), {"t_emb": 0.0, "t_1o": 0.0, "t_rr": 0.0, "primeiro": []})
    return rodada_lat.medir_lat(g, None, qs, paginas, "não")


def _linha_ling(res, lg):
    sub = [r for r in res if r["lingua"] == lg]
    k = sum(r["hit"] for r in sub); lo, hi = wilson(k, len(sub))
    return f"| {lg} | {len(sub)} | {k}/{len(sub)} | {pct(k / len(sub))} | [{pct(lo)}; {pct(hi)}] | {sum(r['mrr'] for r in sub) / len(sub):.3f} |"


def _texto(e, spec, res, base_res, pico, est_real, livro, f01):
    n = len(res); k = sum(r["hit"] for r in res); lo, hi = wilson(k, n)
    p = lambda campo, q: rodada2._p([r[campo] for r in res], q)
    pt_k = sum(r["hit"] for r in res if r["lingua"] == "pt"); pt_n = sum(1 for r in res if r["lingua"] == "pt")
    g_all = bootstrap([r["hit"] for r in base_res], [r["hit"] for r in res])
    g_pt = bootstrap([r["hit"] for r in base_res if r["lingua"] == "pt"], [r["hit"] for r in res if r["lingua"] == "pt"])
    kb = sum(r["hit"] for r in base_res)
    v = lambda g: "vence" if g[1] > 0 else "não separa"
    sn = lambda ok: "sim" if ok else "não"
    est, real = est_real
    p95 = p("t", 95)
    c = ["# final-lat: pontuação única das 100 perguntas do `final` (cadeia de latência)", "",
         f"Braço escolhido no `dev` (`escolha-lat.json`, no último commit): **{e['braco']}** (conexão {e.get('conexao', 'persistente')}). Rodada a frio: sem cache de pergunta nem de resultado, 2 aquecimentos não contados, posto mais próximo. Linha de base: `base` (pagina + hibrido, e5-small local).",
         "", "| medida | valor |", "|---|---|", f"| n | {n} |", f"| hit@5 | {pct(k / n)} ({k}/{n}) |", f"| IC 95% Wilson | [{pct(lo)}; {pct(hi)}] |",
         f"| `pt` | {pt_k}/{pt_n} |", f"| `en` | {k - pt_k}/{n - pt_n} |", f"| MRR@10 | {sum(r['mrr'] for r in res) / n:.3f} |",
         f"| p50 / p95 total (s) | {p('t', 50):.4f} / {p95:.4f} |", f"| p50 / p95 `t_emb` (s) | {p('t_emb', 50):.4f} / {p('t_emb', 95):.4f} |",
         f"| p50 / p95 `t_1o` (s), inclui `t_emb` | {p('t_1o', 50):.4f} / {p('t_1o', 95):.4f} |", f"| p50 / p95 `t_rr` (s) | {p('t_rr', 50):.4f} / {p('t_rr', 95):.4f} |",
         f"| pico de RSS (MiB) | {pico / 2**20:.0f} |", f"| US$ estimado do `final-lat` | {est:.5f} |", f"| US$ real do `final-lat` | {real:.5f} |", f"| US$ da cadeia (livro de gasto) | {livro.gasto():.5f} |",
         "", "## `en` e `pt` à parte", "", "| língua | n | acertos | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|---|", _linha_ling(res, "en"), _linha_ling(res, "pt"),
         "", "## Ganho sobre `base` (pareado, 10 000 reamostras, semente 20261221)", "",
         f"- geral: {g_all[0] * 100:+.1f} pontos, IC 95% [{g_all[1] * 100:+.1f}; {g_all[2] * 100:+.1f}]: {v(g_all)}",
         f"- `pt`: {g_pt[0] * 100:+.1f} pontos, IC 95% [{g_pt[1] * 100:+.1f}; {g_pt[2] * 100:+.1f}]: {v(g_pt)}",
         "`vence` só quando o limite inferior do IC é maior que 0.", f"`base` neste `final`: {kb}/100 (rodada 1: 67/100).", "",
         "## F-01, só para referência (rodada 2, `final-r2.md`; não é pareado)", "",
         f"- hit@5: {f01['hit5']}; p50 {f01['p50']} s; p95 {f01['p95']} s (braço `rr:Qwen/Qwen3-Reranker-4B:20` sobre `Qwen3-Embedding-8B` vetor, página inteira).", "",
         "## Metas (`metas_lat.py`)", "",
         f"p95 ≤ 2,0 s: {sn(p95 <= metas_lat.P95_S)}", f"hit@5 ≥ 90/100: {sn(k >= metas_lat.HIT5_FINAL)}",
         f"pt ≥ 29/33: {sn(pt_k >= metas_lat.PT_FINAL)}", f"RSS ≤ 1,5 GiB: {sn(pico / 2**30 <= metas_lat.RAM_GIB)}"]
    return "\n".join(c)
