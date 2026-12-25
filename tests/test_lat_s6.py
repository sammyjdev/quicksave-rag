"""Latency round: `escolher-lat` and `final-lat`. Fake sender, no network."""
import hashlib, json, os, subprocess
import final_lat, rodada_lat
from tests.test_lat_s1 import BaseLat, RR4
from tests.test_lat_s3 import entrada
from tests.test_r2_s3 import FakeApi


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout


class BaseS6(BaseLat):
    def setUp(self):
        super().setUp()
        (self.ev2 / "final-r2.md").write_text("final-r2 fixture\n| hit@5 | 95,0% (95/100) |\n| p50 (s), com toda | 3.8903 |\n| p95 (s), com toda | 7.0847 |\n", encoding="utf-8")
        for nome, valor in (("PERGUNTAS_SHA", hashlib.sha256((self.ev / "perguntas" / "perguntas.jsonl").read_bytes()).hexdigest()),
                            ("FINAL_R2_SHA", hashlib.sha256((self.ev2 / "final-r2.md").read_bytes()).hexdigest())):
            velho = getattr(final_lat, nome)
            setattr(final_lat, nome, valor)
            self.addCleanup(lambda n=nome, v=velho: setattr(final_lat, n, v))
        git(self.tool, "init", "-q"); git(self.tool, "config", "user.email", "t@t"); git(self.tool, "config", "user.name", "t")
        (self.tool / ".gitignore").write_text("indices/\nmodelos/\n*.pyc\n")
        git(self.tool, "add", "-A"); git(self.tool, "commit", "-q", "-m", "base")
        self.estado = self.base / "cadeias" / "rodada-latencia"; self.estado.mkdir(parents=True, exist_ok=True)
        (self.estado / "STATE.md").write_text("estado\n", encoding="utf-8")
        self.nome = f"rr:{RR4}:5:corte"

    def dev(self, **d):
        self.evl.mkdir(parents=True, exist_ok=True)
        (self.evl / "dev-lat.json").write_text(json.dumps(d), encoding="utf-8")

    def escolher_ok(self):
        self.dev(**{self.nome: entrada(80, 0.5)})
        self.assertEqual(self.run_lab("escolher-lat")[0], 0)


class TestEscolherLat(BaseS6):
    def test_T148_AC22_escolhe_o_menor_p95_que_passa_grava_e_comita(self):
        """T-148: A (p95 1.4, 80/83, pt 47/50) and B (1.2, 78/83) -> A; reads only `dev-lat.json`; `escolha-lat.json` is written and committed with no co-author line"""
        a = entrada(80, 1.4)
        b = entrada(78, 1.2)
        self.dev(**{f"rr:{RR4}:10:trecho": a, f"rr:{RR4}:5:trecho": b})
        rc, out, err = self.run_lab("escolher-lat")
        self.assertEqual(rc, 0, err)
        e = json.loads((self.tool / "escolha-lat.json").read_text(encoding="utf-8"))
        self.assertEqual(e["braco"], f"rr:{RR4}:10:trecho")
        self.assertIn("escolha-lat.json", git(self.tool, "show", "--stat", "--format=%B", "HEAD"))
        self.assertNotIn("Co-authored-by", git(self.tool, "log", "-1", "--format=%B"))
        self.assertEqual(git(self.tool, "status", "--porcelain"), "")

    def test_T149_AC22_nenhum_passa_escreve_a_frase_e_o_final_sai_2(self):
        """T-149: no arm with p95 <= 1.6 s -> `nenhum braço passa a regra do dev` and final-lat exits 2 with 0 calls; warm/cache entries are not candidates"""
        self.dev(**{f"rr:{RR4}:10:trecho": entrada(81, 1.7), f"rr:{RR4}:5:trecho": entrada(83, 0.1, cache="sim")})
        rc, out, err = self.run_lab("escolher-lat")
        self.assertIn("nenhum braço passa a regra do dev", out)
        self.assertEqual(json.loads((self.tool / "escolha-lat.json").read_text(encoding="utf-8"))["braco"], None)
        rc, out, err = self.run_lab("final-lat")
        self.assertEqual(rc, 2)
        self.assertEqual(self.api_lat.chamadas, [])

    def test_T150_AC22_ram_acima_do_limite_tira_o_braco(self):
        """T-150: an arm with RSS above 1.5 GiB does not qualify"""
        self.dev(**{self.nome: entrada(81, 0.2, ram=int(1.6 * 2**30))})
        self.run_lab("escolher-lat")
        self.assertIsNone(json.loads((self.tool / "escolha-lat.json").read_text(encoding="utf-8"))["braco"])


