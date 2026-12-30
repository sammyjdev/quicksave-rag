"""The 20-question comparison of the 5 real models: 1 model at a time, each answer graded right or wrong, cost from the ledger.

`--ensaio` runs the whole path with 5 fake senders, fictitious prices and a virtual clock: no key, no connection, US$ 0.
Results go to `resultados.jsonl` 1 line per question and model as each ends; `comparacao.md` is the report."""
import fcntl, hashlib, json, math, re, statistics, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import agente_dados, gasto, modelos_agente as M, sandbox_codigo

PASTA = Path(__file__).resolve().parent
PERGUNTAS = PASTA / "exemplos" / "perguntas-agente.json"
RESPOSTAS_ENSAIO = PASTA / "exemplos" / "respostas-ensaio.json"
TETO_FUMACA_USD = 0.08  # counted from the ledger total when the smoke round started
ULTIMO = "gpt-oss"  # the model with a daily limit runs last
INTERVALO_S = 60  # between the starts of 2 sends to it
DIA_TOKENS, DIA_ENVIOS = 200000, 100  # its limit in 24 h, counted in the ledger
SEM_PROVEDOR_SEGUIDAS = 3
FMT_T = "%Y-%m-%dT%H:%M:%SZ"
USO = ("uso: lab.py comparar-modelos --ensaio --saida <pasta> | --rodada fumaca|completa --saida <pasta> "
       "--livro <livro de gasto> --precos <preços lidos hoje> [--continuar] [--pedir-chaves] [--comparar-esforco]")
OPCOES = ("--rodada", "--saida", "--livro", "--precos")
FLAGS = ("--ensaio", "--continuar", "--pedir-chaves", "--comparar-esforco")
ESFORCOS = ("low", "medium")  # the effort comparison: each question once in each, per model
LIMITE_ESFORCO = 4000  # output tokens per send in the effort comparison
TENTATIVAS_ESFORCO = 1
SEM_GABARITO = ("g10", "l07")  # questions whose expected answer is arguable

rodar_codigo = sandbox_codigo.rodar  # looked up at run time


def _relogio():
    return time.monotonic()


def _esperar(s):
    time.sleep(s)


class UsoError(Exception):
    codigo = 2


class LimiteDia(M.ProvedorError):
    """The next send to the model with a daily limit would pass it: only that model stops (exit 5)."""


# --- questions and grading ---------------------------------------------------------------------------------------
def carregar_perguntas(caminho=PERGUNTAS):
    dados = Path(caminho).read_bytes()
    d = json.loads(dados.decode("utf-8"))
    return {"perguntas": d["perguntas"], "fumaca": d["fumaca"], "sha256": hashlib.sha256(dados).hexdigest()}


def _numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _igual(e, v, tol):
    if e is None:
        return v is None
    if _numero(e):
        return _numero(v) and abs(v - e) <= tol + 1e-12
    if isinstance(e, str):
        return isinstance(v, str) and v.casefold() == e.casefold()
    return False


def nota(q, valor):
    """Right or wrong: a number within the question's tolerance, a text without case difference, a list without order
    unless `ordem`, `null` only with `null`."""
    e, tol = q["esperado"], q.get("tolerancia", 0) or 0
    if not isinstance(e, list):
        return _igual(e, valor, tol)
    if not isinstance(valor, list) or len(valor) != len(e):
        return False
    if q.get("ordem"):
        return all(_igual(a, b, tol) for a, b in zip(e, valor))
    resto = list(valor)
    for a in e:
        i = next((i for i, b in enumerate(resto) if _igual(a, b, tol)), None)
        if i is None:
            return False
        resto.pop(i)
    return True


# --- score and winner -------------------------------------------------------------------------------------------
def _ultimas(linhas):
    u = {}
    for l in linhas:
        u[(l["modelo"], l["id"])] = l
    return list(u.values())


def _soma(vals):
    """Sum of the counts; None when no line has the count; a list with a None gives (sum, True) as partial."""
    conhecidos = [v for v in vals if v is not None]
    if not conhecidos:
        return None, bool(vals)
    return sum(conhecidos), len(conhecidos) < len(vals)


def placar(linhas, modelos=None):
    """{nickname: {"acertos", "primeira", "concluidas", "envios", "usd", "entrada", "cache_lido", "cache_gravado",
    "saida", "segundos": [...]}} from the last line of each question and model."""
    p = {ap: None for ap in (modelos or [])}
    for l in _ultimas(linhas):
        p.setdefault(l["modelo"], None)
    out = {}
    for ap in p:
        ls = [l for l in _ultimas(linhas) if l["modelo"] == ap]
        r = {"acertos": sum(l["estado"] == "certa" for l in ls), "primeira": sum(bool(l.get("primeira")) for l in ls),
             "concluidas": sum(bool(l["concluida"]) for l in ls), "envios": sum(l.get("envios", 0) for l in ls),
             "usd": sum(l.get("usd", 0.0) for l in ls), "segundos": [l["segundos"] for l in ls if l.get("segundos") is not None]}
        for campo in ("entrada", "cache_lido", "cache_gravado", "saida"):
            r[campo] = _soma([l.get(campo) for l in ls])
        out[ap] = r
    return out


def vencedor(placar_, total):
    """The nicknames with the most right answers, then the lower ledger cost in 6 places; None if a round is incomplete."""
    if not placar_ or any(r["concluidas"] < total for r in placar_.values()):
        return None
    mais = max(r["acertos"] for r in placar_.values())
    cand = {ap: round(r["usd"], 6) for ap, r in placar_.items() if r["acertos"] == mais}
    menor = min(cand.values())
    return sorted(ap for ap, u in cand.items() if u == menor)


def linha_vencedor(placar_, total):
    v = vencedor(placar_, total)
    if v is None:
        falta = ", ".join(f"{ap}: {r['concluidas']} de {total} concluídas" for ap, r in placar_.items() if r["concluidas"] < total)
        return f"sem vencedor: rodada incompleta ({falta})"
    if len(v) == 1:
        return f"vencedor: {v[0]}"
    return "vencedores (empate em acertos e em custo em 6 casas): " + ", ".join(v)


