"""Round 2: `rr:<reranker>:<K>` arms on top of the best first stage, and the building of the arms for the reranker step and the final run."""
import json, math
from pathlib import Path
import numpy as np
import perguntas, busca, gasto, ram, embed, avaliacao, rodada2, api_r2, escolha_r2, estimar
from perguntas import PerguntasError

KS = ("10", "20")


def precisa_api(braco):
    return not (braco == "base" or braco.startswith("llm:local:"))


def ordenar(topo, scores):
    """Pages by descending score; ties keep the first-stage order."""
    idx = sorted(range(len(topo)), key=lambda i: (-scores[i], i))
    return [topo[i] for i in idx]


def construir(braco, corpus, ev1, ev2, ferramenta, cl):
    """Function question -> pages of the arm (`base`, `llm:*`, `emb:*`)."""
    if braco == "base":
        emb = embed.FACTORY(None) if embed.FACTORY else embed.obter(Path(ferramenta) / "modelos")
        return avaliacao._montar(corpus, ferramenta, "pagina", "hibrido", emb)
    partes = braco.split(":")
    tipo, modelo, motor = partes[0], ":".join(partes[1:-1]), partes[-1]
    modo = "pagina" if tipo == "emb" else "llm"
    if modelo == "local":
        emb = embed.FACTORY(None) if embed.FACTORY else embed.obter(Path(ferramenta) / "modelos")
        return avaliacao._montar(corpus, ferramenta, modo, motor, emb)
    cs = avaliacao._indice(corpus, ferramenta, modo)
    mat = api_r2._matriz(cs, ferramenta, modelo)
    return avaliacao._montar(corpus, ferramenta, modo, motor, api_r2.ApiEmb(cl, modelo), mat=mat)


def com_rerank(consulta1, cl, corpus, modelo, k):
    brutas = perguntas._paginas_brutas(corpus)

    def f(q):
        pags = consulta1(q)
        topo = pags[:k]
        docs = [[api_r2.pagina(d, brutas[(d, p)])] for d, p in topo]
        sc = cl.rerank(modelo, [api_r2.pergunta(q)], docs)
        return ordenar(topo, sc) + pags[k:]
    return f


def estimativa_rerank(corpus, modelo, k, n_perguntas, guarda):
    brutas = list(perguntas._paginas_brutas(corpus).values())
    media = sum(len(t) for t in brutas) / max(1, len(brutas))
    por_par = math.ceil((media + 300 + len(api_r2._ab().INSTR_RERANK)) / 3) + 32
    return gasto.usd(n_perguntas * k * por_par, guarda.precos.preco(modelo)[0])


def estimativa_primeiro(braco, qs, guarda):
    if not precisa_api(braco):
        return 0.0
    modelo = ":".join(braco.split(":")[1:-1])
    texts = [(api_r2._ab().INSTR_EMB if api_r2._prefixo(modelo) else "") + q["pergunta"] for q in qs]
    return gasto.usd(gasto.est_embed(texts), api_r2._preco_entrada(guarda, modelo))


def avaliar_rr(corpus, ev1, ev2, ferramenta, base, braco, split):
    if split == "final":
        raise PerguntasError("avaliar-r2 não pontua o `final`; só `final-r2` (uma vez)")
    if split not in (None, "dev"):
        raise PerguntasError("--split precisa ser dev")
    partes = braco.split(":")
    modelo, k = ":".join(partes[1:-1]), partes[-1]
    if modelo not in estimar.RERANKERS or k not in KS:
        raise api_r2.ApiError(f"o braço é rr:<{'|'.join(estimar.RERANKERS)}>:<{'|'.join(KS)}>", 2)
    cl = api_r2.contexto(corpus, ev1, ev2, ferramenta, f"avaliar-r2 {braco}", "S5")
    api_r2.bloqueado(ev2)
    perguntas.exigir_sha(rodada2._pj1(ev1), Path(base) / "cadeias" / rodada2.CADEIA_R1 / "STATE.md")
    rodada2.exigir_sha_r2(ev2, base)
    dev_f = Path(ev2) / "dev-r2.json"
    todos = json.loads(dev_f.read_text(encoding="utf-8")) if dev_f.exists() else {}
    primeiro = escolha_r2.melhor(todos, sem_prefixo="rr:")
    if primeiro is None:
        raise PerguntasError("nenhum 1.º estágio medido dentro dos limites: rode `avaliar-r2 --braco base` antes")
    ram.checar_inicio()
    paginas = perguntas.carregar_paginas(corpus)
    qs = rodada2.perguntas_dev83(ev1, ev2)
    n = len(qs) + rodada2.AQUECIMENTO
    est = estimativa_rerank(corpus, modelo, int(k), n, cl.guarda) + estimativa_primeiro(primeiro, qs + qs[:rodada2.AQUECIMENTO], cl.guarda)
    print(f"1.º estágio: {primeiro}\nestimativa: {n} chamadas de rerank de {k} páginas, US$ {est:.5f}")
    cl.guarda.conferir_total(est)
    c1 = construir(primeiro, corpus, ev1, ev2, ferramenta, cl)
    consulta = com_rerank(c1, cl, corpus, modelo, int(k))
    linhas = rodada2.medir(consulta, qs, paginas)
    e, r = rodada2.arm_gasto(cl.guarda.livro, f"avaliar-r2 {braco}")
    rodada2._guardar(ev2, braco, {"perguntas": linhas, "ram": ram.checar_pico(), "usd_est": e, "usd_real": r, "primeiro": primeiro})
    return _relatorio(ev2)


def _relatorio(ev2):
    todos = json.loads((Path(ev2) / "dev-r2.json").read_text(encoding="utf-8"))
    primeiros = sorted({d["primeiro"] for k, d in todos.items() if k.startswith("rr:")})
    extra = [f"1.º estágio: {', '.join('`' + p + '`' for p in primeiros)}, o de maior pontuação 0,67 × `en` + 0,33 × `pt` entre `base` e os braços S3/S4 dentro dos limites; a linha do 1.º estágio sem rerank está na tabela.",
             "O p95 dos braços `rr:` conta o 1.º estágio e a chamada de rerank. Rerank recebe a página inteira. Instrução fixa em inglês."]
    out = Path(ev2) / "s5-r2-rerank.md"
    out.write_text(rodada2.relatorio_arms("S5 (rodada 2): reranker da API sobre o melhor 1.º estágio", "rr:", ev2, extra, tambem=primeiros), encoding="utf-8")
    return out
