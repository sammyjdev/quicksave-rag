"""Round 2: API smoke test, `indexar-api` with cache and the `emb:<modelo>:vetor|hibrido` arms.
Only reaches the network through the api_braco client; the spend guard applies to every call."""
import hashlib, json, os, time
from pathlib import Path
import numpy as np
import gasto, perguntas, rodada2, ram, avaliacao, estimar, busca, ingest, metas_r2


def _ab():
    import api_braco  # only inside a function: the module that talks to the network stays out of the Gate import
    return api_braco


def ApiError(msg, codigo=5):
    return _ab().ApiError(msg, codigo)


def pagina(doc, t):
    return _ab().pagina(doc, t)


def pergunta(t):
    return _ab().pergunta(t)


def instrucao(t):
    return _ab().instrucao(t)

from relatorio import com_veredito
from stats import wilson

SENDER = None            # tests swap in a fake sender
ESPERAR = time.sleep
RELOGIO = time.perf_counter
BLOQUEIO = "round trip acima de 0,5 s"
LOTE = 16
NOMES_QWEN = "Qwen/Qwen3-Embedding"


def _pj1(ev1):
    return Path(ev1) / "perguntas" / "perguntas.jsonl"


def contexto(corpus, ev1, ev2, ferramenta, comando, slice_, dev=True, llm=False):
    _ab().ambiente(llm=llm)
    guarda = gasto.Guarda(Path(ev2) / "gasto.jsonl", Path(ferramenta) / "precos-r2.json", comando, slice_, dev=dev)
    licencas, saidas = ingest.permissoes(Path(corpus) / "ATRIBUICAO.md")
    textos = {l["pergunta"] for l in perguntas._jsonl(_pj1(ev1))} | {l["pergunta"] for l in rodada2._ler_r2(ev2)}
    return _ab().Cliente.do_ambiente(guarda, licencas, textos, sender=SENDER, esperar=ESPERAR, saidas=saidas)


def bloqueado(ev2):
    if not metas_r2.P95_ELIMINA:
        return
    f = Path(ev2) / "s3-r2-fumaca.md"
    if f.exists() and BLOQUEIO in f.read_text(encoding="utf-8"):
        raise ApiError(f"a fumaça disse `{BLOQUEIO}`: os braços de API ficam parados", 2)


def _seguro(modelo):
    return modelo.replace("/", "__")


def _prefixo(modelo):
    return [instrucao(_ab().INSTR_EMB)] if modelo.startswith(NOMES_QWEN) else []


def _p(xs, p):
    return rodada2._p(xs, p)


def _preco_entrada(guarda, modelo):
    return guarda.precos.preco(modelo)[0]


# ---------------------------------------------------------------- smoke test

