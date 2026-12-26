"""Gate: gate against the last accepted arm, JSON and exit-code table.
Fake data in a temp folder; only the reading of the real evidence leaves it. No network."""
import json, re, shutil, unittest
from pathlib import Path

import ganho as ganho_mod
import registro
from tests.test_mv_s1 import BaseMV, RAIZ, sha

N = 83
IDS = [f"q{i:03d}" for i in range(1, N + 1)]
ACEITO = "aceito"


def dev_json(hits_por_braco, **extra):
    d = {b: {"perguntas": [{"id": i, "lingua": "en", "hit": h, "mrr": 0.5, "t": 0.01} for i, h in zip(IDS, hs)]} for b, hs in hits_por_braco.items()}
    d.update(extra)
    return d


def tabela_codigos(texto):
    """The codes in the README table `| Code | Meaning |` under 'Exit codes'."""
    sec = re.search(r"^## Exit codes\n(.*?)(?=^## |\Z)", texto, re.S | re.M)
    return {int(m.group(1)) for m in re.finditer(r"^\| (\d+) \|", sec.group(1), re.M)} if sec else set()


class BasePortao(BaseMV):
    def setUp(self):
        super().setUp()
        pdir = self.base / "evidence" / "lab-rag" / "perguntas"; pdir.mkdir(parents=True)
        linhas = [{"id": i, "divisao": "dev"} for i in IDS[:50]] + [{"id": f"f{k:03d}", "divisao": "final"} for k in range(1, 101)]
        (pdir / "perguntas.jsonl").write_text("".join(json.dumps(l) + "\n" for l in linhas), encoding="utf-8")
        self.rdir = self.base / "evidence" / "lab-rag-r2"; self.rdir.mkdir(parents=True)
        self.dev = self.rdir / "dev-r2.json"
        self.escreve(self.dev, {ACEITO: [1] * N, "melhor": [1] * N, "pior4": [1] * (N - 4) + [0] * 4, "pior3": [1] * (N - 3) + [0] * 3,
                                "meio": [0] * 10 + [1] * (N - 10)})
        self.aceitar(ACEITO)

    def escreve(self, caminho, hits):
        Path(caminho).write_text(json.dumps(dev_json(hits)), encoding="utf-8")

    def aceitar(self, braco, arquivo=None):
        arquivo = arquivo or self.dev
        rel = arquivo.relative_to(self.base).as_posix()
        registro.anexar(self.lab, self.base, {"id": f"aceito-{len(self.linhas()) + 1}", "split": "dev", "n": N, "braco": braco, "hit5": "83/83", "decisao": "aceita",
                                              "papel": "builder", "arquivos": {rel: sha(arquivo)}}, historico=True)

    def portao(self, braco, dev=None, *extra):
        return self.run_lab("portao", str(dev or self.dev), braco, *extra)

    def tipos(self):
        return [json.loads(l).get("tipo") for l in self.linhas()]


