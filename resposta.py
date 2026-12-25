"""Answer with a [<doc> p.<n>] citation: extractive arm and prompt building for the local arm."""
import re
import busca

MAX_PALAVRAS = 80
JANELA = 60
CONTEXTO = 120
_CIT = re.compile(r"\[([^\]\s]+) p\.(\d+)\]")
_FIM = re.compile(r"(?:\s*\[[^\]\s]+ p\.\d+\])+\s*$")


def citacoes(texto):
    return [(d, int(p)) for d, p in _CIT.findall(texto)]


def limitar(texto):
    texto = texto.strip()
    if len(texto.split()) <= MAX_PALAVRAS:
        return texto
    m = _FIM.search(texto)
    cits = [f"[{d} p.{p}]" for d, p in citacoes(m.group(0))][:5] if m else []
    corpo = (texto[: m.start()] if m else texto).split()
    corpo = corpo[: MAX_PALAVRAS - 2 * len(cits)]
    return " ".join(corpo + cits)


def extrativo(chunks_ordenados, pergunta):
    c = chunks_ordenados[0]
    ws = c["texto"].split()
    q = set(busca.tokens(pergunta))
    melhor, ini = -1, 0
    for i in range(0, max(1, len(ws) - JANELA + 1)):
        n = sum(1 for w in busca.tokens(" ".join(ws[i:i + JANELA])) if w in q)
        if n > melhor:
            melhor, ini = n, i
    return limitar(" ".join(ws[ini:ini + JANELA]) + f" [{c['doc']} p.{c['paginas'][0]}]")


def prompt_local(pergunta, contexto):
    """`contexto`: list of ((doc, `pagina`), `texto`) for the 5 best pages."""
    blocos = ["[%s p.%d] %s" % (d, p, " ".join(t.split()[:CONTEXTO])) for (d, p), t in contexto]
    exemplo = "[%s p.%d]" % contexto[0][0]
    return ("Contexto:\n\n" + "\n\n".join(blocos) + f"\n\nPergunta: {pergunta}\n\n"
            "Responda em no máximo 60 palavras, só com o que está no contexto. "
            f"Termine SEMPRE com a fonte entre colchetes, copiada do contexto, por exemplo {exemplo}.")


def avaliar_citacoes(resp, contexto_paginas, ouro):
    cits = citacoes(resp)
    ctx, g = set(contexto_paginas), set(ouro)
    return {"sem_citacao": 0 if cits else 1,
            "certa": 1 if any(c in g for c in cits) else 0,
            "inventada": 1 if any(c not in ctx for c in cits) else 0}