def fumaca(corpus, ev1, ev2, ferramenta, base):
    cl = contexto(corpus, ev1, ev2, ferramenta, "fumaca-api", "S3", llm=True)
    llm = _ab().modelo_llm()
    g = cl.guarda
    modelos = list(g.precos.modelos)
    brutas = perguntas._paginas_brutas(corpus)
    amostra = [(d, p, t.strip()[:1500]) for (d, p), t in sorted(brutas.items()) if len(t.strip()) >= perguntas.MIN_CHARS][:2]
    qs = rodada2.perguntas_dev83(ev1, ev2)[::4][:20]
    est = 0.0
    for m in modelos:
        p_in = _preco_entrada(g, m)
        if m == llm:
            est += gasto.usd(300, p_in, 20, g.precos.preco(m)[1])
        else:
            est += gasto.usd(2 * 700, p_in)
    pq = _preco_entrada(g, estimar.EMBEDDERS[0])
    est += gasto.usd(20 * (gasto.est_embed([_ab().INSTR_EMB + q["pergunta"] for q in qs]) // 20), pq) + 0.0
    print(f"estimativa: US$ {est:.5f} ({len(modelos)} chamadas de forma + 20 consultas)")
    g.conferir_total(est)
    linhas = []
    (d0, p0, t0), (d1, p1, t1) = amostra
    for m in modelos:
        if m == llm:
            r = cl.chat(m, [instrucao(_ab().PROMPT_CHUNK), pagina(d0, "1 " + t0[:400].replace("\n", "\n2 "))], 20)
            assert isinstance(r, str)
            linhas.append((m, "chat", "resposta de texto"))
        elif "Reranker" in m:
            sc = cl.rerank(m, [pergunta(qs[0]["pergunta"])], [[pagina(d0, t0)], [pagina(d1, t1)]])
            assert len(sc) == 2
            linhas.append((m, "rerank", "1 nota por documento (2)"))
        else:
            vs = cl.embeddings(m, [[pagina(d0, t0)]])
            assert len(vs) == 1
            linhas.append((m, "embedding", f"vetor de {len(vs[0])}"))
    ts = []
    for q in qs:
        t = RELOGIO()
        cl.embeddings(estimar.EMBEDDERS[0], [_prefixo(estimar.EMBEDDERS[0]) + [pergunta(q["pergunta"])]])
        ts.append(RELOGIO() - t)
    p50, p95 = _p(ts, 50), _p(ts, 95)
    ult = {}
    for l in g.livro.linhas():
        if l.get("comando") == "fumaca-api":
            ult[l["id"]] = l
    tok_est = sum(l["tokens_est"] for l in ult.values() if l["estado"] == "fechada")
    tok_api = sum((l["tokens_api"] if l.get("tokens_api") is not None else l["tokens_est"]) for l in ult.values() if l["estado"] == "fechada")
    usd_real = sum(l.get("usd_real", 0.0) for l in ult.values() if l["estado"] == "fechada")
    c = ["# S3 (rodada 2): fumaça da API", "",
         "Uma chamada por modelo de `precos-r2.json` e 20 consultas de `Qwen/Qwen3-Embedding-0.6B` com 20 perguntas do `dev`. Só texto do SRD (CC-BY-4.0) e perguntas do lab saem da VPS.", "",
         "| modelo | tipo | forma da resposta |", "|---|---|---|"] + [f"| {m} | {t} | {f} |" for m, t, f in linhas]
    c += ["", f"Ida e volta das 20 consultas: p50 {p50:.4f} s, p95 {p95:.4f} s (meta 0,5 s).", "",
          f"tokens da API: {tok_api}; estimativa: {tok_est}; razão {tok_api / tok_est:.2f} (parada acima de 1,5).", f"US$ real da fumaça: {usd_real:.6f} (estimado antes: {est:.6f})."]
    if p95 > 0.5:
        c += ["", f"{BLOQUEIO}: `indexar-api` e os braços de API do `avaliar-r2` saem com 2 enquanto este relatório disser isto; `chunk-llm` e os braços locais seguem."]
    Path(ev2).mkdir(parents=True, exist_ok=True)
    out = Path(ev2) / "s3-r2-fumaca.md"
    out.write_text(com_veredito("\n".join(c)), encoding="utf-8")
    return out


# ---------------------------------------------------------------- `indexar-api`

def _chunks(corpus, ferramenta, chunk):
    if chunk == "pagina":
        return avaliacao._indice(corpus, ferramenta, "pagina")
    if chunk == "llm":
        f = Path(ferramenta) / "indices" / "chunks-llm.jsonl"
        if not f.exists():
            raise ApiError("falta indices/chunks-llm.jsonl: o chunker por LLM é do S4 (`chunk-llm`)", 2)
        return perguntas._jsonl(f)
    raise ApiError("--chunk precisa ser pagina ou llm", 2)


def _cache(ferramenta, modelo):
    return Path(ferramenta) / "indices" / "cache-emb" / _seguro(modelo)


def _sha(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


def _modelo_ok(modelo):
    if modelo not in estimar.EMBEDDERS:
        raise ApiError(f"--modelo precisa ser um de {', '.join(estimar.EMBEDDERS)}", 2)


def indexar_api(corpus, ev1, ev2, ferramenta, base, modelo, chunk):
    _modelo_ok(modelo)
    cs = _chunks(corpus, ferramenta, chunk)
    cl = contexto(corpus, ev1, ev2, ferramenta, f"indexar-api {modelo} {chunk}", "S3")
    bloqueado(ev2)
    cache = _cache(ferramenta, modelo)
    vistos, faltam = set(), []
    for c in cs:
        s = _sha(c["texto"])
        if c["texto"].strip() and s not in vistos and not (cache / f"{s}.npy").exists():
            faltam.append(c)
        vistos.add(s)
    toks = gasto.est_embed([c["texto"] for c in faltam])
    usd_ = gasto.usd(toks, _preco_entrada(cl.guarda, modelo))
    print(f"estimativa: {len(faltam)} textos novos, {toks} tokens, US$ {usd_:.5f}")
    if faltam:
        cl.guarda.conferir_total(usd_)
        cache.mkdir(parents=True, exist_ok=True)
    for i in range(0, len(faltam), LOTE):
        lote = faltam[i:i + LOTE]
        vs = cl.embeddings(modelo, [[pagina(c["doc"], c["texto"])] for c in lote])
        for c, v in zip(lote, vs):
            tmp = cache / f"{_sha(c['texto'])}.tmp.npy"
            np.save(tmp, np.asarray(v, dtype=np.float32))
            os.replace(tmp, cache / f"{_sha(c['texto'])}.npy")
    print(f"indexado-api: {len(cs)} chunks, {-(-len(faltam) // LOTE)} chamadas novas")
    return len(cs)


def _matriz(cs, ferramenta, modelo):
    cache = _cache(ferramenta, modelo)
    vs = []
    for c in cs:
        if not c["texto"].strip():
            vs.append(None)  # empty chunk: zero vector
            continue
        f = cache / f"{_sha(c['texto'])}.npy"
        if not f.exists():
            raise ApiError(f"falta o cache de {modelo}: rode `indexar-api --modelo {modelo} --chunk pagina` antes", 2)
        vs.append(np.load(f))
    dim = next((len(v) for v in vs if v is not None), 1)
    m = np.stack([np.zeros(dim, dtype=np.float32) if v is None else v for v in vs]).astype(np.float32)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.where(n == 0, 1, n)


# ---------------------------------------------------------------- emb arm

class ApiEmb:
    def __init__(self, cl, modelo):
        self.cl, self.modelo = cl, modelo

    def consulta(self, q):
        v = np.asarray(self.cl.embeddings(self.modelo, [_prefixo(self.modelo) + [pergunta(q)]])[0], dtype=np.float32)
        n = np.linalg.norm(v)
        return v / n if n else v


def avaliar_emb(corpus, ev1, ev2, ferramenta, base, braco, split):
    if split == "final":
        raise perguntas.PerguntasError("avaliar-r2 não pontua o `final`; só `final-r2` (uma vez)")
    if split not in (None, "dev"):
        raise perguntas.PerguntasError("--split precisa ser dev")
    partes = braco.split(":")
    modelo, motor = ":".join(partes[1:-1]), partes[-1]
    _modelo_ok(modelo)
    if motor not in ("vetor", "hibrido"):
        raise ApiError("o braço é emb:<modelo>:vetor ou emb:<modelo>:hibrido", 2)
    cl = contexto(corpus, ev1, ev2, ferramenta, f"avaliar-r2 {braco}", "S3")
    bloqueado(ev2)
    perguntas.exigir_sha(_pj1(ev1), Path(base) / "cadeias" / rodada2.CADEIA_R1 / "STATE.md")
    rodada2.exigir_sha_r2(ev2, base)
    ram.checar_inicio()
    cs = avaliacao._indice(corpus, ferramenta, "pagina")
    mat = _matriz(cs, ferramenta, modelo)
    paginas = perguntas.carregar_paginas(corpus)
    qs = rodada2.perguntas_dev83(ev1, ev2)
    texts = [(_ab().INSTR_EMB if _prefixo(modelo) else "") + q["pergunta"] for q in qs[:rodada2.AQUECIMENTO] + qs]
    toks = gasto.est_embed(texts)
    usd_ = gasto.usd(toks, _preco_entrada(cl.guarda, modelo))
    print(f"estimativa: {len(texts)} consultas, {toks} tokens, US$ {usd_:.5f}")
    cl.guarda.conferir_total(usd_)
    consulta = avaliacao._montar(corpus, ferramenta, "pagina", motor, ApiEmb(cl, modelo), mat=mat)
    linhas = rodada2.medir(consulta, qs, paginas)
    est, real = rodada2.arm_gasto(cl.guarda.livro, f"avaliar-r2 {braco}")
    rodada2._guardar(ev2, braco, {"perguntas": linhas, "ram": ram.checar_pico(), "usd_est": est, "usd_real": real})
    out = Path(ev2) / "s3-r2-embed.md"
    out.write_text(rodada2.relatorio_arms("S3 (rodada 2): embedders da API no chunking por página", "emb:", ev2, ["Qwen3: pergunta com a instrução em inglês; bge-m3: sem instrução. Páginas enviadas cruas."]), encoding="utf-8")
    return out
