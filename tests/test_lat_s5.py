"""Latency round: cache, measured separately. Fake sender, no network."""
import json, subprocess
from pathlib import Path
import escolha_lat, rodada_lat
from tests.test_lat_s1 import BaseLat, RR4
from tests.test_lat_s3 import entrada


class TestS5(BaseLat):
    def gravar(self, **d):
        self.evl.mkdir(parents=True, exist_ok=True)
        (self.evl / "dev-lat.json").write_text(json.dumps(d), encoding="utf-8")

    def test_T144_AC20_sem_cache_nada_e_lido_e_todo_registro_diz_cache_nao(self):
        """T-144: avaliar-lat without --cache reads and writes no cache and records `cache: não`; a second run still makes all 85 calls"""
        for _ in range(2):
            self.api_lat.chamadas.clear()
            self.assertEqual(self.run_lab("avaliar-lat", "--braco", f"rr:{RR4}:5:corte")[0], 0)
            self.assertEqual(len(self.rerankings()), 85)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        self.assertEqual({r["cache"] for r in d[f"rr:{RR4}:5:corte"]["perguntas"]}, {"não"})
        self.assertFalse((self.tool / "indices" / "cache-consulta").exists())

    def test_T145_AC21_fria_enche_o_cache_quente_faz_0_chamadas_e_o_relatorio_separa(self):
        """T-145: `lat-s5` runs the best arm cold (fills `indices/cache-consulta/`) then warm over the same 83 questions: 0 calls and US$ 0 on the warm pass; `s5-lat.md` has the warm table titled `a quente (não entra na meta)`"""
        self.gravar(**{f"rr:{RR4}:10:trecho": entrada(81, 0.4), f"rr:{RR4}:20:pagina": entrada(81, 0.9)})
        rc, out, err = self.run_lab("lat-s5")
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.rerankings()), 85)
        self.assertEqual(len(self.api_lat.embeddings()), 85)
        self.assertTrue(list((self.tool / "indices" / "cache-consulta").glob("*")))
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        n = f"rr:{RR4}:10:trecho"
        frio, quente = d[f"s5:frio:{n}"], d[f"s5:quente:{n}"]
        self.assertEqual({r["cache"] for r in frio["perguntas"]}, {"não"})
        self.assertEqual({r["cache"] for r in quente["perguntas"]}, {"sim"})
        self.assertEqual({r["chamadas"] for r in quente["perguntas"]}, {0})
        self.assertEqual(quente["usd_real"], 0.0)
        self.assertEqual([r["hit"] for r in frio["perguntas"]], [r["hit"] for r in quente["perguntas"]])
        t = (self.evl / "s5-lat.md").read_text(encoding="utf-8")
        self.assertIn("a quente (não entra na meta)", t)
        self.assertIn("a frio (entra na meta)", t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))

    def test_T146_AC22_a_escolha_ignora_as_passadas_do_s5(self):
        """T-146: s5:* entries never enter the candidates (cold arms of S1 to S4 only)"""
        todos = {"s5:quente:x": entrada(83, 0.001, cache="sim"), f"rr:{RR4}:10:trecho": entrada(81, 0.5)}
        self.assertEqual(list(escolha_lat.candidatos(todos)), [f"rr:{RR4}:10:trecho"])
        todos[f"cache:rr:{RR4}:5:corte"] = entrada(83, 0.001, cache="sim")
        self.assertEqual(list(escolha_lat.candidatos(todos)), [f"rr:{RR4}:10:trecho"])

    def test_T147_AC20_cache_fora_do_git(self):
        """T-147: indices/ is git-ignored, so the cache stays outside git"""
        r = subprocess.run(["git", "check-ignore", "indices/cache-consulta/x.json"], cwd=Path(__file__).resolve().parent.parent, capture_output=True)
        self.assertEqual(r.returncode, 0)
