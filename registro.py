"""Single lab registry: `registro.jsonl`, one line per decision, chained by hash.
No network and no subprocess (T-13). Each line records who ran it (role), the version (commit), the configuration (`config_sha256`), the environment
(Python, pypdf, `requirements.txt`) and the sha256 of the previous line. `registrar` and `portao` check the chain before writing."""
import hashlib, json, os, platform, re
from datetime import date
from importlib import metadata
from pathlib import Path

PAPEIS = ("builder", "revisor", "dono da cadeia", "decisor")
DECISOES = ("aceita", "recusada", "sem-braco", "revisao")
SPLITS = ("dev", "final")
EVIDENCIAS = ("lab-rag", "lab-rag-r2", "lab-rag-lat")
SEMENTE = 20261221
OPCOES = {"--revisado-por", "--id", "--split", "--n", "--braco", "--hit5", "--ganho", "--decisao", "--papel", "--arquivo", "--historico"}


class RegistroError(Exception):
    pass


def sha256_arquivo(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _lista_sha(raiz, filtro):
    itens = []
    for d, _, nomes in os.walk(raiz):
        for n in nomes:
            p = Path(d) / n
            rel = p.relative_to(raiz).as_posix()
            if filtro(rel):
                itens.append((rel, sha256_arquivo(p)))
    return sha256_bytes("".join(f"{rel}\t{s}\n" for rel, s in sorted(itens)).encode("utf-8"))


def hashes_indices(indices):
    """(`indice_sha256`, `cache_consulta_sha256`): the first covers everything in `indices/` except `cache-consulta/`; the second only `cache-consulta/`."""
    if not Path(indices).is_dir():
        raise RegistroError(f"pasta de índices ausente: {indices}")
    return (_lista_sha(indices, lambda r: not r.startswith("cache-consulta/")),
            _lista_sha(indices, lambda r: r.startswith("cache-consulta/")))


def ler_commit(lab):
    """Commit of the lab HEAD, read from the git files (the worktree has `.git` as a file). Without git: `sem-git`."""
    g = Path(lab) / ".git"
    if g.is_file():
        t = g.read_text(encoding="utf-8").strip()
        if not t.startswith("gitdir:"):
            return "sem-git"
        g = (Path(lab) / t[len("gitdir:"):].strip()).resolve()
    if not (g / "HEAD").exists():
        return "sem-git"
    comum = (g / (g / "commondir").read_text(encoding="utf-8").strip()).resolve() if (g / "commondir").exists() else g
    h = (g / "HEAD").read_text(encoding="utf-8").strip()
    if not h.startswith("ref: "):
        return h
    ref = h[5:]
    for d in (g, comum):
        if (d / ref).exists():
            return (d / ref).read_text(encoding="utf-8").strip()
    pk = comum / "packed-refs"
    if pk.exists():
        for l in pk.read_text(encoding="utf-8").splitlines():
            if l.endswith(" " + ref):
                return l.split()[0]
    return "sem-git"


def ambiente():
    try:
        pypdf = metadata.version("pypdf")
    except metadata.PackageNotFoundError:
        pypdf = "ausente"
    return {"python_versao": platform.python_version(), "pypdf_versao": pypdf}


def _linhas(caminho):
    p = Path(caminho)
    if not p.exists():
        return []
    dados = p.read_bytes()
    if not dados:
        raise RegistroError("registro.jsonl existe e está vazio: nada foi escrito; apague o arquivo vazio ou restaure o registro")
    if not dados.endswith(b"\n"):
        raise RegistroError("registro.jsonl sem quebra de linha final: nada foi escrito; acrescente o \\n que falta")
    return dados.split(b"\n")[:-1]


def verificar_cadeia(caminho):
    """Number (1 to n) of the first line that breaks the chain, or None. Line 1 says `inicio`; every other line cites the sha256 of the bytes of the previous one.
    The last line is only covered when the next one arrives: its sha256 goes into the state file at the end of each slice."""
    anterior = "inicio"
    for i, bruto in enumerate(_linhas(caminho), 1):
        try:
            r = json.loads(bruto.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return i
        if not isinstance(r, dict) or r.get("anterior_sha256") != anterior:
            return i
        anterior = sha256_bytes(bruto)
    return None


def sha_ultima_linha(caminho):
    ls = _linhas(caminho)
    return sha256_bytes(ls[-1]) if ls else None


def _resolver(chave, base, lab):
    if chave.startswith("evidence/"):
        return Path(base) / chave
    if chave.startswith("lab/"):
        return Path(lab) / chave[len("lab/"):]
    raise RegistroError(f"arquivo citado fora de `evidence/` e `lab/`: {chave}")


def anexar(lab, base, campos, historico=False, data=None, antes_de_escrever=None, exige_decisao=True):
    """Appends one line. Exits (RegistroError) without writing if the chain is broken, the id already exists, the role or the decision is
    not in the list, or the sha256 of a cited file differs from the given one. `campos['arquivos']` = {key: expected sha256}."""
    lab = Path(lab)
    caminho = lab / "registro.jsonl"
    quebra = verificar_cadeia(caminho)
    if quebra:
        raise RegistroError(f"cadeia do registro quebrada na linha {quebra}: nada foi escrito")
    existentes = [json.loads(l.decode("utf-8")) for l in _linhas(caminho)]
    if any(r.get("id") == campos["id"] for r in existentes):
        raise RegistroError(f"o id {campos['id']} já existe no registro")
    if campos.get("papel") not in PAPEIS:
        raise RegistroError(f"papel fora da lista {PAPEIS}: {campos.get('papel')}")
    if exige_decisao and campos.get("decisao") not in DECISOES:
        raise RegistroError(f"decisao fora da lista {DECISOES}: {campos.get('decisao')}")
    arquivos = {}
    for chave, esperado in campos.get("arquivos", {}).items():
        p = _resolver(chave, base, lab)
        if not p.is_file():
            raise RegistroError(f"arquivo citado não existe: {chave}")
        real = sha256_arquivo(p)
        if real != esperado:
            raise RegistroError(f"sha256 de {chave} difere do dado ({real[:12]}… contra {str(esperado)[:12]}…)")
        arquivos[chave] = real
    if antes_de_escrever:
        antes_de_escrever(existentes)
    indice, cache = hashes_indices(lab / "indices")
    hoje = data or date.today().isoformat()
    medido = "registro" if historico else hoje
    ultimo = _linhas(caminho)[-1] if existentes else None
    linha = {"id": campos["id"], "tipo": campos.get("tipo", "registro"), "data": hoje, "split": campos["split"], "n": campos["n"],
             "braco": campos.get("braco"), "hit5": campos.get("hit5"), "ganho": campos.get("ganho")}
    if "dev" in campos:
        linha["dev"] = campos["dev"]
    if exige_decisao:
        linha["decisao"] = campos["decisao"]
    linha.update({"papel": campos["papel"], "commit": ler_commit(lab), "arquivos": arquivos,
                  "indice_sha256": indice, "cache_consulta_sha256": cache, "indice_medido_em": medido,
                  "config_sha256": sha256_arquivo(lab / "metas.json"), "config_medido_em": medido,
                  "requisitos_sha256": sha256_arquivo(lab / "requirements.txt")})
    linha.update(ambiente())
    linha["ambiente_medido_em"] = medido
    if historico:
        linha["portao"] = "anterior"
    linha.update({k: v for k, v in campos.get("extra", {}).items()})
    linha["anterior_sha256"] = sha256_bytes(ultimo) if ultimo is not None else "inicio"
    bruto = json.dumps(linha, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(caminho, "ab") as f:
        f.write(bruto + b"\n")
    return linha


# ---- historical lines, read from the files that already exist -------------------------------------------------------------

def _num(s):
    return float(s.replace(",", "."))


def _ler(base, rel):
    p = Path(base) / rel
    if not p.is_file():
        raise RegistroError(f"arquivo de origem ausente: {rel}")
    return p.read_text(encoding="utf-8")


def _hit5_md(t):
    m = re.search(r"\| hit@5 \| [\d,.]+% \((\d+)/(\d+)\)", t)
    if not m:
        raise RegistroError("hit@5 não achado")
    return f"{m.group(1)}/{m.group(2)}", int(m.group(2))


def historico(base, lab):
    """The parameters of `r1`, `r2` and `lat`, read from `final.md`, `dev-r2.json`, `s5-r2-rerank.md`, `final-r2.md` and `escolha*.json`."""
    base, lab = Path(base), Path(lab)
    ev1, ev2 = "evidence/lab-rag", "evidence/lab-rag-r2"
    # r1
    t1 = _ler(base, f"{ev1}/final.md")
    hit1, n1 = _hit5_md(t1)
    g1 = re.search(r"ganho hit@5 \(B - A\): \+?(-?[\d,]+) pontos", t1)
    i1 = re.search(r"IC 95%: \[\+?(-?[\d,]+), \+?(-?[\d,]+)\] pontos", t1)
    s1 = re.search(r"semente (\d+)", t1)
    b1 = re.search(r"Configuração escolhida no dev .*?: \*\*(\S+)\*\*", t1)
    r1 = {"id": "r1", "split": "final", "n": n1, "braco": b1.group(1), "hit5": hit1,
          "ganho": {"valor": _num(g1.group(1)), "lo": _num(i1.group(1)), "hi": _num(i1.group(2)), "semente": int(s1.group(1))},
          "decisao": "aceita", "papel": "builder",
          "arquivos": {f"{ev1}/final.md": sha256_arquivo(base / ev1 / "final.md"), "lab/escolha.json": sha256_arquivo(lab / "escolha.json")}}
    # r2
    esc = json.loads((lab / "escolha-r2.json").read_text(encoding="utf-8"))
    braco = esc["braco"]
    dev = json.loads(_ler(base, f"{ev2}/dev-r2.json"))
    hb = sum(int(q["hit"]) for q in dev["base"]["perguntas"]); nb = len(dev["base"]["perguntas"])
    hc = sum(int(q["hit"]) for q in dev[braco]["perguntas"]); nc = len(dev[braco]["perguntas"])
    s5 = _ler(base, f"{ev2}/s5-r2-rerank.md")
    linha5 = next((l for l in s5.split("\n") if l.startswith(f"| {braco} |")), None)
    if linha5 is None:
        raise RegistroError(f"braço {braco} não está em s5-r2-rerank.md")
    gd = re.search(r"\| \+(-?[\d.]+) \[\+?(-?[\d.]+); \+?(-?[\d.]+)\] \|$", linha5)
    sd = re.search(r"semente (\d+)", s5)
    t2 = _ler(base, f"{ev2}/final-r2.md")
    hit2, n2 = _hit5_md(t2)
    g2 = re.search(r"- geral: \+(-?[\d.]+) pontos, IC 95% \[\+?(-?[\d.]+); \+?(-?[\d.]+)\]", t2)
    s2 = re.search(r"semente (\d+)", t2)
    r2 = {"id": "r2", "split": "final", "n": n2, "braco": braco, "hit5": hit2,
          "ganho": {"valor": float(g2.group(1)), "lo": float(g2.group(2)), "hi": float(g2.group(3)), "semente": int(s2.group(1))},
          "dev": {"n": nb, "base_hit5": f"{hb}/{nb}", "hit5": f"{hc}/{nc}",
                  "ganho": {"valor": float(gd.group(1)), "lo": float(gd.group(2)), "hi": float(gd.group(3)), "semente": int(sd.group(1))}},
          "decisao": "aceita", "papel": "builder",
          "arquivos": {f"{ev2}/dev-r2.json": sha256_arquivo(base / ev2 / "dev-r2.json"),
                       f"{ev2}/final-r2.md": sha256_arquivo(base / ev2 / "final-r2.md"),
                       f"{ev2}/s5-r2-rerank.md": sha256_arquivo(base / ev2 / "s5-r2-rerank.md"),
                       "lab/escolha-r2.json": sha256_arquivo(lab / "escolha-r2.json")}}
    # lat
    el = json.loads((lab / "escolha-lat.json").read_text(encoding="utf-8"))
    if el.get("braco") is not None:
        raise RegistroError("escolha-lat.json tem braço; a linha `lat` é `sem-braco`")
    lat = {"id": "lat", "split": "dev", "n": nb, "braco": None, "hit5": None, "ganho": None, "decisao": "sem-braco", "papel": "builder",
           "arquivos": {"lab/escolha-lat.json": sha256_arquivo(lab / "escolha-lat.json")}}
    return [r1, r2, lat]


def registrar_historico(lab, base):
    ps = historico(base, lab)
    if any(r["id"] in {json.loads(l.decode("utf-8")).get("id") for l in _linhas(Path(lab) / "registro.jsonl")} for r in ps):
        raise RegistroError("o registro já tem linha histórica (r1, r2 ou lat)")
    return [anexar(lab, base, p, historico=True) for p in ps]


def conferir_historico(caminho, base, lab):
    """List of differences between the `r1`, `r2` and `lat` lines of the registry and what the source files say today (empty = 0 differences)."""
    lab = Path(lab)
    reg = {}
    for l in _linhas(caminho):
        r = json.loads(l.decode("utf-8"))
        reg[r.get("id")] = r
    if not any(i in reg for i in ("r1", "r2", "lat")):
        return []
    dif = []
    try:
        atual = {p["id"]: p for p in historico(base, lab)}
    except (RegistroError, OSError, KeyError, ValueError) as e:
        return [f"origem ilegível: {e}"]
    for i, p in atual.items():
        if i not in reg:
            continue
        r = reg[i]
        for chave, rel_sha in p["arquivos"].items():
            if r.get("arquivos", {}).get(chave) != rel_sha:
                dif.append(f"{i}: arquivo {chave} com sha256 diferente do registrado")
        for c in ("split", "n", "braco", "hit5", "ganho", "decisao"):
            if r.get(c) != p.get(c):
                dif.append(f"{i} {c}: registrado {r.get(c)}, arquivo {p.get(c)}")
        if "dev" in p:
            for c in ("n", "base_hit5", "hit5", "ganho"):
                if r.get("dev", {}).get(c) != p["dev"][c]:
                    nome = "base hit5" if c == "base_hit5" else f"dev {c}"
                    dif.append(f"{i} {nome}: registrado {r.get('dev', {}).get(c)}, arquivo {p['dev'][c]}")
    return dif


# ---- evidence manifest -------------------------------------------------------------------------------------------------------

def manifesto_evidencias(base):
    linhas = []
    for pasta in EVIDENCIAS:
        raiz = Path(base) / "evidence" / pasta
        for d, _, nomes in os.walk(raiz):
            for n in nomes:
                p = Path(d) / n
                linhas.append((p.relative_to(Path(base) / "evidence").as_posix(), sha256_arquivo(p)))
    return "".join(f"{s}  {rel}\n" for rel, s in sorted(linhas))


def _mapa(texto):
    m = {}
    for l in texto.splitlines():
        s, _, rel = l.partition("  ")
        if rel:
            m[rel] = s
    return m


def comparar_manifestos(antes, depois):
    a, b = _mapa(antes), _mapa(depois)
    return ([f"mudado: {k}" for k in sorted(a) if k in b and a[k] != b[k]] + [f"removido: {k}" for k in sorted(a) if k not in b] +
            [f"novo: {k}" for k in sorted(b) if k not in a])


# ---- command line -------------------------------------------------------------------------------------------------------------

def _opcoes(argv):
    o, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a not in OPCOES:
            raise RegistroError(f"opção desconhecida: {a}")
        if a == "--historico":
            o[a] = True; i += 1; continue
        if i + 1 >= len(argv):
            raise RegistroError(f"{a} pede um valor")
        o.setdefault(a, []).append(argv[i + 1]); i += 2
    return o


def registrar_cmd(lab, base, argv):
    o = _opcoes(argv)
    if "--historico" in o:
        if len(o) > 1:
            raise RegistroError("--historico não combina com outras opções")
        return "\n".join(f"registrado {r['id']}" for r in registrar_historico(lab, base))
    um = lambda k: (o.get(k) or [None])[0]
    if any(len(v) > 1 for k, v in o.items() if k != "--arquivo"):
        raise RegistroError("opção repetida")
    for k in ("--id", "--split", "--n", "--decisao", "--papel"):
        if um(k) is None:
            raise RegistroError(f"falta {k}")
    if not re.fullmatch(r"\S[^\n\r]{0,79}", um("--id")):
        raise RegistroError("--id: 1 a 80 caracteres, uma linha")
    if um("--split") not in SPLITS:
        raise RegistroError(f"--split: {SPLITS}")
    if not re.fullmatch(r"\d+", um("--n")):
        raise RegistroError("--n: inteiro")
    if um("--hit5") is not None and not re.fullmatch(r"\d+/\d+", um("--hit5")):
        raise RegistroError("--hit5: x/n")
    ganho = None
    if um("--ganho") is not None:
        try:
            v, lo, hi, sem = um("--ganho").split(",")
            ganho = {"valor": float(v), "lo": float(lo), "hi": float(hi), "semente": int(sem)}
        except ValueError:
            raise RegistroError("--ganho: valor,lo,hi,semente")
    arquivos = {}
    for a in o.get("--arquivo", []):
        chave, _, s = a.rpartition("=")
        if not chave or not re.fullmatch(r"[0-9a-f]{64}", s):
            raise RegistroError("--arquivo: <caminho>=<sha256>")
        arquivos[chave] = s
    campos = {"id": um("--id"), "split": um("--split"), "n": int(um("--n")), "braco": um("--braco"), "hit5": um("--hit5"), "ganho": ganho,
              "decisao": um("--decisao"), "papel": um("--papel"), "arquivos": arquivos}
    revisor = um("--revisado-por")
    if revisor is not None and revisor not in PAPEIS:
        raise RegistroError(f"--revisado-por fora da lista {PAPEIS}: {revisor}")
    if revisor is not None:
        campos["extra"] = {"revisado_por": revisor}

    def portao_ok(existentes):
        """`aceita` only with a `passa` gate for the arm, or `revisao humana` with `revisado_por`."""
        if campos["decisao"] != "aceita":
            return
        ps = [r for r in existentes if r.get("tipo") == "portao" and r.get("braco") == campos["braco"]]
        res = ps[-1].get("resultado") if ps else None
        if res == "passa" or (res == "revisao humana" and revisor is not None):
            return
        raise RegistroError(f"decisao aceita sem portão: " + (f"o último portão do braço {campos['braco']} diz {res}" + (" (falta --revisado-por)" if res == "revisao humana" else "") if ps else f"nenhuma linha de portão para o braço {campos['braco']}"))
    return f"registrado {anexar(lab, base, campos, antes_de_escrever=portao_ok)['id']}"


def conferir_cmd(lab, base):
    caminho = Path(lab) / "registro.jsonl"
    quebra = verificar_cadeia(caminho)
    if quebra:
        raise RegistroError(f"cadeia do registro quebrada na linha {quebra}")
    dif = conferir_historico(caminho, base, lab)
    if dif:
        raise RegistroError("; ".join(dif))
    n = len(_linhas(caminho))
    return f"registro ok: {n} linhas, cadeia com 0 quebras, sha256 da última linha {sha_ultima_linha(caminho)}"
