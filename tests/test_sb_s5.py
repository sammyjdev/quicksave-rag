"""Data agent, fifth slice: the decision record, the threat model of the agent, the README and the plan page."""
import hashlib, re, unittest
from tests.test_docs import RAIZ, LINK, _ler, _secao, _celulas, palavras, problemas_ameacas, problemas_compra, problemas_plano, problemas_criterios_plano

SHA_0008 = "50a31af40390b0a5ce1f0f420c1b350e5bbce2c6f93b435a3c3a8a8bc20958e2"  # the record as it was on 0d24f99
MODULOS = ("sandbox_codigo.py", "agente_dados.py", "modelos_agente.py", "comparar_modelos.py")
SEM_BARREIRA = ("kernel", "seccomp", "/usr", "instruction", "runs without error", "provider reads the question", "16 bits")


def _tabela(texto, cabecalho):
    """Rows of the first table whose header is `cabecalho`, without the separator."""
    linhas, dentro = [], False
    for l in texto.splitlines():
        if not l.lstrip().startswith("|"):
            if dentro:
                break
            continue
        c = _celulas(l)
        if not dentro:
            dentro = [x.lower() for x in c] == cabecalho
            continue
        if not set("".join(c)) <= set("-: "):
            linhas.append(c)
    return linhas


class TestRegistro0009(unittest.TestCase):
    def test_SB52_registro_0009(self):
        """T-SB-52: record 0009 compares bubblewrap (built), gVisor, Modal and E2B with price, condition and a read date of 2026-12-26, says when it would buy, links 0008, and 0008 is unchanged"""
        regs = list((RAIZ / "docs" / "decisions").glob("0009-*.md"))
        self.assertEqual(len(regs), 1)
        t = regs[0].read_text(encoding="utf-8")
        self.assertEqual(problemas_compra(t), [])
        compra = _tabela(_secao(t, "Buy") or "", ["option", "plan and price", "condition", "read"])
        nomes = [c[0] for c in compra]
        for x in ("bubblewrap", "gVisor", "Modal", "E2B"):
            self.assertTrue(any(x in n for n in nomes), x)
        for c in compra:
            self.assertIn("2026-12-26", c[3])
            self.assertIn("https://", c[3])
        self.assertTrue(any(a.endswith("0008-child-process-instead-of-a-hosted-sandbox.md") for a in LINK.findall(t)))
        self.assertTrue(_secao(t, "When I would buy").strip())
        z = (RAIZ / "docs" / "decisions" / "0008-child-process-instead-of-a-hosted-sandbox.md").read_bytes()
        self.assertEqual(hashlib.sha256(z).hexdigest(), SHA_0008)


class TestAmeacasAgente(unittest.TestCase):
    def test_SB53_secao_do_agente(self):
        """T-SB-53: the threat model keeps its reading and 8 rows, says the missing sandbox holds for the search lab, and has an agent part with 1 test per barrier and what no barrier holds"""
        tm = _ler("threat-model.md")
        self.assertEqual(problemas_ameacas(tm), [])
        self.assertIn("search lab", tm)
        sec = _secao(tm, "The data agent")
        self.assertIsNotNone(sec)
        barreiras = _tabela(sec, ["barrier", "test", "what it does not hold"])
        self.assertGreaterEqual(len(barreiras), 4)
        for c in barreiras:
            self.assertRegex(c[1], r"^T-SB-\d\d$")
            self.assertFalse(c[0].isdigit())
        nomes = " ".join(c[0] for c in barreiras).lower()
        for x in ("network", "files", "keys", "limits"):
            self.assertIn(x, nomes)
        nada = (_secao(tm, "What no barrier holds") or "").lower()
        for x in SEM_BARREIRA:
            self.assertIn(x.lower(), nada, x)
        self.assertIn("sandbox_codigo.py", LINK.findall(sec))


class TestReadmeAgente(unittest.TestCase):
    def test_SB54_readme_e_arquitetura(self):
        """T-SB-54: the README and the architecture page have the 2 commands, the 4 modules with their test, codes 6 and 7, "sandbox" explained at first use, and what goes to the provider"""
        rd, arq = _ler("README.md"), _ler("docs/architecture.md")
        for t in (rd, arq):
            self.assertIn("lab.py perguntar", t)
            self.assertIn("comparar-modelos --ensaio", t)
            i = t.lower().find("sandbox")
            self.assertEqual(t[i + len("sandbox"):i + len("sandbox") + 2], " (", t[i - 40:i + 40])
        sec = _secao(rd, "The data agent") or ""
        alvos = LINK.findall(sec)
        for m in MODULOS:
            self.assertIn(m, alvos)
            self.assertTrue(any(re.fullmatch(r"tests/test_sb_s\d\.py", a) for a in alvos))
        for m in MODULOS:
            linha = next(l for l in arq.splitlines() if l.startswith(f"| `{m}` |"))
            self.assertRegex(linha, r"tests/test_sb_s\d\.py")
        codigos = {c[0]: c[1] for c in _tabela(_secao(rd, "Exit codes") or "", ["code", "meaning"])}
        self.assertIn("sandbox", codigos.get("6", ""))
        self.assertIn("no valid answer", codigos.get("7", ""))
        sai = (_secao(rd, "What may leave the machine") or "").lower()
        for x in ("question", "column", "code", "error type"):
            self.assertIn(x, sai)


class TestPlanoSandbox(unittest.TestCase):
    def test_SB55_pagina_do_plano(self):
        """T-SB-55: `docs/plans/sandbox.md` follows the mould of the other 3 pages, up to 300 words, with `Planned:` and `Written:`"""
        t = _ler("docs/plans/sandbox.md")
        self.assertEqual(problemas_plano(t), [])
        self.assertEqual(problemas_criterios_plano(t), [])
        self.assertLessEqual(palavras(t), 300)
        self.assertIn("Planned: 2026-12-25", t)
        self.assertIn("Written: 2026-12-26", t)
        self.assertTrue(re.search(r"T-SB-\d\d", _secao(t, "Criteria")))


if __name__ == "__main__":
    unittest.main()
