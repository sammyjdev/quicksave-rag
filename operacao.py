"""Daily server readings: counts, for each fixed rule, the days outside it, and says what one reading a day cannot see.

Reads only; writes no file and sends nothing. No model: fixed rules, and a person decides what each signal means."""
import csv, hashlib, io, math, statistics
from datetime import date, timedelta
from pathlib import Path

USO = "uso: lab.py relatorio-operacao --serie <arquivo>"
COLUNAS = ("data", "turno_parado_min", "memoria_disponivel_pct", "cpu_some_avg60", "fila_total", "oom_kill",
           "inicios_servico", "nota")
MARCA = "ficticio"
MAX_DIAS = 10
VIRGULA = str.maketrans(".", ",")

TURNO_PARADO_MAX_MIN = 30
MEMORIA_BAIXA_PCT = 30
MEMORIA_CRITICA_PCT = 20
CPU_PRESSAO = 4
FILA_MAX = 0
OOM_MAX = 0
INICIOS_MAX = 0

NAO_VE = (
    "o que acontece entre duas leituras: um pico de memória, uma falta de memória ou uma fila que acaba antes da leitura seguinte",
    "dois reinícios entre as mesmas duas leituras contam como um",
    "a causa: a leitura mostra o que mudou, não por quê; cada sinal pede uma pessoa para investigar",
    "o custo e o tempo de resposta de cada chamada, que ficam no livro de gasto",
)


class Regra:
    def __init__(self, nome, coluna, sinal, limite):
        self.nome, self.coluna, self.sinal, self.limite = nome, coluna, sinal, limite

    def fora(self, valor):
        if self.sinal == ">":
            return valor > self.limite
        if self.sinal == "<":
            return valor < self.limite
        return valor >= self.limite


REGRAS = (
    Regra("turno parado > 30 min", "turno_parado_min", ">", TURNO_PARADO_MAX_MIN),
    Regra("memória disponível < 30%", "memoria_disponivel_pct", "<", MEMORIA_BAIXA_PCT),
    Regra("memória disponível < 20%", "memoria_disponivel_pct", "<", MEMORIA_CRITICA_PCT),
    Regra("pressão de CPU >= 4", "cpu_some_avg60", ">=", CPU_PRESSAO),
    Regra("fila > 0", "fila_total", ">", FILA_MAX),
    Regra("falta de memória (OOM) > 0", "oom_kill", ">", OOM_MAX),
    Regra("reinício do serviço > 0", "inicios_servico", ">", INICIOS_MAX),
)


class UsoError(Exception):
    pass


class SerieError(Exception):
    pass


def opcoes(argv):
    if len(argv) != 2 or argv[0] != "--serie":
        raise UsoError(" ".join(argv))
    return argv[1]


def ler(texto):
    """Rows of the series as dicts with `date` and floats; raises SerieError naming the line on any wrong input."""
    leitor = csv.reader(io.StringIO(texto))
    cab = next(leitor, None)
    if cab is None:
        raise SerieError("linha 1: arquivo vazio, sem cabeçalho")
    faltam = [c for c in COLUNAS if c not in cab]
    if faltam:
        raise SerieError(f"linha 1: falta a coluna {', '.join(faltam)}")
    linhas, vistas = [], set()
    for n, campos in enumerate(leitor, start=2):
        if len(campos) != len(cab):
            raise SerieError(f"linha {n}: {len(campos)} campos, o cabeçalho tem {len(cab)}")
        x = dict(zip(cab, campos))
        try:
            dia = date.fromisoformat(x["data"])
        except ValueError:
            raise SerieError(f"linha {n}: data inválida")
        if dia in vistas:
            raise SerieError(f"linha {n}: data repetida {dia.isoformat()}")
        vistas.add(dia)
        l = {"data": dia, "nota": x["nota"]}
        for c in COLUNAS[1:-1]:
            try:
                if "_" in x[c]:
                    raise ValueError(c)
                v = float(x[c])
                if not math.isfinite(v) or v < 0:
                    raise ValueError(c)
                l[c] = v
            except ValueError:
                raise SerieError(f"linha {n}: valor que não é número em {c}")
        linhas.append(l)
    return sorted(linhas, key=lambda l: l["data"])


def _num(x):
    return f"{round(x, 2):g}".translate(VIRGULA)


def _dias(dias, curto):
    fmt = (lambda d: f"{d.day:02d}") if curto else (lambda d: d.isoformat())
    mostra = ", ".join(fmt(d) for d in dias[:MAX_DIAS]) + (", ..." if len(dias) > MAX_DIAS else "")
    return f" ({mostra})" if dias else ""


def texto(linhas, nome, sha, ficticio):
    s = ["DADOS FICTÍCIOS"] if ficticio else []
    s.append(f"série: {nome} (sha256 {sha})")
    if not linhas:
        s += ["0 dias lidos", "dias sem leitura: 0"]
    else:
        ini, fim = linhas[0]["data"], linhas[-1]["data"]
        curto = (ini.year, ini.month) == (fim.year, fim.month)
        lidos = {l["data"] for l in linhas}
        faltam = [ini + timedelta(days=i) for i in range((fim - ini).days + 1) if ini + timedelta(days=i) not in lidos]
        s.append(f"{len(linhas)} dias lidos, de {ini.isoformat()} a {fim.isoformat()}")
        s.append(f"dias sem leitura: {len(faltam)}{_dias(faltam, curto)}")
    s.append("regras (dias fora / dias lidos; mínimo, mediana e máximo do valor medido):")
    for r in REGRAS:
        if not linhas:
            s.append(f"  {r.nome}: 0/0 dias; sem valores")
            continue
        valores = [l[r.coluna] for l in linhas]
        fora = [l["data"] for l in linhas if r.fora(l[r.coluna])]
        s.append(f"  {r.nome}: {len(fora)}/{len(linhas)} dias{_dias(fora, curto)}; mínimo {_num(min(valores))}, "
                 f"mediana {_num(statistics.median(valores))}, máximo {_num(max(valores))}")
    s.append("O que a leitura diária não vê:")
    s += [f"  - {x}" for x in NAO_VE]
    s.append("Somente leitura: 0 alertas, 0 ações")
    return "\n".join(s) + "\n"


def main(argv, out, err):
    """Exit codes: 0 ok; 2 usage, a missing or wrong series, or one that mixes fictitious and real lines."""
    try:
        caminho = opcoes(argv)
    except UsoError:
        print(USO, file=err)
        return 2
    p = Path(caminho)
    try:
        bruto = p.read_bytes()
        linhas = ler(bruto.decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        print(f"erro: {p.name}: série ausente ou ilegível", file=err)
        return 2
    except SerieError as e:
        print(f"erro: {p.name}: {e}", file=err)
        return 2
    marcas = {l["nota"] == MARCA for l in linhas}
    if marcas == {True, False}:
        print("erro: série mistura linhas fictícias e reais: nenhuma contagem impressa", file=err)
        return 2
    out.write(texto(linhas, p.name, hashlib.sha256(bruto).hexdigest(), marcas == {True}))
    return 0
