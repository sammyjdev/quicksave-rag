"""API client: the only module that talks to the network. Address and key come only from the environment
(LAB_API_BASE, LAB_API_KEY; `LAB_LLM_MODELO` when the LLM is used); the key goes only in the Authorization header.
Every call goes through the spend guard (`gasto.py`)."""
import base64, http.client, json, os, threading, time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from urllib.parse import urlsplit, unquote
import gasto

VARIAVEIS = ("LAB_API_BASE", "LAB_API_KEY")
VARIAVEL_LLM = "LAB_LLM_MODELO"
INSTR_EMB = ("Instruct: Given a question about tabletop RPG rules, in English or Portuguese, "
             "retrieve the rulebook page that answers it\nQuery: ")
INSTR_RERANK = "Given a question about tabletop RPG rules, in English or Portuguese, retrieve the rulebook page that answers it"
PROMPT_CHUNK = ("Below is one page of a tabletop RPG rulebook, one numbered line per row. "
                "Reply with only a JSON list of increasing line numbers where a new topic starts, for example [4, 9]. "
                "Do not explain.\n\n")
INSTRUCOES = {INSTR_EMB, INSTR_RERANK, PROMPT_CHUNK}
# Documents that may be sent to the paid API: besides this, their line in `ATRIBUICAO.md` needs
# `CC-BY-4.0` and `api`. Changing this list requires changing the test that pins it.
API_PERMITIDOS = frozenset({"srd-5.1", "srd-5.2.1"})
TENTATIVAS = 3


class ApiError(Exception):
    def __init__(self, msg, codigo=5):
        super().__init__(msg)
        self.codigo = codigo


def _falta(nomes):
    faltam = [v for v in nomes if not os.environ.get(v)]
    if faltam:
        raise ApiError(f"falta {', '.join(faltam)} no ambiente; nenhuma chamada foi feita", 2)


def _base():
    """LAB_API_BASE without the trailing slash; variable missing or not https:// -> ApiError 2, before any connection."""
    _falta(("LAB_API_BASE",))
    base = os.environ["LAB_API_BASE"].rstrip("/")
    if not base.startswith("https://"):
        raise ApiError("LAB_API_BASE precisa começar com https://; nenhuma chamada foi feita", 2)
    return base


def modelo_llm():
    """LLM id, only from `LAB_LLM_MODELO`."""
    _falta((VARIAVEL_LLM,))
    return os.environ[VARIAVEL_LLM]


def ambiente(llm=False):
    """(address, key) from the environment; with llm=True also requires `LAB_LLM_MODELO`. Failure -> ApiError 2, before any connection."""
    _falta(VARIAVEIS + ((VARIAVEL_LLM,) if llm else ()))
    return _base(), os.environ["LAB_API_KEY"]


def pagina(doc, texto):
    return ("pagina", texto, doc)


def pergunta(texto):
    return ("pergunta", texto, None)


def instrucao(texto):
    return ("instrucao", texto, None)


