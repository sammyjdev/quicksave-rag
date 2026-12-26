"""Data agent: a question in Portuguese, code written by a model, run in the sandbox, a checked value on the screen.

The answer is only the `valor` printed by the run; text from the model outside the code block is dropped."""
import csv, io, json, re
from pathlib import Path
import modelos_agente, sandbox_codigo

PASTA = Path(__file__).resolve().parent
GASTO_PADRAO = PASTA / "exemplos" / "gasto-ficticio.jsonl"
OPERACAO_PADRAO = PASTA / "exemplos" / "operacao-ficticia.csv"
ARQUIVO_MAX = 4 * 1024 * 1024
PERGUNTA_MAX_CHARS = 300
PERGUNTA_MAX_BYTES = 600
TENTATIVAS = 3
MARCA = "ficticio"
USO = 'uso: lab.py perguntar "<pergunta>" [--modelo falso] [--gasto <arquivo>] [--operacao <arquivo>]'
OPCOES = ("--modelo", "--gasto", "--operacao")
BLOCO = re.compile(r"```[ \t]*(?:python|py|python3)?[ \t]*\n(.*?)```", re.S)


class UsoError(Exception):
    codigo = 2


def opcoes(argv):
    """(question, {option: value}); anything else is a usage error. Checked before any file or process."""
    pergunta, vals, i = None, {}, 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            if a not in OPCOES or i + 1 >= len(argv) or a in vals:
                raise UsoError(f"opção desconhecida ou sem valor: {sandbox_codigo.limpo(a)[:40]}")
            vals[a] = argv[i + 1]
            i += 2
            continue
        if pergunta is not None:
            raise UsoError("uma pergunta só, entre aspas")
        pergunta = a
        i += 1
    if pergunta is None or not pergunta.strip():
        raise UsoError("falta a pergunta")
    if len(pergunta) > PERGUNTA_MAX_CHARS or len(pergunta.encode("utf-8")) > PERGUNTA_MAX_BYTES:
        raise UsoError(f"pergunta longa demais: até {PERGUNTA_MAX_CHARS} caracteres e {PERGUNTA_MAX_BYTES} bytes")
    return pergunta, vals


def ler_dados(caminho, nome):
    """The bytes of one data file, up to 4 MiB; missing, unreadable or larger: UsoError (exit 2)."""
    p = Path(caminho)
    try:
        with open(p, "rb") as f:
            dados = f.read(ARQUIVO_MAX + 1)
    except OSError:
        raise UsoError(f"{nome}: arquivo ausente ou ilegível: {sandbox_codigo.limpo(str(p))[:200]}")
    if len(dados) > ARQUIVO_MAX:
        raise UsoError(f"{nome}: arquivo passa de 4 MiB")
    return dados


def ficticio(gasto, operacao):
    """True when every ledger line and every reading row carries the fictitious mark."""
    try:
        linhas = [json.loads(l) for l in gasto.decode("utf-8").splitlines() if l.strip()]
        leituras = list(csv.DictReader(io.StringIO(operacao.decode("utf-8"))))
    except (ValueError, csv.Error):
        return False
    return bool(linhas) and bool(leituras) and all(isinstance(l, dict) and l.get("nota") == MARCA for l in linhas) \
        and all(r.get("nota") == MARCA for r in leituras)


def extrair_codigo(texto):
    """The single code block of the answer, or None when there are 0 or more than 1."""
    blocos = BLOCO.findall(texto or "")
    return blocos[0] if len(blocos) == 1 else None


def responder(pergunta, modelo, gasto, operacao, rodar=None):
    """Up to 3 attempts. {"ok", "valor", "codigo", "tentativas": [reason of each failed attempt]}."""
    rodar = rodar or sandbox_codigo.rodar
    motivos, codigo = [], None
    for n in range(1, TENTATIVAS + 1):
        correcao = {"codigo": codigo, "erro": motivos[-1]} if motivos else None
        codigo = extrair_codigo(modelo.pedir(pergunta, tentativa=n, correcao=correcao))
        if codigo is None:
            motivos.append("sem bloco de código")
            continue
        r = rodar(codigo, gasto, operacao)
        if r["ok"]:
            return {"ok": True, "valor": r["valor"], "codigo": codigo, "tentativas": motivos}
        motivos.append(r["motivo"])
    return {"ok": False, "valor": None, "codigo": codigo, "tentativas": motivos}


def mostrar(valor):
    if valor is None:
        return "não está nos dados"
    if isinstance(valor, list):
        return ", ".join(mostrar(v) for v in valor) if valor else "(lista vazia)"
    if isinstance(valor, float):
        return repr(valor)
    return str(valor)


def tela(pergunta, modelo, r, ficticio):
    """The screen text: value, model, attempts, cost and code, without control characters."""
    L = sandbox_codigo.limpo
    s = ["DADOS FICTÍCIOS"] if ficticio else []
    s.append(f"pergunta: {L(pergunta)}")
    if r["ok"]:
        s.append(f"resposta: {L(mostrar(r['valor']))}")
    else:
        s.append(f"sem resposta válida em {TENTATIVAS} tentativas")
    for i, m in enumerate(r["tentativas"], 1):
        s.append(f"tentativa {i} falhou: {L(m)}")
    if not modelo.real:
        s.append(f"modelo falso: {modelo.chamadas} chamadas, US$ 0")
    s.append(f"tentativas: {len(r['tentativas']) + (1 if r['ok'] else 0)} de {TENTATIVAS}")
    if r["ok"] and r.get("codigo") is not None:
        s.append("código que calculou a resposta (rodou no sandbox: sem rede, sem chave, sem arquivo do usuário):")
        s.append(L(r["codigo"].rstrip("\n"), linhas=True))
    return "\n".join(s) + "\n"


def main(argv, out, err):
    try:
        pergunta, vals = opcoes(argv)
        modelo = modelos_agente.modelo(vals.get("--modelo", "falso"))
        if not modelo.real and not modelo.conhece(pergunta):
            raise UsoError("o modelo falso só conhece estas perguntas: " + " | ".join(modelo.conhecidas()))
        gasto = ler_dados(vals.get("--gasto", GASTO_PADRAO), "--gasto")
        operacao = ler_dados(vals.get("--operacao", OPERACAO_PADRAO), "--operacao")
        sandbox_codigo.pronto()  # before anything is sent
        r = responder(pergunta, modelo, gasto, operacao)
    except (UsoError, modelos_agente.ModeloError) as e:
        print(f"erro: {e}", file=err)
        print(USO, file=err)
        return 2
    except sandbox_codigo.SandboxIndisponivel as e:
        print(f"erro: {e}", file=err)
        return 6
    except KeyboardInterrupt:  # the sandbox group was already killed by rodar's finally
        print("interrompido: nada mais foi executado", file=err)
        return 130
    out.write(tela(pergunta, modelo, r, ficticio(gasto, operacao)))
    return 0 if r["ok"] else 7
