"""PDF reading in a child process with limits, so that a PDF that hangs or swells stops at the limit, alone.

The child runs `python -I` with only `LANG` in its environment, its input on /dev/null, its own process group and
limits on virtual memory, CPU time, wall clock, file writes and output size. What it does not contain: the network,
the files its user can read, and the operating system kernel it shares; see docs/isolation.md."""
import json, os, resource, selectors, signal, subprocess, sys, textwrap, time
from pathlib import Path

MIB = 1024 * 1024
MEMORIA_MIB = 1024
CPU_S = 120
RELOGIO_S = 180
ARQUIVO_BYTES = 0
SAIDA_MAX_BYTES = 64 * MIB
MOTIVOS = ("memória", "tempo de CPU", "tempo de relógio", "saída grande", "saída inválida", "pdf ilegível")

SAI_MEMORIA, SAI_ILEGIVEL = 4, 3

LER_PDF = """import pypdf
r = pypdf.PdfReader(sys.argv[1])
paginas = [(p.extract_text() or "") for p in r.pages]
sys.stdout.write(json.dumps({"versao": pypdf.__version__, "paginas": paginas}))
"""


class LeitorError(Exception):
    def __init__(self, motivo, grupo=None):
        super().__init__(motivo)
        self.motivo, self.grupo = motivo, grupo


def _codigo(programa):
    """The child's program: the body, with a memory error and any other error turned into an exit code."""
    return ("import json, os, sys\ntry:\n" + textwrap.indent(programa, "    ") +
            f"\nexcept MemoryError:\n    os._exit({SAI_MEMORIA})\nexcept Exception:\n    os._exit({SAI_ILEGIVEL})\n")


def _limites():
    memoria = MEMORIA_MIB * MIB
    resource.setrlimit(resource.RLIMIT_AS, (memoria, memoria))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_S, CPU_S + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (ARQUIVO_BYTES, ARQUIVO_BYTES))


def _matar(grupo):
    try:
        os.killpg(grupo, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _validar(bruto):
    try:
        d = json.loads(bruto.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("versao"), str) or not isinstance(d.get("paginas"), list):
        return None
    if not all(isinstance(t, str) for t in d["paginas"]):
        return None
    return d["paginas"], d["versao"]


def rodar(programa, argumento):
    """Runs `programa` in a limited child with `argumento` as `sys.argv[1]`; returns (pages, version) from its
    JSON output, or raises LeitorError with one of MOTIVOS. The child's whole group is killed before returning."""
    p = subprocess.Popen([sys.executable, "-I", "-c", _codigo(programa), argumento], cwd="/",
                         env={"LANG": os.environ.get("LANG", "C.UTF-8")}, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, preexec_fn=_limites,
                         start_new_session=True)
    grupo, partes, total, motivo = p.pid, [], 0, None
    try:
        fim = time.monotonic() + RELOGIO_S
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout, selectors.EVENT_READ)
            while True:
                resta = fim - time.monotonic()
                if resta <= 0:
                    motivo = "tempo de relógio"
                    break
                if not sel.select(timeout=min(resta, 0.05)):
                    if _saiu(p.pid) and not sel.select(timeout=0):
                        break
                    continue
                bloco = os.read(p.stdout.fileno(), 1 << 16)
                if not bloco:
                    break
                total += len(bloco)
                if total > SAIDA_MAX_BYTES:
                    motivo = "saída grande"
                    break
                partes.append(bloco)
        while motivo is None and not _saiu(p.pid):
            if time.monotonic() >= fim:
                motivo = "tempo de relógio"
                break
            time.sleep(0.01)
    finally:
        _matar(grupo)
        p.stdout.close()
        p.wait()
    if motivo is None:
        rc = p.returncode
        if rc == SAI_MEMORIA:
            motivo = "memória"
        elif rc == SAI_ILEGIVEL:
            motivo = "pdf ilegível"
        elif rc == -signal.SIGXCPU:
            motivo = "tempo de CPU"
        elif rc != 0:
            motivo = "saída inválida"
    if motivo is None:
        lido = _validar(b"".join(partes))
        if lido is not None:
            return lido
        motivo = "saída inválida"
    raise LeitorError(motivo, grupo)


def _saiu(pid):
    """True when the child has ended. It is not reaped here (WNOWAIT): it stays a zombie until the group is killed,
    so its process and group ids cannot be reused before `_matar`."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None


def ler(path):
    """The pages of a PDF read by pypdf in a limited child: (pages, "pypdf", version), as `ingest._extrair` returned.
    The path is made absolute first, because the child runs in `/`."""
    paginas, versao = rodar(LER_PDF, str(Path(path).resolve()))
    return paginas, "pypdf", versao