# --- order, budget and the daily limit ----------------------------------------------------------------------------
def ordem_modelos(guarda):
    """From the lowest to the highest worst send price, with the model with a daily limit last."""
    outros = [ap for ap in M.APELIDOS if ap != ULTIMO]
    return sorted(outros, key=lambda ap: M.pior_envio(guarda, ap)) + [ULTIMO]


class Orcamento:
    """Each (cap, base): ledger total - base + worst case of what is left must stay within cap."""

    def __init__(self, livro, tetos, pendente=0.0):
        self.livro = livro if isinstance(livro, gasto.Livro) else gasto.Livro(livro)
        self.tetos, self.pendente = list(tetos), pendente

    def _passa(self, extra):
        g = self.livro.gasto()
        for teto, base in self.tetos:
            if g - base + self.pendente + extra > teto + 1e-12:
                return g - base, teto
        return None

    def inicio(self):
        p = self._passa(0.0)
        if p:
            raise gasto.GastoError(f"teto de gasto: {p[0]:.4f} no livro + pior caso {self.pendente:.4f} do que falta acima de {p[1]:.2f}")

    def cabe(self, usd):
        return self._passa(usd) is None

    def usar(self, usd):
        self.pendente = max(0.0, self.pendente - usd)


def orcamento(livro, tetos, pendente=0.0):
    return Orcamento(livro, tetos, pendente)


def _t(texto):
    try:
        return datetime.strptime(texto, FMT_T).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


class Controle:
    """Before each send to the model with a daily limit: its sends and tokens in the last 24 h, read from the ledger,
    plus this send must fit; then at least 60 s since the start of its last send."""

    def __init__(self, guarda, apelido, relogio, esperar, agora):
        self.guarda, self.apelido, self.mid = guarda, apelido, M.MODELOS[apelido][0]
        self.relogio, self.esperar, self.agora = relogio, esperar, agora
        self.ultimo = None

    def __call__(self, tokens):
        inicio, ultima = {}, {}
        for l in self.guarda.livro.linhas():
            if l.get("modelo") != self.mid:
                continue
            t = _t(l.get("t"))
            if t is not None and l["id"] not in inicio:
                inicio[l["id"]] = t
            ultima[l["id"]] = l
        desde = self.agora() - timedelta(hours=24)
        ids = [i for i, t in inicio.items() if t > desde]
        usados = 0
        for i in ids:
            l = ultima[i]
            usados += l["tokens_api"] if l.get("tokens_api") is not None else l.get("tokens_est", 0)
        if len(ids) + 1 > DIA_ENVIOS or usados + tokens > DIA_TOKENS:
            volta = (max(inicio[i] for i in ids) + timedelta(hours=24)).strftime(FMT_T)
            raise LimiteDia(f"{self.apelido}: limite do dia ({len(ids)} envios e {usados} tokens em 24 h); retomar depois de {volta}")
        if self.ultimo is not None:
            falta = INTERVALO_S - (self.relogio() - self.ultimo)
            if falta > 0:
                self.esperar(falta)
        self.ultimo = self.relogio()


def montar_modelos(guarda, orc, chaves, envios, relogio=None, esperar=None, agora=None):
    """{nickname: ModeloReal} in the comparison's order; the last one gets the daily limit and the 60 s interval."""
    relogio, esperar = relogio or _relogio, esperar or _esperar
    agora = agora or (lambda: datetime.now(timezone.utc))
    out = {}
    for ap in ordem_modelos(guarda):
        m = M.ModeloReal(ap, guarda, orc, chaves[ap], envios[ap], esperar=esperar)
        if ap == ULTIMO:
            m.antes = Controle(guarda, ap, relogio, esperar, agora)
        out[ap] = m
    return out


# --- the round ----------------------------------------------------------------------------------------------------
def feitos(caminho, esforco=False):
    """The (nickname, question id) already concluded in a results file; with `esforco`, (nickname, effort, id), counting
    also a question already paid for when a spending error stopped the round (`pago`), so it is never sent again."""
    p = Path(caminho)
    if not p.exists():
        return set()
    out = set()
    for t in p.read_text(encoding="utf-8").splitlines():
        if t.strip():
            l = json.loads(t)
            if l.get("concluida") or (esforco and l.get("pago")):
                out.add((l["modelo"], l.get("esforco"), l["id"]) if esforco else (l["modelo"], l["id"]))
    return out


def _contas(usos):
    if not usos:
        return {"entrada": 0, "cache_lido": 0, "cache_gravado": 0, "saida": 0}
    out = {}
    for campo in ("entrada", "cache_lido", "cache_gravado", "saida"):
        vals = [u[campo] for u in usos]
        out[campo] = None if any(v is None for v in vals) else sum(vals)
    return out