class TestPortao(BasePortao):
    def test_MV26_AC6_braco_aceito_contra_ele_mesmo(self):
        """T-MV-26: the accepted arm against itself -> `ganho 0,0 [0,0; 0,0] n=83`, result `passa`, one line of `tipo` `portao` appended"""
        rc, out, err = self.portao(ACEITO)
        self.assertEqual(rc, 0, err)
        self.assertIn("ganho 0,0 [0,0; 0,0] n=83", out)
        self.assertEqual(self.tipos(), ["registro", "portao"])
        p = json.loads(self.linhas()[-1])
        self.assertEqual((p["tipo"], p["braco"], p["n"], p["resultado"], p["split"]), ("portao", ACEITO, 83, "passa", "dev"))
        self.assertEqual(p["ganho"], {"valor": 0.0, "lo": 0.0, "hi": 0.0, "semente": 20261221})

    def test_MV27_AC6_ganho_vem_do_bootstrap_do_lab(self):
        """T-MV-27: the gain and the interval come from `ganho.bootstrap` (10 000 resamples, seed 20261221) of the paired arm, in points"""
        self.escreve(self.dev, {"aceito2": [1] * 40 + [0] * 43, "novo": [1] * 40 + [1] * 20 + [0] * 23})
        self.aceitar("aceito2", self.dev)  # the last accepted one becomes this arm
        rc, out, _ = self.portao("novo")
        g, lo, hi = ganho_mod.bootstrap([1] * 40 + [0] * 43, [1] * 60 + [0] * 23)
        f = lambda v: ("+" if round(v * 100, 1) > 0 else "") + f"{round(v * 100, 1):.1f}".replace(".", ",")
        self.assertEqual(rc, 0)
        self.assertIn(f"ganho {f(g)} [{f(lo)}; {f(hi)}] n=83", out)

    def test_MV28_AC7_4_perdidas_saem_6_e_3_saem_0_com_revisao(self):
        """T-MV-28: 4 questions the accepted arm gets right turn into errors -> exit 6 `reprovado`; 3 -> exit 0 `revisao humana`"""
        rc, out, _ = self.portao("pior4")
        self.assertEqual(rc, 6); self.assertIn("reprovado", out)
        self.assertEqual(json.loads(self.linhas()[-1])["resultado"], "reprovado")
        rc, out, _ = self.portao("pior3")
        self.assertEqual(rc, 0); self.assertIn("revisao humana", out); self.assertNotIn("reprovado", out)
        self.assertEqual(json.loads(self.linhas()[-1])["resultado"], "revisao humana")

    def test_MV29_AC8_final_split_ou_ids_diferentes_saem_2_sem_escrever(self):
        """T-MV-29: an id from the 100 final questions, a split other than dev, or ids that differ from the last accepted -> exit 2, registry unchanged"""
        antes = self.reg.read_bytes()
        casos = {}
        hits = {ACEITO: [1] * N, "x": [1] * N}
        d = dev_json(hits); d["x"]["perguntas"][0]["id"] = "f001"; casos["id da final"] = d
        d = dev_json(hits, split="final"); casos["split final"] = d
        d = dev_json(hits); d["x"]["perguntas"] = d["x"]["perguntas"][:-1]; casos["menos um id"] = d
        d = dev_json(hits); d["x"]["perguntas"][5]["id"] = "q999"; casos["id trocado"] = d
        for nome, d in casos.items():
            p = self.rdir / "outro.json"; p.write_text(json.dumps(d), encoding="utf-8")
            rc, _, err = self.portao("x", p)
            self.assertEqual(rc, 2, nome); self.assertEqual(self.reg.read_bytes(), antes, nome)

    def test_MV30_AC9_aceita_exige_portao_passa_ou_revisao_com_revisado_por(self):
        """T-MV-30: `registrar` with `decisao` `aceita` -> exit 2 unless a `portao` line for that arm says `passa`, or `revisao humana` with a `revisado_por` role"""
        ac = lambda b, **kw: self.registrar("novo-" + b + str(len(self.linhas())), **{"--braco": b, "--decisao": "aceita",
                                                                                  "--arquivo": f"evidence/lab-rag-r2/dev-r2.json={sha(self.dev)}", **kw})
        self.assertEqual(ac("melhor")[0], 2)  # no gate line
        self.assertEqual(self.portao("melhor")[0], 0)
        self.assertEqual(self.portao("pior4")[0], 6)
        self.assertEqual(ac("pior4", **{"--revisado-por": "decisor"})[0], 2)  # `reprovado` never becomes `aceita`
        self.assertEqual(ac("melhor")[0], 0)  # passes
        self.portao("pior3")
        antes = self.reg.read_bytes()
        self.assertEqual(ac("pior3")[0], 2); self.assertEqual(self.reg.read_bytes(), antes)  # `revisao humana` without `revisado_por`
        self.assertEqual(ac("pior3", **{"--revisado-por": "pessoa"})[0], 2)  # role not in the list
        rc, _, err = ac("pior3", **{"--revisado-por": "decisor"})
        self.assertEqual(rc, 0, err)
        self.assertEqual(json.loads(self.linhas()[-1])["revisado_por"], "decisor")

    def test_MV31_AC10_dev_no_teto_imprime_a_linha(self):
        """T-MV-31: WHEN the last accepted arm has hit = n THEN `portao` prints `dev no teto (83/83): o portão só vê queda`"""
        _, out, _ = self.portao(ACEITO)
        self.assertIn("dev no teto (83/83): o portão só vê queda", out)
        self.escreve(self.dev, {"aceito2": [1] * 70 + [0] * 13, "b": [1] * N})
        self.aceitar("aceito2", self.dev)
        _, out, _ = self.portao("b")
        self.assertNotIn("dev no teto", out)

    def test_MV32_AC34_portao_leva_config_anterior_e_confere_a_cadeia(self):
        """T-MV-32: `portao` writes `config_sha256` and `anterior_sha256`; a broken chain -> exit 2 naming the line, nothing written"""
        self.portao(ACEITO)
        p = json.loads(self.linhas()[-1])
        self.assertEqual(p["config_sha256"], sha(self.lab / "metas.json"))
        self.assertEqual(p["anterior_sha256"], registro.sha256_bytes(self.linhas()[0]))
        ls = self.linhas(); ls[0] = ls[0].replace(b'"split":"dev"', b'"split":"fin"', 1)
        self.reg.write_bytes(b"\n".join(ls) + b"\n")
        antes = self.reg.read_bytes()
        rc, _, err = self.portao(ACEITO)
        self.assertEqual(rc, 2); self.assertIn("linha 2", err); self.assertEqual(self.reg.read_bytes(), antes)


