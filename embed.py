"""Local embedding: only models listed in `modelos/MODELOS.md`, with the sha256 of the weights checked."""
import hashlib, re
from pathlib import Path

NOME, REVISAO = "multilingual-e5-small", "614241f622f5"
FACTORY = None  # tests swap in a fake embedder


class ModeloError(Exception):
    pass


def _sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def verificar(modelos, nome, rev):
    modelos = Path(modelos)
    md = modelos / "MODELOS.md"
    if not md.exists():
        raise ModeloError("modelos/MODELOS.md não existe")
    for l in md.read_text(encoding="utf-8").splitlines():
        c = [x.strip() for x in l.strip().strip("|").split("|")]
        if len(c) >= 6 and c[0] == nome and c[1] == rev:
            pasta = modelos / f"{nome}@{rev}"
            pesos = pasta / "model.safetensors"
            if not pesos.exists():
                raise ModeloError(f"faltam os pesos de {nome}@{rev}")
            if _sha256(pesos) != c[5]:
                raise ModeloError(f"sha256 dos pesos de {nome}@{rev} difere de MODELOS.md")
            return pasta
    raise ModeloError(f"{nome}@{rev} não está listado em MODELOS.md")


class E5:
    """multilingual-e5-small on CPU: 'query: ' / 'passage: ', mean of the tokens, normalized."""

    def __init__(self, pasta):
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(str(pasta), local_files_only=True)
        self.modelo = AutoModel.from_pretrained(str(pasta), local_files_only=True).train(False)
        self.pasta = pasta

    def _codificar(self, textos):
        t = self.torch
        with t.inference_mode():
            lote = self.tok(textos, max_length=512, truncation=True, padding=True, return_tensors="pt")
            h = self.modelo(**lote).last_hidden_state
            m = lote["attention_mask"].unsqueeze(-1).to(h.dtype)
            v = (h * m).sum(1) / m.sum(1)
            return t.nn.functional.normalize(v, dim=1).numpy()

    def passagens(self, textos, lote=16):
        import numpy as np
        textos = ["passage: " + x for x in textos]
        ordem = sorted(range(len(textos)), key=lambda i: len(textos[i]))  # batches of similar size
        saida = [None] * len(textos)
        for i in range(0, len(ordem), lote):
            idx = ordem[i:i + lote]
            for j, v in zip(idx, self._codificar([textos[k] for k in idx])):
                saida[j] = v
        return np.stack(saida)

    def consulta(self, texto):
        return self._codificar(["query: " + texto])[0]


def obter(modelos):
    if FACTORY:
        return FACTORY(modelos)
    return E5(verificar(modelos, NOME, REVISAO))
