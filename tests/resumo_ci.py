"""Reads the log of the test run and writes its summary: "N tests, 0 skipped" and exit 0, or the skipped tests with one
line per reason, or "no test result found", and exit 1. It covers every skip, also the ones EXIGE_SANDBOX does not reach."""
import os, re, sys
from collections import Counter
from pathlib import Path

RODOU = re.compile(r"(?m)^Ran (\d+) tests? in ")
FIM = re.compile(r"(?m)^(?:OK|FAILED) \((.*)\)\s*$")
MOTIVO = re.compile(r"(?m) \.\.\. skipped '(.*)'\s*$")


def resumo(texto):
    """(exit code, lines of the summary) for the text of a log, or for None when the log does not exist."""
    rodou = RODOU.findall(texto or "")
    if not rodou:
        return 1, ["no test result found"]
    total = int(rodou[-1])
    fim = FIM.findall(texto)
    m = re.search(r"skipped=(\d+)", fim[-1]) if fim else None
    motivos = Counter(MOTIVO.findall(texto))
    pulados = max(int(m.group(1)) if m else 0, sum(motivos.values()))
    linhas = [f"{total} tests, {pulados} skipped"]
    if not pulados:
        return 0, linhas
    linhas += [f"- {n} x {motivo}" for motivo, n in motivos.most_common()]
    if pulados > sum(motivos.values()):
        linhas.append(f"- {pulados - sum(motivos.values())} x reason not in the log")
    return 1, linhas


def main(argv):
    log = Path(argv[0]) if argv else Path("test.log")
    rc, linhas = resumo(log.read_text(encoding="utf-8", errors="replace") if log.is_file() else None)
    texto = "\n".join(linhas) + "\n"
    print(texto, end="")
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(texto)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