class Rodada:
    def __init__(self, perguntas, modelos, guarda, orc, resultados, gasto_bytes, operacao_bytes, rodar=None, relogio=None, feitos=None):
        self.perguntas, self.modelos, self.guarda, self.orc = perguntas, modelos, guarda, orc
        self.resultados = Path(resultados)
        self.gasto, self.operacao = gasto_bytes, operacao_bytes
        self.rodar = rodar or rodar_codigo
        self.relogio = relogio or _relogio
        self.feitos = set(feitos or ())
        self.linhas, self.parada = [], ""
        self.pior = {ap: M.pior_envio(guarda, ap) for ap in modelos}

    def _gravar(self, linha):
        self.linhas.append(linha)
        with open(self.resultados, "a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
            f.flush()

    def correr(self):
        """0: every question of every model concluded; 5: a model stopped or incomplete; 4: a spending cap."""
        pares = [(ap, q) for ap in self.modelos for q in self.perguntas if (ap, q["id"]) not in self.feitos]
        parados, seguidas, rc, motivos = set(), {}, 0, []
        for i, (ap, q) in enumerate(pares):
            if ap in parados:
                continue
            # worst case of what is left: 3 sends per open question of the models still running
            self.orc.pendente = agente_dados.TENTATIVAS * sum(self.pior[a] for a, _ in pares[i:] if a not in parados)
            modelo = self.modelos[ap]
            antes = (modelo.envios, modelo.usd, len(modelo.usos))
            t0 = self.relogio()
            estado, r = None, None
            try:
                self.orc.inicio()
                r = agente_dados.responder(q["pergunta"], modelo, self.gasto, self.operacao, rodar=self.rodar)
            except gasto.GastoError as e:
                self.parada = f"{ap}: {e}"
                return 4
            except LimiteDia as e:
                parados.add(ap)
                motivos.append(str(e))
                rc = 5
                continue
            except M.SemProvedor:
                estado = "sem provedor"
            except M.ProvedorError as e:
                estado = "parado"
                motivos.append(str(e))
            if r is not None:
                estado = "certa" if r["ok"] and nota(q, r["valor"]) else "errada"
            tentativas = (len(r["tentativas"]) + (1 if r["ok"] else 0)) if r else None
            linha = {"modelo": ap, "id": q["id"], "concluida": r is not None, "estado": estado,
                     "valor": r["valor"] if r else None, "tentativas": tentativas,
                     "primeira": estado == "certa" and tentativas == 1, "envios": modelo.envios - antes[0],
                     **_contas(modelo.usos[antes[2]:]), "usd": modelo.usd - antes[1],
                     "segundos": round(self.relogio() - t0, 3)}
            self._gravar(linha)
            if estado == "parado":
                parados.add(ap)
                rc = 5
            elif estado == "sem provedor":
                seguidas[ap] = seguidas.get(ap, 0) + 1
                if seguidas[ap] >= SEM_PROVEDOR_SEGUIDAS:
                    parados.add(ap)
                    motivos.append(f"{ap}: {SEM_PROVEDOR_SEGUIDAS} perguntas seguidas sem provedor")
                    rc = 5
            else:
                seguidas[ap] = 0
        feitas = self.feitos | {(l["modelo"], l["id"]) for l in self.linhas if l["concluida"]}
        if any((ap, q["id"]) not in feitas for ap in self.modelos for q in self.perguntas):
            rc = 5
        self.parada = "; ".join(motivos)
        return rc


# --- the effort comparison ----------------------------------------------------------------------------------------
def ordem_esforco(perguntas, apelidos):
    """[(nickname, effort, question)]: per model, an odd question starts in `low` and an even one in `medium`."""
    out = []
    for ap in apelidos:
        for i, q in enumerate(perguntas):
            for e in (ESFORCOS if i % 2 == 0 else ESFORCOS[::-1]):
                out.append((ap, e, q))
    return out


def montar_modelos_esforco(guarda, orc, chaves, envios, relogio=None, esperar=None, agora=None):
    """{(nickname, effort): ModeloReal} at 4,000 output tokens, in the comparison's order; the 2 efforts of a model share
    its sender, and the last model's daily limit and 60 s interval count across both."""
    relogio, esperar = relogio or _relogio, esperar or _esperar
    agora = agora or (lambda: datetime.now(timezone.utc))
    out = {}
    for ap in ordem_modelos(guarda):
        controle = Controle(guarda, ap, relogio, esperar, agora) if ap == ULTIMO else None
        for e in ESFORCOS:
            m = M.ModeloReal(ap, guarda, orc, chaves[ap], envios[ap], esperar=esperar, esforco=e, limite=LIMITE_ESFORCO,
                             relogio=relogio)
            m.antes = controle
            out[(ap, e)] = m
    return out


class RodadaEsforco(Rodada):
    """Each question once per model and effort, 1 attempt, a cut answer wrong at once; a send that costs more than the
    worst case of 1 send stops the round (exit 4) before the next send."""

    def __init__(self, perguntas, modelos, guarda, orc, resultados, gasto_bytes, operacao_bytes, rodar=None, relogio=None, feitos=None):
        self.apelidos = list(dict.fromkeys(ap for ap, _ in modelos))
        super().__init__(perguntas, {ap: None for ap in self.apelidos}, guarda, orc, resultados, gasto_bytes, operacao_bytes,
                         rodar=rodar, relogio=relogio, feitos=feitos)
        self.modelos = modelos
        self.pior = {ap: M.pior_envio(guarda, ap, LIMITE_ESFORCO) for ap in self.apelidos}

    def correr(self):
        trios = [(ap, e, q) for ap, e, q in ordem_esforco(self.perguntas, self.apelidos) if (ap, e, q["id"]) not in self.feitos]
        parados, seguidas, rc, motivos = set(), {}, 0, []
        for i, (ap, e, q) in enumerate(trios):
            if ap in parados:
                continue
            self.orc.pendente = TENTATIVAS_ESFORCO * sum(self.pior[a] for a, _, _ in trios[i:] if a not in parados)
            modelo = self.modelos[(ap, e)]
            antes = (modelo.envios, modelo.usd, len(modelo.usos), len(modelo.medidas))
            t0 = self.relogio()
            estado, r = None, None
            try:
                self.orc.inicio()
                r = agente_dados.responder(q["pergunta"], modelo, self.gasto, self.operacao, rodar=self.rodar,
                                           tentativas=TENTATIVAS_ESFORCO, cortar=True)
            except gasto.GastoError as x:
                self.parada = f"{ap} {e}: {x}"
                if modelo.envios > antes[0]:  # already paid: its line keeps `--continuar` from sending it again
                    self._gravar({"modelo": ap, "esforco": e, "id": q["id"], "concluida": False, "estado": "parado", "pago": True,
                                  "valor": None, "tentativas": None, "primeira": False, "envios": modelo.envios - antes[0],
                                  **_contas(modelo.usos[antes[2]:]), "usd": modelo.usd - antes[1],
                                  **{k: None for k in ("raciocinio", "origem_raciocinio", "parada", "bytes_visiveis", "segundos_envio")},
                                  "cortada": False, "vazia": False, "segundos": round(self.relogio() - t0, 3)})
                return 4
            except LimiteDia as x:
                parados.add(ap)
                motivos.append(str(x))
                rc = 5
                continue
            except M.SemProvedor:
                estado = "sem provedor"
            except M.ProvedorError as x:
                estado = "parado"
                motivos.append(str(x))
            if r is not None:
                estado = "cortada" if r["cortada"] else "certa" if r["ok"] and nota(q, r["valor"]) else "errada"
            novas = modelo.medidas[antes[3]:]
            med = novas[-1] if novas else {}
            tentativas = (len(r["tentativas"]) + (1 if r["ok"] else 0)) if r else None
            linha = {"modelo": ap, "esforco": e, "id": q["id"], "concluida": r is not None, "estado": estado,
                     "valor": r["valor"] if r else None, "tentativas": tentativas,
                     "primeira": estado == "certa" and tentativas == 1, "envios": modelo.envios - antes[0],
                     **_contas(modelo.usos[antes[2]:]), "usd": modelo.usd - antes[1],
                     **{k: med.get(k) for k in ("raciocinio", "origem_raciocinio", "parada", "bytes_visiveis", "segundos_envio")},
                     "cortada": bool(r and r["cortada"]), "vazia": bool(r and r["vazia"]),
                     "segundos": round(self.relogio() - t0, 3)}
            self._gravar(linha)
            acima = [m["usd_envio"] for m in novas if m["usd_envio"] > self.pior[ap] + 1e-12]
            if acima:
                self.parada = (f"{ap} {e}: um envio custou US$ {max(acima):.6f}, acima do pior caso de 1 envio "
                               f"(US$ {self.pior[ap]:.6f}); a rodada parou antes do envio seguinte")
                return 4
            if estado == "parado":
                parados.add(ap)
                rc = 5
            elif estado == "sem provedor":
                seguidas[ap] = seguidas.get(ap, 0) + 1
                if seguidas[ap] >= SEM_PROVEDOR_SEGUIDAS:
                    parados.add(ap)
                    motivos.append(f"{ap}: {SEM_PROVEDOR_SEGUIDAS} perguntas seguidas sem provedor")
                    rc = 5
            else:
                seguidas[ap] = 0
        feitas = self.feitos | {(l["modelo"], l["esforco"], l["id"]) for l in self.linhas if l["concluida"]}
        if any((ap, e, q["id"]) not in feitas for ap, e, q in ordem_esforco(self.perguntas, self.apelidos)):
            rc = 5
        self.parada = "; ".join(motivos)
        return rc


# --- the report ---------------------------------------------------------------------------------------------------
def commit():
    """The checked-out commit, read from .git without running git."""
    try:
        g = PASTA / ".git"
        cabeca = (g / "HEAD").read_text(encoding="utf-8").strip()
        if not cabeca.startswith("ref: "):
            return cabeca
        ref = cabeca[5:]
        if (g / ref).exists():
            return (g / ref).read_text(encoding="utf-8").strip()
        for t in (g / "packed-refs").read_text(encoding="utf-8").splitlines():
            if t.endswith(" " + ref):
                return t.split()[0]
    except OSError:
        pass
    return "desconhecido"


def _conta(par):
    v, parcial = par
    if v is None:
        return "não informado"
    return f"{v} (parcial)" if parcial else str(v)


def comparacao(linhas, perguntas, rodada="completa", ids=None, sha_perguntas="", ensaio=False, hoje=None):
    total = len(perguntas)
    ids = ids or {ap: M.MODELOS[ap][0] for ap in M.APELIDOS}
    p = placar(linhas, list(ids))
    s = ["ENSAIO: nenhum modelo real", ""] if ensaio else []
    s += [f"# Comparação dos modelos: rodada {rodada}", "",
          f"1 rodada de {total} perguntas, {len(ids)} modelos, 1 modelo por vez. Data: {hoje or gasto.hoje_sp()}. esforço: low.",
          "US$ é o custo do livro, não é a conta do provedor.", ""]
    if ensaio:
        s += ["Ensaio: os 5 modelos são envios falsos no formato de cada provedor, com preços fictícios e relógio virtual.", ""]
    s += ["| modelo | acertos | acertos na 1ª tentativa | envios | tokens de entrada | cache lido | cache gravado | saída | US$ | tempo mediano | concluídas |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for ap, r in p.items():
        tempo = f"{statistics.median(r['segundos']):.1f} s" if r["segundos"] else "não informado"
        s.append(f"| {ap} | {r['acertos']} | {r['primeira']} | {r['envios']} | {_conta(r['entrada'])} | {_conta(r['cache_lido'])} "
                 f"| {_conta(r['cache_gravado'])} | {_conta(r['saida'])} | {r['usd']:.6f} | {tempo} | {r['concluidas']} de {total} |")
    s += ["", linha_vencedor(p, total), "",
          "Com 1 rodada, diferença menor que 6 perguntas não separa dois modelos "
          "(teste exato de 2 lados a 5%: 6 a 0 dá 0,031 e 5 a 0 dá 0,063).", "",
          "## Ids", ""] + [f"- {ap}: `{mid}`" for ap, mid in ids.items()] + [
          "", "## Conferência", "",
          f"- sha256 das perguntas: {sha_perguntas}",
          f"- sha256 do prefixo: {hashlib.sha256(M.PREFIXO.encode()).hexdigest()}",
          f"- commit: {commit()}", ""]
    return "\n".join(s)


def teste_sinal(a, b):
    """Exact two-sided sign test: a wins against b, ties already removed."""
    n = a + b
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(a, b) + 1)) / 2 ** n)


