"""Latency round: per-stage timing, rerank arms, a separate cache and reports s1 to s5."""
import fcntl, hashlib, json, os, time
from contextlib import contextmanager
from pathlib import Path
import numpy as np
import perguntas, busca, gasto, ram, embed, avaliacao, rodada2, escolha_lat, metas_lat, texto_lat, estimar
from perguntas import PerguntasError
from relatorio import com_veredito, pct
from stats import wilson

SENDER = None            # tests swap this for a fake sender
ESPERAR = time.sleep
RELOGIO = time.perf_counter
CADEIA = "rodada-latencia"
EMB8B = "Qwen/Qwen3-Embedding-8B"
RERANKERS = ("Qwen/Qwen3-Reranker-0.6B", "Qwen/Qwen3-Reranker-4B")
KS = (5, 10, 20, 30, 40)
PAR_TOKENS = {"pagina": 1300, "corte": 500, "trecho": 500}   # estimated tokens per pair (from the cost estimate)
TOKENS_PERGUNTA = 70
PADROES_LIVRO = ("s[2-9]-lat.md", "final-lat*.md")


def _ab():
    import api_braco  # only inside a function: the module that talks to the network stays out of the Gate import
    return api_braco


def ApiError(msg, codigo=5):
    return _ab().ApiError(msg, codigo)


def pastas(base):
    ev1, ev2 = rodada2.pastas(base)
    return ev1, ev2, Path(base) / "evidence" / "lab-rag-lat"


# ---------------------------------------------------------------- arms

def nome_braco(modelo, k, texto="pagina", lotes=1, hedge=False, primeiro=EMB8B):
    return f"rr:{modelo}:{k}:{texto}" + (f":lotes{lotes}" if lotes > 1 else "") + (":hedge" if hedge else "") + (":local" if primeiro == "local" else "")


def ler_braco(nome):
    """K in {5, 10, 20, 30, 40} and the two rerankers; anything else exits with 2 before any call."""
    p = nome.split(":")
    if len(p) < 4 or p[0] != "rr" or p[1] not in RERANKERS or not p[2].isdigit() or int(p[2]) not in KS or p[3] not in texto_lat.MODOS:
        raise ApiError(f"o braço é rr:<{'|'.join(RERANKERS)}>:<{'|'.join(map(str, KS))}>:<{'|'.join(texto_lat.MODOS)}>[:lotes2][:hedge][:local]", 2)
    extra = p[4:]
    if any(x not in ("lotes2", "hedge", "local") for x in extra) or len(set(extra)) != len(extra):
        raise ApiError(f"flag desconhecida no braço {nome}", 2)
    return {"modelo": p[1], "K": int(p[2]), "texto": p[3], "lotes": 2 if "lotes2" in extra else 1, "hedge": "hedge" in extra,
            "primeiro": "local" if "local" in extra else EMB8B}


def estimar_braco(spec, precos, n=estimar.PERGUNTAS_DEV):
    """Worst-case US$ estimate: n calls, a pair of 1300 (page) or 500 tokens, hedge counts 2 ×, plus the question embedding."""
    rr = n * spec["K"] * PAR_TOKENS[spec["texto"]] * (2 if spec["hedge"] else 1)
    usd = gasto.usd(rr, precos.preco(spec["modelo"])[0])
    if spec["primeiro"] != "local":
        usd += gasto.usd(n * TOKENS_PERGUNTA, precos.preco(spec["primeiro"])[0])
    return usd


# ---------------------------------------------------------------- paid context

class Ctx:
    pass


@contextmanager
def trava_paga(evl):
    """One paid round at a time."""
    Path(evl).mkdir(parents=True, exist_ok=True)
    with open(Path(evl) / ".trava-paga", "a+") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise gasto.GastoError("outra rodada paga em curso")
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def contexto(base, comando, slice_, modelos, dev=True, persistente=True):
    """Key, prices for today, lock, guard and client. Nothing is sent here; any failure exits before the first call."""
    base = Path(base)
    ev1, ev2, evl = pastas(base)
    ferramenta, corpus = base / "tools" / "lab-rag", base / "corpus-rpg"
    import api_braco
    try:
        api_braco.ambiente()
    except api_braco.ApiError as x:
        raise ApiError(f"API não medida: chave ausente; {x}", 2)
    guarda = gasto.Guarda(gasto.Livro(evl / "gasto.jsonl", PADROES_LIVRO), ferramenta / "precos-lat.json", comando, slice_, dev=dev, limites=metas_lat)
    for m in modelos:
        guarda.precos.preco(m)  # the price for today, before any call
    c = Ctx()
    c.base, c.ev1, c.ev2, c.evl, c.ferramenta, c.corpus, c.guarda = base, ev1, ev2, evl, ferramenta, corpus, guarda
    return c


