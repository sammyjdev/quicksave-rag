"""API LLM chunker and the `llm:<embedder>:hibrido` arms."""
import hashlib, json, math, os, statistics
from pathlib import Path
import numpy as np
import perguntas, busca, gasto, ram, embed, avaliacao, rodada2, api_r2
from perguntas import PerguntasError

MAX_SAIDA = 200
MAX_PALAVRAS = 400


def _prompt():
    return api_r2._ab().PROMPT_CHUNK


def linhas_da(texto):
    return [l.strip() for l in texto.split("\n") if l.strip()]


def _partir(texto):
    ws = texto.split()
    return [" ".join(ws[i:i + MAX_PALAVRAS]) for i in range(0, len(ws), MAX_PALAVRAS)]


def _valida(resposta, n):
    try:
        v = json.loads(resposta.strip())
    except (ValueError, AttributeError):
        return None
    if not isinstance(v, list) or any(type(x) is not int or not 1 <= x <= n for x in v):
        return None
    if any(b <= a for a, b in zip(v, v[1:])):
        return None
    return v


def cortar(linhas, resposta):
    """(chunks, fallback). A valid answer splits at the given lines; line 1 always starts a chunk; a chunk above 400 words is split every 400."""
    v = _valida(resposta, len(linhas))
    if v is None:
        return _partir(" ".join(linhas)), True
    ini = sorted(set(v) | {1})
    fim = ini[1:] + [len(linhas) + 1]
    saida = []
    for a, b in zip(ini, fim):
        saida += _partir(" ".join(linhas[a - 1:b - 1]))
    return saida, False


def modelo():
    """The LLM comes only from `LAB_LLM_MODELO`."""
    return api_r2._ab().modelo_llm()


def _chave(texto, m):
    return hashlib.sha256("\n".join((texto, m, _prompt())).encode("utf-8")).hexdigest()


def _ler_cache(f):
    if not f.exists():
        return {}
    return {l["chave"]: l for l in perguntas._jsonl(f)}


def _mensagem(linhas):
    return _prompt() + "\n".join(f"{i} {l}" for i, l in enumerate(linhas, 1))


def chunk_llm(corpus, ev1, ev2, ferramenta, base):
    cl = api_r2.contexto(corpus, ev1, ev2, ferramenta, "chunk-llm", "S4", llm=True)
    MODELO = modelo()
    g = cl.guarda
    cache_f = Path(ev2) / "chunks-llm.jsonl"
    cache = _ler_cache(cache_f)
    paginas = [(d, p, t) for (d, p), t in sorted(perguntas._paginas_brutas(corpus).items()) if t.strip()]
    p_in, p_out = g.precos.preco(MODELO)
    faltam = [x for x in paginas if _chave(x[2], MODELO) not in cache]
    tin = sum(gasto.est_chat(_mensagem(linhas_da(t)), MAX_SAIDA)[0] for _, _, t in faltam)
    est = gasto.usd(tin, p_in, len(faltam) * MAX_SAIDA, p_out)
    print(f"estimativa: {len(faltam)} páginas novas de {len(paginas)}, {tin} tokens de entrada, {len(faltam) * MAX_SAIDA} de saída, US$ {est:.5f}")
    if faltam:
        g.conferir_total(est)
        cache_f.parent.mkdir(parents=True, exist_ok=True)
    for d, p, t in faltam:
        r = cl.chat(MODELO, [api_r2.instrucao(_prompt()), api_r2.pagina(d, "\n".join(f"{i} {l}" for i, l in enumerate(linhas_da(t), 1)))], MAX_SAIDA)
        lin = {"chave": _chave(t, MODELO), "doc": d, "pagina": p, "resposta": r}
        with open(cache_f, "a", encoding="utf-8") as f:
            f.write(json.dumps(lin, ensure_ascii=False) + "\n")
        cache[lin["chave"]] = lin
    saida, fb = [], 0
    for d, p, t in paginas:
        cs, f = cortar(linhas_da(t), cache[_chave(t, MODELO)]["resposta"])
        fb += f
        saida += [{"doc": d, "paginas": [p], "texto": c} for c in cs]
    alvo = Path(ferramenta) / "indices" / "chunks-llm.jsonl"
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in saida), encoding="utf-8")
    alvo.with_suffix(".meta.json").write_text(json.dumps({"trechos": len(saida), "fallback": fb, "paginas": len(paginas), "modelo": MODELO}), encoding="utf-8")
    print(f"trechos: {len(saida)}; fallback: {fb}")
    return len(saida)


