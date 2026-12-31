"""Data agent, fix pass after the review: a huge integer, a corrupt ledger, an empty typed key and the size of the correction channel."""
import json, math, tempfile, unittest
from pathlib import Path
from unittest import mock
import agente_dados, gasto, modelos_agente, sandbox_codigo
from tests.apoio_sandbox import RAIZ, exigir_sandbox

M = modelos_agente
TOTAL = "Quanto foi gasto no total?"
GASTO = (RAIZ / "exemplos" / "gasto-ficticio.jsonl").read_bytes()
OPERACAO = (RAIZ / "exemplos" / "operacao-ficticia.csv").read_bytes()
GRANDE = 'import json\nprint(json.dumps({"valor": 10 ** 400}))'


def bloco(codigo):
    return "```python\n" + codigo + "\n```\n"


class TestInteiroGrande(unittest.TestCase):
    def caso_SB56_inteiro_enorme_falha_como_saida_invalida(self):
        """T-SB-56: an integer too large for a float, alone or in a list, fails the attempt as `saída inválida`; run in the sandbox, 3 such attempts end with no valid answer, not a crash"""
        L = sandbox_codigo.ler_saida
        for b in (b'{"valor": 1' + b"0" * 400 + b"}\n", b'{"valor": -1' + b"0" * 400 + b"}\n", b'{"valor": [1, 1' + b"0" * 400 + b"]}\n"):
            r = L(b)
            self.assertFalse(r["ok"])
            self.assertEqual(r["motivo"], "saída inválida")
        self.assertFalse(sandbox_codigo.valor_aceito(2 ** 2000))
        self.assertTrue(sandbox_codigo.valor_aceito(10 ** 300))  # still a finite float
        self.assertTrue(L(b'{"valor": 12345678901234567890}\n')["ok"])
        exigir_sandbox(self)
        r = sandbox_codigo.rodar(GRANDE, GASTO, OPERACAO)
        self.assertFalse(r["ok"])
        self.assertEqual(r["motivo"], "saída inválida")
        m = M.ModeloFalso({TOTAL: bloco(GRANDE)})
        r = agente_dados.responder(TOTAL, m, GASTO, OPERACAO)
        self.assertFalse(r["ok"])
        with tempfile.TemporaryDirectory() as d:
            g, o = Path(d) / "g.jsonl", Path(d) / "o.csv"
            g.write_bytes(GASTO)
            o.write_bytes(OPERACAO)
            with mock.patch.object(M, "modelo", lambda apelido: m):
                import io
                out, err = io.StringIO(), io.StringIO()
                rc = agente_dados.main([TOTAL, "--gasto", str(g), "--operacao", str(o)], out, err)
        self.assertEqual(rc, 7, err.getvalue())


class TestLivroAdulterado(unittest.TestCase):
    def caso_SB57_livro_com_nan_ou_negativo_para_com_4(self):
        """T-SB-57: a ledger line with a US$ value that is NaN, infinite, negative or not a number stops the sum with a ledger error (exit 4), so the ceiling cannot be passed by it"""
        base = {"t": "2026-12-26T00:00:00Z", "id": "c0001", "comando": "x", "slice": "S3", "modelo": "m", "tokens_est": 1}
        for campo, v in (("usd_real", float("nan")), ("usd_real", float("inf")), ("usd_real", -5.0), ("usd_real", "1"),
                         ("usd_est", float("nan")), ("usd_est", -1.0)):
            estado = "fechada" if campo == "usd_real" else "reservada"
            with self.assertRaises(gasto.GastoError, msg=(campo, v)):
                gasto.Livro.somar([{**base, "estado": estado, campo: v}])
        self.assertEqual(gasto.Livro.somar([{**base, "estado": "fechada", "usd_real": 0.25}]), 0.25)
        with tempfile.TemporaryDirectory() as d:
            livro = Path(d) / "gasto.jsonl"
            livro.write_text(json.dumps({**base, "estado": "fechada", "usd_real": float("nan")}) + "\n", encoding="utf-8")
            with self.assertRaises(gasto.GastoError):
                gasto.Livro(livro).gasto()


class TestChaveDigitada(unittest.TestCase):
    def caso_SB58_chave_digitada_vazia_sai_com_2(self):
        """T-SB-58: with `--pedir-chaves`, a key typed empty or only spaces is refused (exit 2) before any send, naming the model and not the value"""
        for vazio in ("", "   "):
            with mock.patch.object(M, "_terminal", lambda: True), mock.patch.object(M, "_oculto", lambda p: vazio):
                with self.assertRaises(M.ModeloError) as e:
                    M.chaves(["gemini"], pedir=True)
            self.assertIn("gemini", str(e.exception))


class TestCanalDaCorrecao(unittest.TestCase):
    def caso_SB59_linha_so_dentro_do_codigo_enviado(self):
        """T-SB-59: the line goes back to the model only when it falls inside the code sent (up to 3,000 bytes), so a correction carries at most log2(17 x 3,001) < 16 bits chosen by the code"""
        codigo = "".join(f"x{i} = {i}\n" for i in range(1, 8))
        self.assertIn("Erro: KeyError na linha 7\n", M.texto_variavel(TOTAL, 2, {"codigo": codigo, "erro": "KeyError", "linha": 7}))
        for linha in (8, 4000, 0, -1):
            v = M.texto_variavel(TOTAL, 2, {"codigo": codigo, "erro": "KeyError", "linha": linha})
            self.assertIn("Erro: KeyError\n", v, linha)
        v = M.texto_variavel(TOTAL, 2, {"codigo": None, "erro": "sem bloco de código", "linha": 5})
        self.assertIn("Erro: sem bloco de código\n", v)
        self.assertLess(math.log2((len(M.ERROS) + 1) * (M.CODIGO_MAX_BYTES + 1)), 16)


if __name__ == "__main__":
    unittest.main()
