"""Spend report: reads a ledger through `gasto.Livro` and prints totals, limits, cost per question and what to check.

Reads only; writes no file. The total and every breakdown come from `Livro.somar`; this module adds nothing itself."""
import hashlib
from pathlib import Path
import gasto, metas_r2

USO = "uso: lab.py relatorio-gasto --livro <arquivo> [--perguntas <n>]"
LIMITES = ("GASTO_DEV_USD", "GASTO_PARADA_USD", "TETO_USD")
ESTADOS = ("estimativa", "estimada", "reservada", "recusada", "falhou", "fechada")
MARCA = "ficticio"
MAX_IDS = 10


class UsoError(Exception):
    pass


def opcoes(argv):
    """`--livro <arquivo>` (required) and `--perguntas <n>` (integer >= 1); anything else is a usage error."""
    livro, perguntas, i = None, None, 0
    while i < len(argv):
        nome = argv[i]
        if nome not in ("--livro", "--perguntas") or i + 1 >= len(argv):
            raise UsoError(nome)
        valor = argv[i + 1]
        if nome == "--livro":
            livro = valor
        else:
            if not (valor.isascii() and valor.isdigit()) or int(valor) < 1:
                raise UsoError(valor)
            perguntas = int(valor)
        i += 2
    if livro is None:
        raise UsoError("--livro")
    return livro, perguntas


def _ultimas(linhas):
    ultimo = {}
    for l in linhas:
        ultimo[l["id"]] = l
    return ultimo


def _por(linhas, ultimo, campo, vazio):
    """Total per value of `campo` in each id's last line, each one from `Livro.somar` over that id's lines."""
    grupos = {}
    for cid, l in ultimo.items():
        grupos.setdefault(str(l.get(campo) or vazio), set()).add(cid)
    return {k: gasto.Livro.somar([l for l in linhas if l["id"] in ids]) for k, ids in sorted(grupos.items())}


def resumir(linhas):
    ultimo = _ultimas(linhas)
    estados = {}
    for cid, l in ultimo.items():
        estados.setdefault(l["estado"], []).append(cid)
    fechadas = [l for l in ultimo.values() if l["estado"] == "fechada"]
    com_contagem = [l for l in fechadas if l.get("tokens_api") is not None]
    conferir = {
        "reserva aberta": estados.get("reservada", []),
        "fechada sem contagem da API": [l["id"] for l in fechadas if l.get("tokens_api") is None],
        "fechada sem usd_real": [l["id"] for l in fechadas if l.get("usd_real") is None],
        "estado desconhecido": [cid for cid, l in ultimo.items() if l["estado"] not in ESTADOS],
    }
    return {
        "total": gasto.Livro.somar(linhas),
        "chamadas": len(ultimo), "linhas": len(linhas),
        "por_slice": _por(linhas, ultimo, "slice", "(sem slice)"),
        "por_comando": _por(linhas, ultimo, "comando", "(sem comando)"),
        "por_modelo": _por(linhas, ultimo, "modelo", "(sem modelo)"),
        "estados": estados,
        "usd": (sum(l.get("usd_real") or 0.0 for l in fechadas), sum(l.get("usd_est", 0.0) for l in fechadas)),
        "tokens": (sum(l["tokens_api"] for l in com_contagem), sum(l.get("tokens_est", 0) for l in com_contagem)),
        "n_fechadas": len(fechadas),
        "cache": _cache([l for l in fechadas if "cache_lido" in l]),
        "conferir": conferir,
    }


def _cache(linhas):
    """(cache read, cache written, input) over the data agent's closed calls; None when no line reported that part."""
    if not linhas:
        return None

    def soma(campo):
        vals = [l.get(campo) for l in linhas if l.get(campo) is not None]
        return sum(vals) if vals else None
    return soma("cache_lido"), soma("cache_gravado"), soma("tokens_entrada") or 0


def _ou(n):
    return "não informado" if n is None else str(n)