class TestFinalLat(BaseS6):
    def final(self):
        return self.run_lab("final-lat")

    def test_T151_AC23_travas_saem_2_sem_chamada(self):
        """T-151: no `escolha`, `escolha` not committed, dirty tree, wrong `perguntas` sha, wrong final-r2 sha, final-lat.md present, no key -> exit 2 and 0 API calls"""
        self.assertEqual(self.final()[0], 2)
        self.dev(**{self.nome: entrada(80, 0.5)})
        (self.tool / "escolha-lat.json").write_text(json.dumps({"braco": self.nome}), encoding="utf-8")
        rc, out, err = self.final(); self.assertEqual(rc, 2); self.assertIn("alterações", err)
        git(self.tool, "add", "-A"); git(self.tool, "commit", "-q", "-m", "escolha")
        (self.tool / "sujo.txt").write_text("x"); rc, out, err = self.final(); self.assertEqual(rc, 2); self.assertIn("alterações", err); (self.tool / "sujo.txt").unlink()
        for nome in ("PERGUNTAS_SHA", "FINAL_R2_SHA"):
            v = getattr(final_lat, nome); setattr(final_lat, nome, "0" * 64)
            self.assertEqual(self.final()[0], 2, nome); setattr(final_lat, nome, v)
        k = os.environ.pop("LAB_API_KEY"); self.assertEqual(self.final()[0], 2); os.environ["LAB_API_KEY"] = k
        (self.evl / "final-lat.md").write_text("x", encoding="utf-8"); self.assertEqual(self.final()[0], 2); (self.evl / "final-lat.md").unlink()
        self.assertEqual(self.api_lat.chamadas, [])
        self.assertEqual(self.livro_lat(), [])

    def test_T152_AC23_AC24_final_unica_com_relatorio_e_as_4_linhas(self):
        """T-152: final-lat runs once cold over the 100 final questions (+2 warm-ups), writes final-lat.md and final-lat.jsonl with hit@5, pt, en, MRR, p50/p95 total and per stage, RSS, US$ estimated and real, paired gain over base, the reference result and the 4 `sim|não` lines; a 2nd run exits 2"""
        self.escolher_ok()
        rc, out, err = self.final()
        self.assertEqual(rc, 0, err)
        self.assertEqual(len(self.rerankings()), 102)
        t = (self.evl / "final-lat.md").read_text(encoding="utf-8")
        for x in ("hit@5", "`pt`", "`en`", "MRR@10", "p50 / p95 total", "`t_emb`", "`t_1o`", "`t_rr`", "RSS", "US$ estimado", "US$ real", "Ganho sobre `base`", "F-01", "95,0% (95/100)",
                  "p95 ≤ 2,0 s: sim", "hit@5 ≥ 90/100:", "pt ≥ 29/33:", "RSS ≤ 1,5 GiB: sim", self.nome):
            self.assertIn(x, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))
        linhas = (self.evl / "final-lat.jsonl").read_text(encoding="utf-8").strip().split("\n")
        self.assertEqual(len(linhas), 100)
        self.assertEqual({"id", "lingua", "hit", "mrr", "t", "t_emb", "t_1o", "t_rr", "chamadas", "tokens", "usd", "reuso", "hedge", "cache"} <= set(json.loads(linhas[0])), True)
        self.assertTrue(all(json.loads(l)["cache"] == "não" for l in linhas))
        n = len(self.api_lat.chamadas)
        self.assertEqual(self.final()[0], 2)
        self.assertEqual(len(self.api_lat.chamadas), n)
        self.assertTrue(all(l["slice"] == "S6" for l in self.livro_lat()))

    def test_T153_AC24_pt_28_de_33_diz_nao(self):
        """T-153: the verdict lines say `não` when a goal fails (pt 28/33; p95 above 2.0 s)"""
        t = final_lat._texto({"braco": self.nome}, {}, [{"id": str(i), "lingua": "pt" if i < 33 else "en", "hit": int(i != 0 and i != 1 and i != 2 and i != 3 and i != 4 or i >= 33), "mrr": 1, "t": 2.01,
                                                          "t_emb": 0, "t_1o": 0, "t_rr": 0} for i in range(100)],
                            [{"lingua": "pt" if i < 33 else "en", "hit": 0} for i in range(100)], 2**29, (0.1, 0.1), type("L", (), {"gasto": lambda s: 0.2})(), {"hit5": "x", "p50": "x", "p95": "x"})
        self.assertIn("pt ≥ 29/33: não", t)
        self.assertIn("p95 ≤ 2,0 s: não", t)

    def test_T154_AC25_falha_no_meio_escreve_abortada_e_trava_nova_tentativa(self):
        """T-154: a failure mid-run writes final-lat-abortada.md with reason and US$ spent and no final-lat.md; a new attempt exits 2 unless the chain state file holds `final-lat nova tentativa:`"""
        self.escolher_ok()
        class Cai(FakeApi):
            def __call__(s, url, cab, corpo, timeout):
                if "/inference/" in url:
                    return 500, {}
                return super().__call__(url, cab, corpo, timeout)
        rodada_lat.SENDER = Cai()
        rc, out, err = self.final()
        self.assertEqual(rc, 5)
        ab = (self.evl / "final-lat-abortada.md").read_text(encoding="utf-8")
        self.assertIn("US$ gasto", ab)
        self.assertFalse((self.evl / "final-lat.md").exists())
        rodada_lat.SENDER = self.api_lat
        self.assertEqual(self.final()[0], 2)
        with open(self.estado / "STATE.md", "a", encoding="utf-8") as f:
            f.write("final-lat nova tentativa: dono, \"pode rodar de novo\"\n")
        self.assertEqual(self.final()[0], 0)