def abrir_cliente(c, persistente=True):
    import api_braco, ingest
    licencas, saidas = ingest.permissoes(c.corpus / "ATRIBUICAO.md")
    textos = {l["pergunta"] for l in perguntas._jsonl(rodada2._pj1(c.ev1))} | {l["pergunta"] for l in rodada2._ler_r2(c.ev2)}
    c.brutas = perguntas._paginas_brutas(c.corpus)
    c.paginas_srd = {k: t for k, t in c.brutas.items() if licencas.get(k[0]) == "CC-BY-4.0" and saidas.get(k[0]) == "api" and k[0] in api_braco.API_PERMITIDOS}
    c.sender_nova = SENDER or api_braco.SenderPersistente(lambda h, t: api_braco._conexao_real(h, t), manter=False)
    c.sender_pers = SENDER or api_braco.SenderPersistente(lambda h, t: api_braco._conexao_real(h, t))
    c.cl = api_braco.ClienteLat(api_braco.ambiente()[1], c.guarda, licencas, textos, sender=c.sender_pers if persistente else c.sender_nova,
                                esperar=ESPERAR, paginas=c.paginas_srd, hedge_s=metas_lat.HEDGE_S, em_voo_max=metas_lat.EM_VOO_MAX, saidas=saidas)
    return c


def anunciar(c, slice_, usd, dev=True):
    """Prints and writes the full estimate before the first call; above the limit = exit 4."""
    print(f"estimativa {slice_}: US$ {usd:.4f}")

    def f(escrever):
        n = len({l["id"] for l in c.guarda.livro.linhas()}) + 1
        escrever({"t": gasto._agora(), "id": f"est-{n:04d}", "estado": "estimativa", "comando": c.guarda.comando, "slice": slice_, "usd_est": usd})
    c.guarda.livro.sob_trava(f)
    if dev:
        c.guarda.conferir_total(usd)
    else:
        c.guarda.pode_final(usd)


def real_slice(c, slice_):
    ult = {}
    for l in c.guarda.livro.linhas():
        if l.get("slice") == slice_:
            ult[l["id"]] = l
    return sum((l.get("usd_real", 0.0) if l["estado"] == "fechada" else l.get("usd_est", 0.0)) for l in ult.values() if l["estado"] in ("fechada", "falhou", "reservada"))


# ---------------------------------------------------------------- first stage and per-stage rerank

class ApiEmbLat:
    """Question vector from the API; stores the time of the last call (t_emb). With `cache`, reads and writes the vector (S5 only)."""

    def __init__(self, cl, modelo, cache=None, ler=False):
        self.cl, self.modelo, self.cache, self.ler, self.t = cl, modelo, cache, ler, 0.0

    def consulta(self, q):
        import api_braco
        arq = None
        if self.cache is not None:
            arq = Path(self.cache) / ("emb-" + hashlib.sha256(f"{self.modelo}\n{q}".encode()).hexdigest() + ".npy")
            if self.ler and arq.exists():
                self.t = 0.0
                return np.load(arq)
        import api_r2
        prefixo = api_r2._prefixo(self.modelo)
        t0 = RELOGIO()
        v = np.asarray(self.cl.embeddings(self.modelo, [prefixo + [api_braco.pergunta(q)]])[0], dtype=np.float32)
        self.t = RELOGIO() - t0
        n = np.linalg.norm(v)
        v = v / n if n else v
        if arq is not None:
            arq.parent.mkdir(parents=True, exist_ok=True)
            np.save(arq, v)
        return v


def _local(c):
    return embed.FACTORY(None) if embed.FACTORY else embed.obter(Path(c.ferramenta) / "modelos")


