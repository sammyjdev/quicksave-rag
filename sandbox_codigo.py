"""Runs code written by a model inside bubblewrap (`bwrap`): no network, no user files, no keys, with limits.

This is the only function in the lab that runs code nobody in the project wrote. The code and the two data files
go in by file descriptor, never by mounting a folder. The output is untrusted data: it is checked before use.
"""
import json, math, os, resource, selectors, shutil, signal, subprocess, time, unicodedata

MIB = 1024 * 1024
MEMORIA = 512 * MIB
CPU_S = 5
RELOGIO_S = 10
SAIDA_MAX = 64 * 1024
DISCO_TMP = 16 * MIB
ARQUIVO_MAX = 32 * MIB
PY = "/usr/bin/python3"
BWRAP = None  # None: `bwrap` from PATH; the tests point it to a missing file
TEXTO_MAX = 200
LISTA_MAX = 50
INDISPONIVEL = "sandbox indisponível: nada foi executado nem enviado"

# Fixed text: it shares the process with the generated code, so what it prints is checked like the rest
EXECUTOR = r'''import json, os, resource, runpy, sys, traceback
resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
os.closerange(3, 65536)
try:
    runpy.run_path("/gerado.py", run_name="__main__")
except SystemExit as e:
    if e.code not in (None, 0):
        sys.stdout.write("\n" + json.dumps({"erro": "SystemExit", "linha": 0}) + "\n")
        sys.stdout.flush()
        os._exit(1)
except BaseException as e:
    linha = 0
    for q in traceback.extract_tb(e.__traceback__):
        if q.filename == "/gerado.py":
            linha = q.lineno or 0
    if isinstance(e, SyntaxError) and e.filename == "/gerado.py":
        linha = e.lineno or 0
    sys.stdout.write("\n" + json.dumps({"erro": type(e).__name__, "linha": linha}) + "\n")
    sys.stdout.flush()
    os._exit(1)
'''


class SandboxIndisponivel(Exception):
    codigo = 6

    def __init__(self, msg=INDISPONIVEL):
        super().__init__(msg)


def comando(fds):
    """The exact `bwrap` line; `fds` = descriptors of executor, code, ledger and readings, in this order."""
    ex, ge, ga, op = (str(f) for f in fds)
    return [BWRAP or shutil.which("bwrap") or "bwrap",
            "--unshare-all", "--unshare-user", "--die-with-parent", "--new-session", "--clearenv", "--setenv", "LANG", "C.UTF-8",
            "--hostname", "sandbox", "--cap-drop", "ALL", "--disable-userns", "--assert-userns-disabled",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--ro-bind-data", ex, "/executor.py", "--ro-bind-data", ge, "/gerado.py",
            "--ro-bind-data", ga, "/gasto.jsonl", "--ro-bind-data", op, "/operacao.csv",
            "--size", str(DISCO_TMP), "--tmpfs", "/tmp", "--chdir", "/tmp", "--remount-ro", "/",
            PY, "-I", "-S", "/executor.py"]


def _limites():
    resource.setrlimit(resource.RLIMIT_AS, (MEMORIA, MEMORIA))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S))
    resource.setrlimit(resource.RLIMIT_FSIZE, (ARQUIVO_MAX, ARQUIVO_MAX))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _memfd(nome, dados):
    fd = os.memfd_create(nome)
    _escrever_tudo(fd, dados)
    os.lseek(fd, 0, os.SEEK_SET)
    return fd


def _escrever_tudo(fd, dados):
    v = memoryview(dados)
    while v:
        v = v[os.write(fd, v):]