def avaliar_llm(corpus, ev1, ev2, ferramenta, base, braco, split):
    if split == "final":
        raise PerguntasError("avaliar-r2 não pontua o `final`; só `final-r2` (uma vez)")
    if split not in (None, "dev"):
        raise PerguntasError("--split precisa ser dev")
    partes = braco.split(":")
    modelo, motor = ":".join(partes[1:-1]), partes[-1]
    if motor != "hibrido" or not modelo:
        raise PerguntasError("o braço é llm:local:hibrido ou llm:<embedder>:hibrido")
    if modelo != "local":
        api_r2._modelo_ok(modelo)
    cj, cn, _ = avaliacao._caminhos(ferramenta, "llm")
    meta_f = Path(ferramenta) / "indices" / "chunks-llm.meta.json"
    if not cj.exists() or not meta_f.exists() or (modelo == "local" and not cn.exists()):
        raise PerguntasError("falta o índice do chunker: rode `chunk-llm` e `indexar --chunk llm --busca hibrido` antes")
    cl = None
    if modelo != "local":
        cl = api_r2.contexto(corpus, ev1, ev2, ferramenta, f"avaliar-r2 {braco}", "S4")
        api_r2.bloqueado(ev2)
    perguntas.exigir_sha(rodada2._pj1(ev1), Path(base) / "cadeias" / rodada2.CADEIA_R1 / "STATE.md")
    rodada2.exigir_sha_r2(ev2, base)
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    qs = rodada2.perguntas_dev83(ev1, ev2)
    if modelo == "local":
        emb = embed.FACTORY(None) if embed.FACTORY else embed.obter(Path(ferramenta) / "modelos")
        consulta = avaliacao._montar(corpus, ferramenta, "llm", "hibrido", emb)
    else:
        texts = [(api_r2._ab().INSTR_EMB if api_r2._prefixo(modelo) else "") + q["pergunta"] for q in qs[:rodada2.AQUECIMENTO] + qs]
        toks = gasto.est_embed(texts)
        usd_ = gasto.usd(toks, api_r2._preco_entrada(cl.guarda, modelo))
        print(f"estimativa: {len(texts)} consultas, {toks} tokens, US$ {usd_:.5f}")
        cl.guarda.conferir_total(usd_)
        mat = api_r2._matriz(busca.ler_indice(cj), ferramenta, modelo)
        consulta = avaliacao._montar(corpus, ferramenta, "llm", "hibrido", api_r2.ApiEmb(cl, modelo), mat=mat)
    linhas = rodada2.medir(consulta, qs, paginas)
    d = {"perguntas": linhas, "ram": ram.checar_pico(), "usd_est": 0.0, "usd_real": 0.0}
    if cl:
        d["usd_est"], d["usd_real"] = rodada2.arm_gasto(cl.guarda.livro, f"avaliar-r2 {braco}")
    rodada2._guardar(ev2, braco, d)
    return _relatorio(ev2, ferramenta, meta_f, cj)


def _relatorio(ev2, ferramenta, meta_f, cj):
    meta = json.loads(meta_f.read_text(encoding="utf-8"))
    cs = busca.ler_indice(cj)
    pal = [len(c["texto"].split()) for c in cs]
    livro = gasto.Livro(Path(ev2) / "gasto.jsonl")
    est, real = rodada2.arm_gasto(livro, "chunk-llm")
    extra = [f"trechos: {len(cs)} (de {meta['paginas']} páginas); palavras por trecho: p50 {int(statistics.median(pal))}, máx {max(pal)}; fallback: {meta['fallback']}.",
             f"`chunk-llm` ({meta.get('modelo', 'LLM')}): US$ estimado {est:.5f}, US$ real {real:.5f}. Os US$ da tabela são só das consultas do braço.",
             "Braços com embedder da API só existem se o S3 mediu um; com `round trip acima de 0,5 s` ficam parados."]
    out = Path(ev2) / "s4-r2-chunker.md"
    out.write_text(rodada2.relatorio_arms("S4 (rodada 2): chunker por LLM da API", "llm:", ev2, extra), encoding="utf-8")
    return out
