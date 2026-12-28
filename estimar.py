"""`lab.py estimar --slice S3|S4|S5|S6`: counts before spending, without calling the API."""
import math
import gasto
from relatorio import com_veredito

EMBEDDERS = ("Qwen/Qwen3-Embedding-0.6B", "Qwen/Qwen3-Embedding-4B", "Qwen/Qwen3-Embedding-8B", "BAAI/bge-m3")
RERANKERS = ("Qwen/Qwen3-Reranker-0.6B", "Qwen/Qwen3-Reranker-4B", "Qwen/Qwen3-Reranker-8B")
PERGUNTAS_DEV, PERGUNTAS_FINAL, TOKENS_PERGUNTA = 85, 102, 70   # 83 + 2 warm-up; 100 + 2
TRECHOS_LLM, PROMPT_FIXO_TOKENS = 3000, 300


def estatisticas(paginas):
    """`paginas`: list of texts."""
    chars = sum(len(t) for t in paginas)
    return {"paginas": len(paginas), "chars": chars, "linhas": sum(1 for t in paginas for l in t.split("\n") if l.strip()),
            "tokens_paginas": gasto.est_embed(paginas), "media_pagina_tokens": math.ceil(chars / len(paginas) / 3) + 97,
            "tokens_pergunta": TOKENS_PERGUNTA, "perguntas_dev": PERGUNTAS_DEV, "perguntas_final": PERGUNTAS_FINAL}


def _linha(braco, textos, tokens, preco, usd_, saida=0, preco_saida=None):
    return {"braco": braco, "textos": textos, "tokens": tokens + saida, "preco": preco, "usd": usd_}


def _caro(precos, nomes):
    return max(precos.preco(m)[0] for m in nomes if m in precos.modelos)


def s3(st, precos):
    linhas = []
    for m in EMBEDDERS:
        p = precos.preco(m)[0]
        linhas.append(_linha(f"indexar-api {m}", st["paginas"], st["tokens_paginas"], p, gasto.usd(st["tokens_paginas"], p)))
        tq = 2 * st["perguntas_dev"] * st["tokens_pergunta"]
        linhas.append(_linha(f"perguntas emb:{m}:vetor|hibrido", 2 * st["perguntas_dev"], tq, p, gasto.usd(tq, p)))
    p = _caro(precos, EMBEDDERS)
    tf = 28 * 60 + 20 * st["tokens_pergunta"]
    linhas.append(_linha("fumaca-api", 8 + 20, tf, p, gasto.usd(tf, p)))
    return linhas, sum(l["usd"] for l in linhas)


def s4(st, precos):
    import api_braco
    CHUNKER = api_braco.modelo_llm()
    p_in, p_out = precos.preco(CHUNKER)
    tin = math.ceil((st["chars"] + 5 * st["linhas"]) / 3) + st["paginas"] * PROMPT_FIXO_TOKENS
    tout = st["paginas"] * 200
    linhas = [_linha(f"chunk-llm {CHUNKER}", st["paginas"], tin, p_in, gasto.usd(tin, p_in, tout, p_out), saida=tout, preco_saida=p_out)]
    p = _caro(precos, EMBEDDERS)
    te = st["chars"] // 3 + 16 * TRECHOS_LLM
    linhas.append(_linha("trechos llm no embedder mais caro", TRECHOS_LLM, te, p, gasto.usd(te, p)))
    tq = 2 * st["perguntas_dev"] * st["tokens_pergunta"]
    linhas.append(_linha("perguntas dos 2 braços llm", 2 * st["perguntas_dev"], tq, p, gasto.usd(tq, p)))
    return linhas, sum(l["usd"] for l in linhas)


def s5(st, precos):
    linhas = []
    for m in RERANKERS:
        p = precos.preco(m)[0]
        for k in (20, 10):
            tok = st["perguntas_dev"] * k * st["media_pagina_tokens"]
            linhas.append(_linha(f"rr:{m}:{k}", st["perguntas_dev"] * k, tok, p, gasto.usd(tok, p)))
    p = _caro(precos, EMBEDDERS)
    tq = 6 * st["perguntas_dev"] * st["tokens_pergunta"]
    linhas.append(_linha("1.º estágio dos 6 braços", 6 * st["perguntas_dev"], tq, p, gasto.usd(tq, p)))
    return linhas, sum(l["usd"] for l in linhas)


def s6(st, precos):
    m = "Qwen/Qwen3-Reranker-8B"
    p = precos.preco(m)[0]
    tok = st["perguntas_final"] * 20 * st["media_pagina_tokens"]
    pe = _caro(precos, EMBEDDERS)
    tq = st["perguntas_final"] * st["tokens_pergunta"]
    linhas = [_linha(f"rr:{m}:20 (pior braço)", st["perguntas_final"] * 20, tok, p, gasto.usd(tok, p)),
              _linha("perguntas do final", st["perguntas_final"], tq, pe, gasto.usd(tq, pe))]
    return linhas, sum(l["usd"] for l in linhas)


FATIAS = {"S3": s3, "S4": s4, "S5": s5, "S6": s6}


def relatorio(slice, linhas, total):
    corpo = [f"# Estimativa de gasto {slice} (sem chamar a API)", "",
             "| braço | textos | tokens | US$ por 1M | US$ |", "|---|---|---|---|---|"]
    corpo += [f"| {l['braco']} | {l['textos']} | {l['tokens']} | {l['preco']} | {l['usd']:.5f} |" for l in linhas]
    corpo += ["", f"Total {slice}: US$ {total:.4f}"]
    return com_veredito("\n".join(corpo))
