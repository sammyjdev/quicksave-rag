"""Ingestion of PDFs whose license is recorded in `ATRIBUICAO.md`."""
import csv, hashlib, json, random, re
from pathlib import Path
from relatorio import com_veredito, sem_veredito, pct

SEED = 20261221
LICENCAS = ("CC-BY-4.0", "cópia comprada pelo dono")
MIN_TEXTO = 20


class IngestError(Exception):
    pass


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _sem_espaco(s):
    return re.sub(r"\s+", "", s)


def ler_atribuicao(path):
    """sha256 -> dict(doc, url, `data`, `licenca`, `frase`, `pagina`, `saida`). Table rows with 7 or 8 columns;
    `saida` = `api` only if the 8th cell is exactly `api`; anything else, or 7 columns, means `local`."""
    res = {}
    p = Path(path)
    if not p.exists():
        return res
    for l in p.read_text(encoding="utf-8").splitlines():
        if not l.startswith("|"):
            continue
        c = [x.strip() for x in l.strip().strip("|").split("|")]
        if len(c) not in (7, 8) or not re.fullmatch(r"[0-9a-f]{64}", c[1]):
            continue
        saida = "api" if len(c) == 8 and c[7] == "api" else "local"
        res[c[1]] = dict(doc=c[0], url=c[2], data=c[3], licenca=c[4], frase=c[5], pagina=int(c[6]), saida=saida)
    return res


def permissoes(path):
    """(doc -> license, doc -> output) from an `ATRIBUICAO.md`."""
    es = ler_atribuicao(path).values()
    return {e["doc"]: e["licenca"] for e in es}, {e["doc"]: e["saida"] for e in es}


def estranhos(texto):
    n = 0
    for ch in texto:
        o = ord(ch)
        if o == 0xFFFD or (o < 32 and ch not in "\n\t") or o == 127 or 0xE000 <= o <= 0xF8FF:
            n += 1
    return n


def pagina_estranha(texto):
    """More than 2% odd characters (25/1000 is flagged, 20/1000 is not)."""
    return len(texto) > 0 and estranhos(texto) * 1000 > 20 * len(texto)


def normalizar(t):
    """A PDF artifact (tab, CR and NBSP after each word) becomes a space; a real odd character stays."""
    t = re.sub(r"[\t\r\xa0]+", " ", t)
    t = re.sub(r" +\n", "\n", t)
    t = re.sub(r" {2,}", " ", t)
    return t.strip(" ")


def tem_texto(t):
    return len(_sem_espaco(t)) >= MIN_TEXTO


def _extrair(path):
    """pypdf reads the PDF in a limited child process (leitor_isolado.py); a stop at a limit becomes an IngestError."""
    import leitor_isolado
    try:
        return leitor_isolado.ler(path)
    except leitor_isolado.LeitorError as e:
        raise IngestError(f"{Path(path).name}: leitor parou ({e.motivo})")


