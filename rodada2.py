"""Round 2: 33 new Portuguese questions in `dev`, the reviewer sample and the baseline."""
import csv, hashlib, json, random, re, time
from pathlib import Path
import perguntas, busca, ram, embed, metas, metas_r2
from perguntas import PerguntasError
from stats import wilson
from relatorio import com_veredito, pct

CADEIA_R1 = "rodada-1"
CADEIA_R2 = "rodada-2"
SEED_R2 = 20261222
N_R2 = 33
AQUECIMENTO = 2


def pastas(base):
    base = Path(base)
    return base / "evidence" / "lab-rag", base / "evidence" / "lab-rag-r2"


def _pj1(ev):
    return Path(ev) / "perguntas" / "perguntas.jsonl"


def sortear_r2(corpus, ev, ev2):
    brutas = perguntas._paginas_brutas(corpus)
    pool = sorted(k for k, t in brutas.items() if len(t.strip()) >= perguntas.MIN_CHARS)
    usadas = {(r["doc"], int(r["pagina"])) for r in perguntas._sorteio(ev)}
    paginas = perguntas.carregar_paginas(corpus)
    for l in perguntas._jsonl(_pj1(ev)):
        usadas.update(perguntas.ouro(l["ancora"], paginas))
    pool = [k for k in pool if k not in usadas]
    if len(pool) < N_R2:
        raise PerguntasError(f"só {len(pool)} páginas livres; preciso de {N_R2}")
    esc = random.Random(SEED_R2).sample(pool, N_R2)
    Path(ev2).mkdir(parents=True, exist_ok=True)
    with open(Path(ev2) / "sorteio-r2.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["n", "doc", "pagina", "lingua", "divisao"])
        for i, (d, p) in enumerate(esc):
            w.writerow([i + 1, d, p, "pt", "dev"])


def _sorteio_r2(ev2):
    try:
        with open(Path(ev2) / "sorteio-r2.csv", encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    except OSError:
        raise PerguntasError("falta sorteio-r2.csv: rode `sortear-r2`")


def _ler_r2(ev2):
    try:
        return perguntas._jsonl(Path(ev2) / "perguntas-r2-dev.jsonl")
    except (OSError, ValueError) as e:
        raise PerguntasError(f"perguntas-r2-dev.jsonl ilegível: {e}")


def conferir_r2(corpus, ev, ev2):
    sor = _sorteio_r2(ev2)
    ls = _ler_r2(ev2)
    if len(ls) != len(sor):
        raise PerguntasError(f"perguntas-r2-dev.jsonl tem {len(ls)} linhas; o sorteio tem {len(sor)}")
    paginas = perguntas.carregar_paginas(corpus)
    ouro_final = {}
    for l in perguntas._jsonl(_pj1(ev)):
        if l.get("divisao") == "final":
            for k in perguntas.ouro(l["ancora"], paginas):
                ouro_final.setdefault(k, l["id"])
    for l, s in zip(ls, sor):
        quem = f"r2q{int(s['n']):03d}"
        try:
            perguntas.checar_linha(l, s, paginas, "r2q")
            for k in perguntas.ouro(l["ancora"], paginas):
                if k in ouro_final:
                    raise PerguntasError(f"ouro compartilhado com a pergunta final {ouro_final[k]} ({k[0]} p.{k[1]})")
        except PerguntasError as e:
            raise PerguntasError(f"{quem}: {e}")
    sha = hashlib.sha256((Path(ev2) / "perguntas-r2-dev.jsonl").read_bytes()).hexdigest()
    return f"ok {len(ls)} (dev {len(ls)}; pt {len(ls)})", sha


def exigir_sha_r2(ev2, base):
    st = Path(base) / "cadeias" / CADEIA_R2 / "STATE.md"
    pj = Path(ev2) / "perguntas-r2-dev.jsonl"
    try:
        shas = re.findall(r"^perguntas-r2 sha256 ([0-9a-f]{64})\s*$", st.read_text(encoding="utf-8"), re.M)
        atual = hashlib.sha256(pj.read_bytes()).hexdigest()
    except OSError:
        raise PerguntasError("falta o STATE da cadeia ou perguntas-r2-dev.jsonl")
    if not shas or shas[-1] != atual:
        raise PerguntasError("sha256 de perguntas-r2-dev.jsonl difere do STATE (ou o STATE não tem a linha `perguntas-r2 sha256`)")


def amostra_revisor_r2(ev2):
    ls = _ler_r2(ev2)
    por_id = {l["id"]: l for l in ls}
    esc = random.Random(SEED_R2).sample([f"r2q{i:03d}" for i in range(1, N_R2 + 1)], 10)
    with open(Path(ev2) / "amostra-revisor-r2.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "pergunta", "resposta", "doc", "pagina", "veredito"])
        for i in esc:
            l = por_id[i]
            w.writerow([i, l["pergunta"], l["resposta"], l["doc"], l["pagina"], ""])


def fechar_revisor_r2(ev2):
    try:
        with open(Path(ev2) / "amostra-revisor-r2.csv", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        raise PerguntasError("falta amostra-revisor-r2.csv")
    for r in rows:
        if r["veredito"].strip() not in ("ok", "nao"):
            raise PerguntasError(f"amostra-revisor-r2.csv: veredito vazio ou inválido em {r['id']}")
    k = sum(1 for r in rows if r["veredito"].strip() == "ok")
    lo, hi = wilson(k, len(rows))
    return f"amostra revisor r2: {k}/{len(rows)} ok (IC 95% Wilson [{pct(lo)}; {pct(hi)}])"


def _p(xs, p):
    import math
    s = sorted(xs)
    return s[max(1, math.ceil(p / 100 * len(s))) - 1]


def perguntas_dev83(ev, ev2):
    """The 50 round-1 `dev` questions + the 33 new ones, in order."""
    return [q for q in perguntas._jsonl(_pj1(ev)) if q["divisao"] == "dev"] + _ler_r2(ev2)


def medir(consulta, qs, paginas):
    for q in qs[:AQUECIMENTO]:
        consulta(q["pergunta"])
    linhas = []
    for q in qs:
        t0 = time.perf_counter()
        pags = consulta(q["pergunta"])
        dt = time.perf_counter() - t0
        g = perguntas.ouro(q["ancora"], paginas)
        linhas.append({"id": q["id"], "lingua": q["lingua"], "hit": busca.hit5(pags, g), "mrr": busca.mrr10(pags, g), "t": dt})
    return linhas


def relatorio_braco(titulo, braco, d, extra=()):
    """Table shared by all arms: hit@5 with Wilson interval, MRR@10, en/pt, p50, p95, RSS."""
    res = d["perguntas"]; n = len(res); k = sum(r["hit"] for r in res); lo, hi = wilson(k, n)
    ts = [r["t"] for r in res]
    c = [f"# {titulo}", "", f"Braço `{braco}`. n={n} perguntas do `dev` (50 da rodada 1 + {N_R2} novas em pt). `final` não foi tocado.",
         f"Tempo = pergunta até o ranking de páginas, depois de {AQUECIMENTO} de aquecimento não contadas, posto mais próximo.", "",
         "| n | hit@5 | IC 95% Wilson | MRR@10 | p50 (s) | p95 (s) | RSS pico (MiB) |", "|---|---|---|---|---|---|---|",
         f"| {n} | {pct(k / n)} | [{pct(lo)}; {pct(hi)}] | {sum(r['mrr'] for r in res) / n:.3f} | {_p(ts, 50):.4f} | {_p(ts, 95):.4f}{' (p95 fora da meta)' if _p(ts, 95) > metas.P95_S else ''} | {d['ram'] / 2**20:.0f} |",
         "", "## `en` e `pt` à parte", "", "| língua | n | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|"]
    for lg in ("en", "pt"):
        sub = [r for r in res if r["lingua"] == lg]
        if not sub:
            continue
        ks = sum(r["hit"] for r in sub); l2, h2 = wilson(ks, len(sub))
        c.append(f"| {lg} | {len(sub)} | {pct(ks / len(sub))} | [{pct(l2)}; {pct(h2)}] | {sum(r['mrr'] for r in sub) / len(sub):.3f} |")
    c += ["", f"Metas da Q1 (só informação): hit@5 ≥ {pct(metas.HIT5)}; `pt` ≥ {pct(metas_r2.PT_HIT5)}; p95 ≤ {metas.P95_S} s; RSS ≤ {metas.RAM_GIB} GiB."]
    c += list(extra)
    return com_veredito("\n".join(c))


def _guardar(ev2, braco, d):
    p = Path(ev2) / "dev-r2.json"
    todos = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    todos[braco] = d
    p.write_text(json.dumps(todos, ensure_ascii=False, indent=1), encoding="utf-8")


def avaliar_base(corpus, ev, ev2, ferramenta, base, split):
    import avaliacao
    if split == "final":
        raise PerguntasError("avaliar-r2 não pontua o `final`; só `final-r2` (uma vez)")
    if split not in (None, "dev"):
        raise PerguntasError("--split precisa ser dev")
    perguntas.exigir_sha(_pj1(ev), Path(base) / "cadeias" / CADEIA_R1 / "STATE.md")
    exigir_sha_r2(ev2, base)
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    qs = perguntas_dev83(ev, ev2)
    emb = embed.obter(Path(ferramenta) / "modelos") if not embed.FACTORY else embed.FACTORY(None)
    consulta = avaliacao._montar(corpus, ferramenta, "pagina", "hibrido", emb)
    linhas = medir(consulta, qs, paginas)
    d = {"perguntas": linhas, "ram": ram.checar_pico(), "gasto_usd": 0.0}
    _guardar(ev2, "base", d)
    out = Path(ev2) / "s2-r2-base.md"
    out.write_text(relatorio_braco("S2 (rodada 2): linha de base pagina+hibrido, e5-small local", "base", d, ["Sem chamada paga (US$ 0)."]), encoding="utf-8")
    return out


def arm_gasto(livro, comando):
    """(estimated US$, real US$) of a command's calls, from the last state of each id in the ledger."""
    ultimo = {}
    for l in livro.linhas():
        if l.get("comando") == comando:
            ultimo[l["id"]] = l
    est = sum(l.get("usd_est", 0.0) for l in ultimo.values() if l["estado"] in ("fechada", "falhou", "reservada"))
    real = sum((l.get("usd_real", 0.0) if l["estado"] == "fechada" else l.get("usd_est", 0.0)) for l in ultimo.values() if l["estado"] in ("fechada", "falhou", "reservada"))
    return est, real


def relatorio_arms(titulo, prefixo, ev2, extra=(), tambem=()):
    """Table of all `<prefixo>...` arms in `dev-r2.json`, with the paired gain over `base`."""
    import ganho as g
    todos = json.loads((Path(ev2) / "dev-r2.json").read_text(encoding="utf-8"))
    arms = sorted(k for k in todos if k.startswith(prefixo)) + [t for t in tambem if t in todos]
    base = {r["id"]: r["hit"] for r in todos["base"]["perguntas"]} if "base" in todos else None
    n = len(todos[arms[0]]["perguntas"])
    c = [f"# {titulo}", "", f"n={n} perguntas do `dev` (50 da rodada 1 + {N_R2} novas em pt). `final` não foi tocado.",
         f"Tempo = pergunta até o ranking de páginas, com todas as idas e voltas da API, depois de {AQUECIMENTO} de aquecimento não contadas, posto mais próximo. RRF k = 60.",
         "Ganho sobre `base` = diferença de hit@5 pareada por pergunta, bootstrap percentil de 10 000 reamostras (semente 20261221); só informação.", "",
         "| braço | n | hit@5 | IC 95% Wilson | MRR@10 | p50 (s) | p95 (s) | RSS (MiB) | US$ estimado | US$ real | US$ por pergunta | ganho sobre `base` (pontos; IC 95%) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    ling = []
    for a in arms:
        d = todos[a]; res = d["perguntas"]; k = sum(r["hit"] for r in res); lo, hi = wilson(k, len(res)); ts = [r["t"] for r in res]
        if base and all(r["id"] in base for r in res):
            gan, gl, gh = g.bootstrap([base[r["id"]] for r in res], [r["hit"] for r in res])
            ganho_txt = f"{gan * 100:+.1f} [{gl * 100:+.1f}; {gh * 100:+.1f}]"
        else:
            ganho_txt = "sem `base`"
        c.append(f"| {a} | {len(res)} | {pct(k / len(res))} | [{pct(lo)}; {pct(hi)}] | {sum(r['mrr'] for r in res) / len(res):.3f} | {_p(ts, 50):.4f} | {_p(ts, 95):.4f}{' (p95 fora da meta)' if _p(ts, 95) > metas.P95_S else ''} | "
                 f"{d['ram'] / 2**20:.0f} | {d.get('usd_est', 0):.5f} | {d.get('usd_real', 0):.5f} | {d.get('usd_real', 0) / len(res):.6f} | {ganho_txt} |")
        for lg in ("en", "pt"):
            sub = [r for r in res if r["lingua"] == lg]
            if sub:
                ks = sum(r["hit"] for r in sub); l2, h2 = wilson(ks, len(sub))
                ling.append(f"| {a} | {lg} | {len(sub)} | {pct(ks / len(sub))} | [{pct(l2)}; {pct(h2)}] | {sum(r['mrr'] for r in sub) / len(sub):.3f} |")
    c += ["", "## `en` e `pt` à parte", "", "| braço | língua | n | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|---|"] + ling
    c += ["", f"Metas da Q1 (só informação): hit@5 ≥ {pct(metas.HIT5)}; `pt` ≥ {pct(metas_r2.PT_HIT5)}; p95 ≤ {metas.P95_S} s; RSS ≤ {metas.RAM_GIB} GiB."]
    c += list(extra)
    return com_veredito("\n".join(c))
