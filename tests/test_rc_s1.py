"""Reasoning, first slice: the effort as a parameter, the reasoning count, the cut answer and the billed output, with a fake sender (no paid call, no network)."""
import hashlib, json, math, unittest
import agente_dados, gasto, modelos_agente
from tests.test_sb_s3 import GASTO, OPERACAO, TOTAL, Base, Envio, bloco, ok_anthropic

M = modelos_agente
# sha256 of the request bodies at 8a9f2a7, for the question and for a correction (criterion 6)
BASE_8A9F2A7 = {
    "deepseek": ("376ebec4eb1f055886516a25d961b3a309777e66696b86a6be032d84d5ca7263", "928aa601308e28940d9720b459a7bb2d273bc4c20cd6b46b81c040382096a1b1"),
    "luna": ("9d1fa2683b24afec023fef22bbce16fae73e0f4471fb8a669d5f2bfd11c8c1b4", "f1711dfc83682839c18e739a17aa94810186a4de5931e6519facaa166227f129"),
    "haiku": ("d7b3bc3368b833f00cf57e54d68603cb2eac4d7004671bf299d0cbecab5fa3b4", "727ceb4b053e14a1a391e6e8b68eda3554d8a7c02792493c93bc5a22adb67392"),
    "gpt-oss": ("50828c3e89dfcb6a0c66f3e4bd59d421a878bf903d59a77c092a8d1856535985", "bea558ec9b528bc94275f14f3a2c1bffdac538cca5abc57f3aa60e34f619e212"),
    "gemini": ("3c7203ea43592ad55982022472a35ea0e9aebc7ec0bdd81c7a72bb9f9c380f43", "28ba6777e2c91832fcef9b5ba51bca6f46819d8231ccd2710110305d01588833"),
}
PIOR_4000 = {"deepseek": 0.001666, "luna": 0.002625, "haiku": 0.002625, "gpt-oss": 0.004490, "gemini": 0.007250}  # plan table
MARCA = "MARCA-DO-RACIOCINIO-7Q"  # text that only the reasoning carries


def esforco_de(ap, d):
    return d.get("output_config", {}).get("effort") if ap == "haiku" else \
        d.get("reasoning", {}).get("effort") if ap == "luna" else d.get("reasoning_effort")


def openai_com(texto="x", prompt=100, saida=20, total=None, raciocinio=None, parada="stop", **extra):
    uso = {"prompt_tokens": prompt, "completion_tokens": saida}
    if total is not None:
        uso["total_tokens"] = total
    if raciocinio is not None:
        uso["completion_tokens_details"] = {"reasoning_tokens": raciocinio}
    msg = {"role": "assistant", "content": texto, **extra}
    return 200, {"choices": [{"message": msg, "finish_reason": parada}], "usage": uso}


def anthropic_com(texto="x", saida=300, pensou=None, parada="end_turn", bloco_pensado=None):
    st, r = ok_anthropic(texto, saida=saida)
    if pensou is not None:
        r["usage"]["output_tokens_details"] = {"thinking_tokens": pensou}
    if bloco_pensado is not None:
        r["content"].insert(0, {"type": "thinking", "thinking": bloco_pensado, "signature": "x"})
    r["stop_reason"] = parada
    return st, r


class Relogio:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t

    def andar(self, s):
        self.t += s


