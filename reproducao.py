"""`lab.py reproduzir-dev`: redoes the dev check at US$ 0, read-only (no key, no network, no writes outside `--saida`).
Level 1: the hits of each arm recomputed from the stored items against the tables. Level 2: the `base` arm recomputed locally.
Level 3: the latency arm with cache, recomputed from the query cache. The rest cannot be redone at US$ 0 and is listed."""
import hashlib, json, re, time
from pathlib import Path
import perguntas, busca, ram, embed, rodada2, ganho as ganho_mod
import registro
from registro import RegistroError
from relatorio import pct

RELOGIO = time.monotonic
PALPITE_MIN = 15
TABELAS = ("s2-r2-base.md", "s3-r2-embed.md", "s4-r2-chunker.md", "s5-r2-rerank.md")
DEV = "evidence/lab-rag-r2/dev-r2.json"


def chave_cache(braco, q):
    return hashlib.sha256(f"{braco}\n{q}".encode()).hexdigest()


def _pontos(x):
    t = f"{round(x * 100, 1):.1f}".replace(".", ",")
    return ("+" + t) if round(x * 100, 1) > 0 else ("0,0" if t in ("-0,0", "0,0") else t)


def _num(txt):
    return float(txt.strip().rstrip("%").replace(",", "."))


def _tabelas(ev2):
    """{arm: [hit@5 in %, ...]} read from the summary lines of the tables (the per-language ones are left out)."""
    achados = {}
    for nome in TABELAS:
        for l in (Path(ev2) / nome).read_text(encoding="utf-8").splitlines():
            if not l.startswith("|"):
                continue
            c = [x.strip() for x in l.strip().strip("|").split("|")]
            if len(c) >= 3 and c[0].isdigit() and c[1].endswith("%") and nome == "s2-r2-base.md":
                achados.setdefault("base", []).append(_num(c[1]))
            elif len(c) >= 3 and c[1].isdigit() and c[2].endswith("%"):
                achados.setdefault(c[0], []).append(_num(c[2]))
    return achados


def _linha_r2(lab):
    achadas = [json.loads(l.decode("utf-8")) for l in registro._linhas(Path(lab) / "registro.jsonl")]
    achadas = [r for r in achadas if r.get("tipo", "registro") == "registro" and DEV in r.get("arquivos", {})]
    if not achadas:
        raise RegistroError(f"o registro não tem linha que cite {DEV}")
    return achadas[-1]


def nivel1(base, braco, ganho_reg):
    ev2 = Path(base) / "evidence" / "lab-rag-r2"
    dev = json.loads((ev2 / "dev-r2.json").read_text(encoding="utf-8"))
    tab = _tabelas(ev2)
    linhas, iguais = [], 0
    for arm in dev:
        res = dev[arm]["perguntas"]
        v = round(sum(r["hit"] for r in res) / len(res) * 100, 1)
        valores = tab.get(arm)
        if not valores:
            linhas.append(f"  {arm}: refeito {pct(v / 100)}, sem linha nas tabelas, diferença n/d")
            continue
        dif = max(abs(round(v - t, 1)) for t in valores)
        iguais += dif == 0
        linhas.append(f"  {arm}: refeito {pct(v / 100)}, tabela {pct(valores[0] / 100)}, diferença {_pontos(dif / 100)}")
    b = [r["hit"] for r in dev["base"]["perguntas"]]
    c = [r["hit"] for r in dev[braco]["perguntas"]]
    g, lo, hi = ganho_mod.bootstrap(b, c)
    ref = tuple(round(x * 100, 1) for x in (g, lo, hi))
    reg = (ganho_reg["valor"], ganho_reg["lo"], ganho_reg["hi"])
    dif_g = max(abs(round(a - r, 1)) for a, r in zip(ref, reg))
    txt = lambda t: f"{_pontos(t[0] / 100)} [{_pontos(t[1] / 100)}; {_pontos(t[2] / 100)}]"
    linha_g = f"ganho base -> {braco}: refeito {txt(ref)}, registrado {txt(reg)}, diferença {_pontos(dif_g / 100)}"
    return {"linhas": linhas, "iguais": iguais, "total": len(dev), "ganho": ref, "ganho_dif": dif_g, "linha_ganho": linha_g, "dev": dev}


def nivel2(base, ferramenta, dev):
    ferramenta = Path(ferramenta)
    for f in ("pagina.json", "vetor-pagina.npy"):
        if not (ferramenta / "indices" / f).is_file():
            raise RegistroError(f"falta indices/{f}: o nível 2 só lê o índice pronto, não o refaz")
    import avaliacao
    ev1, ev2 = rodada2.pastas(base)
    corpus = Path(base) / "corpus-rpg"
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    qs = rodada2.perguntas_dev83(ev1, ev2)
    emb = embed.obter(ferramenta / "modelos") if not embed.FACTORY else embed.FACTORY(None)
    consulta = avaliacao._montar(corpus, ferramenta, "pagina", "hibrido", emb)
    novo = {r["id"]: r["hit"] for r in rodada2.medir(consulta, qs, paginas)}
    ram.checar_pico()
    velho = {r["id"]: r["hit"] for r in dev["base"]["perguntas"]}
    ids = [i for i in velho if novo.get(i) != velho[i]]
    a = [velho[i] for i in velho]
    b = [novo.get(i, 0) for i in velho]
    ic = ganho_mod.bootstrap(a, b) if ids else None
    return {"refeito": sum(b), "registrado": sum(a), "n": len(a), "ids": ids, "ic": ic}