def _enviar_real(url, cabecalhos, corpo, timeout):
    import urllib.request, urllib.error
    req = urllib.request.Request(url, data=corpo, headers=cabecalhos, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (OSError, ValueError):
        return 0, {}


class Cliente:
    def __init__(self, chave, guarda, licencas, perguntas, sender=None, esperar=time.sleep, saidas=None):
        self._chave = chave
        self.guarda, self.licencas, self.perguntas = guarda, licencas, set(perguntas)
        self.saidas = saidas or {}  # doc -> `api` | `local`; no entry means `local`
        self.sender, self.esperar = sender or _enviar_real, esperar

    def __repr__(self):
        return "Cliente(<chave oculta>)"

    @classmethod
    def do_ambiente(cls, guarda, licencas, perguntas, sender=None, esperar=time.sleep, saidas=None):
        try:
            chave = ambiente()[1]
        except ApiError:
            return None
        return cls(chave, guarda, licencas, perguntas, sender, esperar, saidas)

    def _pode_ir(self, doc):
        return self.licencas.get(doc) == "CC-BY-4.0" and self.saidas.get(doc) == "api" and doc in API_PERMITIDOS

    def _texto(self, partes):
        for tipo, texto, doc in partes:
            if not texto.strip():
                continue
            if tipo == "pagina" and self._pode_ir(doc):
                continue
            if tipo == "pergunta" and texto in self.perguntas:
                continue
            if tipo == "instrucao" and texto in INSTRUCOES:
                continue
            raise ApiError("texto de outra origem; nada foi enviado", 2)
        return "".join(t for _, t, _ in partes)

    def _post(self, url, corpo):
        cab = {"Authorization": f"Bearer {self._chave}", "Content-Type": "application/json"}
        dados = json.dumps(corpo).encode("utf-8")
        status = 0
        for tentativa in range(1, TENTATIVAS + 1):
            status, js = self.sender(url, cab, dados, 30)
            if status == 200:
                return js
            if not (status == 429 or status >= 500 or status == 0) or tentativa == TENTATIVAS:
                break
            self.esperar(tentativa)  # 1 s, then 2 s
        raise ApiError(f"API falhou: {status}")

    def _chamar(self, modelo, tin, tout, url, corpo, ler):
        cid = self.guarda.reservar(modelo, tin, tout)
        try:
            js = self._post(url, corpo)
            saida, tok_in, tok_out = ler(js)
        except ApiError:
            self.guarda.falhar(cid)
            raise
        except (KeyError, IndexError, TypeError):
            self.guarda.falhar(cid)
            raise ApiError("API falhou: resposta fora do formato")
        self.guarda.fechar(cid, tok_in, tok_out)
        return saida

    def embeddings(self, modelo, itens):
        textos = [self._texto(p) for p in itens]
        corpo = {"model": modelo, "input": textos, "encoding_format": "float"}

        def ler(js):
            vs = [d["embedding"] for d in js["data"]]
            if len(vs) != len(textos):
                raise KeyError("data")
            return vs, js.get("usage", {}).get("prompt_tokens"), None
        return self._chamar(modelo, gasto.est_embed(textos), 0, f"{_base()}/openai/embeddings", corpo, ler)

    def rerank(self, modelo, pergunta_partes, paginas, instrucao_txt=INSTR_RERANK):
        q = self._texto(pergunta_partes)
        docs = [self._texto(p) for p in paginas]
        self._texto([instrucao(instrucao_txt)])
        corpo = {"queries": [q] * len(docs), "documents": docs, "instruction": instrucao_txt}

        def ler(js):
            sc = js["scores"]
            if len(sc) != len(docs):
                raise KeyError("scores")
            return sc, js.get("input_tokens"), None
        est = gasto.est_rerank([(d, q, instrucao_txt) for d in docs])
        return self._chamar(modelo, est, 0, f"{_base()}/inference/{modelo}", corpo, ler)

    def chat(self, modelo, partes, max_tokens):
        prompt = self._texto(partes)
        corpo = {"model": modelo, "messages": [{"role": "user", "content": prompt}], "temperature": 0, "max_tokens": max_tokens}

        def ler(js):
            u = js.get("usage") or {}
            return js["choices"][0]["message"]["content"], u.get("prompt_tokens"), u.get("completion_tokens") if u.get("prompt_tokens") is not None else None
        tin, tout = gasto.est_chat(prompt, max_tokens)
        return self._chamar(modelo, tin, tout, f"{_base()}/openai/chat/completions", corpo, ler)


# ---------------------------------------------------------------- latency round

def _sem_proxy(host):
    """NO_PROXY: comma-separated list; `*` or a domain suffix."""
    lista = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    for item in (x.strip().lstrip(".").lower() for x in lista.split(",") if x.strip()):
        if item == "*" or host.lower() == item or host.lower().endswith("." + item):
            return True
    return False


def _conexao_real(host, timeout):
    """Direct HTTPS or through a CONNECT tunnel of the HTTPS_PROXY proxy (the proxy credential never leaves this function)."""
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy and not _sem_proxy(host):
        u = urlsplit(proxy)
        c = http.client.HTTPSConnection(u.hostname, u.port or 3128, timeout=timeout) if u.scheme == "https" else http.client.HTTPConnection(u.hostname, u.port or 3128, timeout=timeout)
        cab = {}
        if u.username:
            cred = f"{unquote(u.username)}:{unquote(u.password or '')}".encode()
            cab["Proxy-Authorization"] = "Basic " + base64.b64encode(cred).decode()
        c.set_tunnel(host, 443, headers=cab)
        return c
    return http.client.HTTPSConnection(host, timeout=timeout)


class SenderPersistente:
    """Sender with one HTTPS connection per thread (`--conexao persistente`). A connection closed by the server is reopened
    once without counting as a retry; `reuso` says whether the last call of the thread used an already open connection."""

    def __init__(self, fabrica=None, manter=True):
        self._fabrica = fabrica or _conexao_real
        self._manter = manter  # False = new connection on every call (`--conexao nova`)
        self._tl = threading.local()

    @property
    def reuso(self):
        return getattr(self._tl, "reuso", None)

    def _fechar(self, host):
        c = getattr(self._tl, "conns", {}).pop(host, None)
        if c is not None:
            try:
                c.close()
            except Exception:
                pass

    def fechar(self):
        for h in list(getattr(self._tl, "conns", {})):
            self._fechar(h)

    def __call__(self, url, cabecalhos, corpo, timeout):
        u = urlsplit(url)
        host, caminho = u.hostname, u.path + (("?" + u.query) if u.query else "")
        if not hasattr(self._tl, "conns"):
            self._tl.conns = {}
        for passo in (0, 1):
            reuso = host in self._tl.conns
            try:
                if not reuso:
                    self._tl.conns[host] = self._fabrica(host, timeout)
                c = self._tl.conns[host]
                c.request("POST", caminho, body=corpo, headers=cabecalhos)
                r = c.getresponse()
                dados = r.read()
            except Exception:  # no error text is passed on: it may contain the proxy URL
                self._fechar(host)
                if reuso and passo == 0:
                    continue  # the server closed the idle connection: reopen once
                self._tl.reuso = False
                return 0, {}
            self._tl.reuso = reuso
            if getattr(r, "will_close", False) or not self._manter:
                self._fechar(host)
            if r.status != 200:
                return r.status, {}
            try:
                return 200, json.loads(dados.decode("utf-8"))
            except ValueError:
                return 0, {}
        return 0, {}


class ClienteLat(Cliente):
    """Latency round client: checks the text against the page, times each call, splits into batches and duplicates the slow request."""

    def __init__(self, chave, guarda, licencas, perguntas, sender=None, esperar=time.sleep, paginas=None, hedge_s=1.0, em_voo_max=4, saidas=None):
        super().__init__(chave, guarda, licencas, perguntas, sender, esperar, saidas)
        self.paginas = paginas      # {(doc, page): text}; None = only check the doc license
        self.hedge_s, self.em_voo_max = hedge_s, em_voo_max
        self._ok, self._acc = set(), []
        self._lock = threading.Lock()
        self._voo = threading.BoundedSemaphore(em_voo_max)
        self._pool = self._orq = None
        self._doc_cache = {}

    def __repr__(self):
        return "ClienteLat(<chave oculta>)"

    def fechar(self):
        for p in (self._pool, self._orq):
            if p:
                p.shutdown(wait=False, cancel_futures=True)
        f = getattr(self.sender, "fechar", None)
        if f:
            f()

    # --- text: must be an excerpt of a page of a CC-BY-4.0 doc
    def _na_pagina(self, doc, texto):
        if isinstance(doc, tuple):
            return texto in (self.paginas or {}).get(doc, "") if self.paginas is not None else True
        if self.paginas is None:
            return True
        if doc not in self._doc_cache:
            self._doc_cache[doc] = [t for (d, _), t in self.paginas.items() if d == doc]
        return any(texto in t for t in self._doc_cache[doc])

    def _texto(self, partes):
        norm = [(t, x, d[0] if isinstance(d, tuple) else d) for t, x, d in partes]
        saida = super()._texto(norm)
        for tipo, texto, doc in partes:
            if tipo == "pagina" and texto.strip():
                chave = (doc, hash(texto))
                if chave in self._ok:
                    continue
                if not self._na_pagina(doc, texto):
                    raise ApiError("texto de outra origem; nada foi enviado", 2)
                self._ok.add(chave)
        return saida

    # --- per-question measurement
    def iniciar_medida(self):
        with self._lock:
            self._acc = []

    def _anotar(self, **kw):
        with self._lock:
            self._acc.append(kw)

    def medida(self):
        with self._lock:
            a = list(self._acc)
        return {"chamadas": sum(x["chamadas"] for x in a), "tokens": sum(x["tokens"] or 0 for x in a), "usd": sum(x["usd"] for x in a),
                "reuso": "sim" if a and all(x["reuso"] for x in a) else "não", "hedge": "sim" if any(x["hedge"] for x in a) else "não"}

    def _post_com_reuso(self, url, corpo):
        with self._voo:
            js = self._post(url, corpo)
        return js, bool(getattr(self.sender, "reuso", False))

    def _chamar(self, modelo, tin, tout, url, corpo, ler):
        cid = self.guarda.reservar(modelo, tin, tout)
        try:
            js, reuso = self._post_com_reuso(url, corpo)
            saida, tok_in, tok_out = ler(js)
        except ApiError:
            self.guarda.falhar(cid)
            raise
        except (KeyError, IndexError, TypeError):
            self.guarda.falhar(cid)
            raise ApiError("API falhou: resposta fora do formato")
        usd = self.guarda.fechar(cid, tok_in, tok_out)
        self._anotar(chamadas=1, tokens=tok_in, usd=usd, reuso=reuso, hedge=False)
        return saida

    # --- rerank with batches and a duplicate request
    def _req(self):
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=self.em_voo_max)
        return self._pool

    def _pedido(self, modelo, est, url, corpo, ler, hedge):
        cids = [self.guarda.reservar(modelo, est, 0)]
        if not hedge:
            futs = {}
            try:
                js, reuso = self._post_com_reuso(url, corpo)
                saida, tok, _ = ler(js)
            except ApiError:
                self.guarda.falhar(cids[0])
                raise
            except (KeyError, IndexError, TypeError):
                self.guarda.falhar(cids[0])
                raise ApiError("API falhou: resposta fora do formato")
            usd = self.guarda.fechar(cids[0], tok, None)
            self._anotar(chamadas=1, tokens=tok, usd=usd, reuso=reuso, hedge=False)
            return saida
        futs = {self._req().submit(self._post_com_reuso, url, corpo): cids[0]}
        hedgeou = False
        ok = None
        pend = set(futs)
        espera = self.hedge_s
        while pend and ok is None:
            feitos, pend = wait(pend, timeout=espera, return_when=FIRST_COMPLETED)
            if not feitos and not hedgeou:
                try:
                    c2 = self.guarda.reservar(modelo, est, 0)  # the duplicate also goes through the spend guard
                except gasto.GastoError:
                    espera = None
                    continue
                cids.append(c2)
                f2 = self._req().submit(self._post_com_reuso, url, corpo)
                futs[f2] = c2
                pend.add(f2)
                hedgeou = True
                espera = None
                continue
            for f in feitos:
                try:
                    js, reuso = f.result()
                    ok = (ler(js), reuso)
                    break
                except (ApiError, KeyError, IndexError, TypeError):
                    continue
            espera = None if hedgeou else espera
        if ok is None:
            for c in cids:
                self.guarda.falhar(c)
            raise ApiError("API falhou: sem resposta válida")
        (saida, tok, _), reuso = ok
        usd = 0.0
        erro = None
        for c in cids:
            try:
                usd += self.guarda.fechar(c, tok, None)
            except gasto.GastoError as e:
                erro = e
        for f in pend:
            f.cancel()
        self._anotar(chamadas=len(cids), tokens=tok * len(cids) if tok is not None else None, usd=usd, reuso=reuso, hedge=hedgeou)
        if erro:
            raise erro
        return saida

    def rerank_lat(self, modelo, pergunta_partes, paginas, instrucao_txt=INSTR_RERANK, lotes=1, hedge=False):
        q = self._texto(pergunta_partes)
        docs = [self._texto(p) for p in paginas]
        self._texto([instrucao(instrucao_txt)])
        n = len(docs)
        meio = -(-n // lotes) if lotes > 1 else n
        faixas = [(i, min(n, i + meio)) for i in range(0, n, meio)] if n else []

        def um(a, b):
            ds = docs[a:b]
            corpo = {"queries": [q] * len(ds), "documents": ds, "instruction": instrucao_txt}

            def ler(js):
                sc = js["scores"]
                if len(sc) != len(ds):
                    raise KeyError("scores")
                return sc, js.get("input_tokens"), None
            est = gasto.est_rerank([(d, q, instrucao_txt) for d in ds])
            return self._pedido(modelo, est, f"{_base()}/inference/{modelo}", corpo, ler, hedge)
        if len(faixas) <= 1:
            return um(0, n)
        if self._orq is None:
            self._orq = ThreadPoolExecutor(max_workers=lotes)
        futs = [self._orq.submit(um, a, b) for a, b in faixas]
        saida = []
        erro = None
        for f in futs:
            try:
                saida += f.result()
            except (ApiError, gasto.GastoError) as e:
                erro = erro or e
        if erro:
            raise erro
        return saida
