"""Git state without subprocess: reads .git/index, HEAD and loose objects."""
import fnmatch, hashlib, os, struct, zlib
from pathlib import Path


class GitError(Exception):
    pass


def _blob_sha(dados):
    return hashlib.sha1(b"blob %d\0" % len(dados) + dados).hexdigest()


def _objeto(d, sha):
    p = Path(d) / ".git" / "objects" / sha[:2] / sha[2:]
    if not p.exists():
        raise GitError(f"objeto {sha[:8]} não está solto (repositório empacotado ou corrompido)")
    raw = zlib.decompress(p.read_bytes())
    tipo, _, resto = raw.partition(b"\0")
    return tipo.split()[0], resto


def _head_commit(d):
    g = Path(d) / ".git"
    h = (g / "HEAD").read_text().strip()
    if not h.startswith("ref: "):
        return h
    ref = h[5:]
    if (g / ref).exists():
        return (g / ref).read_text().strip()
    pk = g / "packed-refs"
    if pk.exists():
        for l in pk.read_text().splitlines():
            if l.endswith(" " + ref):
                return l.split()[0]
    return None


def _arvore(d, sha, prefixo=""):
    saida = {}
    _, dados = _objeto(d, sha)
    i = 0
    while i < len(dados):
        j = dados.index(b"\0", i)
        modo, nome = dados[i:j].split(b" ", 1)
        s = dados[j + 1:j + 21].hex()
        i = j + 21
        nome = nome.decode()
        if modo == b"40000":
            saida.update(_arvore(d, s, prefixo + nome + "/"))
        else:
            saida[prefixo + nome] = s
    return saida


def _head_arquivos(d):
    c = _head_commit(d)
    if not c:
        return {}
    _, dados = _objeto(d, c)
    return _arvore(d, dados.split(b"\n")[0].split()[1].decode())


def _indice(d):
    p = Path(d) / ".git" / "index"
    if not p.exists():
        return {}
    b = p.read_bytes()
    if b[:4] != b"DIRC":
        raise GitError("index ilegível")
    ver, n = struct.unpack(">II", b[4:12])
    if ver not in (2, 3):
        raise GitError(f"index versão {ver} não suportada")
    i, saida = 12, {}
    for _ in range(n):
        ini = i
        sha = b[i + 40:i + 60].hex()
        flags = struct.unpack(">H", b[i + 60:i + 62])[0]
        i += 62
        if ver == 3 and flags & 0x4000:
            i += 2
        j = b.index(b"\0", i)
        saida[b[i:j].decode()] = sha
        i = ini + ((j + 1 - ini + 7) // 8) * 8
    return saida


def _regras(d):
    p = Path(d) / ".gitignore"
    saida = []
    if p.exists():
        for l in p.read_text(encoding="utf-8").splitlines():
            l = l.strip()
            if l and not l.startswith("#"):
                saida.append(l)
    return saida


def _ignorado(regras, rel, eh_dir):
    partes = rel.split("/")
    for k in range(1, len(partes) + 1):
        sub = "/".join(partes[:k])
        dir_ = eh_dir or k < len(partes)
        res = False
        for r in regras:
            neg = r.startswith("!")
            r = r[1:] if neg else r
            so_dir = r.endswith("/")
            r = r.rstrip("/")
            if so_dir and not dir_:
                continue
            casa = fnmatch.fnmatchcase(sub, r) if "/" in r else fnmatch.fnmatchcase(partes[k - 1], r)
            if casa:
                res = not neg
        if res:
            return True
    return False


def alteracoes(d):
    """Paths that are modified, staged, deleted or untracked (and not ignored)."""
    d = Path(d)
    idx, head = _indice(d), _head_arquivos(d)
    sujos = set()
    for rel, sha in idx.items():
        f = d / rel
        if not f.is_file() or _blob_sha(f.read_bytes()) != sha or head.get(rel) != sha:
            sujos.add(rel)
    sujos |= set(head) - set(idx)
    regras = _regras(d)
    for raiz, dirs, arqs in os.walk(d):
        r = Path(raiz).relative_to(d).as_posix()
        r = "" if r == "." else r
        dirs[:] = [x for x in dirs if x != ".git" and not _ignorado(regras, f"{r}/{x}".lstrip("/"), True)]
        for a in arqs:
            rel = f"{r}/{a}".lstrip("/")
            if rel not in idx and not _ignorado(regras, rel, False):
                sujos.add(rel)
    return sorted(sujos)


def no_ultimo_commit(d, rel):
    """Is the file in HEAD, with the same content it has now?"""
    f = Path(d) / rel
    if not f.is_file():
        return False
    return _head_arquivos(d).get(rel) == _blob_sha(f.read_bytes())