def _virgula(x, casas=2):
    return f"{x:.{casas}f}".replace(".", ",")


def _ultimas_esforco(linhas):
    u = {}
    for l in linhas:
        u[(l["modelo"], l.get("esforco"), l["id"])] = l
    return u


def _completa(l):
    """Answered, and not stopped by the output limit."""
    return l is not None and bool(l.get("concluida")) and l.get("estado") != "cortada" and l.get("parada") not in M.CORTE


def _somar(vals):
    v = [x for x in vals if x is not None]
    return sum(v) if v else None


def _razoes(pares, campo):
    """(sum ratio, lowest and highest ratio, medium higher in, medium lower in, pairs with the value) over complete pairs."""
    ps = [(b[campo], m[campo]) for b, m in pares if b.get(campo) is not None and m.get(campo) is not None]
    if not ps:
        return None
    sb, sm = sum(x for x, _ in ps), sum(y for _, y in ps)
    rs = [y / x for x, y in ps if x > 0]
    return {"vezes": sm / sb if sb > 0 else None, "menor": min(rs) if rs else None, "maior": max(rs) if rs else None,
            "mais": sum(y > x for x, y in ps), "menos": sum(y < x for x, y in ps), "n": len(ps)}


def _frase(mais, menos, verbo):
    p = teste_sinal(mais, menos)
    if p < 0.05:
        return f"neste teste, o médio {verbo} {'mais' if mais > menos else 'menos'} (p = {_virgula(p, 3)})", mais > menos
    return f"não separa (p = {_virgula(p, 3)})", False