def nivel3(base, ferramenta):
    base, ferramenta = Path(base), Path(ferramenta)
    lat = json.loads((base / "evidence" / "lab-rag-lat" / "dev-lat.json").read_text(encoding="utf-8"))
    chave = next((k for k in lat if k.startswith("s5:frio:")), None)
    if chave is None:
        raise RegistroError("dev-lat.json não tem braço `s5:frio:`")
    nome = chave[len("s5:frio:"):]
    guardado = {r["id"]: r["hit"] for r in lat[chave]["perguntas"]}
    paginas = perguntas.carregar_paginas(base / "corpus-rpg")
    ev1, ev2 = rodada2.pastas(base)
    qs = rodada2.perguntas_dev83(ev1, ev2)
    cache = ferramenta / "indices" / "cache-consulta"
    refeito, dif = 0, []
    for q in qs:
        f = cache / (chave_cache(nome, q["pergunta"]) + ".json")
        if not f.is_file():
            dif.append(q["id"]); continue
        rank = [tuple(p) for p in json.loads(f.read_text(encoding="utf-8"))["ranking"]]
        h = busca.hit5(rank, perguntas.ouro(q["ancora"], paginas))
        refeito += h
        if guardado.get(q["id"]) != h:
            dif.append(q["id"])
    return {"arm": nome, "chave": chave, "n": len(qs), "refeito": refeito, "guardado": sum(guardado.get(q["id"], 0) for q in qs), "diferentes": len(dif), "ids": dif, "lat": lat}


def m2(difs_n1, k, ic):
    if difs_n1:
        return f"M-2: nao: nível 1 com {difs_n1} diferença(s)"
    if k and not (ic[1] <= 0 <= ic[2]):
        return f"M-2: nao: nível 2 com {k} item(ns) diferente(s) e a diferença pareada exclui 0"
    return "M-2: sim"


def linha_tempo(minutos):
    t = f"tempo: {minutos:.1f} min".replace(".", ",")
    return t + ("; tempo acima do palpite de 15 min" if minutos > PALPITE_MIN else "")


def _motivo(arm, lat=False):
    if lat:
        return "medida de tempo local, não de acerto" if arm.startswith("1o:") else "medida de tempo pela API, sem cache"
    if arm.startswith("rr:"):
        return "rerank pela API, sem cache"
    if arm.startswith("emb:"):
        return "embedding pela API, sem cache"
    return "chunker por LLM, sem cache"


def reproduzir(lab, base, ferramenta, saida):
    t0 = RELOGIO()
    base, ferramenta, saida = Path(base), Path(ferramenta), Path(saida)
    r2 = _linha_r2(lab)
    dev_f = base / DEV
    if not dev_f.is_file() or registro.sha256_arquivo(dev_f) != r2["arquivos"][DEV]:
        raise RegistroError("o sha256 de dev-r2.json não bate com o da linha r2 do registro")
    braco = r2["braco"]
    n1 = nivel1(base, braco, r2["dev"]["ganho"])
    out = ["# reproduzir-dev (US$ 0, sem rede, sem chave)", "", f"commit: {registro.ler_commit(lab)}", "", "Nível 1: itens guardados contra as tabelas"] + n1["linhas"]
    out += [f"nivel 1: {n1['iguais']} de {n1['total']} com diferença 0,0", n1["linha_ganho"], ""]
    n2 = nivel2(base, ferramenta, n1["dev"])
    out.append(f"nivel 2: base refeito {n2['refeito']}/{n2['n']}, registrado {n2['registrado']}/{n2['n']}, itens diferentes {len(n2['ids'])}")
    if n2["ids"]:
        g, lo, hi = n2["ic"]
        out += [f"ids: {', '.join(n2['ids'])}", f"diferença pareada (refeito - registrado): {_pontos(g)} [{_pontos(lo)}; {_pontos(hi)}]"]
    out.append("")
    n3 = nivel3(base, ferramenta)
    out.append(f"nivel 3: cache de latência ({n3['arm']}): hit@5 refeito {n3['refeito']}/{n3['n']}, {n3['chave'].split(':', 2)[0]}:{n3['chave'].split(':', 2)[1]} {n3['guardado']}/{n3['n']}, itens diferentes {n3['diferentes']}")
    if n3["ids"]:
        out.append(f"ids: {', '.join(n3['ids'])}")
    out.append("")
    for arm in n1["dev"]:
        if arm != "base":
            out.append(f"nao refeito a US$ 0: {_motivo(arm)} [{arm}]")
    for arm in n3["lat"]:
        if arm != n3["chave"]:
            out.append(f"nao refeito a US$ 0: {_motivo(arm, True)} [{arm}]")
    out.append("")
    k = len(n2["ids"])
    out.append(m2((n1["total"] - n1["iguais"]) + (1 if n1["ganho_dif"] else 0), k, n2["ic"]))
    out.append(linha_tempo((RELOGIO() - t0) / 60))
    texto = "\n".join(out) + "\n"
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "reproducao-dev.md").write_text(texto, encoding="utf-8")
    return texto
