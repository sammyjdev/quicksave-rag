"""Registry: single registry, index hash, chain and configuration.
Fake data in a temporary folder. No network."""
import contextlib, hashlib, io, json, os, platform, re, shutil, subprocess, tempfile, unittest
from importlib import metadata
from pathlib import Path

import lab, registro

RAIZ = Path(__file__).resolve().parent.parent

METAS_ANTES = {
    "metas": {"HIT5": 0.70, "P95_S": 0.5, "RAM_GIB": 1.5},
    "metas_r2": {"HIT5": 0.70, "P95_S": 0.5, "RAM_GIB": 1.5, "PT_HIT5": 0.50, "GASTO_PARADA_USD": 0.80, "GASTO_DEV_USD": 0.60,
                 "P95_ELIMINA": False, "TETO_USD": 1.00},
    "metas_lat": {"P95_S": 2.0, "P95_DEV_S": 1.6, "HIT5_FINAL": 90, "PT_FINAL": 29, "HIT5_DEV": 79, "PT_DEV": 46, "RAM_GIB": 1.5,
                  "GASTO_DEV_USD": 0.60, "GASTO_PARADA_USD": 0.80, "TETO_USD": 1.00, "HEDGE_S": 1.0, "EM_VOO_MAX": 4,
                  "PREVISAO_BRACO_USD": 0.20},
}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True).stdout


