"""Data agent, first slice: one question answered end to end by code run in the sandbox, with the fake model."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
import agente_dados, modelos_agente, sandbox_codigo
from tests.apoio_sandbox import RAIZ, ContaProcessos, exigir_sandbox, rodar_lab

TOTAL = "Quanto foi gasto no total?"
MEMORIA = "Em quantos dias a memória ficou abaixo de 30%?"
GASTO = (RAIZ / "exemplos" / "gasto-ficticio.jsonl").read_bytes()
OPERACAO = (RAIZ / "exemplos" / "operacao-ficticia.csv").read_bytes()


def bloco(codigo, antes="", depois=""):
    return f"{antes}\n```python\n{codigo}\n```\n{depois}"


class TestPonta(unittest.TestCase):
    def setUp(self):
        exigir_sandbox(self)

    def caso_SB01_total_gasto_de_ponta_a_ponta_num_processo_limpo(self):
        """T-SB-01: `lab.py perguntar "Quanto foi gasto no total?"` in a clean process prints the fictitious-data line, 0 calls, 0.039 and the code, exit 0"""
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
        p = subprocess.run([sys.executable, "-I", str(RAIZ / "lab.py"), "perguntar", TOTAL], capture_output=True, text=True, env=env, cwd=tempfile.gettempdir(), timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("DADOS FICTÍCIOS", p.stdout)
        self.assertIn("modelo falso: 0 chamadas, US$ 0", p.stdout)
        self.assertIn("resposta: 0.039\n", p.stdout)
        self.assertIn('open("/gasto.jsonl"', p.stdout)
        self.assertIn('print(json.dumps({"valor": round(total, 6)}))', p.stdout)

    def caso_SB02_dias_com_memoria_abaixo_de_30(self):
        """T-SB-02: "Em quantos dias a memória ficou abaixo de 30%?" answers 3"""
        rc, out, err = rodar_lab("perguntar", MEMORIA)
        self.assertEqual(rc, 0, err)
        self.assertIn("resposta: 3\n", out)

    def caso_SB03_arquivo_passa_por_descritor_sem_montar_a_pasta(self):
        """T-SB-03: `--gasto` and `--operacao` files are read by the main program and passed by descriptor; their folder is never mounted"""
        with tempfile.TemporaryDirectory() as d:
            g, o = Path(d) / "livro.jsonl", Path(d) / "leituras.csv"
            g.write_bytes(GASTO.replace(b'"usd_real": 0.02', b'"usd_real": 0.03'))
            o.write_bytes(OPERACAO)
            with ContaProcessos() as c:
                rc, out, err = rodar_lab("perguntar", TOTAL, "--gasto", str(g), "--operacao", str(o))
            self.assertEqual(rc, 0, err)
            self.assertIn("resposta: 0.049\n", out)
            self.assertIn("DADOS FICTÍCIOS", out)  # every line still carries the mark
            for cmd in c.cmds:
                self.assertFalse([a for a in cmd if d in a], cmd)
                self.assertNotIn("--bind", cmd)
            g.write_bytes(GASTO.replace(b'"nota": "ficticio"', b'"nota": "outro"', 1))
            rc, out, err = rodar_lab("perguntar", TOTAL, "--gasto", str(g), "--operacao", str(o))
            self.assertEqual(rc, 0, err)
            self.assertNotIn("DADOS FICTÍCIOS", out)

    def caso_SB04_comando_e_o_da_forma_aprovada(self):
        """T-SB-04: the code runs only through the approved `bwrap` line"""
        with ContaProcessos() as c:
            rc, _, err = rodar_lab("perguntar", TOTAL)
        self.assertEqual(rc, 0, err)
        self.assertTrue(c.cmds)
        esperado = ("--unshare-all --unshare-user --die-with-parent --new-session --clearenv --setenv LANG C.UTF-8 "
                    "--hostname sandbox --cap-drop ALL --disable-userns --assert-userns-disabled "
                    "--ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 "
                    "--ro-bind-data N /executor.py --ro-bind-data N /gerado.py "
                    "--ro-bind-data N /gasto.jsonl --ro-bind-data N /operacao.csv "
                    "--size 16777216 --tmpfs /tmp --chdir /tmp --remount-ro / "
                    "/usr/bin/python3 -I -S /executor.py").split()
        for cmd in c.cmds:
            self.assertTrue(cmd[0].endswith("bwrap"), cmd[0])
            self.assertEqual(["N" if a.isdigit() and cmd[i - 1] == "--ro-bind-data" else a for i, a in enumerate(cmd)][1:], esperado)

    def caso_SB05_texto_fora_do_bloco_e_descartado(self):
        """T-SB-05: an answer without a code block fails the attempt and its number never shows; text around a block is dropped"""
        m = modelos_agente.ModeloFalso({TOTAL: ["O total é 99", bloco('import json\nprint(json.dumps({"valor": 0.039}))', "O total é 99, veja:", "ou 98")]})
        r = agente_dados.responder(TOTAL, m, GASTO, OPERACAO)
        self.assertTrue(r["ok"])
        self.assertEqual(r["valor"], 0.039)
        self.assertEqual(r["tentativas"][0], "sem bloco de código")
        tela = agente_dados.tela(TOTAL, m, r, ficticio=True)
        self.assertNotIn("99", tela)
        self.assertNotIn("98", tela)
        m = modelos_agente.ModeloFalso({TOTAL: "O total é 99"})
        r = agente_dados.responder(TOTAL, m, GASTO, OPERACAO)
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["tentativas"]), 3)
        self.assertNotIn("99", agente_dados.tela(TOTAL, m, r, ficticio=True))

    def caso_SB06_saidas_invalidas_falham_de_verdade_no_sandbox(self):
        """T-SB-06: NaN, a nested object, 2 lines and 65,537 bytes of output fail as invalid; null becomes "não está nos dados" """
        casos = ['print(\'{"valor": NaN}\')', 'print(\'{"valor": {"a": 1}}\')', 'print(\'{"valor": 1}\')\nprint(\'{"valor": 2}\')',
                 'import sys\nsys.stdout.write("x" * 65537)']
        for codigo in casos:
            r = sandbox_codigo.rodar(codigo, GASTO, OPERACAO)
            self.assertFalse(r["ok"], codigo)
            self.assertIn(r["motivo"], ("saída inválida", "limite: 64 KiB de saída"), codigo)
        m = modelos_agente.ModeloFalso({TOTAL: bloco('print(\'{"valor": null}\')')})
        r = agente_dados.responder(TOTAL, m, GASTO, OPERACAO)
        self.assertTrue(r["ok"])
        self.assertIn("resposta: não está nos dados\n", agente_dados.tela(TOTAL, m, r, ficticio=False))


class TestSaida(unittest.TestCase):
    def caso_SB07_regra_da_saida(self):
        """T-SB-07: exactly 1 JSON line with a finite number, a text up to 200, a list up to 50 of those, or null"""
        L = sandbox_codigo.ler_saida
        for b in (b'{"valor": 1}\n', b'{"valor": -2.5}', b'{"valor": "a"}\n', b'{"valor": ["a", 1]}\n', b'{"valor": null}\n',
                  ('{"valor": "%s"}' % ("x" * 200)).encode(), json.dumps({"valor": list(range(50))}).encode()):
            self.assertTrue(L(b)["ok"], b)
        for b in (b'{"valor": NaN}', b'{"valor": Infinity}', b'{"valor": 1e999}', b'{"valor": {"a": 1}}', b'{"valor": [[1]]}',
                  b'{"valor": true}', b'{"valor": 1, "x": 2}', b'[1]', b'{"valor": 1}\n{"valor": 1}\n', b'', b'\n{"valor": 1}',
                  ('{"valor": "%s"}' % ("x" * 201)).encode(), json.dumps({"valor": list(range(51))}).encode(), b'{"valor": "\xff"}'):
            r = L(b)
            self.assertFalse(r["ok"], b)
            self.assertEqual(r["motivo"], "saída inválida", b)

    def caso_SB08_tela_sem_caracteres_de_controle(self):
        """T-SB-08: the value and the code reach the screen without control characters"""
        m = modelos_agente.ModeloFalso({TOTAL: "x"})
        r = {"ok": True, "valor": "a\x1b[2Jb\rc\u202ed", "codigo": "print(1)\x1b]0;t\x07\n# \u200bfim", "tentativas": []}
        t = agente_dados.tela(TOTAL, m, r, ficticio=False)
        for c in ("\x1b", "\r", "\x07", "\u202e", "\u200b"):
            self.assertNotIn(c, t)
        self.assertIn("print(1)", t)


class TestEntrada(unittest.TestCase):
    def caso_SB09_arquivo_ausente_ilegivel_ou_grande_sai_com_2_sem_processo(self):
        """T-SB-09: a missing, unreadable or larger than 4 MiB `--gasto`/`--operacao` exits 2 with 0 processes and 0 calls"""
        with tempfile.TemporaryDirectory() as d:
            grande = Path(d) / "g.jsonl"
            grande.write_bytes(b"x" * (4 * 1024 * 1024 + 1))
            ilegivel = Path(d) / "i.csv"
            ilegivel.write_bytes(OPERACAO)
            ilegivel.chmod(0)
            casos = [("--gasto", str(Path(d) / "falta.jsonl")), ("--gasto", str(grande)), ("--gasto", d)]
            if not os.access(ilegivel, os.R_OK):
                casos.append(("--operacao", str(ilegivel)))
            for opcao, caminho in casos:
                with ContaProcessos() as c, mock.patch.object(modelos_agente.ModeloFalso, "pedir") as pedir:
                    rc, _, err = rodar_lab("perguntar", TOTAL, opcao, caminho)
                self.assertEqual(rc, 2, (opcao, caminho, err))
                self.assertEqual(c.cmds, [])
                pedir.assert_not_called()
            ilegivel.chmod(0o600)

    def caso_SB10_sem_bwrap_sai_com_6_antes_de_pedir(self):
        """T-SB-10: without `bwrap`, or when the test program does not come up, exit 6 before the model is asked"""
        with mock.patch.object(sandbox_codigo, "BWRAP", "/nao/existe/bwrap"), mock.patch.object(modelos_agente.ModeloFalso, "pedir") as pedir:
            rc, out, err = rodar_lab("perguntar", TOTAL)
        self.assertEqual(rc, 6)
        self.assertIn("erro: sandbox indisponível: nada foi executado nem enviado", err)
        self.assertNotIn("resposta:", out)
        pedir.assert_not_called()
        with mock.patch.object(sandbox_codigo, "rodar", return_value={"ok": False, "motivo": "x", "erro": None, "linha": None}), \
                mock.patch.object(modelos_agente.ModeloFalso, "pedir") as pedir:
            rc, _, err = rodar_lab("perguntar", TOTAL)
        self.assertEqual(rc, 6)
        pedir.assert_not_called()

    def caso_SB11_entrada_invalida_sai_com_2_sem_processo(self):
        """T-SB-11: empty question, more than 300 characters or 600 bytes, unknown option (`--sem-sandbox`), unknown nickname or unrecorded question: exit 2, 0 processes"""
        casos = [[""], ["   "], ["a" * 301], ["€" * 201], [TOTAL, "--sem-sandbox"], [TOTAL, "--modelo", "xyz"], [TOTAL, "--modelo"],
                 [TOTAL, "--gasto"], [TOTAL, "extra"], [], ["Qual comando gastou mais?"]]
        for argv in casos:
            with ContaProcessos() as c:
                rc, _, err = rodar_lab("perguntar", *argv)
            self.assertEqual(rc, 2, (argv, err))
            self.assertEqual(c.cmds, [], argv)
        rc, _, err = rodar_lab("perguntar", "Qual comando gastou mais?")
        self.assertIn(TOTAL, err)
        self.assertIn(MEMORIA, err)


if __name__ == "__main__":
    unittest.main()
