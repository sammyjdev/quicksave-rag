"""Round 2: `escolher-r2` and `final-r2`. Fake sender, no network."""
import hashlib, json, os, subprocess
from tests.test_r2_s3 import BaseS3, Q3
from tests.test_r2_s5 import RrApi
import final_r2


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout


class BaseS6(BaseS3):
    def setUp(self):
        super().setUp()
        self.api = RrApi()
        self.api_r2.SENDER = self.api
        (self.ev / "final.md").write_text("final da rodada 1 (fixture)\n", encoding="utf-8")
        old = final_r2.FINAL_MD_SHA
        final_r2.FINAL_MD_SHA = hashlib.sha256((self.ev / "final.md").read_bytes()).hexdigest()
        self.addCleanup(lambda: setattr(final_r2, "FINAL_MD_SHA", old))
        git(self.tool, "init", "-q"); git(self.tool, "config", "user.email", "t@t"); git(self.tool, "config", "user.name", "t")
        (self.tool / ".gitignore").write_text("indices/\nmodelos/\n*.pyc\n")
        git(self.tool, "add", "-A"); git(self.tool, "commit", "-q", "-m", "base")
        self.estado = self.base / "cadeias" / "rodada-2"; self.estado.mkdir(parents=True, exist_ok=True)

    def commitar(self):
        git(self.tool, "add", "-A"); git(self.tool, "commit", "-q", "-m", "escolha")

    def escolha(self, **dados):
        (self.tool / "escolha-r2.json").write_text(json.dumps(dados), encoding="utf-8")
        self.commitar()


class TestFinal(BaseS6):
    def caso_T118_AC22_23_final_local_uma_vez_com_todas_as_travas(self):
        """T-118: refuses without a committed `escolha`, with a dirty tree, with a wrong `final.md` sha; scores once (chosen arm and base once when base), report content; 2nd run -> 2; US$ 0, no ledger line"""
        self.assertEqual(self.run_lab("final-r2")[0], 2)  # no choice
        self.assertEqual(self.run_lab("escolher-r2")[0], 0)
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 2); self.assertIn("escolha-r2.json", err)
        self.commitar()
        (self.tool / "sujo.txt").write_text("x")
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 2); self.assertIn("alterações", err)
        (self.tool / "sujo.txt").unlink()
        sha = final_r2.FINAL_MD_SHA
        final_r2.FINAL_MD_SHA = "0" * 64
        self.assertEqual(self.run_lab("final-r2")[0], 2)
        final_r2.FINAL_MD_SHA = sha
        self.assertFalse((self.ev2 / "final-r2.md").exists())
        n = len(self.livro())
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 0, err)
        t = (self.ev2 / "final-r2.md").read_text(encoding="utf-8")
        for trecho in ("**base**", "hit@5", "IC 95% Wilson", "MRR@10", "p50", "p95", "RSS", "| en |", "| pt |", "Ganho sobre `base`", "geral:", "`pt`:",
                       "não separa", "10 000", "atinge", "linha de base difere da rodada 1: 100/100", "US$ real do `final-r2`", "US$ da rodada", "n | 100"):
            self.assertIn(trecho, t)
        self.assertNotIn("vence", t.replace("`vence`", ""))
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        for proibido in ("aprovado", "reprovado", "seguir", "parar"):
            self.assertNotIn(proibido, t)
        self.assertEqual(len(self.livro()), n)
        antes = (self.ev2 / "final-r2.md").read_bytes()
        self.assertEqual(self.run_lab("final-r2")[0], 2)
        self.assertEqual((self.ev2 / "final-r2.md").read_bytes(), antes)

    def caso_T119_AC23_braco_de_api_sem_chave_sai_2_e_perto_da_parada_sai_4_antes_de_chamar(self):
        """T-119: chosen arm uses the API: no key -> 2 before scoring; spent + 1.5 x estimate above 0.80 -> 4 with 0 calls; final uses the stop limit, not the dev limit"""
        self.assertEqual(self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")[0], 0)
        self.escolha(braco=f"emb:{Q3}:hibrido", primeiro_estagio=None, modelo=Q3, K=None)
        os.environ.pop("LAB_API_KEY")
        self.assertEqual(self.run_lab("final-r2")[0], 2)
        os.environ["LAB_API_KEY"] = "sk-TESTE0000"
        with open(self.ev2 / "gasto.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": "x", "id": "c9999", "estado": "fechada", "comando": "outro", "slice": "S3", "modelo": "m", "tokens_est": 1,
                                "usd_est": 0.79999, "tokens_api": 1, "usd_real": 0.79999}) + "\n")
        n = len(self.api.chamadas)
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 4)
        self.assertEqual(len(self.api.chamadas), n)
        self.assertFalse((self.ev2 / "final-r2.md").exists())

    def caso_T120_AC23_braco_de_api_pontua_com_limite_de_parada_e_gasto_no_livro(self):
        """T-120: an API arm scores the 100 `final` once (+2 warm-up), guard in final mode (limit 0.80, not 0.60), US$ real in the report"""
        self.assertEqual(self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")[0], 0)
        self.escolha(braco=f"emb:{Q3}:hibrido", primeiro_estagio=None, modelo=Q3, K=None)
        with open(self.ev2 / "gasto.jsonl", "a", encoding="utf-8") as f:  # 0.70 spent: `dev` (0.60) would refuse, `final` does not
            f.write(json.dumps({"t": "x", "id": "c9998", "estado": "fechada", "comando": "outro", "slice": "S3", "modelo": "m", "tokens_est": 1,
                                "usd_est": 0.7, "tokens_api": 1, "usd_real": 0.7}) + "\n")
        antes = len(self.api.embeddings())
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.api.embeddings()) - antes, 102)
        t = (self.ev2 / "final-r2.md").read_text(encoding="utf-8")
        self.assertIn(f"**emb:{Q3}:hibrido**", t)
        self.assertTrue(all(l["slice"] == "S6" for l in self.livro() if l["comando"] == "final-r2"))

    def caso_T121_AC23_parada_no_meio_grava_abortada_sem_nota_e_exige_nova_tentativa(self):
        """T-121: API failing after the start -> exit 5, `final-r2-abortada.md` with reason and US$, no `final-r2.md`, no score printed; rerun -> 2 until the state file has the line `final-r2 nova tentativa:`"""
        self.assertEqual(self.run_lab("indexar-api", "--modelo", Q3, "--chunk", "pagina")[0], 0)
        self.escolha(braco=f"emb:{Q3}:hibrido", primeiro_estagio=None, modelo=Q3, K=None)
        self.api.status = 500
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 5)
        self.assertNotIn("hit@5", out)
        self.assertFalse((self.ev2 / "final-r2.md").exists())
        a = (self.ev2 / "final-r2-abortada.md").read_text(encoding="utf-8")
        self.assertIn("Motivo", a); self.assertIn("US$", a)
        self.api.status = 200
        rc, out, err = self.run_lab("final-r2")
        self.assertEqual(rc, 2); self.assertIn("nova tentativa", err)
        (self.estado / "STATE.md").write_text('final-r2 nova tentativa: dono: "pode rodar"\n', encoding="utf-8")
        self.assertEqual(self.run_lab("final-r2")[0], 0)


if __name__ == "__main__":
    import unittest
    unittest.main()