def comparacao_esforco(linhas, perguntas, rodada="completa", ids=None, sha_perguntas="", ensaio=False, hoje=None):
    total = len(perguntas)
    qids = [q["id"] for q in perguntas]
    ids = ids or {ap: M.MODELOS[ap][0] for ap in M.APELIDOS}
    aps = [ap for ap in ids if ap != ULTIMO] + [ap for ap in ids if ap == ULTIMO]
    u = _ultimas_esforco(linhas)
    de = lambda ap, e: [u[(ap, e, q)] for q in qids if (ap, e, q) in u]
    s = ["ENSAIO: nenhum modelo real", ""] if ensaio else []
    s += [f"# Comparação dos esforços: rodada {rodada}", "",
          f"1 rodada de {total} perguntas, {len(aps)} modelos, 1 modelo por vez. Data: {hoje or gasto.hoje_sp()}. "
          f"esforço: low e medium, limite de {LIMITE_ESFORCO} tokens de saída, {TENTATIVAS_ESFORCO} tentativa por pergunta.",
          "US$ é o custo do livro, não é a conta do provedor.", ""]
    if ensaio:
        s += ["Ensaio: os 5 modelos são envios falsos no formato de cada provedor, com preços fictícios e relógio virtual.", ""]
    # 1. one row per model and effort
    s += ["## Por modelo e esforço", "",
          "| modelo | esforço | acertos | cortadas | vazias | sem resposta | entrada | saída cobrada | raciocínio "
          "| porcentagem de raciocínio | bytes visíveis | US$ | tempo mediano do envio |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for ap in aps:
        for e in ESFORCOS:
            ls = de(ap, e)
            com = [l for l in ls if l.get("raciocinio") is not None]
            if com:
                inf = sum(l.get("origem_raciocinio") == "informado" for l in com)
                sem = sum(bool(l.get("concluida")) and l.get("raciocinio") is None for l in ls)
                rac = (f"{sum(l['raciocinio'] for l in com)} ({inf} informado, {sum(l.get('origem_raciocinio') == 'calculado' for l in com)} calculado"
                       + (f", {sem} não informado)" if sem else ")"))
            else:
                rac = "não informado"
            den = sum(l["saida"] for l in com if l.get("saida") is not None)
            num = sum(l["raciocinio"] for l in com if l.get("saida") is not None)
            pct = f"{_virgula(100 * num / den, 1)}%" if den > 0 else "não informado"
            seg = [l["segundos_envio"] for l in ls if l.get("segundos_envio") is not None]
            tempo = f"{statistics.median(seg):.1f} s" if seg else "não informado"
            s.append(f"| {ap} | {e} | {sum(l['estado'] == 'certa' for l in ls)} de {total} | {sum(l['estado'] == 'cortada' for l in ls)} "
                     f"| {sum(bool(l.get('vazia')) for l in ls)} | {total - sum(bool(l.get('concluida')) for l in ls)} "
                     f"| {_conta(_soma([l.get('entrada') for l in ls]))} | {_conta(_soma([l.get('saida') for l in ls]))} | {rac} | {pct} "
                     f"| {_conta(_soma([l.get('bytes_visiveis') for l in ls]))} | {sum(l.get('usd', 0.0) for l in ls):.6f} | {tempo} |")
    # 2. medium against low, over complete pairs
    s += ["", "## Médio contra baixo", "",
          "Só pares completos: as 2 respostas da pergunta vieram e nenhuma parou no limite. Vezes é a soma do médio dividida pela "
          "soma do baixo; acertos contam as 20 perguntas.", "",
          "| modelo | pares completos | saída: vezes | saída: menor e maior | saída: médio maior em | US$: vezes | US$: menor e maior "
          "| US$: médio maior em | tempo: vezes | tempo: menor e maior | tempo: médio maior em | acertos: ganhas e perdidas | sem g10 e l07 |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    frases = []
    for ap in aps:
        pares = [(u[(ap, "low", q)], u[(ap, "medium", q)]) for q in qids
                 if _completa(u.get((ap, "low", q))) and _completa(u.get((ap, "medium", q)))]
        cel, med = [], {}
        for campo in ("saida", "usd", "segundos_envio"):
            r = _razoes(pares, campo)
            med[campo] = r
            if r is None:
                cel += ["não informado"] * 3
                continue
            cel += [_virgula(r["vezes"]) if r["vezes"] is not None else "não informado",
                    f"{_virgula(r['menor'])} a {_virgula(r['maior'])}" if r["menor"] is not None else "não informado",
                    f"{r['mais']} de {r['n']}"]
        certa = lambda e, q: (u.get((ap, e, q)) or {}).get("estado") == "certa"
        ganhas = lambda qs: (sum(certa("medium", q) and not certa("low", q) for q in qs), sum(certa("low", q) and not certa("medium", q) for q in qs))
        g, p = ganhas(qids)
        g2, p2 = ganhas([q for q in qids if q not in SEM_GABARITO])
        s.append(f"| {ap} | {len(pares)} de {total} | " + " | ".join(cel) + f" | {g} e {p} | {g2} e {p2} |")
        partes, respeitado = [], False
        for campo, nome, verbo in (("saida", "saída cobrada", "gastou"), ("usd", "US$", "gastou"), ("segundos_envio", "tempo", "demorou")):
            r = med[campo]
            f, para_mais = _frase(r["mais"], r["menos"], verbo) if r is not None else ("não informado", False)
            if campo == "saida":
                respeitado = para_mais
            partes.append(f"{nome}: {f}")
        partes.append(f"acertos: {_frase(g, p, 'acertou')[0]}")
        if not respeitado:
            partes.append("não dá para saber se o médio foi respeitado")
        frases.append(f"- {ap}: " + "; ".join(partes))
    s += ["", "Teste exato de sinal, de 2 lados, sem os empates: abaixo de 0,05 separa.", ""] + frases
    # 3. haiku against luna, over the questions both answered completely
    s += ["", "## haiku contra luna", "",
          "| esforço | modelo | perguntas | saída cobrada | raciocínio | tokens visíveis | bytes visíveis |", "|---|---|---|---|---|---|---|"]
    for e in ESFORCOS:
        qs = [q for q in qids if _completa(u.get(("haiku", e, q))) and _completa(u.get(("luna", e, q)))]
        for ap in ("haiku", "luna"):
            ls = [u[(ap, e, q)] for q in qs]
            vis = [l["saida"] - l["raciocinio"] if l.get("saida") is not None and l.get("raciocinio") is not None else None for l in ls]
            s.append(f"| {e} | {ap} | {len(qs)} | {_conta(_soma([l.get('saida') for l in ls]))} "
                     f"| {_conta(_soma([l.get('raciocinio') for l in ls]))} | {_conta(_soma(vis))} "
                     f"| {_conta(_soma([l.get('bytes_visiveis') for l in ls]))} |")
    s += ["", "## Avisos", "",
          "- `g10` e `l07` têm gabarito discutível: a coluna sem g10 e l07 tira as 2.",
          "- O mesmo nome de esforço não é o mesmo esforço entre provedores: compare o médio com o baixo dentro de cada modelo.",
          "- No deepseek, médio é igual a alto (página do modelo na DeepInfra, "
          "https://deepinfra.com/deepseek-ai/DeepSeek-V4.1-Flash-1214, lida em 30/12/2026).",
          "- Cada modelo conta tokens do seu jeito, por isso os bytes visíveis vão junto.", "",
          "## Limites do método", "",
          "- É 1 execução, sem fixar o sorteio do modelo.",
          "- A variação de um dia para o outro não foi medida.",
          "- São até 20 testes, e 1 pode passar por acaso.",
          "- Tirar as cortadas pode deixar a razão do médio menor que a real.",
          "- O tempo inclui a rede deste servidor.", "",
          "## Ids", ""] + [f"- {ap}: `{ids[ap]}`" for ap in aps] + [
          "", "## Conferência", "",
          f"- sha256 das perguntas: {sha_perguntas}",
          f"- sha256 do prefixo: {hashlib.sha256(M.PREFIXO.encode()).hexdigest()}",
          f"- commit: {commit()}", ""]
    return "\n".join(s)


# --- the rehearsal ------------------------------------------------------------------------------------------------
class RelogioVirtual:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def esperar(self, s):
        self.t += max(0.0, s)


PRECOS_ENSAIO = {  # nickname: (in, out, cache read, cache write, write origin); fictitious, none is a provider's price
    "deepseek": (0.1, 0.3, 0.01, 0.1, "cobrado como entrada"), "luna": (0.12, 0.48, 0.012, 0.15, "lido"),
    "haiku": (0.11, 0.55, 0.011, 0.14, "lido"), "gpt-oss": (0.3, 0.7, 0.15, 0.3, "cobrado como entrada"),
    "gemini": (0.2, 1.2, 0.02, 0.2, "cobrado como entrada")}


def precos_ensaio(hoje):
    return {"nota": "ficticio: preços do ensaio, não lidos de nenhum provedor",
            "modelos": {M.MODELOS[ap][0]: {"acessado_em": hoje, "usd_1m_entrada": pi, "usd_1m_saida": po,
                                           "usd_1m_cache_lido": pl, "usd_1m_cache_gravado": pg,
                                           "origem_cache_lido": "lido", "origem_cache_gravado": og}
                        for ap, (pi, po, pl, pg, og) in PRECOS_ENSAIO.items()}}


class EnvioEnsaio:
    """A fake sender for one model: the recorded code for each question, with the profile's planted errors, in the
    provider's answer shape, and token counts from the bytes (the prefix is read from cache after the 1st send)."""

    def __init__(self, apelido, perguntas, respostas):
        self.apelido, self.tipo = apelido, M.MODELOS[apelido][2]
        self.ids = {q["pergunta"]: q["id"] for q in perguntas}
        self.codigos, self.perfil = respostas["codigos"], respostas["perfis"][apelido]
        self.envios = 0

    def __call__(self, url, cab, corpo, timeout):
        d = json.loads(corpo)
        texto = d["messages"][-1]["content"]
        qid = self.ids[re.match(r"Pergunta: (.*)\n", texto).group(1)]
        m = re.search(r"Tentativa (\d) de 3", texto)
        tentativa = int(m.group(1)) if m else 1
        if qid in self.perfil["sem_bloco_1a"] and tentativa == 1:
            resposta = "Vou calcular a partir dos dados."
        elif qid in self.perfil["errada"]:
            resposta = "```python\nimport json\nprint(json.dumps({\"valor\": -1}))\n```"
        else:
            resposta = "```python\n" + self.codigos[qid] + "\n```"
        prefixo = math.ceil(len(M.PREFIXO.encode()) / 4)
        variavel = math.ceil(len(texto.encode()) / 4)
        saida = math.ceil(len(resposta.encode()) / 4)
        primeiro = self.envios == 0
        self.envios += 1
        if self.tipo == "anthropic":
            return 200, {"content": [{"type": "text", "text": resposta}],
                         "usage": {"input_tokens": variavel, "cache_read_input_tokens": 0 if primeiro else prefixo,
                                   "cache_creation_input_tokens": prefixo if primeiro else 0, "output_tokens": saida}}
        return 200, {"choices": [{"message": {"content": resposta}}],
                     "usage": {"prompt_tokens": prefixo + variavel, "completion_tokens": saida,
                               "prompt_tokens_details": {"cached_tokens": 0 if primeiro else prefixo}}}


RACIOCINIO_ENSAIO = {"low": 200, "medium": 600}  # fictitious reasoning tokens per send
# planted cases: (nickname, effort, question id)
CORTADA_ENSAIO, VAZIA_ENSAIO, ZERO_ENSAIO = ("gpt-oss", "medium", "g05"), ("luna", "medium", "l04"), ("haiku", "low", "g03")


class EnvioEnsaioEsforco(EnvioEnsaio):
    """The rehearsal sender of the effort comparison: the reasoning count in each provider's shape (haiku, luna and
    gpt-oss inform it, gemini only in the total, deepseek not at all), 1 answer cut by the limit, 1 empty answer, 1
    informed 0, and a virtual clock that moves during each send."""

    def __init__(self, apelido, perguntas, respostas, relogio=None):
        super().__init__(apelido, perguntas, respostas)
        self.relogio = relogio

    def __call__(self, url, cab, corpo, timeout):
        d = json.loads(corpo)
        esf = d["output_config"]["effort"] if "output_config" in d else d["reasoning"]["effort"] if "reasoning" in d else d["reasoning_effort"]
        st, r = super().__call__(url, cab, corpo, timeout)
        texto = d["messages"][-1]["content"]
        caso = (self.apelido, esf, self.ids[re.match(r"Pergunta: (.*)\n", texto).group(1)])
        rac = 0 if caso == ZERO_ENSAIO else RACIOCINIO_ENSAIO[esf]
        parada = "length" if caso == CORTADA_ENSAIO else None
        if self.tipo == "anthropic":
            u = r["usage"]
            u["output_tokens"] += rac
            u["output_tokens_details"] = {"thinking_tokens": rac}
            r["stop_reason"] = "end_turn"
            cobrada = u["output_tokens"]
        else:
            u, msg = r["usage"], r["choices"][0]
            if caso == VAZIA_ENSAIO:
                msg["message"]["content"] = ""
                u["completion_tokens"] = 0
            if caso == CORTADA_ENSAIO:
                msg["message"]["content"] = msg["message"]["content"][:40]
                u["completion_tokens"] = d["max_tokens"]
                rac = d["max_tokens"] - 10
            if self.apelido == "gemini":
                u["total_tokens"] = u["prompt_tokens"] + u["completion_tokens"] + rac
            else:
                if caso != CORTADA_ENSAIO:
                    u["completion_tokens"] += rac
                if self.apelido != "deepseek":
                    u["completion_tokens_details"] = {"reasoning_tokens": rac}
            msg["finish_reason"] = parada or "stop"
            cobrada = max(u["completion_tokens"], u.get("total_tokens", 0) - u["prompt_tokens"])
        if self.relogio:
            self.relogio.esperar(1.0 + cobrada / 200)
        return st, r


# --- command line -------------------------------------------------------------------------------------------------
def opcoes(argv):
    vals, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a in FLAGS and a not in vals:
            vals[a] = True
            i += 1
        elif a in OPCOES and a not in vals and i + 1 < len(argv):
            vals[a] = argv[i + 1]
            i += 2
        else:
            raise UsoError(f"opção desconhecida, repetida ou sem valor: {sandbox_codigo.limpo(a)[:40]}")
    if "--saida" not in vals:
        raise UsoError("falta --saida <pasta>")
    if vals.get("--ensaio"):
        if any(k in vals for k in ("--livro", "--precos", "--pedir-chaves")):
            raise UsoError("--livro, --precos e --pedir-chaves não valem no ensaio")
        if vals.get("--rodada", "completa") not in ("fumaca", "completa"):
            raise UsoError("--rodada fumaca ou completa")
    else:
        if vals.get("--rodada") not in ("fumaca", "completa"):
            raise UsoError("--rodada fumaca ou completa, ou --ensaio")
        if "--livro" not in vals or "--precos" not in vals:
            raise UsoError("rodada real precisa de --livro e --precos")
    return vals


def _travar(saida):
    f = open(saida / ".trava", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        raise UsoError(f"outra cópia roda nesta pasta: {sandbox_codigo.limpo(str(saida))[:200]}")
    return f


def _conferir_pasta(saida, info, continuar):
    """A folder with results needs `--continuar`; with it, the questions, prefix and models must be the same."""
    res, arq = saida / "resultados.jsonl", saida / "rodada.json"
    tem = res.exists() and res.read_text(encoding="utf-8").strip() != ""
    if tem and not continuar:
        raise UsoError("a pasta já tem resultados: use --continuar para retomar, ou outra pasta")
    if tem:
        try:
            antes = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise UsoError("rodada.json ausente ou ilegível: perguntas, prefixo ou modelos mudaram ou não dá para conferir")
        for k in ("rodada", "perguntas_sha256", "prefixo_sha256", "modelos"):
            if antes.get(k) != info[k]:
                raise UsoError(f"perguntas, prefixo ou modelos mudaram desde o início desta rodada ({k})")
        for k in ("esforcos", "limite_saida", "tentativas"):  # absent in a folder of the round without --comparar-esforco
            if antes.get(k) != info.get(k):
                raise UsoError(f"esforço, limite ou tentativas mudaram desde o início desta rodada ({k})")
        return antes
    arq.write_text(json.dumps(info, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return info


def main(argv, out, err):
    trava = []
    try:
        return _main(argv, out, err, trava)
    except (UsoError, M.ModeloError, agente_dados.UsoError) as e:
        print(f"erro: {e}", file=err)
        print(USO, file=err)
        return 2
    except sandbox_codigo.SandboxIndisponivel as e:
        print(f"erro: {e}", file=err)
        return 6
    except gasto.GastoError as e:
        print(f"erro: {e}", file=err)
        return 4
    except KeyboardInterrupt:
        print("interrompido: os resultados já gravados ficam; retome com --continuar", file=err)
        return 130
    finally:
        for f in trava:
            f.close()


def _main(argv, out, err, trava):
    vals = opcoes(argv)
    ensaio = bool(vals.get("--ensaio"))
    rodada = vals.get("--rodada", "completa")
    saida = Path(vals["--saida"])
    saida.mkdir(parents=True, exist_ok=True)
    trava.append(_travar(saida))
    q = carregar_perguntas()
    perguntas = q["perguntas"] if rodada == "completa" else q["fumaca"]
    if ensaio:
        precos, livro = saida / "precos-ensaio.json", saida / "gasto-ensaio.jsonl"
        precos.write_text(json.dumps(precos_ensaio(gasto.hoje_sp()), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    else:
        precos, livro = Path(vals["--precos"]), Path(vals["--livro"])
    guarda = gasto.Guarda(livro, precos, "comparar-modelos", "ensaio" if ensaio else rodada, limites=M.LIMITES)
    ordem = ordem_modelos(guarda)
    ids = {ap: M.MODELOS[ap][0] for ap in ordem}
    info = {"rodada": rodada, "perguntas_sha256": q["sha256"], "prefixo_sha256": hashlib.sha256(M.PREFIXO.encode()).hexdigest(),
            "modelos": ids, "livro_inicio": guarda.livro.gasto()}
    esforco = bool(vals.get("--comparar-esforco"))
    if esforco:
        info.update(esforcos=list(ESFORCOS), limite_saida=LIMITE_ESFORCO, tentativas=TENTATIVAS_ESFORCO)
    info = _conferir_pasta(saida, info, bool(vals.get("--continuar")))
    if ensaio:
        respostas = json.loads(RESPOSTAS_ENSAIO.read_text(encoding="utf-8"))
        chaves = {ap: M.Chave("ensaio") for ap in ordem}
        rel = RelogioVirtual()
        relogio, esperar = rel, rel.esperar
    else:
        chaves = M.chaves(ordem, pedir=vals.get("--pedir-chaves", False))
        relogio, esperar = _relogio, _esperar
    dados_gasto = agente_dados.ler_dados(agente_dados.GASTO_PADRAO, "--gasto")
    dados_operacao = agente_dados.ler_dados(agente_dados.OPERACAO_PADRAO, "--operacao")
    tetos = [(M.TETO_USD, 0.0)] + ([(TETO_FUMACA_USD, info["livro_inicio"])] if rodada == "fumaca" else [])
    resultados = saida / "resultados.jsonl"
    if esforco:
        feitos_ = feitos(resultados, esforco=True)
        abertas = [ap for ap, e, x in ordem_esforco(perguntas, ordem) if (ap, e, x["id"]) not in feitos_]
        pendente = TENTATIVAS_ESFORCO * sum(M.pior_envio(guarda, ap, LIMITE_ESFORCO) for ap in abertas)
    else:
        feitos_ = feitos(resultados)
        abertas = [ap for ap in ordem for x in perguntas if (ap, x["id"]) not in feitos_]
        pendente = agente_dados.TENTATIVAS * sum(M.pior_envio(guarda, ap) for ap in abertas)
    orc = orcamento(guarda.livro, tetos, pendente=pendente)
    orc.inicio()  # ledger + the worst case of each open send, before any send
    sandbox_codigo.pronto()
    if ensaio and esforco:
        envios = {ap: EnvioEnsaioEsforco(ap, perguntas, respostas, relogio=rel) for ap in ordem}
    elif ensaio:
        envios = {ap: EnvioEnsaio(ap, perguntas, respostas) for ap in ordem}
    else:
        envios = {ap: M.enviador() for ap in ordem}
    if esforco:
        modelos = montar_modelos_esforco(guarda, orc, chaves, envios, relogio=relogio, esperar=esperar)
        r = RodadaEsforco(perguntas, modelos, guarda, orc, resultados, dados_gasto, dados_operacao,
                          rodar=rodar_codigo, relogio=relogio, feitos=feitos_)
    else:
        modelos = montar_modelos(guarda, orc, chaves, envios, relogio=relogio, esperar=esperar)
        r = Rodada(perguntas, modelos, guarda, orc, resultados, dados_gasto, dados_operacao,
                   rodar=rodar_codigo, relogio=relogio, feitos=feitos_)
    rc = r.correr()
    todas = [json.loads(t) for t in resultados.read_text(encoding="utf-8").splitlines() if t.strip()] if resultados.exists() else []
    if esforco:
        md = comparacao_esforco(todas, perguntas, rodada=rodada, ids=ids, sha_perguntas=q["sha256"], ensaio=ensaio, hoje=gasto.hoje_sp())
    else:
        md = comparacao(todas, perguntas, rodada=rodada, ids=ids, sha_perguntas=q["sha256"], ensaio=ensaio, hoje=gasto.hoje_sp())
    (saida / "comparacao.md").write_text(md, encoding="utf-8")
    if ensaio:
        print("ENSAIO: nenhum modelo real", file=out)
    if esforco:
        feitas = feitos(resultados, esforco=True)
        print(f"{len(feitas)} de {len(ordem) * len(ESFORCOS) * len(perguntas)} respostas concluídas (modelo, esforço e pergunta)", file=out)
    else:
        print(linha_vencedor(placar(todas, list(ids)), len(perguntas)), file=out)
    if r.parada:
        print(f"parada: {sandbox_codigo.limpo(r.parada)}", file=err if rc else out)
    print(f"comparação: {saida / 'comparacao.md'}", file=out)
    return rc
