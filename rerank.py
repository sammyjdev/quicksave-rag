"""Local reranker: bge-reranker-base, only from `modelos/MODELOS.md` with a checked sha256."""
from pathlib import Path
import embed
from embed import ModeloError

NOME, REVISAO = "bge-reranker-base", "2cfc18c9415c"
FACTORY = None  # tests swap this for a fake reranker
TOPO = 20


class CrossEncoder:
    def __init__(self, pasta):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(str(pasta), local_files_only=True)
        self.modelo = AutoModelForSequenceClassification.from_pretrained(str(pasta), local_files_only=True).train(False)

    def pontuar(self, pergunta, textos, lote=8):
        saida = []
        with self.torch.inference_mode():
            for i in range(0, len(textos), lote):
                par = self.tok([pergunta] * len(textos[i:i + lote]), textos[i:i + lote], max_length=512,
                               truncation="only_second", padding=True, return_tensors="pt")
                saida += self.modelo(**par).logits.reshape(-1).tolist()
        return saida


def obter(modelos):
    if FACTORY:
        return FACTORY(modelos)
    return CrossEncoder(embed.verificar(modelos, NOME, REVISAO))


def reordenar(rr, pergunta, paginas, texto_de):
    """Rescores only the first `TOPO` pages; the rest keeps the original order."""
    topo = paginas[:TOPO]
    if not topo:
        return paginas
    pts = rr.pontuar(pergunta, [texto_de(p) for p in topo])
    ordem = sorted(range(len(topo)), key=lambda i: (-pts[i], i))
    return [topo[i] for i in ordem] + paginas[TOPO:]
