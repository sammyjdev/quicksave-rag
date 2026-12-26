"""Models the data agent can ask for code: the fake model, which answers only recorded questions and costs nothing."""
import json
from pathlib import Path

PASTA = Path(__file__).resolve().parent
RESPOSTAS_FALSAS = PASTA / "exemplos" / "respostas-falsas.json"


class ModeloError(Exception):
    codigo = 2


class ModeloFalso:
    """Answers from a fixed table, question by question. No network, no key, no cost: `chamadas` stays 0."""

    apelido = "falso"
    real = False

    def __init__(self, respostas=None):
        if respostas is None:
            respostas = json.loads(RESPOSTAS_FALSAS.read_text(encoding="utf-8"))["respostas"]
        self.respostas = dict(respostas)
        self.chamadas = 0  # paid calls
        self.usd = 0.0
        self.pedidos = 0  # answers taken from the table

    def conhece(self, pergunta):
        return pergunta in self.respostas

    def conhecidas(self):
        return list(self.respostas)

    def pedir(self, pergunta, tentativa=1, correcao=None):
        """The recorded text for this question and attempt (a list holds one text per attempt; the last one repeats)."""
        if not self.conhece(pergunta):
            raise ModeloError("modelo falso: pergunta não gravada")
        self.pedidos += 1
        r = self.respostas[pergunta]
        return r[min(tentativa, len(r)) - 1] if isinstance(r, list) else r


def modelo(apelido):
    """The model with this nickname; unknown nickname: ModeloError (exit 2)."""
    if apelido == "falso":
        return ModeloFalso()
    raise ModeloError(f"--modelo: apelido desconhecido: {apelido}; conhecidos: falso")
