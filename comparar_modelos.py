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
       "--livro <livro de gasto> --precos <preços lidos hoje> [--continuar] [--pedir-chaves]")
OPCOES = ("--rodada", "--saida", "--livro", "--precos")
FLAGS = ("--ensaio", "--continuar", "--pedir-chaves")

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
def feitos(caminho):
    """The (nickname, question id) already concluded in a results file."""
    p = Path(caminho)
    if not p.exists():
        return set()
    out = set()
    for t in p.read_text(encoding="utf-8").splitlines():
        if t.strip():
            l = json.loads(t)
            if l.get("concluida"):
                out.add((l["modelo"], l["id"]))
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
    feitos_ = feitos(resultados)
    abertas = [ap for ap in ordem for x in perguntas if (ap, x["id"]) not in feitos_]
    orc = orcamento(guarda.livro, tetos, pendente=agente_dados.TENTATIVAS * sum(M.pior_envio(guarda, ap) for ap in abertas))
    orc.inicio()  # ledger + 3 sends at the worst price for each open question, before any send
    sandbox_codigo.pronto()
    if ensaio:
        envios = {ap: EnvioEnsaio(ap, perguntas, respostas) for ap in ordem}
    else:
        envios = {ap: M.enviador() for ap in ordem}
    modelos = montar_modelos(guarda, orc, chaves, envios, relogio=relogio, esperar=esperar)
    r = Rodada(perguntas, modelos, guarda, orc, resultados, dados_gasto, dados_operacao,
               rodar=rodar_codigo, relogio=relogio, feitos=feitos_)
    rc = r.correr()
    todas = [json.loads(t) for t in resultados.read_text(encoding="utf-8").splitlines() if t.strip()] if resultados.exists() else []
    md = comparacao(todas, perguntas, rodada=rodada, ids=ids, sha_perguntas=q["sha256"], ensaio=ensaio, hoje=gasto.hoje_sp())
    (saida / "comparacao.md").write_text(md, encoding="utf-8")
    if ensaio:
        print("ENSAIO: nenhum modelo real", file=out)
    print(linha_vencedor(placar(todas, list(ids)), len(perguntas)), file=out)
    if r.parada:
        print(f"parada: {sandbox_codigo.limpo(r.parada)}", file=err if rc else out)
    print(f"comparação: {saida / 'comparacao.md'}", file=out)
    return rc