class TestJson(BasePortao):
    CAMPOS = ("schema", "versao", "braco", "n", "ganho", "lo", "hi", "resultado", "codigo_saida")

    def test_MV33_AC37_json_dos_3_resultados(self):
        """T-MV-33: --json writes schema `portao`, `versao` 1, `braco`, `n`, `ganho`, `lo`, `hi`, `resultado`, `codigo_saida`; `passa`, `revisao humana`, `reprovado` with 0 missing fields"""
        for braco, res, cod in (("melhor", "passa", 0), ("pior3", "revisao humana", 0), ("pior4", "reprovado", 6)):
            alvo = self.base / f"{braco}.json"
            rc, _, err = self.portao(braco, None, "--json", str(alvo))
            self.assertEqual(rc, cod, err)
            j = json.loads(alvo.read_text(encoding="utf-8"))
            self.assertEqual([c for c in self.CAMPOS if c not in j], [], braco)
            self.assertEqual((j["schema"], j["versao"], j["braco"], j["n"], j["resultado"], j["codigo_saida"]), ("portao", 1, braco, 83, res, cod))
            self.assertLessEqual(j["lo"], j["ganho"]); self.assertLessEqual(j["ganho"], j["hi"])

    def test_MV34_AC37_saida_2_nao_escreve_json(self):
        """T-MV-34: IF `portao` exits 2 THEN it writes 0 JSON files"""
        d = dev_json({ACEITO: [1] * N, "x": [1] * N}); d["x"]["perguntas"][0]["id"] = "f001"
        p = self.rdir / "outro.json"; p.write_text(json.dumps(d), encoding="utf-8")
        alvo = self.base / "saida.json"
        rc, _, _ = self.portao("x", p, "--json", str(alvo))
        self.assertEqual(rc, 2); self.assertFalse(alvo.exists())


class TestTabela(unittest.TestCase):
    def setUp(self):
        self.texto = (RAIZ / "README.md").read_text(encoding="utf-8")

    def test_MV35_AC38_tabela_tem_os_7_codigos(self):
        """T-MV-35: README.md holds one table of exit codes whose codes are exactly {0, 2, 3, 4, 5, 6, 7}"""
        self.assertEqual(tabela_codigos(self.texto), {0, 2, 3, 4, 5, 6, 7})

    def test_MV36_AC38_codigo_6_fora_ou_8_dentro_falha(self):
        """T-MV-36: code 6 out of the table -> the comparison fails; a code 8 in the table -> it fails"""
        sem6 = re.sub(r"^\| 6 \|.*\n", "", self.texto, flags=re.M)
        com8 = self.texto.replace("\n| 6 |", "\n| 8 | teste |\n| 6 |", 1)
        self.assertNotEqual(tabela_codigos(sem6), {0, 2, 3, 4, 5, 6, 7})
        self.assertNotEqual(tabela_codigos(com8), {0, 2, 3, 4, 5, 6, 7})


if __name__ == "__main__":
    unittest.main()
