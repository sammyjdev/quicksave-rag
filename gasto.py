"""Round 2 spending guard: estimates, checks the limit, records in the ledger and closes with the API's count."""
import fcntl, json, math, threading
from datetime import datetime, timezone
from pathlib import Path
import metas_r2


class GastoError(Exception):
    codigo = 4


def _usd_do_livro(linha, campo):
    """A US$ value read back from the ledger: a finite number of at least 0, else the ledger is corrupt."""
    v = linha.get(campo, 0.0)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise GastoError(f"livro de gasto corrompido: {campo} não é número")
    try:
        ok = math.isfinite(v) and v >= 0
    except OverflowError:
        ok = False
    if not ok:
        raise GastoError(f"livro de gasto corrompido: {campo} inválido")
    return v


def hoje_sp():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date().isoformat()


def est_embed(textos):
    return sum(math.ceil(len(t) / 3) + 16 for t in textos)


def est_rerank(pares):
    """pairs: (page, question, instruction)"""
    return sum(math.ceil((len(p) + len(q) + len(i)) / 3) + 32 for p, q, i in pares)


def est_chat(prompt, max_tokens):
    return math.ceil(len(prompt) / 3), max_tokens


def usd(tokens_entrada, preco_entrada, tokens_saida=0, preco_saida=None):
    return tokens_entrada * preco_entrada / 1e6 + tokens_saida * (preco_saida or 0) / 1e6


class Precos:
    def __init__(self, modelos, hoje):
        self.modelos, self.hoje = modelos, hoje

    def preco(self, modelo):
        m = self.modelos.get(modelo)
        if not m or m.get("acessado_em") != self.hoje or m.get("usd_1m_entrada") is None:
            raise GastoError(f"preço não lido hoje: {modelo}")
        return m["usd_1m_entrada"], m.get("usd_1m_saida")

    def preco_cache(self, modelo):
        """{"entrada", "saida", "lido", "gravado"} per 1M tokens, all read today; a cache price empty, 0 or without
        origin (`lido`, or `cobrado como entrada` with the input price), or a read price above the higher of input and
        write, is refused."""
        p_in, p_out = self.preco(modelo)
        m = self.modelos[modelo]
        if not _preco_ok(p_in) or not _preco_ok(p_out):
            raise GastoError(f"preço não lido hoje: {modelo} (entrada ou saída)")
        r = {"entrada": p_in, "saida": p_out}
        for parte in ("lido", "gravado"):
            v, origem = m.get(f"usd_1m_cache_{parte}"), m.get(f"origem_cache_{parte}")
            if not _preco_ok(v) or v == 0 or origem not in ("lido", "cobrado como entrada") \
                    or (origem == "cobrado como entrada" and v != p_in):
                raise GastoError(f"preço de cache sem valor ou sem origem: {modelo} ({parte})")
            r[parte] = v
        if r["lido"] > max(r["entrada"], r["gravado"]):
            raise GastoError(f"preço de cache incoerente: {modelo} (leitura acima da entrada e da gravação)")
        return r


def _preco_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def carregar_precos(caminho, hoje=None):
    try:
        modelos = json.loads(Path(caminho).read_text(encoding="utf-8")).get("modelos", {})
    except (OSError, ValueError):
        modelos = {}
    return Precos(modelos, hoje or hoje_sp())


def _agora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_TRAVADOS = threading.local()  # ledger paths this thread holds under `sob_trava`


def _travados():
    if not hasattr(_TRAVADOS, "caminhos"):
        _TRAVADOS.caminhos = set()
    return _TRAVADOS.caminhos


