"""Page draw, check of the 150 first-round questions, gold pages from the anchor, reviewer sample."""
import csv, hashlib, json, random, re
from pathlib import Path
from relatorio import pct
from stats import wilson

SEED = 20261221
CHAVES = ["id", "doc", "pagina", "lingua", "divisao", "pergunta", "resposta", "ancora"]
MIN_CHARS = 400


class PerguntasError(Exception):
    pass


def normalizar(t):
    t = re.sub(r"(\w)\s*-\s*\n\s*(\w)", r"\1\2", t)
    return re.sub(r"\s+", " ", t.lower()).strip()


def _jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").split("\n") if l]


def _paginas_brutas(corpus):
    res = {}
    for f in sorted((Path(corpus) / "texto").glob("*.jsonl")):
        for r in _jsonl(f):
            res[(r["doc"], r["pagina"])] = r["texto"]
    return res


def carregar_paginas(corpus):
    return {k: normalizar(v) for k, v in _paginas_brutas(corpus).items()}


def pagina_texto(corpus, doc, pagina):
    return _paginas_brutas(corpus)[(doc, pagina)]


def ouro(ancora, paginas):
    a = normalizar(ancora)
    return sorted(k for k, t in paginas.items() if a in t)


def copia_consecutiva(pergunta, texto_pagina):
    q = re.findall(r"\w+", normalizar(pergunta))
    p = re.findall(r"\w+", normalizar(texto_pagina))
    melhor = 0
    anterior = [0] * (len(p) + 1)
    for i in range(1, len(q) + 1):
        atual = [0] * (len(p) + 1)
        for j in range(1, len(p) + 1):
            if q[i - 1] == p[j - 1]:
                atual[j] = anterior[j - 1] + 1
                melhor = max(melhor, atual[j])
        anterior = atual
    return melhor


def sortear(corpus, ev, n=150, n_en=100, dev_en=33, dev_pt=17):
    pool = sorted(k for k, t in _paginas_brutas(corpus).items() if len(t.strip()) >= MIN_CHARS)
    if len(pool) < n:
        raise PerguntasError(f"só {len(pool)} páginas com {MIN_CHARS}+ caracteres; preciso de {n}")
    rng = random.Random(SEED)
    esc = rng.sample(pool, n)
    dev = set(rng.sample(range(n_en), dev_en)) | set(n_en + i for i in rng.sample(range(n - n_en), dev_pt))
    d = Path(ev) / "perguntas"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "sorteio.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["n", "doc", "pagina", "lingua", "divisao"])
        for i, (doc, pag) in enumerate(esc):
            w.writerow([i + 1, doc, pag, "en" if i < n_en else "pt", "dev" if i in dev else "final"])


def _sorteio(ev):
    with open(Path(ev) / "perguntas" / "sorteio.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def checar_linha(l, s, paginas, prefixo="q"):
    """Raises PerguntasError with the reason; l = question, s = draw line."""
    faltam = [k for k in CHAVES if k not in l]
    if faltam:
        raise PerguntasError(f"falta chave {faltam[0]}")
    if l["id"] != f"{prefixo}{int(s['n']):03d}":
        raise PerguntasError("id fora da ordem do sorteio")
    if (l["doc"], str(l["pagina"]), l["lingua"], l["divisao"]) != (s["doc"], s["pagina"], s["lingua"], s["divisao"]):
        raise PerguntasError("não bate com o sorteio.csv")
    if len(str(l["resposta"]).split()) > 30:
        raise PerguntasError("resposta com mais de 30 palavras")
    nw = len(l["ancora"].split())
    if not 6 <= nw <= 20:
        raise PerguntasError(f"âncora com {nw} palavras (precisa de 6 a 20)")
    g = ouro(l["ancora"], paginas)
    if (l["doc"], l["pagina"]) not in g:
        raise PerguntasError("âncora não está na própria página")
    if len(g) > 3:
        raise PerguntasError(f"âncora em {len(g)} páginas (máximo 3)")
    if l["lingua"] == "en" and copia_consecutiva(l["pergunta"], paginas[(l["doc"], l["pagina"])]) >= 5:
        raise PerguntasError("pergunta copia 5 ou mais palavras seguidas da página")


def conferir(corpus, ev):
    sor = _sorteio(ev)
    pj = Path(ev) / "perguntas" / "perguntas.jsonl"
    try:
        ls = _jsonl(pj)
    except (OSError, ValueError) as e:
        raise PerguntasError(f"perguntas.jsonl ilegível: {e}")
    if len(ls) != len(sor):
        raise PerguntasError(f"perguntas.jsonl tem {len(ls)} linhas; o sorteio tem {len(sor)}")
    paginas = carregar_paginas(corpus)
    for l, s in zip(ls, sor):
        try:
            checar_linha(l, s, paginas)
        except PerguntasError as e:
            raise PerguntasError(f"{l.get('id', 'q' + format(int(s['n']), '03d'))}: {e}")
    dev = sum(1 for s in sor if s["divisao"] == "dev")
    en = sum(1 for s in sor if s["lingua"] == "en")
    sha = hashlib.sha256(pj.read_bytes()).hexdigest()
    return f"ok {len(ls)} (dev {dev}, final {len(ls) - dev}; en {en}, pt {len(ls) - en})", sha


def exigir_sha(pj, state):
    """The sha256 of `perguntas.jsonl` must equal the last `perguntas sha256 <hex>` line of the chain state file."""
    shas = re.findall(r"^perguntas sha256 ([0-9a-f]{64})\s*$", Path(state).read_text(encoding="utf-8"), re.M)
    atual = hashlib.sha256(Path(pj).read_bytes()).hexdigest()
    if not shas or shas[-1] != atual:
        raise PerguntasError("sha256 de perguntas.jsonl difere do STATE (ou o STATE não tem a linha)")


def amostra_revisor(ev):
    ls = _jsonl(Path(ev) / "perguntas" / "perguntas.jsonl")
    esc = random.Random(SEED).sample(ls, 20)
    with open(Path(ev) / "perguntas" / "amostra-revisor.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["id", "pergunta", "resposta", "doc", "pagina", "veredito"])
        for l in esc:
            w.writerow([l["id"], l["pergunta"], l["resposta"], l["doc"], l["pagina"], ""])


def fechar_revisor(ev):
    with open(Path(ev) / "perguntas" / "amostra-revisor.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["veredito"].strip() not in ("ok", "nao"):
            raise PerguntasError(f"amostra-revisor.csv: veredito vazio ou inválido em {r['id']}")
    k = sum(1 for r in rows if r["veredito"].strip() == "ok")
    lo, hi = wilson(k, len(rows))
    return f"amostra revisor: {k}/{len(rows)} ok (IC 95% Wilson [{pct(lo)}; {pct(hi)}])"