class TestEsforco(Base):
    def caso_RC01_esforco_e_limite_no_lugar_de_hoje(self):
        """T-RC-01: `medium` goes where `low` goes today, for each provider, with no extra option for the haiku; the limit sets `max_tokens` and the reservation; with no effort nor limit the body is byte for byte the one of 8a9f2a7"""
        correcao = M.texto_variavel("x", 2, {"codigo": "a=1", "erro": "KeyError", "linha": 1})
        for ap, (sha_q, sha_c) in BASE_8A9F2A7.items():
            with self.subTest(ap):
                for v, sha in ((M.texto_variavel(TOTAL), sha_q), (correcao, sha_c)):
                    self.assertEqual(hashlib.sha256(M.pedido(ap, v)[2]).hexdigest(), sha)
                    self.assertEqual(M.pedido(ap, v, esforco="low", limite=2000), M.pedido(ap, v))
                url, cab, corpo = M.pedido(ap, M.texto_variavel(TOTAL), esforco="medium", limite=4000)
                d = json.loads(corpo)
                self.assertEqual(esforco_de(ap, d), "medium")
                self.assertEqual(d["max_tokens"], 4000)
                self.assertNotIn('"low"', json.dumps({k: v for k, v in d.items() if k not in ("system", "messages")}))
                self.assertNotIn("thinking", corpo.decode())
                self.assertNotIn("budget", corpo.decode())
                self.assertAlmostEqual(M.pior_envio(self.guarda(), ap, 4000), PIOR_4000[ap], places=9)
        self.assertAlmostEqual(sum(M.pior_envio(self.guarda(), ap, 4000) for ap in M.APELIDOS), 0.018656, places=9)
        self.assertAlmostEqual(M.pior_envio(self.guarda(), "haiku"), M.pior_envio(self.guarda(), "haiku", 2000), places=12)
        # a real model with effort and limit: the body and the reservation follow them
        envio = Envio(anthropic_com(bloco("x")))
        g = self.guarda()
        m = M.ModeloReal("haiku", g, M.Orcamento(g.livro, M.TETO_USD, pendente=M.pior_envio(g, "haiku", 4000)),
                         lambda: self.chave, envio, esperar=self.esperas.append, esforco="medium", limite=4000)
        m.pedir(TOTAL)
        d = self.corpos(envio)[0]
        self.assertEqual((d["output_config"]["effort"], d["max_tokens"]), ("medium", 4000))
        res = [l for l in gasto.Livro(self.livro).linhas() if l["estado"] == "reservada"][0]
        n = len((M.PREFIXO + M.texto_variavel(TOTAL)).encode("utf-8"))
        self.assertEqual(res["tokens_est"], math.ceil(n / 2) + 4000)


class TestRaciocinio(Base):


    def caso_RC05_saida_cobrada_e_o_maior_valor(self):
        """T-RC-05: with `total_tokens` the ledger closes with the higher of the reported output and the total minus the input (200, not 20); without it, with the reported output as today"""
        self.assertEqual(M.ler_uso("gemini", openai_com(prompt=100, saida=20, total=300)[1])["saida"], 200)
        self.assertEqual(M.ler_uso("gemini", openai_com(prompt=100, saida=20, total=110)[1])["saida"], 20)
        self.assertEqual(M.ler_uso("gemini", openai_com(prompt=100, saida=20)[1])["saida"], 20)
        self.assertEqual(M.ler_uso("luna", openai_com(prompt=100, saida=20, total=-1)[1])["saida"], 20)
        self.assertEqual(M.ler_uso("luna", {"usage": {"prompt_tokens": 100, "total_tokens": 300}})["saida"], None)
        for total, saida in ((300, 200), (None, 20)):
            with self.subTest(total=total):
                self.livro.unlink(missing_ok=True)
                envio = Envio(openai_com(bloco("x"), prompt=100, saida=20, total=total))
                m = self.real("gemini", envio)
                m.pedir(TOTAL)
                ult = gasto.Livro(self.livro).linhas()[-1]
                self.assertEqual((ult["estado"], ult["tokens_api"]), ("fechada", 100 + saida))
                self.assertAlmostEqual(ult["usd_real"], (100 * 0.25 + saida * 1.50) / 1e6, places=12)
                self.assertAlmostEqual(m.usd, ult["usd_real"], places=12)
                self.assertEqual(m.usos[-1]["saida"], saida)
                self.assertEqual(set(m.usos[-1]), {"entrada", "cache_lido", "cache_gravado", "saida"})  # the new fields do not go to the ledger close


