"""Text of each rerank candidate: `pagina` (whole page), `corte:1200` (first 1 200 characters)
or `trecho:1200` (the 1 200-character window, step 600, with the highest local BM25 for the question). Ranking stays per page."""
import busca

TAMANHO, PASSO = 1200, 600
MODOS = ("pagina", "corte", "trecho")


def janelas(texto):
    """Windows of `TAMANHO` characters every `PASSO`; the last one reaches the end of the page."""
    if len(texto) <= TAMANHO:
        return [texto]
    saida, i = [], 0
    while True:
        saida.append(texto[i:i + TAMANHO])
        if i + TAMANHO >= len(texto):
            return saida
        i += PASSO


class Janelas:
    """Index of the windows per page (tokens stored once, like an index; the question is scored on the fly)."""

    def __init__(self, brutas):
        self.brutas = brutas
        self._tok = {}

    def _janelas(self, chave):
        if chave not in self._tok:
            js = janelas(self.brutas[chave])
            self._tok[chave] = (js, [busca.tokens(j) for j in js])
        return self._tok[chave]

    def preparar(self):
        for k in self.brutas:
            self._janelas(k)

    def texto(self, modo, chave, pergunta):
        t = self.brutas[chave]
        if modo == "pagina" or len(t) <= TAMANHO:
            return t
        if modo == "corte":
            return t[:TAMANHO]
        if modo != "trecho":
            raise ValueError(f"modo de texto desconhecido: {modo}")
        js, toks = self._janelas(chave)
        pts = busca.BM25(toks).pontuar(busca.tokens(pergunta))
        melhor = max(range(len(js)), key=lambda i: (pts[i], -i))  # tie: the first window
        return js[melhor]