class Livro:
    """Append-only JSONL with an fcntl lock. Spending is always reread from the file.

    Reads take a shared lock, so they never see a line another thread or process is still writing;
    a read inside `sob_trava` on the same thread already holds the lock and does not take it again."""

    PADROES_R2 = ("s[3-9]-r2-*.md", "final-r2*.md")

    def __init__(self, caminho, padroes=None):
        self.caminho = Path(caminho)
        self.padroes = tuple(padroes or self.PADROES_R2)

    def _com_relatorio(self):
        d = self.caminho.parent
        # the baseline report (local, US$ 0) is not proof of spending
        return any(True for pat in self.padroes for _ in d.glob(pat))

    def linhas(self):
        if not self.caminho.exists():
            if self._com_relatorio():
                raise GastoError("livro de gasto ausente ou corrompido")
            return []
        try:
            texto = self._ler()
        except FileNotFoundError:
            if self._com_relatorio():
                raise GastoError("livro de gasto ausente ou corrompido")
            return []
        saida = []
        for l in texto.split("\n"):
            if not l.strip():
                continue
            try:
                d = json.loads(l)
                assert isinstance(d, dict) and "id" in d and "estado" in d
            except (ValueError, AssertionError):
                raise GastoError("livro de gasto ausente ou corrompido")
            saida.append(d)
        return saida

    def _ler(self):
        if str(self.caminho.resolve()) in _travados():
            return self.caminho.read_text(encoding="utf-8")
        with open(self.caminho, encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_SH)
            try:
                return f.read()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    @staticmethod
    def somar(linhas):
        ultimo = {}
        for l in linhas:
            ultimo[l["id"]] = l
        total = 0.0
        for l in ultimo.values():
            if l["estado"] == "fechada":
                total += _usd_do_livro(l, "usd_real")
            elif l["estado"] in ("falhou", "reservada"):
                total += _usd_do_livro(l, "usd_est")
        return total

    def gasto(self):
        return self.somar(self.linhas())

    def sob_trava(self, fn):
        """`fn(escrever)` runs with the ledger locked; `escrever(linha)` appends one line."""
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        chave = str(self.caminho.resolve())
        with open(self.caminho, "a", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            _travados().add(chave)
            try:
                def escrever(linha):
                    f.write(json.dumps(linha, ensure_ascii=False) + "\n")
                    f.flush()
                return fn(escrever)
            finally:
                _travados().discard(chave)
                fcntl.flock(f, fcntl.LOCK_UN)


class Guarda:
    def __init__(self, livro, precos, comando, slice, dev=True, hoje=None, limites=None):
        self.livro = livro if isinstance(livro, Livro) else Livro(livro)
        self.precos = carregar_precos(precos, hoje)
        self.comando, self.slice, self.dev = comando, slice, dev
        self.limites = limites or metas_r2  # module with `GASTO_DEV_USD` and `GASTO_PARADA_USD`
        self.abertas = {}

    @property
    def limite(self):
        return self.limites.GASTO_DEV_USD if self.dev else self.limites.GASTO_PARADA_USD

    def _recusa(self, gasto, est):
        return GastoError(f"teto de gasto: gasto {gasto:.4f} + estimativa {est:.4f} acima de {self.limite:.2f}")

    def conferir_total(self, usd_total):
        g = self.livro.gasto()
        if g + usd_total > self.limite:
            raise self._recusa(g, usd_total)

    def pode_final(self, usd_est):
        g = self.livro.gasto()
        if g + 1.5 * usd_est > self.limites.GASTO_PARADA_USD:
            raise GastoError(f"teto de gasto: gasto {g:.4f} + 1,5 × estimativa {usd_est:.4f} acima de {self.limites.GASTO_PARADA_USD:.2f}")

    def reservar(self, modelo, tokens_entrada, tokens_saida):
        p_in, p_out = self.precos.preco(modelo)  # before any write
        if tokens_saida and p_out is None:
            raise GastoError(f"preço não lido hoje: {modelo} (saída)")
        return self._reservar(modelo, tokens_entrada, tokens_saida, (p_in, p_out), usd(tokens_entrada, p_in, tokens_saida, p_out))

    def reservar_agente(self, modelo, tokens_entrada, tokens_saida):
        """A data-agent send: input at the higher of the input and cache write prices (the cache prices must be valid)."""
        pc = self.precos.preco_cache(modelo)  # before any write
        est = usd(tokens_entrada, max(pc["entrada"], pc["gravado"]), tokens_saida, pc["saida"])
        cid = self._reservar(modelo, tokens_entrada, tokens_saida, (pc["entrada"], pc["saida"]), est)
        self.abertas[cid]["pc"] = pc
        return cid

    def _reservar(self, modelo, tokens_entrada, tokens_saida, precos, est):
        p_in, p_out = precos
        self.livro.linhas()  # ledger missing while a report exists, or an unreadable line: exit 4 before creating the file

        def f(escrever):
            linhas = self.livro.linhas()
            cid = f"c{len({l['id'] for l in linhas}) + 1:04d}"
            base = {"t": _agora(), "id": cid, "comando": self.comando, "slice": self.slice, "modelo": modelo,
                    "tokens_est": tokens_entrada + tokens_saida, "usd_est": est}
            g = self.livro.somar(linhas)
            if g + est > self.limite:
                escrever({**base, "estado": "recusada"})
                raise self._recusa(g, est)
            escrever({**base, "estado": "estimada"})
            escrever({**base, "estado": "reservada"})
            self.abertas[cid] = {**base, "p": (p_in, p_out)}
            return cid
        return self.livro.sob_trava(f)

    def _anexar(self, linha):
        self.livro.sob_trava(lambda escrever: escrever(linha))

    def falhar(self, cid):
        a = self.abertas.pop(cid)
        self._anexar({**{k: v for k, v in a.items() if k not in ("p", "pc")}, "t": _agora(), "estado": "falhou"})

    def fechar_cache(self, cid, entrada, cache_lido, cache_gravado, saida):
        """Closes a data-agent send with each part at its price; a cache write not reported prices the part
        without cache at the higher of input and cache write. Returns the US$ written."""
        a = self.abertas.pop(cid)
        pc = a["pc"]
        lido, grav = cache_lido or 0, cache_gravado or 0
        sem = max(0, entrada - lido - grav)
        p_sem = pc["entrada"] if cache_gravado is not None else max(pc["entrada"], pc["gravado"])
        valor = (sem * p_sem + lido * pc["lido"] + grav * pc["gravado"] + saida * pc["saida"]) / 1e6
        total = entrada + saida
        base = {k: v for k, v in a.items() if k not in ("p", "pc")}
        self._anexar({**base, "t": _agora(), "estado": "fechada", "tokens_api": total, "tokens_entrada": entrada,
                      "cache_lido": cache_lido, "cache_gravado": cache_gravado, "usd_real": valor})
        if total > 1.5 * a["tokens_est"]:
            raise GastoError(f"estimador abaixo do real: API contou {total} tokens, estimativa {a['tokens_est']}")
        return valor

    def fechar(self, cid, tokens_api, tokens_saida=None, bruto=None):
        a = self.abertas.pop(cid)
        base = {k: v for k, v in a.items() if k != "p"}
        base["t"] = _agora()
        if tokens_api is None:
            linha = {**base, "estado": "fechada", "tokens_api": None, "usd_real": a["usd_est"], "nota": "sem contagem da API"}
            total = None
        else:
            p_in, p_out = a["p"]
            total = tokens_api + (tokens_saida or 0)
            linha = {**base, "estado": "fechada", "tokens_api": total, "usd_real": usd(tokens_api, p_in, tokens_saida or 0, p_out)}
        if bruto is not None:
            linha["bruto"] = bruto
        self._anexar(linha)
        if total is not None and total > 1.5 * a["tokens_est"]:
            raise GastoError(f"estimador abaixo do real: API contou {total} tokens, estimativa {a['tokens_est']}")
        return linha["usd_real"]
