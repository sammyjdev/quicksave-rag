"""Gate: puts a `dev` arm next to the last `aceita` in the registry, on the same 83 questions.
Gain = `ganho.bootstrap` (paired, 10 000 resamples, seed 20261221), in points. `hi` < 0 fails (code 6); estimate < 0 with `hi` >= 0 asks for
human review (code 0); everything else passes. No network and no subprocess (T-13)."""
import json
from pathlib import Path

import ganho as ganho_mod
import registro
from registro import RegistroError

CODIGO = {"passa": 0, "revisao humana": 0, "reprovado": 6}


def _pontos(v):
    v = round(v * 100, 1)
    return 0.0 if v == 0 else v


def _fmt(v):
    t = f"{v:.1f}".replace(".", ",")
    return "+" + t if v > 0 else t


def _hits(dados, braco, onde):
    """{id: hit} of arm `braco` from a dev file (`{braco: {"perguntas": [{"id", "hit"}]}}`)."""
    try:
        qs = dados[braco]["perguntas"]
        h = {q["id"]: int(q["hit"]) for q in qs}
    except (KeyError, TypeError, ValueError):
        raise RegistroError(f"{onde}: sem o braço {braco} com perguntas e hit")
    if len(h) != len(qs):
        raise RegistroError(f"{onde}: ids repetidos no braço {braco}")
    return h


def _ler_json(p, onde):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RegistroError(f"{onde}: não consegui ler ({e})")


def ultimo_aceito(lab, base):
    """(line, {id: hit}) of the last `aceita` in the registry, read from the dev file it cites (the cited sha256 must match)."""
    caminho = Path(lab) / "registro.jsonl"
    aceitas = [r for r in (json.loads(l.decode("utf-8")) for l in registro._linhas(caminho)) if r.get("decisao") == "aceita" and r.get("tipo", "registro") == "registro"]
    if not aceitas:
        raise RegistroError("o registro não tem linha `aceita`")
    r = aceitas[-1]
    for chave, esperado in r.get("arquivos", {}).items():
        if not chave.endswith(".json") or not chave.startswith("evidence/"):
            continue
        p = Path(base) / chave
        if not p.is_file():
            continue
        dados = _ler_json(p, chave)
        if isinstance(dados, dict) and isinstance(dados.get(r.get("braco")), dict):
            if registro.sha256_arquivo(p) != esperado:
                raise RegistroError(f"{chave}: sha256 difere do registrado na linha {r['id']}")
            return r, _hits(dados, r["braco"], chave)
    raise RegistroError(f"a linha {r['id']} não cita um arquivo de dev com o braço {r.get('braco')}")


def _ids_da_final(base):
    p = Path(base) / "evidence" / "lab-rag" / "perguntas" / "perguntas.jsonl"
    if not p.is_file():
        raise RegistroError("perguntas.jsonl ausente: não dá para provar que o dev não tem id da final")
    return {json.loads(l)["id"] for l in p.read_text(encoding="utf-8").splitlines() if l.strip() and json.loads(l).get("divisao") == "final"}


def decidir(g, lo, hi):
    return "reprovado" if hi < 0 else ("revisao humana" if g < 0 else "passa")


def portao_cmd(lab, base, argv):
    """Returns (text, exit code). RegistroError = code 2, nothing written."""
    pos, json_out, papel, i = [], None, "builder", 0
    while i < len(argv):
        a = argv[i]
        if a in ("--json", "--papel"):
            if i + 1 >= len(argv):
                raise RegistroError(f"{a} pede um valor")
            if a == "--json":
                json_out = argv[i + 1]
            else:
                papel = argv[i + 1]
            i += 2
        elif a.startswith("--"):
            raise RegistroError(f"opção desconhecida: {a}")
        else:
            pos.append(a); i += 1
    if len(pos) != 2:
        raise RegistroError("uso: lab.py portao <dev.json> <braco> [--json <arquivo>] [--papel P]")
    dev_path, braco = pos
    dados = _ler_json(dev_path, dev_path)
    if not isinstance(dados, dict):
        raise RegistroError(f"{dev_path}: não é um arquivo de dev")
    if dados.get("split", "dev") != "dev":
        raise RegistroError(f"{dev_path}: split {dados.get('split')}, só `dev` entra no portão")
    novo = _hits(dados, braco, dev_path)
    aceito, ref = ultimo_aceito(lab, base)
    if any(q.get("divisao", "dev") != "dev" for q in dados[braco]["perguntas"] if isinstance(q, dict)):
        raise RegistroError(f"{dev_path}: pergunta fora do split dev")
    if set(novo) & _ids_da_final(base):
        raise RegistroError(f"{dev_path}: tem id das 100 perguntas da final")
    if set(novo) != set(ref):
        raise RegistroError(f"{dev_path}: os ids diferem dos do último aceito ({aceito['id']})")
    ids = sorted(ref)
    g, lo, hi = ganho_mod.bootstrap([ref[k] for k in ids], [novo[k] for k in ids])
    g, lo, hi = _pontos(g), _pontos(lo), _pontos(hi)
    res = decidir(g, lo, hi)
    cod = CODIGO[res]
    n = len(ids)
    n_hit = sum(novo.values())
    linhas = []
    if sum(ref.values()) == n:
        linhas.append(f"dev no teto ({n}/{n}): o portão só vê queda")
    linhas += [f"ganho {_fmt(g)} [{_fmt(lo)}; {_fmt(hi)}] n={n}", res]
    k = sum(1 for r in registro._linhas(Path(lab) / "registro.jsonl") if json.loads(r.decode("utf-8")).get("tipo") == "portao") + 1
    registro.anexar(lab, base, {"id": f"portao-{k}", "tipo": "portao", "split": "dev", "n": n, "braco": braco, "hit5": f"{n_hit}/{n}",
                                "ganho": {"valor": g, "lo": lo, "hi": hi, "semente": ganho_mod.SEMENTE}, "papel": papel, "arquivos": {},
                                "extra": {"resultado": res, "codigo_saida": cod, "contra": aceito["id"],
                                          "dev_sha256": registro.sha256_arquivo(dev_path)}}, exige_decisao=False)
    if json_out:
        Path(json_out).write_text(json.dumps({"schema": "portao", "versao": 1, "braco": braco, "n": n, "ganho": g, "lo": lo, "hi": hi,
                                              "resultado": res, "codigo_saida": cod}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return "\n".join(linhas), cod