def _ids(ids):
    mostra = ", ".join(ids[:MAX_IDS]) + (", ..." if len(ids) > MAX_IDS else "")
    return f"{len(ids)} ({mostra})" if ids else "nenhum"


def _virgula(x, casas):
    return f"{x:.{casas}f}".replace(".", ",")


def _razao(a, b, casas=3):
    return f"{a / b:.{casas}f}" if b else "sem estimativa"


def texto(r, nome, sha, perguntas, ficticio):
    s = []
    if ficticio:
        s.append("DADOS FICTÍCIOS")
    s.append(f"livro: {nome} (sha256 {sha})")
    s.append(f"{r['chamadas']} chamadas ({r['linhas']} linhas)")
    s.append(f"total: US$ {r['total']:.4f}")
    for titulo, chave in (("por slice:", "por_slice"), ("por comando:", "por_comando"), ("por modelo:", "por_modelo")):
        s.append(titulo)
        s += [f"  {k}: US$ {v:.4f}" for k, v in r[chave].items()] or ["  nenhum"]
    s.append("ids por estado:")
    s += [f"  {e}: {_ids(r['estados'][e])}" for e in ESTADOS + tuple(sorted(set(r["estados"]) - set(ESTADOS)))
          if e in r["estados"]] or ["  nenhum"]
    s.append("real contra estimado (chamadas fechadas):")
    if r["n_fechadas"]:
        (ur, ue), (tr, te) = r["usd"], r["tokens"]
        s.append(f"  US$ {ur:.4f} real / {ue:.4f} estimado = {_razao(ur, ue)}")
        s.append(f"  tokens {tr} real / {te} estimado = {_razao(tr, te)}" if te else "  tokens: sem contagem da API")
        if r.get("cache"):
            lidos, gravados, entrada = r["cache"]
            pct = _virgula(100 * lidos / entrada, 1) + "%" if entrada and lidos is not None else "não informado"
            s.append(f"  tokens em cache: {_ou(lidos)} lidos, {_ou(gravados)} gravados, de {entrada} de entrada ({pct})")
    else:
        s.append("  sem chamadas fechadas")
    s.append("parte usada dos limites (metas_r2, lidos de metas.json):")
    for nome_lim in LIMITES:
        lim = getattr(metas_r2, nome_lim)
        s.append(f"  {nome_lim} {_virgula(lim, 2)}: {_virgula(100 * r['total'] / lim, 1)}%")
    if perguntas:
        s.append(f"por pergunta: US$ {r['total'] / perguntas:.6f} ({perguntas} perguntas); "
                 f"por 1.000 perguntas: US$ {1000 * r['total'] / perguntas:.4f}")
    else:
        s.append("por pergunta: não informado")
    s.append("Para conferir:")
    s += [f"  {k}: {_ids(v)}" for k, v in r["conferir"].items()]
    return "\n".join(s) + "\n"


def main(argv, out, err):
    """Exit codes: 0 ok; 2 usage or a ledger that mixes fictitious and real lines; 4 ledger missing or unreadable."""
    try:
        caminho, perguntas = opcoes(argv)
    except UsoError:
        print(USO, file=err)
        return 2
    p = Path(caminho)
    try:
        if not p.is_file():
            raise gasto.GastoError("livro de gasto ausente ou corrompido")
        linhas = gasto.Livro(p).linhas()
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
    except (gasto.GastoError, OSError, UnicodeDecodeError):
        print("erro: livro de gasto ausente ou corrompido", file=err)
        return 4
    marcas = {l.get("nota") == MARCA for l in linhas}
    if marcas == {True, False}:
        print("erro: livro mistura linhas fictícias e reais: nenhum total impresso", file=err)
        return 2
    try:
        saida = texto(resumir(linhas), p.name, sha, perguntas, marcas == {True})
    except (TypeError, ValueError, AttributeError, KeyError, gasto.GastoError):
        print("erro: livro de gasto ausente ou corrompido", file=err)
        return 4
    out.write(saida)
    return 0