def primeiro_estagio(c, spec, cache=None, ler=False):
    """(first-stage query, API embedding object or None)."""
    if spec["primeiro"] == "local":
        return avaliacao._montar(c.corpus, c.ferramenta, "pagina", "hibrido", _local(c)), None
    cs = avaliacao._indice(c.corpus, c.ferramenta, "pagina")
    import api_r2
    mat = api_r2._matriz(cs, c.ferramenta, spec["primeiro"])
    emb = ApiEmbLat(c.cl, spec["primeiro"], cache, ler)
    return avaliacao._montar(c.corpus, c.ferramenta, "pagina", "vetor", emb, mat=mat), emb


def chave_cache(braco, q):
    return hashlib.sha256(f"{braco}\n{q}".encode()).hexdigest()


def consulta_lat(c, nome, spec, cache=None, ler=False):
    """Function question -> (pages, info) with the time of each stage."""
    import rerank_r2
    c1, emb = primeiro_estagio(c, spec, cache, ler)
    if not hasattr(c, "janelas"):
        c.janelas = texto_lat.Janelas(c.brutas)
        c.janelas.preparar()
    api = _ab()

    def f(q):
        arq = Path(cache) / (chave_cache(nome, q) + ".json") if cache is not None else None
        if ler and arq is not None and arq.exists():
            return [tuple(p) for p in json.loads(arq.read_text(encoding="utf-8"))["ranking"]], {"t_emb": 0.0, "t_1o": 0.0, "t_rr": 0.0, "primeiro": []}
        t0 = RELOGIO()
        pags = c1(q)
        t_1o = RELOGIO() - t0
        t_emb = emb.t if emb else 0.0
        topo = pags[:spec["K"]]
        t1 = RELOGIO()
        docs = [[("pagina", c.janelas.texto(spec["texto"], p, q), p)] for p in topo]
        sc = c.cl.rerank_lat(spec["modelo"], [api.pergunta(q)], docs, lotes=spec["lotes"], hedge=spec["hedge"])
        t_rr = RELOGIO() - t1
        saida = rerank_r2.ordenar(topo, sc) + pags[spec["K"]:]
        if arq is not None:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps({"ranking": saida}), encoding="utf-8")
        return saida, {"t_emb": t_emb, "t_1o": t_1o, "t_rr": t_rr, "primeiro": pags}
    return f


def medir_lat(f, cl, qs, paginas, cache="não"):
    """Two warm-up calls are not counted; per question: `id`, `lingua`, `hit`, `mrr`, `t`, `t_emb`, `t_1o`, `t_rr`, `chamadas`, `tokens`, `usd`, `reuso`, `hedge`, `cache`."""
    for q in qs[:rodada2.AQUECIMENTO]:
        f(q["pergunta"])
    linhas = []
    for q in qs:
        if cl:
            cl.iniciar_medida()
        t0 = RELOGIO()
        pags, info = f(q["pergunta"])
        dt = RELOGIO() - t0
        m = cl.medida() if cl else {"chamadas": 0, "tokens": 0, "usd": 0.0, "reuso": "não", "hedge": "não"}
        g = set(perguntas.ouro(q["ancora"], paginas))
        pos = next((i + 1 for i, p in enumerate(info["primeiro"]) if p in g), None)
        linhas.append({"id": q["id"], "lingua": q["lingua"], "hit": busca.hit5(pags, g), "mrr": busca.mrr10(pags, g), "t": dt,
                       "t_emb": info["t_emb"], "t_1o": info["t_1o"], "t_rr": info["t_rr"], "chamadas": m["chamadas"], "tokens": m["tokens"],
                       "usd": m["usd"], "reuso": m["reuso"], "hedge": m["hedge"], "cache": cache, "pos1": pos})
    return linhas


def _dev_json(evl):
    return Path(evl) / "dev-lat.json"


def ler_dev(evl):
    p = _dev_json(evl)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def guardar(evl, nome, entrada):
    p = _dev_json(evl)
    todos = ler_dev(evl)
    todos[nome] = entrada
    Path(evl).mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(todos, ensure_ascii=False, indent=1), encoding="utf-8")


def perguntas_dev(c):
    perguntas.exigir_sha(rodada2._pj1(c.ev1), c.base / "cadeias" / rodada2.CADEIA_R1 / "STATE.md")
    rodada2.exigir_sha_r2(c.ev2, c.base)
    return rodada2.perguntas_dev83(c.ev1, c.ev2)