class BaseMV(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.base = Path(self._t.name)
        self.lab = self.base / "tools" / "lab-rag"; self.lab.mkdir(parents=True)
        shutil.copy(RAIZ / "metas.json", self.lab / "metas.json")
        (self.lab / "requirements.txt").write_text("pypdf==5.1.0\nnumpy==2.5.5\n", encoding="utf-8")
        for n, c in (("pagina.json", "p"), ("vetor-pagina.json", "v"), ("sub/x.json", "s"), ("cache-consulta/q1.json", "c1"), ("cache-consulta/q2.json", "c2")):
            f = self.lab / "indices" / n; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(c, encoding="utf-8")
        self.ev = self.base / "evidence" / "x"; self.ev.mkdir(parents=True)
        (self.ev / "a.md").write_text("alfa\n", encoding="utf-8")
        git(self.lab, "init", "-q"); git(self.lab, "config", "user.email", "t@t"); git(self.lab, "config", "user.name", "t")
        git(self.lab, "add", "-A"); git(self.lab, "commit", "-q", "-m", "base")
        self.reg = self.lab / "registro.jsonl"

    def run_lab(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = lab.main(list(argv), base=self.base)
        return rc, out.getvalue(), err.getvalue()

    def registrar(self, id_="t1", **kw):
        a = {"--id": id_, "--split": "dev", "--n": "83", "--braco": "b", "--hit5": "64/83", "--decisao": "recusada", "--papel": "builder",
             "--arquivo": f"evidence/x/a.md={sha(self.ev / 'a.md')}"}
        a.update(kw)
        argv = ["registrar"]
        for k, v in a.items():
            if v is not None:
                argv += [k, v]
        return self.run_lab(*argv)

    def linhas(self):
        return self.reg.read_bytes().split(b"\n")[:-1] if self.reg.exists() else []


class TestRegistrar(BaseMV):
    def test_MV01_AC1_acrescenta_uma_linha_com_os_campos(self):
        """T-MV-01: WHEN `registrar` runs THEN it appends 1 line with id, `data` (date only), split, n, `braco`, hit5, `decisao`, `papel`, commit, sha256 of cited files, indice and cache hashes"""
        rc, out, err = self.registrar(**{"--ganho": "22.9,14.5,32.5,20261221"})
        self.assertEqual(rc, 0, err)
        ls = self.linhas(); self.assertEqual(len(ls), 1)
        r = json.loads(ls[0])
        for c in ("id", "data", "split", "n", "braco", "hit5", "ganho", "decisao", "papel", "commit", "arquivos", "indice_sha256",
                  "cache_consulta_sha256", "indice_medido_em"):
            self.assertIn(c, r)
        self.assertRegex(r["data"], r"^\d{4}-\d\d-\d\d$")
        self.assertEqual((r["id"], r["split"], r["n"], r["hit5"], r["decisao"], r["papel"]), ("t1", "dev", 83, "64/83", "recusada", "builder"))
        self.assertEqual(r["ganho"], {"valor": 22.9, "lo": 14.5, "hi": 32.5, "semente": 20261221})
        self.assertEqual(r["arquivos"], {"evidence/x/a.md": sha(self.ev / "a.md")})
        self.assertEqual(r["commit"], git(self.lab, "rev-parse", "HEAD").strip())

    def test_MV02_AC1_id_repetido_sai_2_e_nao_escreve(self):
        """T-MV-02: id r2 already in the registry -> exit 2, `registro.jsonl` byte for byte equal"""
        self.assertEqual(self.registrar("r2")[0], 0)
        antes = self.reg.read_bytes()
        rc, _, err = self.registrar("r2")
        self.assertEqual(rc, 2, err)
        self.assertEqual(self.reg.read_bytes(), antes)

    def test_MV03_AC1_papel_fora_da_lista_e_sha_diferente_saem_2(self):
        """T-MV-03: `papel` off the list -> exit 2; a cited file whose sha256 differs -> exit 2; nothing written"""
        for kw in ({"--papel": "pessoa"}, {"--papel": "Builder"}, {"--arquivo": f"evidence/x/a.md={'0' * 64}"}, {"--decisao": "talvez"},
                   {"--arquivo": f"evidence/x/nao-existe.md={'0' * 64}"}):
            rc, _, err = self.registrar(**kw)
            self.assertEqual(rc, 2, (kw, err))
            self.assertEqual(self.linhas(), [], kw)
        for p in ("builder", "revisor", "dono da cadeia", "decisor"):
            self.assertEqual(self.registrar(f"p-{p}", **{"--papel": p})[0], 0)


class TestIndice(BaseMV):
    def hashes(self):
        return registro.hashes_indices(self.lab / "indices")

    def test_MV07_AC3_um_byte_em_indices_muda_so_o_indice(self):
        """T-MV-07: 1 byte changed in a file under `indices/` -> `indice_sha256` changes; a new file only in `cache-consulta/` -> only `cache_consulta_sha256` changes"""
        i0, c0 = self.hashes()
        (self.lab / "indices" / "pagina.json").write_text("q", encoding="utf-8")
        i1, c1 = self.hashes()
        self.assertNotEqual(i1, i0); self.assertEqual(c1, c0)
        (self.lab / "indices" / "cache-consulta" / "novo.json").write_text("n", encoding="utf-8")
        i2, c2 = self.hashes()
        self.assertEqual(i2, i1); self.assertNotEqual(c2, c1)
        (self.lab / "indices" / "outro.json").write_text("o", encoding="utf-8")
        self.assertNotEqual(self.hashes()[0], i2)

    def test_MV08_AC3_formula_do_indice(self):
        """T-MV-08: `indice_sha256` = sha256 of the sorted (relative path, sha256) list of every file except `cache-consulta/`"""
        lista = "".join(f"{rel}\t{hashlib.sha256(c.encode()).hexdigest()}\n" for rel, c in sorted((("pagina.json", "p"), ("sub/x.json", "s"), ("vetor-pagina.json", "v"))))
        self.assertEqual(self.hashes()[0], hashlib.sha256(lista.encode()).hexdigest())
        lista = "".join(f"{rel}\t{hashlib.sha256(c.encode()).hexdigest()}\n" for rel, c in sorted((("cache-consulta/q1.json", "c1"), ("cache-consulta/q2.json", "c2"))))
        self.assertEqual(self.hashes()[1], hashlib.sha256(lista.encode()).hexdigest())

    def test_MV10_AC3_linha_traz_os_hashes_do_indice(self):
        """T-MV-10: the registry line holds the 2 hashes computed from the lab `indices/`"""
        self.assertEqual(self.registrar()[0], 0)
        r = json.loads(self.linhas()[0])
        self.assertEqual((r["indice_sha256"], r["cache_consulta_sha256"]), self.hashes())


class TestEvidencias(unittest.TestCase):
    def test_MV11_AC4_manifesto_acusa_linha_a_mais(self):
        """T-MV-11: `gasto.jsonl` of r2 with 1 extra line -> the manifest comparison fails (changed); an added or removed file also fails"""
        with tempfile.TemporaryDirectory() as t:
            ev = Path(t) / "evidence"
            for n in ("lab-rag/final.md", "lab-rag-r2/gasto.jsonl", "lab-rag-lat/dev-lat.json"):
                (ev / n).parent.mkdir(parents=True, exist_ok=True); (ev / n).write_text(n + "\n", encoding="utf-8")
            m0 = registro.manifesto_evidencias(Path(t))
            self.assertEqual(registro.comparar_manifestos(m0, registro.manifesto_evidencias(Path(t))), [])
            with open(ev / "lab-rag-r2" / "gasto.jsonl", "a", encoding="utf-8") as f:
                f.write("{}\n")
            self.assertEqual(len(registro.comparar_manifestos(m0, registro.manifesto_evidencias(Path(t)))), 1)
            (ev / "lab-rag" / "extra.md").write_text("x", encoding="utf-8")
            self.assertEqual(len(registro.comparar_manifestos(m0, registro.manifesto_evidencias(Path(t)))), 2)


class TestCadeia(BaseMV):
    def test_MV14_AC34_linha_leva_configuracao_e_anterior(self):
        """T-MV-14: each line holds `config_sha256` and `anterior_sha256` (`inicio`, then the sha256 of the bytes of the previous line); `papel` is always one of the roles in `registro.PAPEIS`"""
        for i in ("a", "b", "c"):
            self.assertEqual(self.registrar(i)[0], 0)
        ls = self.linhas(); rs = [json.loads(l) for l in ls]
        self.assertEqual(rs[0]["anterior_sha256"], "inicio")
        self.assertEqual(rs[1]["anterior_sha256"], hashlib.sha256(ls[0]).hexdigest())
        self.assertEqual(rs[2]["anterior_sha256"], hashlib.sha256(ls[1]).hexdigest())
        for r in rs:
            self.assertEqual(r["config_sha256"], sha(self.lab / "metas.json"))
        for r in rs:  # `papel` is a role of the fixed list, never a person's name
            self.assertIn(r["papel"], registro.PAPEIS)
        self.assertIsNone(registro.verificar_cadeia(self.reg))

    def test_MV15_AC34_byte_mudado_na_linha_2_sai_2_com_a_linha_3(self):
        """T-MV-15: 1 byte changed in line 2 of a copy -> `registrar` exits 2, names line 3, file byte for byte equal"""
        for i in ("a", "b", "c"):
            self.assertEqual(self.registrar(i)[0], 0)
        ls = self.linhas(); ls[1] = ls[1].replace(b'"decisao":"recusada"', b'"decisao":"revisao"', 1)
        self.assertNotEqual(ls[1], self.linhas()[1])
        self.reg.write_bytes(b"\n".join(ls) + b"\n")
        antes = self.reg.read_bytes()
        rc, _, err = self.registrar("d")
        self.assertEqual(rc, 2); self.assertIn("linha 3", err)
        self.assertEqual(self.reg.read_bytes(), antes)
        self.assertEqual(registro.verificar_cadeia(self.reg), 3)

    def test_MV16_AC34_linha_apagada_sai_2(self):
        """T-MV-16: 1 line deleted -> exit 2, nothing written"""
        for i in ("a", "b", "c"):
            self.assertEqual(self.registrar(i)[0], 0)
        ls = self.linhas(); del ls[1]
        self.reg.write_bytes(b"\n".join(ls) + b"\n")
        antes = self.reg.read_bytes()
        rc, _, err = self.registrar("d")
        self.assertEqual(rc, 2, err)
        self.assertEqual(self.reg.read_bytes(), antes)

    def test_MV17_AC34_conferir_registro_acusa_a_quebra(self):
        """T-MV-17: `conferir-registro` exits 0 on an intact chain and 2 with the first broken line otherwise"""
        for i in ("a", "b"):
            self.assertEqual(self.registrar(i)[0], 0)
        self.assertEqual(self.run_lab("conferir-registro")[0], 0)
        ls = self.linhas(); ls[0] = ls[0].replace(b'"n":83', b'"n":84', 1)
        self.reg.write_bytes(b"\n".join(ls) + b"\n")
        rc, _, err = self.run_lab("conferir-registro")
        self.assertEqual(rc, 2); self.assertIn("linha 2", err)


class TestConfig(BaseMV):
    def valores(self, caminho):
        d = json.loads(Path(caminho).read_text(encoding="utf-8"))
        return {s: dict(v) for s, v in d.items()}

    def test_MV18_AC35_24_metas_iguais_as_de_antes(self):
        """T-MV-18: the 24 values of `metas.json` equal the ones the 3 modules held before they moved to `metas.json`, 0 differences; the 3 modules expose the same 24 names"""
        self.assertEqual(sum(len(v) for v in METAS_ANTES.values()), 24)
        self.assertEqual(self.valores(RAIZ / "metas.json"), METAS_ANTES)
        import metas, metas_r2, metas_lat
        for mod, sec in ((metas, "metas"), (metas_r2, "metas_r2"), (metas_lat, "metas_lat")):
            for nome, v in METAS_ANTES[sec].items():
                self.assertEqual((getattr(mod, nome), type(getattr(mod, nome))), (v, type(v)), f"{sec}.{nome}")

    def test_MV20_AC35_um_valor_trocado_numa_copia_da_1_diferenca(self):
        """T-MV-20: 1 value changed in a copy of `metas.json` -> 1 difference"""
        d = json.loads((RAIZ / "metas.json").read_text(encoding="utf-8")); d["metas_lat"]["HEDGE_S"] = 1.5
        p = self.base / "metas-copia.json"; p.write_text(json.dumps(d), encoding="utf-8")
        v = self.valores(p)
        dif = [(s, n) for s in METAS_ANTES for n in METAS_ANTES[s] if v[s][n] != METAS_ANTES[s][n]]
        self.assertEqual(dif, [("metas_lat", "HEDGE_S")])


class TestAmbiente(BaseMV):
    def test_MV22_AC36_ambiente_lido_do_processo(self):
        """T-MV-22: `python_versao` and `pypdf_versao` come from the running environment; `requisitos_sha256` is the sha256 of requirements.txt"""
        self.assertEqual(self.registrar()[0], 0)
        r = json.loads(self.linhas()[0])
        self.assertEqual((r["python_versao"], r["pypdf_versao"]), (platform.python_version(), metadata.version("pypdf")))
        self.assertEqual(r["requisitos_sha256"], sha(self.lab / "requirements.txt"))

    def test_MV23_AC36_um_byte_a_mais_em_requirements_muda_o_hash(self):
        """T-MV-23: 1 byte more in a copy of requirements.txt -> `requisitos_sha256` changes"""
        self.assertEqual(self.registrar("a")[0], 0)
        with open(self.lab / "requirements.txt", "a", encoding="utf-8") as f:
            f.write("#")
        self.assertEqual(self.registrar("b")[0], 0)
        a, b = (json.loads(l) for l in self.linhas())
        self.assertNotEqual(a["requisitos_sha256"], b["requisitos_sha256"])

    def test_MV24_AC36_opcao_para_digitar_a_versao_sai_2(self):
        """T-MV-24: a command-line option to type the version -> exit 2, nothing written"""
        for op in ("--python-versao", "--pypdf-versao", "--commit", "--config-sha256", "--ambiente"):
            rc, _, err = self.registrar(**{op: "3.0"})
            self.assertEqual(rc, 2, op)
        self.assertEqual(self.linhas(), [])


if __name__ == "__main__":
    unittest.main()