class TestResposta(Base):
    def caso_RC06_parada_bytes_e_tempo_do_envio_respondido(self):
        """T-RC-06: an answer keeps the stop reason, the bytes of the visible text and the time of the answered send only: 60 s of wait, 2 s of provider and 1 s of sandbox give 2 s; the reasoning text is written, shown or run 0 times"""
        rel = Relogio()
        texto = bloco('print("ação")')

        def lento(segundos, resposta):
            def r(n):
                rel.andar(segundos)
                return resposta
            return r
        envio = Envio(lento(5, (429, {})), lento(2, openai_com(texto, saida=80, raciocinio=30, parada="stop",
                                                                 reasoning=MARCA + "\n```python\nprint(9)\n```", reasoning_content=MARCA)))
        g = self.guarda()
        m = M.ModeloReal("gpt-oss", g, M.Orcamento(g.livro, M.TETO_USD, pendente=3 * M.pior_envio(g, "gpt-oss")),
                         lambda: self.chave, envio, esperar=rel.andar, relogio=rel)
        rodados = []

        def rodar(codigo, gs, op):
            rodados.append(codigo)
            rel.andar(1)
            return {"ok": True, "valor": 1}
        r = agente_dados.responder(TOTAL, m, GASTO, OPERACAO, rodar=rodar)
        self.assertTrue(r["ok"])
        self.assertEqual(len(envio.chamadas), 2)
        self.assertEqual(rel.t, 100 + 5 + 60 + 2 + 1)
        med = m.medidas[-1]
        self.assertEqual(med["segundos_envio"], 2.0)
        self.assertEqual(med["parada"], "stop")
        self.assertEqual(med["bytes_visiveis"], len(texto.encode("utf-8")))
        self.assertEqual((med["raciocinio"], med["origem_raciocinio"]), (30, "informado"))
        self.assertEqual(rodados, ['print("ação")\n'])
        # the Anthropic shape: a thinking block is not text, is not run and is not written
        envio = Envio(anthropic_com(bloco("y = 1"), saida=300, pensou=120, parada="end_turn",
                                    bloco_pensado=MARCA + "\n```python\nprint(9)\n```"))
        h = self.real("haiku", envio)
        rodados.clear()
        r = agente_dados.responder(TOTAL, h, GASTO, OPERACAO, rodar=rodar)
        self.assertEqual(rodados, ["y = 1\n"])
        self.assertEqual(h.medidas[-1]["parada"], "end_turn")
        self.assertEqual(h.medidas[-1]["bytes_visiveis"], len(bloco("y = 1").encode("utf-8")))
        self.assertNotIn(MARCA, json.dumps(h.medidas) + json.dumps(m.medidas) + json.dumps(r, ensure_ascii=False))
        self.assertNotIn(MARCA, self.livro.read_text(encoding="utf-8"))
        self.assertNotIn(MARCA, agente_dados.tela(TOTAL, h, r, False))
        self.assertNotIn(MARCA, M.ler_texto("haiku", envio.respostas[0][1]))

    def caso_RC07_cortada_pelo_limite_e_vazia(self):
        """T-RC-07: in the effort comparison a stop reason `length` or `max_tokens` is `cortada pelo limite`, with 0 codes run and 0 new attempts even with a code block; a complete answer with 0 visible bytes is wrong and counted as empty"""
        nao = lambda *a: self.fail("rodou o código de uma resposta cortada")
        for ap, resp in (("luna", openai_com(bloco("x = 1"), saida=4000, parada="length")),
                         ("deepseek", openai_com(bloco("x = 1"), saida=4000, parada="length")),
                         ("haiku", anthropic_com(bloco("x = 1"), saida=4000, parada="max_tokens"))):
            with self.subTest(ap):
                envio = Envio(resp)
                r = agente_dados.responder(TOTAL, self.real(ap, envio), GASTO, OPERACAO, rodar=nao, tentativas=1, cortar=True)
                self.assertEqual((r["ok"], r["cortada"], r["vazia"], r["valor"]), (False, True, False, None))
                self.assertEqual(r["tentativas"], ["cortada pelo limite"])
                self.assertEqual(len(envio.chamadas), 1)
        # control: outside the comparison the same answer runs, as today
        rodou = []
        envio = Envio(openai_com(bloco("x = 1"), saida=4000, parada="length"))
        r = agente_dados.responder(TOTAL, self.real("luna", envio), GASTO, OPERACAO, rodar=lambda c, g, o: rodou.append(c) or {"ok": True, "valor": 1})
        self.assertEqual((r["ok"], r["cortada"], len(rodou)), (True, False, 1))
        # an empty complete answer: wrong, empty, 1 attempt only
        for ap, resp in (("luna", openai_com("", saida=3, parada="stop")), ("gemini", openai_com(None, saida=3, parada="stop")),
                         ("haiku", anthropic_com("", saida=3, parada="end_turn"))):
            with self.subTest(vazia=ap):
                envio = Envio(resp)
                m = self.real(ap, envio)
                r = agente_dados.responder(TOTAL, m, GASTO, OPERACAO, rodar=nao, tentativas=1, cortar=True)
                self.assertEqual((r["ok"], r["cortada"], r["vazia"]), (False, False, True))
                self.assertEqual(r["tentativas"], ["sem bloco de código"])
                self.assertEqual((len(envio.chamadas), m.medidas[-1]["bytes_visiveis"]), (1, 0))
        # a visible text without a code block is not empty
        r = agente_dados.responder(TOTAL, self.real("luna", Envio(openai_com("sem código", parada="stop"))), GASTO, OPERACAO,
                                   rodar=nao, tentativas=1, cortar=True)
        self.assertEqual((r["ok"], r["vazia"]), (False, False))
        # the fake model and the 3 attempts of today are unchanged
        r = agente_dados.responder(TOTAL, M.ModeloFalso({TOTAL: ""}), GASTO, OPERACAO, rodar=nao)
        self.assertEqual(r["tentativas"], ["sem bloco de código"] * 3)


if __name__ == "__main__":
    unittest.main()