def _matar_grupo(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _falha(motivo, erro=None, linha=None):
    return {"ok": False, "motivo": motivo, "erro": erro, "linha": linha}


def rodar(codigo, gasto, operacao):
    """Runs `codigo` (text) with the bytes of the ledger and of the readings. Returns
    {"ok": True, "valor": v} or {"ok": False, "motivo": text, "erro": class or limit, "linha": n}."""
    fds = [_memfd("executor", EXECUTOR.encode()), _memfd("gerado", codigo.encode("utf-8", "replace")),
           _memfd("gasto", gasto), _memfd("operacao", operacao)]
    inicio = time.monotonic()
    try:
        p = subprocess.Popen(comando(fds), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             pass_fds=fds, cwd="/", env={}, start_new_session=True, preexec_fn=_limites)
    except OSError:
        raise SandboxIndisponivel()
    finally:
        for f in fds:
            os.close(f)
    saida, estouro, relogio = bytearray(), False, False
    try:
        fim = inicio + RELOGIO_S
        sel = selectors.DefaultSelector()
        sel.register(p.stdout, selectors.EVENT_READ)
        sel.register(p.stderr, selectors.EVENT_READ)
        abertos = 2
        while abertos:
            resta = fim - time.monotonic()
            if resta <= 0:
                relogio = True
                break
            for chave, _ in sel.select(resta):
                pedaco = os.read(chave.fd, 65536)
                if not pedaco:
                    sel.unregister(chave.fileobj)
                    abertos -= 1
                elif chave.fileobj is p.stdout:
                    saida += pedaco
                    if len(saida) > SAIDA_MAX:
                        estouro = True
                        abertos = 0
                        break
        sel.close()
    finally:
        _matar_grupo(p.pid)  # the whole group, also after a normal end
        p.wait()
        p.stdout.close()
        p.stderr.close()
    duracao = time.monotonic() - inicio
    if relogio:
        return _falha(f"limite: {RELOGIO_S} s de relógio", "limite de relógio")
    if estouro:
        return _falha("limite: 64 KiB de saída", "limite de saída")
    if p.returncode in (128 + signal.SIGKILL, 128 + signal.SIGXCPU, -signal.SIGKILL, -signal.SIGXCPU):
        if duracao >= CPU_S - 0.5:  # the CPU limit ends the code with SIGKILL after 5 s
            return _falha(f"limite: {CPU_S} s de CPU", "limite de CPU")
        return _falha("processo encerrado por sinal", "encerrado por sinal")
    return ler_saida(bytes(saida))


def ler_saida(saida):
    """Checks the output: exactly 1 JSON line `{"valor": ...}`; an executor error line becomes a failed run."""
    try:
        texto = saida.decode("utf-8")
    except UnicodeDecodeError:
        return _falha("saída inválida")
    linhas = texto.split("\n")
    if linhas and linhas[-1] == "":
        linhas.pop()
    if linhas:
        try:
            ultima = json.loads(linhas[-1], parse_constant=_recusa)
        except ValueError:
            ultima = None
        if isinstance(ultima, dict) and set(ultima) == {"erro", "linha"} and isinstance(ultima["erro"], str) \
                and isinstance(ultima["linha"], int) and not isinstance(ultima["linha"], bool):
            nome = ultima["erro"]
            if nome == "MemoryError":
                return _falha(f"limite: {MEMORIA // MIB} MiB de memória", "limite de memória", ultima["linha"])
            return _falha(f"erro: {limpo(nome)[:60]} na linha {ultima['linha']}", nome, ultima["linha"])
    if len(linhas) != 1:
        return _falha("saída inválida")
    try:
        obj = json.loads(linhas[0], parse_constant=_recusa)
    except ValueError:
        return _falha("saída inválida")
    if not isinstance(obj, dict) or set(obj) != {"valor"} or not valor_aceito(obj["valor"]):
        return _falha("saída inválida")
    return {"ok": True, "valor": obj["valor"]}


def _recusa(nome):
    raise ValueError(nome)


def _simples(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        try:
            return math.isfinite(v)
        except OverflowError:  # an integer too large for a float is not a finite number here
            return False
    return isinstance(v, str) and len(v) <= TEXTO_MAX


def valor_aceito(v):
    """A finite number, a text of up to 200 characters, a list of up to 50 of those, or null."""
    if v is None or _simples(v):
        return True
    return isinstance(v, list) and len(v) <= LISTA_MAX and all(_simples(x) for x in v)


def limpo(texto, linhas=False):
    """Text for the screen without control or format characters (a newline stays only with `linhas`)."""
    return "".join(c if (linhas and c == "\n") or unicodedata.category(c) not in ("Cc", "Cf", "Zl", "Zp") else "?" for c in texto)


def pronto():
    """A test program must come up before anything is sent; otherwise SandboxIndisponivel (exit 6)."""
    r = rodar('import json\nprint(json.dumps({"valor": 4}))\n', b"", b"")
    if not (r["ok"] and r["valor"] == 4):
        raise SandboxIndisponivel()
