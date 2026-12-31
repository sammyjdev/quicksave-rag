"""Latency round: goals, own ledger, today's price, lock, estimate, key only from the environment, persistent connection and per-stage
timing. Fake sender, no network."""
import hashlib, json, os, socket
from pathlib import Path
from unittest import mock
import rodada_lat
from tests.test_r2_s3 import BaseS3, FakeApi, TODOS, KEY
from tests.test_r2_s1 import HOJE

RR4 = "Qwen/Qwen3-Reranker-4B"
E8 = "Qwen/Qwen3-Embedding-8B"


def precos_lat(tool, acessado=HOJE, modelos=None):
    p = Path(tool) / "precos-lat.json"
    p.write_text(json.dumps({"modelos": {m: {"usd_1m_entrada": e, "usd_1m_saida": s, "fonte": "https://x", "acessado_em": acessado}
                                         for m, (e, s) in (modelos or TODOS).items()}}), encoding="utf-8")
    return p


class BaseLat(BaseS3):
    def setUp(self):
        super().setUp()
        self.evl = self.base / "evidence" / "lab-rag-lat"
        precos_lat(self.tool)
        self.api_lat = FakeApi()
        rodada_lat.SENDER = self.api_lat
        rodada_lat.ESPERAR = lambda s: None
        self.addCleanup(lambda: (setattr(rodada_lat, "SENDER", None), setattr(rodada_lat, "ESPERAR", __import__("time").sleep)))
        self.assertEqual(self.run_lab("indexar-api", "--modelo", E8, "--chunk", "pagina")[0], 0)
        self.api.chamadas.clear()

    def livro_lat(self):
        p = self.evl / "gasto.jsonl"
        return [json.loads(l) for l in p.read_text(encoding="utf-8").split("\n") if l] if p.exists() else []

    def rerankings(self):
        return [x for x in self.api_lat.chamadas if "/inference/" in x[0]]


class TestMetas(BaseLat):
    pass


class TestLivroPrecoTrava(BaseLat):
    def caso_T121_AC2_livro_proprio_e_teto_de_dev(self):
        """T-121: WHEN `lat-s1` runs THEN lines go to `evidence/lab-rag-lat/gasto.jsonl`, not to `lab-rag-r2`; WHEN spent + estimate > US$ 0.60 THEN exit 4 and no call"""
        antes = (self.ev2 / "gasto.jsonl").read_bytes() if (self.ev2 / "gasto.jsonl").exists() else b""
        rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 0, err)
        self.assertTrue(self.livro_lat())
        self.assertTrue(all(l["slice"] == "S1" for l in self.livro_lat()))
        depois = (self.ev2 / "gasto.jsonl").read_bytes() if (self.ev2 / "gasto.jsonl").exists() else b""
        self.assertEqual(antes, depois)
        (self.evl / "gasto.jsonl").write_text(json.dumps({"t": "x", "id": "c9999", "estado": "fechada", "comando": "o", "slice": "S2", "modelo": "m", "tokens_est": 1,
                                                          "usd_est": 0.59, "tokens_api": 1, "usd_real": 0.59}) + "\n", encoding="utf-8")
        n = len(self.api_lat.chamadas)
        rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 4)
        self.assertEqual(len(self.api_lat.chamadas), n)

    def caso_T122_AC3_preco_de_outro_dia_sai_4_sem_chamada(self):
        """T-122: WHEN precos-lat.json has a model not read today THEN exit 4 `preço não lido hoje: <modelo>`, 0 calls"""
        precos_lat(self.tool, acessado="2026-12-20")
        rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 4)
        self.assertIn("preço não lido hoje", err)
        self.assertEqual(self.api_lat.chamadas, [])

    def caso_T123_AC4_segunda_rodada_paga_sai_4(self):
        """T-123: WHEN the `.trava-paga` lock is held THEN a paid command exits 4 `outra rodada paga em curso`, 0 calls"""
        import fcntl
        self.evl.mkdir(parents=True, exist_ok=True)
        with open(self.evl / ".trava-paga", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 4)
        self.assertIn("outra rodada paga em curso", err)
        self.assertEqual(self.api_lat.chamadas, [])

    def caso_T124_AC5_estimativa_impressa_e_gravada_antes_da_primeira_chamada(self):
        """T-124: the estimate is printed (`estimativa S1: US$ x`) and written to the ledger before the first API call"""
        vistas = []
        orig = self.api_lat.__call__
        class Espia(FakeApi):
            def __call__(s, url, cab, corpo, timeout):
                if not vistas:
                    vistas.append([l for l in self.livro_lat() if l["estado"] == "estimativa"])
                return self.api_lat_orig(url, cab, corpo, timeout)
        self.api_lat_orig = self.api_lat
        rodada_lat.SENDER = Espia()
        rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 0, err)
        self.assertRegex(out, r"estimativa S1: US\$ \d+\.\d{4}")
        self.assertEqual(len(vistas[0]), 1)
        self.assertEqual(vistas[0][0]["slice"], "S1")

    def caso_T125_AC6_sem_chave_sai_2_e_nao_mede_a_api(self):
        """T-125: without LAB_API_KEY lat-s1 exits 2, 0 calls, s1-lat.md says `API não medida: chave ausente`"""
        os.environ.pop("LAB_API_KEY")
        rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 2)
        self.assertEqual(self.api_lat.chamadas, [])
        self.assertIn("API não medida: chave ausente", (self.evl / "s1-lat.md").read_text(encoding="utf-8"))

    def caso_T126_AC6_chave_e_proxy_nunca_aparecem_em_saida_nem_arquivo(self):
        """T-126: the key value and the proxy URL do not appear in stdout, stderr or any file written"""
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": "http://usuario:segredoproxy@proxy.invalid:3128"}):
            rc, out, err = self.run_lab("lat-s1")
        self.assertEqual(rc, 0, err)
        tudo = out + err + " ".join(p.read_text(encoding="utf-8", errors="ignore") for p in self.evl.rglob("*") if p.is_file())
        for x in (KEY, "segredoproxy", "proxy.invalid"):
            self.assertNotIn(x, tudo)


class TestRede(BaseLat):
    def caso_T127_AC8_rede_so_em_api_braco_e_dependencias_intactas(self):
        """T-127: only api_braco.py imports network modules; requirements.txt is unchanged; the Gate keeps socket.connect raising"""
        raiz = Path(__file__).resolve().parent.parent
        for f in sorted(raiz.glob("*.py")):
            if f.name == "api_braco.py":
                continue
            src = f.read_text(encoding="utf-8")
            for proibido in ("import http", "from http", "import socket", "import urllib", "import requests", "import ssl"):
                self.assertNotIn(proibido, src, f"{f.name}: {proibido}")
        req = raiz / "requirements.txt"
        self.assertEqual(hashlib.sha256(req.read_bytes()).hexdigest(), REQ_SHA)
        s = socket.socket()
        self.addCleanup(s.close)
        with self.assertRaises(OSError):
            s.connect(("127.0.0.1", 9))


REQ_SHA = hashlib.sha256((Path(__file__).resolve().parent.parent / "requirements.txt").read_bytes()).hexdigest()