def medir_braco(c, nome, qs, paginas, conexao="persistente", cache_dir=None, ler=False, chave=None, slice_="S2"):
    """Measures one arm on dev and writes it to `dev-lat.json` (key `chave` or the arm name)."""
    spec = ler_braco(nome)
    c.cl.sender = c.sender_pers if conexao == "persistente" else c.sender_nova
    c.guarda.comando = f"avaliar-lat {chave or nome}"
    ram.checar_inicio()
    f = consulta_lat(c, nome, spec, cache_dir, ler)
    linhas = medir_lat(f, None if ler else c.cl, qs, paginas, "sim" if ler else "não")
    est, real = rodada2.arm_gasto(c.guarda.livro, c.guarda.comando)
    entrada = {"perguntas": linhas, "ram": ram.checar_pico(), "usd_est": est, "usd_real": real, "conexao": conexao, "spec": spec}
    guardar(c.evl, chave or nome, entrada)
    return entrada


def medir_varios(c, nomes, slice_, qs, paginas, conexao="persistente"):
    """Measures the arms not yet in `dev-lat.json`; the forecast for each arm stays below US$ 0.20."""
    feitos = ler_dev(c.evl)
    falta = [n for n in nomes if n not in feitos]
    est = {n: estimar_braco(ler_braco(n), c.guarda.precos) for n in falta}
    for n, u in est.items():
        if u > metas_lat.PREVISAO_BRACO_USD:
            raise gasto.GastoError(f"previsão do braço {n}: US$ {u:.4f} acima de US$ {metas_lat.PREVISAO_BRACO_USD:.2f}; pare e avise o dono da rodada")
    if falta:
        anunciar(c, slice_, sum(est.values()))
    for n in falta:
        medir_braco(c, n, qs, paginas, conexao, slice_=slice_)
    if falta:
        print(f"real {slice_}: US$ {real_slice(c, slice_):.4f}")
    return falta


# ---------------------------------------------------------------- reports

def _p(xs, p):
    return rodada2._p(xs, p)


def _etapa(res, campo):
    ts = [r[campo] for r in res]
    return f"{_p(ts, 50):.4f} / {_p(ts, 95):.4f}"