def _ler_semtexto(ev):
    p = Path(ev) / "s1-semtexto.csv"
    res = {}
    if p.exists():
        with open(p, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                res[(r["doc"], int(r["pagina"]))] = r["classe"].strip()
    return res


def ingerir(corpus, ev, ocr=None):
    corpus, ev = Path(corpus), Path(ev)
    entradas = ler_atribuicao(corpus / "ATRIBUICAO.md")
    pdfs = sorted(corpus.glob("*.pdf"))
    if not pdfs:
        raise IngestError("nenhum PDF em corpus-rpg/")
    # 1) validate everything before writing anything
    lidos = []
    for pdf in pdfs:
        e = entradas.get(sha256(pdf))
        if e is None:
            raise IngestError(f"{pdf.name}: sem linha em ATRIBUICAO.md para este sha256")
        if e["licenca"] not in LICENCAS:
            raise IngestError(f"{pdf.name}: licença não aceita ({e['licenca']})")
        if e["doc"] == "srd-5.1" and "OGL" in e["url"].upper():
            raise IngestError(f"{pdf.name}: srd-5.1 deve ser o download Creative Commons, não o OGL")
        paginas, lib, ver = _extrair(pdf)
        if not (1 <= e["pagina"] <= len(paginas)) or _sem_espaco(e["frase"]) not in _sem_espaco(paginas[e["pagina"] - 1]):
            raise IngestError(f"{pdf.name}: frase de atribuição não confere com a página {e['pagina']}")
        lidos.append((pdf, e, paginas, lib, ver))
    cls = _ler_semtexto(ev)
    # 2) write
    (corpus / "texto").mkdir(exist_ok=True)
    ev.mkdir(parents=True, exist_ok=True)
    corpo = ["# S1 - ingestão", ""]
    for pdf, e, paginas, lib, ver in lidos:
        linhas, sem, estr, ocr_pend, ocr_ok, ocr_info = [], [], [], [], 0, None
        estr_bruto = sum(1 for t in paginas if pagina_estranha(t))
        paginas = [normalizar(t) for t in paginas]
        for i, t in enumerate(paginas, 1):
            reg = {"doc": e["doc"], "pagina": i, "texto": t}
            if not tem_texto(t) and cls.get((e["doc"], i)) == "OCR":
                if ocr is None:
                    ocr_pend.append(i)
                else:
                    reg["texto"] = ocr[0](pdf, i)
                    reg["ocr"] = True
                    ocr_info = f"{ocr[1]} {ocr[2]}"
                    ocr_ok += 1
            t = reg["texto"]
            if not tem_texto(t):
                sem.append(i)
            if pagina_estranha(t):
                estr.append(i)
            linhas.append(reg)
        (corpus / "texto" / f"{e['doc']}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in linhas), encoding="utf-8")
        n = len(paginas)
        corpo += [f"## {e['doc']}", "",
                  f"- URL: {e['url']}", f"- sha256: {e['sha256'] if 'sha256' in e else sha256(pdf)}",
                  f"- licença: {e['licenca']} (baixado em {e['data']})",
                  f"- páginas: {n}",
                  f"- com texto: {pct((n - len(sem)) / n if n else 0)}",
                  f"- sem texto: {len(sem)}"]
        for i in sem:
            c = cls.get((e["doc"], i))
            if i in ocr_pend:
                rot = "OCR pendente: decisão humana"
            elif c in ("arte", "OCR"):
                rot = c
            else:
                rot = "sem classificação"
            corpo.append(f"  - {e['doc']} p.{i}: {rot}")
        corpo.append(f"- páginas com mais de 2% de caracteres estranhos: {len(estr)}" + (f" ({', '.join('p.' + str(i) for i in estr)})" if estr else ""))
        corpo.append(f"- páginas estranhas antes da normalização (tab/CR/NBSP viram espaço): {estr_bruto}")
        corpo.append(f"- biblioteca de extração: {lib} {ver}")
        if ocr_info:
            corpo.append(f"- motor de OCR (pip): {ocr_info}; páginas com OCR: {ocr_ok}")
        corpo.append("")
    (ev / "s1-ingestao.md").write_text(com_veredito("\n".join(corpo)), encoding="utf-8")


def paginas_com_texto(corpus):
    res = []
    for f in sorted((Path(corpus) / "texto").glob("*.jsonl")):
        for l in f.read_text(encoding="utf-8").split("\n"):
            if not l:
                continue
            r = json.loads(l)
            if tem_texto(r["texto"]):
                res.append((r["doc"], r["pagina"]))
    return sorted(res)


def amostra(corpus, ev):
    pares = paginas_com_texto(corpus)
    esc = random.Random(SEED).sample(pares, min(10, len(pares)))
    with open(Path(ev) / "s1-amostra.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["doc", "pagina", "veredito", "motivo"])
        for d, p in esc:
            w.writerow([d, p, "", ""])


def fechar_amostra(ev):
    ev = Path(ev)
    with open(ev / "s1-amostra.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["veredito"].strip() not in ("ok", "falha"):
            raise IngestError(f"s1-amostra.csv: veredito vazio ou inválido em {r['doc']} p.{r['pagina']}")
    ok = sum(1 for r in rows if r["veredito"].strip() == "ok")
    rel = sem_veredito((ev / "s1-ingestao.md").read_text(encoding="utf-8"))
    rel = rel.split("\n## Amostra")[0].rstrip("\n")
    bloco = ["", "", "## Amostra", "", f"amostra: {ok}/{len(rows)} ok"]
    for r in rows:
        if r["veredito"].strip() == "falha":
            bloco.append(f"- falha {r['doc']} p.{r['pagina']}: {r['motivo']}")
    (ev / "s1-ingestao.md").write_text(com_veredito(rel + "\n".join(bloco)), encoding="utf-8")
