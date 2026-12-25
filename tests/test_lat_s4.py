"""Latency round: parallel batches and duplicate request. Fake sender, no network."""
import json, threading, time
from unittest import mock
import metas_lat, rodada_lat
from tests.test_lat_s1 import BaseLat, RR4
from tests.test_lat_s3 import entrada
from tests.test_r2_s3 import FakeApi


class Lento(FakeApi):
    """Rerank: the 1st call of each question/batch pair is slow; counts how many are in flight at the same time."""
    def __init__(self, demora=0.0, so_a_primeira=False):
        super().__init__()
        self.demora, self.so_a_primeira = demora, so_a_primeira
        self.lock = threading.Lock()
        self.voo = self.max_voo = 0
        self.visto = set()
        self.threads = set()

    def __call__(self, url, cab, corpo, timeout):
        if "/inference/" not in url:
            return super().__call__(url, cab, corpo, timeout)
        c = json.loads(corpo)
        with self.lock:
            self.voo += 1
            self.max_voo = max(self.max_voo, self.voo)
            self.threads.add(threading.get_ident())
            chave = (c["queries"][0], tuple(c["documents"]))
            primeira = chave not in self.visto
            self.visto.add(chave)
            self.chamadas.append((url, cab, c))
        try:
            if self.demora and (primeira or not self.so_a_primeira):
                time.sleep(self.demora)
            return 200, {"scores": [float(len(d) % 7) for d in c["documents"]], "input_tokens": 10 * len(c["documents"])}
        finally:
            with self.lock:
                self.voo -= 1


class TestS4(BaseLat):
    def gravar_base(self):
        self.evl.mkdir(parents=True, exist_ok=True)
        base = {f"rr:{RR4}:20:pagina": entrada(80, 0.9), f"rr:{RR4}:10:trecho": entrada(81, 0.4), f"rr:{RR4}:5:trecho": entrada(70, 0.1)}
        (self.evl / "dev-lat.json").write_text(json.dumps(base), encoding="utf-8")

    def test_T139_AC17_lotes2_divide_em_duas_metades_e_junta_na_ordem(self):
        """T-139: `lotes2` sends the K candidates as 2 halves at the same time, merges the scores in input order (same ranking as 1 request), never more than 4 in flight"""
        api = Lento(demora=0.02)
        rodada_lat.SENDER = api
        self.assertEqual(self.run_lab("avaliar-lat", "--braco", f"rr:{RR4}:10:corte")[0], 0)
        um = [c[2]["documents"] for c in api.chamadas if "/inference/" in c[0]]
        api2 = Lento(demora=0.02)
        rodada_lat.SENDER = api2
        self.assertEqual(self.run_lab("avaliar-lat", "--braco", f"rr:{RR4}:10:corte:lotes2")[0], 0)
        d2 = [c[2]["documents"] for c in api2.chamadas if "/inference/" in c[0]]
        self.assertEqual(len(d2), 2 * len(um))
        self.assertLessEqual(api2.max_voo, metas_lat.EM_VOO_MAX)
        self.assertGreaterEqual(api2.max_voo, 2)
        self.assertEqual(len(api2.threads) >= 2, True)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        a, b = d[f"rr:{RR4}:10:corte"], d[f"rr:{RR4}:10:corte:lotes2"]
        self.assertEqual([r["hit"] for r in a["perguntas"]], [r["hit"] for r in b["perguntas"]])
        self.assertTrue(all(len(x) <= 5 for x in d2))

    def test_T140_AC18_pedido_duplicado_depois_de_hedge_s_usa_a_primeira_e_registra_os_dois(self):
        """T-140: IF no answer after HEDGE_S THEN 1 identical duplicate is sent, the first answer wins, both are booked with the winner's input_tokens, hedge `sim`; a fast answer sends no duplicate"""
        api = Lento(demora=0.3, so_a_primeira=True)
        rodada_lat.SENDER = api
        with mock.patch.object(metas_lat, "HEDGE_S", 0.05):
            rc, out, err = self.run_lab("avaliar-lat", "--braco", f"rr:{RR4}:5:corte:hedge")
        self.assertEqual(rc, 0, err)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        res = d[f"rr:{RR4}:5:corte:hedge"]["perguntas"]
        # the first 2 questions already went through the warm-up (the fake answers a repeated request fast): no hedge
        self.assertTrue(all(r["hedge"] == "sim" and r["chamadas"] == 3 for r in res[2:]))  # 1 embedding + the request and its duplicate
        n = len([c for c in api.chamadas if "/inference/" in c[0]])
        self.assertEqual(n, 2 * 2 + 2 + 2 * 81)
        fech = [l for l in self.livro_lat() if l["estado"] == "fechada" and l.get("modelo") == RR4]
        self.assertEqual(len(fech), n)
        self.assertTrue(all(l["tokens_api"] == 10 * 5 for l in fech))

    def test_T141_AC18_resposta_rapida_nao_duplica(self):
        """T-141: a request answered before HEDGE_S sends no duplicate and records hedge `não`"""
        api = Lento()
        rodada_lat.SENDER = api
        with mock.patch.object(metas_lat, "HEDGE_S", 5.0):
            self.assertEqual(self.run_lab("avaliar-lat", "--braco", f"rr:{RR4}:5:corte:hedge")[0], 0)
        self.assertEqual(len([c for c in api.chamadas if "/inference/" in c[0]]), 85)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        self.assertTrue(all(r["hedge"] == "não" for r in d[f"rr:{RR4}:5:corte:hedge"]["perguntas"]))

    def test_T142_AC19_s4_mede_3_bracos_sobre_o_de_menor_p95_que_passa(self):
        """T-142: `lat-s4` takes the lowest-p95 arm with hit >= 79/83 and pt >= 46/50 (`4B:10:trecho`, not the faster one that fails quality) and measures `lotes2`, hedge and `lotes2+hedge`; s4-lat.md shows the hedged share"""
        self.gravar_base()
        rc, out, err = self.run_lab("lat-s4")
        self.assertEqual(rc, 0, err)
        d = json.loads((self.evl / "dev-lat.json").read_text(encoding="utf-8"))
        novos = [f"rr:{RR4}:10:trecho:lotes2", f"rr:{RR4}:10:trecho:hedge", f"rr:{RR4}:10:trecho:lotes2:hedge"]
        for n in novos:
            self.assertEqual(len(d[n]["perguntas"]), 83, n)
        t = (self.evl / "s4-lat.md").read_text(encoding="utf-8")
        for x in ("hedge", "lotes2", "p50 / p95", "4B:10:trecho".replace("4B", "Qwen/Qwen3-Reranker-4B")):
            self.assertIn(x, t)
        self.assertTrue(t.rstrip().endswith("veredito: humano"))

    def test_T143_AC19_sem_base_que_passe_sai_2(self):
        """T-143: with no arm passing hit/pt in dev-lat.json lat-s4 exits 2 and calls nothing"""
        self.evl.mkdir(parents=True, exist_ok=True)
        (self.evl / "dev-lat.json").write_text(json.dumps({f"rr:{RR4}:10:trecho": entrada(60, 0.1)}), encoding="utf-8")
        self.assertEqual(self.run_lab("lat-s4")[0], 2)
        self.assertEqual(self.api_lat.chamadas, [])
