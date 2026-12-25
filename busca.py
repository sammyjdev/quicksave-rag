"""Chunkings (`pagina`, `fixo`, `secao`), BM25 and per-page metrics."""
import json, math, re
import ingest
from perguntas import normalizar

K1, B = 1.5, 0.75
RRF_K = 60
MODOS = ("pagina", "fixo", "secao")
FIXO, SOBRE, SECAO_MAX = 250, 50, 400
_CABECALHO = re.compile(r"^System Reference Document")
_NAO_TITULO = re.compile(r"[.,;:!?()\d]")


def _junta(t):
    return re.sub(r"(\w)\s*-\s*\n\s*(\w)", r"\1\2", t)


def eh_titulo(linha):
    """Heading rule of `secao` (`LEIA-ME.md`): 1 to 6 words, starts with a capital letter, no . , ; : ! ? ( ) and no digits."""
    l = linha.strip()
    p = l.split()
    return 1 <= len(p) <= 6 and l[0].isupper() and not _NAO_TITULO.search(l)


def _paginas_do(pares):
    vistas = []
    for p in pares:
        if p not in vistas:
            vistas.append(p)
    return vistas


def chunks(paginas, modo):
    """`paginas`: list of (doc, `pagina`, `texto`) in order. Returns [{doc, `paginas`, `texto`}]."""
    if modo == "pagina":
        return [{"doc": d, "paginas": [p], "texto": t} for d, p, t in paginas if ingest.tem_texto(t)]
    docs = {}
    for d, p, t in paginas:
        docs.setdefault(d, []).append((p, t))
    saida = []
    for d, ps in docs.items():
        if modo == "fixo":
            palavras = [(w, p) for p, t in ps for w in _junta(t).split()]
            passo, i = FIXO - SOBRE, 0
            while i < len(palavras):
                fatia = palavras[i:i + FIXO]
                saida.append({"doc": d, "paginas": _paginas_do([p for _, p in fatia]),
                              "texto": " ".join(w for w, _ in fatia)})
                if i + FIXO >= len(palavras):
                    break
                i += passo
        elif modo == "secao":
            secoes, atual = [], []
            for p, t in ps:
                for linha in _junta(t).split("\n"):
                    if not linha.strip() or _CABECALHO.match(linha.strip()):
                        continue
                    if eh_titulo(linha) and atual:
                        secoes.append(atual); atual = []
                    atual += [(w, p) for w in linha.split()]
            if atual:
                secoes.append(atual)
            for s in secoes:
                for i in range(0, len(s), SECAO_MAX):
                    fatia = s[i:i + SECAO_MAX]
                    saida.append({"doc": d, "paginas": _paginas_do([p for _, p in fatia]),
                                  "texto": " ".join(w for w, _ in fatia)})
        else:
            raise ValueError(f"chunking desconhecido: {modo}")
    return saida


def tokens(texto):
    return re.findall(r"\w+", normalizar(texto))


class BM25:
    def __init__(self, docs):
        self.n = len(docs)
        self.dl = [len(d) for d in docs]
        self.avg = (sum(self.dl) / self.n) if self.n else 0.0
        self.post = {}
        for i, d in enumerate(docs):
            tf = {}
            for w in d:
                tf[w] = tf.get(w, 0) + 1
            for w, c in tf.items():
                self.post.setdefault(w, []).append((i, c))

    def pontuar(self, consulta):
        s = [0.0] * self.n
        for w in set(consulta):
            pl = self.post.get(w)
            if not pl:
                continue
            idf = math.log(1 + (self.n - len(pl) + 0.5) / (len(pl) + 0.5))
            for i, tf in pl:
                s[i] += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.dl[i] / self.avg))
        return s

    def ranking(self, consulta, k=None):
        s = self.pontuar(consulta)
        ordem = sorted(range(self.n), key=lambda i: (-s[i], i))
        return [i for i in ordem if s[i] > 0][:k]


def paginas_distintas(chunks_ordenados):
    vistas, saida = set(), []
    for c in chunks_ordenados:
        for p in c["paginas"]:
            k = (c["doc"], p)
            if k not in vistas:
                vistas.add(k); saida.append(k)
    return saida


def hit5(paginas, ouro):
    return 1 if any(p in set(ouro) for p in paginas[:5]) else 0


def mrr10(paginas, ouro):
    g = set(ouro)
    for r, p in enumerate(paginas[:10], 1):
        if p in g:
            return 1 / r
    return 0


def gravar_indice(caminho, modo, cs):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = {"chunk": modo, "chunks": [{"doc": c["doc"], "paginas": c["paginas"], "texto": c["texto"], "tokens": " ".join(tokens(c["texto"]))} for c in cs]}
    caminho.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")


def ler_indice(caminho):
    d = json.loads(caminho.read_text(encoding="utf-8"))
    return d["chunks"]


def rrf_pontos(rankings):
    """Reciprocal rank fusion: each ranking of distinct pages adds 1/(60 + rank), rank counted from 1."""
    pts = {}
    for r in rankings:
        for pos, p in enumerate(r, 1):
            pts[p] = pts.get(p, 0.0) + 1.0 / (RRF_K + pos)
    return pts


def rrf(rankings):
    pts = rrf_pontos(rankings)
    ordem = {}
    for r in rankings:
        for p in r:
            ordem.setdefault(p, len(ordem))
    return sorted(pts, key=lambda p: (-pts[p], ordem[p]))