def tabela_arms(nomes, todos):
    c = ["| braço | n | hit@5 | `pt` | MRR@10 | p50 / p95 total (s) | p50 / p95 `t_emb` | p50 / p95 `t_1o` | p50 / p95 `t_rr` | tokens por pergunta | hedge | reuso | US$ estimado | US$ real | RSS (MiB) |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n in nomes:
        d = todos[n]; res = d["perguntas"]; k = len(res)
        pt = [r for r in res if r["lingua"] == "pt"]
        hedg = sum(1 for r in res if r["hedge"] == "sim")
        reu = sum(1 for r in res if r["reuso"] == "sim")
        c.append(f"| {n} | {k} | {sum(r['hit'] for r in res)}/{k} | {sum(r['hit'] for r in pt)}/{len(pt)} | {sum(r['mrr'] for r in res) / k:.3f} | {_etapa(res, 't')} | {_etapa(res, 't_emb')} | "
                 f"{_etapa(res, 't_1o')} | {_etapa(res, 't_rr')} | {sum(r['tokens'] for r in res) / k:.0f} | {hedg}/{k} | {reu}/{k} | {d.get('usd_est', 0):.5f} | {d.get('usd_real', 0):.5f} | {d['ram'] / 2**20:.0f} |")
    return c


def relatorio(nome_arq, titulo, nomes, evl, extra=()):
    todos = ler_dev(evl)
    c = [f"# {titulo}", "", f"n={escolha_lat.N_DEV} perguntas do `dev` (50 da rodada 1 + 33 novas em pt); `final` não foi tocado. Tempo = pergunta até o ranking de páginas, a frio (sem cache de pergunta nem de resultado), "
         f"depois de {rodada2.AQUECIMENTO} aquecimentos não contados, posto mais próximo. `t_1o` inclui `t_emb`; `t_rr` inclui a escolha do texto e a ida e volta do rerank.", ""]
    c += tabela_arms(nomes, todos)
    c += ["", "## `en` e `pt` à parte", "", "| braço | língua | n | hit@5 | IC 95% Wilson | MRR@10 |", "|---|---|---|---|---|---|"]
    for n in nomes:
        res = todos[n]["perguntas"]
        for lg in ("en", "pt"):
            sub = [r for r in res if r["lingua"] == lg]
            if sub:
                ks = sum(r["hit"] for r in sub); lo, hi = wilson(ks, len(sub))
                c.append(f"| {n} | {lg} | {len(sub)} | {pct(ks / len(sub))} | [{pct(lo)}; {pct(hi)}] | {sum(r['mrr'] for r in sub) / len(sub):.3f} |")
    c += ["", f"Regra do dev: hit@5 ≥ {metas_lat.HIT5_DEV}/83, `pt` ≥ {metas_lat.PT_DEV}/50, p95 ≤ {metas_lat.P95_DEV_S} s, RSS ≤ {metas_lat.RAM_GIB} GiB. Meta final: p95 ≤ {metas_lat.P95_S} s."]
    c += list(extra)
    Path(evl).mkdir(parents=True, exist_ok=True)
    out = Path(evl) / nome_arq
    out.write_text(com_veredito("\n".join(c)), encoding="utf-8")
    return out


# ---------------------------------------------------------------- `lat-s1`: cold latency

ATUAL = nome_braco("Qwen/Qwen3-Reranker-4B", 20, "pagina")


def recall_tabela(d, rotulo):
    c = [f"| {rotulo} | " + " | ".join(f"{escolha_lat.recall(d, k)}/83 (`pt` {escolha_lat.recall(d, k, 'pt')}/50)" for k in (5, 10, 20, 30, 40)) + " |"]
    return c


def _so_local(c, qs, paginas):
    """Local first-stage recall (US$ 0): heavy load, e5-small."""
    ram.checar_inicio()
    spec = {"primeiro": "local", "K": 5, "texto": "pagina", "modelo": RERANKERS[0], "lotes": 1, "hedge": False}
    c1, _ = primeiro_estagio(c, spec)
    g = lambda q: (c1(q), {"t_emb": 0.0, "t_1o": 0.0, "t_rr": 0.0, "primeiro": None})
    linhas = []
    for q in qs[:rodada2.AQUECIMENTO]:
        c1(q["pergunta"])
    for q in qs:
        t0 = RELOGIO(); pags = c1(q["pergunta"]); dt = RELOGIO() - t0
        gold = set(perguntas.ouro(q["ancora"], paginas))
        pos = next((i + 1 for i, p in enumerate(pags) if p in gold), None)
        linhas.append({"id": q["id"], "lingua": q["lingua"], "hit": busca.hit5(pags, gold), "mrr": busca.mrr10(pags, gold), "t": dt, "t_emb": 0.0, "t_1o": dt,
                       "t_rr": 0.0, "chamadas": 0, "tokens": 0, "usd": 0.0, "reuso": "não", "hedge": "não", "cache": "não", "pos1": pos})
    return {"perguntas": linhas, "ram": ram.checar_pico(), "usd_est": 0.0, "usd_real": 0.0, "spec": spec}


def lat_s1(base, persistente_ok=True):
    base = Path(base)
    ev1, ev2, evl = pastas(base)
    ferramenta, corpus = base / "tools" / "lab-rag", base / "corpus-rpg"
    c0 = Ctx(); c0.base, c0.ev1, c0.ev2, c0.evl, c0.ferramenta, c0.corpus = base, ev1, ev2, evl, ferramenta, corpus
    c0.brutas = perguntas._paginas_brutas(corpus)
    paginas = perguntas.carregar_paginas(corpus)
    perguntas.exigir_sha(rodada2._pj1(ev1), base / "cadeias" / rodada2.CADEIA_R1 / "STATE.md")
    rodada2.exigir_sha_r2(ev2, base)
    qs = rodada2.perguntas_dev83(ev1, ev2)
    if "1o:local" not in ler_dev(evl):   # resume: the heavy e5 load is not repeated
        guardar(evl, "1o:local", _so_local(c0, qs, paginas))   # US$ 0
    try:
        c = contexto(base, "lat-s1", "S1", (RERANKERS[1], EMB8B))
    except _ab().ApiError as e:
        _relatorio_s1(evl, f"API não medida: chave ausente" if "chave ausente" in str(e) else f"API não medida: {e}")
        raise
    with trava_paga(evl):
        abrir_cliente(c)
        spec = ler_braco(ATUAL)
        est = estimar_braco(spec, c.guarda.precos) + 2 * gasto.usd(len(qs) * TOKENS_PERGUNTA + 2 * TOKENS_PERGUNTA, c.guarda.precos.preco(EMB8B)[0])
        anunciar(c, "S1", est)
        medir_braco(c, ATUAL, qs, paginas, "persistente", chave=ATUAL, slice_="S1")
        for conexao in ("nova", "persistente"):
            medir_emb_sozinho(c, qs, conexao)
        print(f"real S1: US$ {real_slice(c, 'S1'):.4f}")
    return _relatorio_s1(evl, None)


def medir_emb_sozinho(c, qs, conexao):
    """85 calls (83 + 2 warm-up) of the 8B question embedding, alone, on a new connection per call or a persistent one."""
    c.cl.sender = c.sender_pers if conexao == "persistente" else c.sender_nova
    c.guarda.comando = f"lat-s1 emb8b-{conexao}"
    emb = ApiEmbLat(c.cl, EMB8B)
    for q in qs[:rodada2.AQUECIMENTO]:
        emb.consulta(q["pergunta"])
    ts = []
    for q in qs:
        c.cl.iniciar_medida()
        emb.consulta(q["pergunta"])
        ts.append(emb.t)
    est, real = rodada2.arm_gasto(c.guarda.livro, c.guarda.comando)
    linhas = [{"id": q["id"], "lingua": q["lingua"], "hit": 0, "mrr": 0.0, "t": t, "t_emb": t, "t_1o": t, "t_rr": 0.0, "chamadas": 1, "tokens": 0, "usd": 0.0,
               "reuso": "sim" if conexao == "persistente" else "não", "hedge": "não", "cache": "não", "pos1": None} for q, t in zip(qs, ts)]
    guardar(c.evl, f"emb8b:{conexao}", {"perguntas": linhas, "ram": ram.rss_pico(), "usd_est": est, "usd_real": real, "conexao": conexao})


def _relatorio_s1(evl, aviso):
    todos = ler_dev(evl)
    c = ["# S1 (cadeia de latência): medição por estágio, conexão persistente e livro próprio", "",
         f"n=83 perguntas do `dev`; `final` não foi tocado. Tempos a frio (sem cache), {rodada2.AQUECIMENTO} aquecimentos não contados, posto mais próximo."]
    if aviso:
        c += ["", aviso]
    if ATUAL in todos:
        c += ["", f"## Braço atual `{ATUAL}` (página inteira, 1.º estágio `{EMB8B}` vetor, conexão persistente)", ""] + tabela_arms([ATUAL], todos)
    emb = [n for n in ("emb8b:nova", "emb8b:persistente") if n in todos]
    if emb:
        c += ["", f"## Embedding da pergunta (`{EMB8B}`) sozinho, 85 chamadas por modo", "", "| conexão | n | p50 (s) | p95 (s) |", "|---|---|---|---|"]
        for n in emb:
            ts = [r["t"] for r in todos[n]["perguntas"]]
            c.append(f"| {n.split(':')[1]} | {len(ts)} | {_p(ts, 50):.4f} | {_p(ts, 95):.4f} |")
    c += ["", "## Recall do 1.º estágio (a página de ouro entre as K primeiras; `en` + `pt`)", "", "| 1.º estágio | @5 | @10 | @20 | @30 | @40 |", "|---|---|---|---|---|---|"]
    if "1o:local" in todos:
        c += recall_tabela(todos["1o:local"], "local (e5-small, híbrido; US$ 0)")
    if ATUAL in todos:
        c += recall_tabela(todos[ATUAL], f"`{EMB8B}` vetor")
    Path(evl).mkdir(parents=True, exist_ok=True)
    out = Path(evl) / "s1-lat.md"
    out.write_text(com_veredito("\n".join(c)), encoding="utf-8")
    return out


# ---------------------------------------------------------------- `lat-s2` to `lat-s5` and `avaliar-lat`

S2_BRACOS = (f"rr:{RERANKERS[1]}:10:trecho", f"rr:{RERANKERS[1]}:5:trecho", f"rr:{RERANKERS[0]}:10:trecho",
             f"rr:{RERANKERS[0]}:5:trecho", f"rr:{RERANKERS[1]}:10:corte", f"rr:{RERANKERS[1]}:20:trecho")


def _modelos(nomes):
    ms = set()
    for n in nomes:
        s = ler_braco(n)
        ms.add(s["modelo"])
        if s["primeiro"] != "local":
            ms.add(s["primeiro"])
    return sorted(ms)


def _rodar(base, slice_, nomes, conexao="persistente", chave=None):
    """Paid context + lock + measurement of the missing arms. Returns (context, arms measured now)."""
    base = Path(base)
    for n in nomes:
        ler_braco(n)  # bad input exits with 2 before anything else
    c = contexto(base, f"lat-{slice_.lower()}", slice_, _modelos(nomes), persistente=conexao == "persistente")
    paginas = perguntas.carregar_paginas(c.corpus)
    qs = perguntas_dev(c)
    with trava_paga(c.evl):
        abrir_cliente(c, conexao == "persistente")
        medidos = medir_varios(c, nomes, slice_, qs, paginas, conexao)
    return c, medidos


def lat_s2(base):
    _rodar(base, "S2", S2_BRACOS)
    ev1, ev2, evl = pastas(base)
    return relatorio("s2-lat.md", "S2 (cadeia de latência): texto curto e K menor no rerank", S2_BRACOS, evl)


def lat_s3(base):
    base = Path(base)
    ev1, ev2, evl = pastas(base)
    todos = ler_dev(evl)
    loc = todos.get("1o:local")
    if loc is None:
        raise perguntas.PerguntasError("falta `1o:local` em dev-lat.json: rode `lat-s1` antes")
    k = escolha_lat.k_local(loc)
    if k is None:
        r40, p40 = escolha_lat.recall(loc, 40), escolha_lat.recall(loc, 40, "pt")
        linhas = [f"1.º estágio local descartado: recall@40 {r40}/83, pt {p40}/50", "",
                  "embedding local descartado: cosseno não medido (pesos de `Qwen/Qwen3-Embedding-0.6B` ausentes em `modelos/`), RSS não medido", "",
                  "Nenhuma chamada paga foi feita no S3."]
        Path(evl).mkdir(parents=True, exist_ok=True)
        out = Path(evl) / "s3-lat.md"
        out.write_text(com_veredito("# S3 (cadeia de latência): 1.º estágio local\n\n" + "\n".join(linhas)), encoding="utf-8")
        return out
    cfgs, vistos = [], set()
    for n in escolha_lat.melhores_por_p95(todos, 6, so=lambda n: n in S2_BRACOS):
        s = ler_braco(n)
        chave = (s["modelo"], s["texto"])
        if chave not in vistos:
            vistos.add(chave)
            cfgs.append(nome_braco(s["modelo"], k, s["texto"], primeiro="local"))
        if len(cfgs) == 2:
            break
    if not cfgs:
        raise perguntas.PerguntasError("nenhum braço do S2 passa hit@5 ≥ 79/83 e `pt` ≥ 46/50: o S3 não tem o que medir")
    _rodar(base, "S3", cfgs)
    return relatorio("s3-lat.md", f"S3 (cadeia de latência): 1.º estágio local, K_local = {k}", cfgs, evl,
                     extra=[f"", f"K_local = {k} (menor K com recall ≥ {metas_lat.HIT5_DEV}/83 e `pt` ≥ {metas_lat.PT_DEV}/50 no 1.º estágio local). Sem chamada de embedding nestes braços."])


def lat_s4(base):
    base = Path(base)
    ev1, ev2, evl = pastas(base)
    todos = ler_dev(evl)
    melhor = escolha_lat.melhores_por_p95({n: d for n, d in todos.items() if n.startswith("rr:") and ler_braco(n)["lotes"] == 1 and not ler_braco(n)["hedge"]}, 1)
    if not melhor:
        raise perguntas.PerguntasError("nenhuma configuração com hit@5 ≥ 79/83 e `pt` ≥ 46/50 nos dados do dev: o S4 não tem base")
    b = ler_braco(melhor[0])
    nomes = [nome_braco(b["modelo"], b["K"], b["texto"], lotes, hedge, b["primeiro"]) for lotes, hedge in ((2, False), (1, True), (2, True))]
    _rodar(base, "S4", nomes)
    return relatorio("s4-lat.md", "S4 (cadeia de latência): lotes em paralelo e pedido duplicado", nomes, evl,
                     extra=["", f"Base: `{melhor[0]}`, a de menor p95 do dev com hit@5 ≥ {metas_lat.HIT5_DEV}/83 e `pt` ≥ {metas_lat.PT_DEV}/50. A coluna `hedge` é a parte das perguntas com pedido duplicado."])


def pasta_cache(base):
    return Path(base) / "tools" / "lab-rag" / "indices" / "cache-consulta"


def lat_s5(base):
    """Cold pass (fills the cache) and warm pass (0 calls); only the separate report counts the warm one."""
    base = Path(base)
    ev1, ev2, evl = pastas(base)
    todos = ler_dev(evl)
    melhor = escolha_lat.melhores_por_p95(todos, 1)
    if not melhor:
        raise perguntas.PerguntasError("nenhuma configuração com hit@5 ≥ 79/83 e `pt` ≥ 46/50 nos dados do dev: o S5 não tem braço")
    nome = melhor[0]
    cache = pasta_cache(base)
    c = contexto(base, "lat-s5", "S5", _modelos([nome]))
    paginas = perguntas.carregar_paginas(c.corpus)
    qs = perguntas_dev(c)
    with trava_paga(evl):
        abrir_cliente(c)
        if f"s5:frio:{nome}" not in ler_dev(evl):
            anunciar(c, "S5", estimar_braco(ler_braco(nome), c.guarda.precos))
            medir_braco(c, nome, qs, paginas, "persistente", cache_dir=cache, ler=False, chave=f"s5:frio:{nome}", slice_="S5")
            print(f"real S5: US$ {real_slice(c, 'S5'):.4f}")
        n0 = len(c.guarda.livro.linhas())
        medir_braco(c, nome, qs, paginas, "persistente", cache_dir=cache, ler=True, chave=f"s5:quente:{nome}", slice_="S5")
        if len(c.guarda.livro.linhas()) != n0:
            raise ApiError("a passada quente escreveu no livro", 5)
    todos = ler_dev(evl)
    frio, quente = todos[f"s5:frio:{nome}"], todos[f"s5:quente:{nome}"]
    t = [f"# S5 (cadeia de latência): cache, medido à parte", "",
         f"Braço: `{nome}` (o de menor p95 do dev com hit@5 ≥ {metas_lat.HIT5_DEV}/83 e `pt` ≥ {metas_lat.PT_DEV}/50). n=83. Cache em `indices/cache-consulta/` (fora do git).", "",
         "## a frio (entra na meta)", ""] + tabela_arms([f"s5:frio:{nome}"], todos) + \
        ["", "## a quente (não entra na meta)", ""] + tabela_arms([f"s5:quente:{nome}"], todos) + \
        ["", f"A passada quente fez 0 chamadas à API e somou US$ 0 ao livro. Frio: p95 {escolha_lat.p95(frio):.4f} s; quente: p95 {escolha_lat.p95(quente):.4f} s."]
    out = Path(evl) / "s5-lat.md"
    out.write_text(com_veredito("\n".join(t)), encoding="utf-8")
    return out


def avaliar_lat(base, braco, conexao="persistente", cache=False):
    """One arm on dev, cold (no cache read). With `--cache` writes/reads the separate cache and stores it under `cache:<braço>`."""
    base = Path(base)
    if conexao not in ("persistente", "nova"):
        raise perguntas.PerguntasError("--conexao precisa ser persistente ou nova")
    ler_braco(braco)
    c = contexto(base, "avaliar-lat", "S2", _modelos([braco]), persistente=conexao == "persistente")
    paginas = perguntas.carregar_paginas(c.corpus)
    qs = perguntas_dev(c)
    with trava_paga(c.evl):
        abrir_cliente(c, conexao == "persistente")
        anunciar(c, "S2", estimar_braco(ler_braco(braco), c.guarda.precos))
        medir_braco(c, braco, qs, paginas, conexao, cache_dir=pasta_cache(base) if cache else None, ler=False, chave=("cache:" if cache else "") + braco)
        print(f"real S2: US$ {real_slice(c, 'S2'):.4f}")
    return Path(c.evl) / "dev-lat.json"
