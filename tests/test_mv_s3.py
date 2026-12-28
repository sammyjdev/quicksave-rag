"""Reproduction: `lab.py reproduzir-dev` at US$ 0.
Fake data in a temporary folder and a fake embedder; the only reads outside it are the real evidence files, read-only. No network."""
import hashlib, json, os, shutil, socket, subprocess, sys, textwrap, unittest
from pathlib import Path
from unittest import mock

import embed, perguntas, rodada2, rodada_lat, registro
import ganho as ganho_mod
from relatorio import pct
from tests.test_r2_s2 import BaseR2
from tests.test_s4_vetor import FakeEmb
from tests.test_mv_s1 import RAIZ, sha

BRACOS = ["base", "llm:local:hibrido", "emb:Qwen/Qwen3-Embedding-0.6B:vetor", "emb:Qwen/Qwen3-Embedding-0.6B:hibrido",
          "emb:Qwen/Qwen3-Embedding-4B:vetor", "emb:Qwen/Qwen3-Embedding-4B:hibrido", "emb:Qwen/Qwen3-Embedding-8B:vetor",
          "emb:Qwen/Qwen3-Embedding-8B:hibrido", "emb:BAAI/bge-m3:vetor", "emb:BAAI/bge-m3:hibrido", "llm:Qwen/Qwen3-Embedding-8B:hibrido",
          "rr:Qwen/Qwen3-Reranker-0.6B:10", "rr:Qwen/Qwen3-Reranker-0.6B:20", "rr:Qwen/Qwen3-Reranker-4B:10", "rr:Qwen/Qwen3-Reranker-4B:20",
          "rr:Qwen/Qwen3-Reranker-8B:10", "rr:Qwen/Qwen3-Reranker-8B:20"]
ESCOLHIDO = "rr:Qwen/Qwen3-Reranker-4B:20"
ARM_LAT = "rr:Qwen/Qwen3-Reranker-4B:20:pagina:hedge"
SPY_VAR = "LAB_API_KEY"


def ponto(v):
    t = f"{round(v * 100, 1):.1f}".replace(".", ",")
    return ("+" + t) if round(v * 100, 1) > 0 else t


class BaseS3(BaseR2):
    def setUp(self):
        super().setUp()
        embed.FACTORY = lambda modelos: FakeEmb()
        self.addCleanup(lambda: setattr(embed, "FACTORY", None))
        os.environ.pop(SPY_VAR, None)
        self.r1(False); self.perguntas_r2(); self.gravar_sha_r2()
        self.assertEqual(self.run_lab("indexar", "--chunk", "pagina", "--busca", "hibrido")[0], 0)
        self.assertEqual(self.run_lab("avaliar-r2", "--braco", "base")[0], 0)
        self.lab = self.base / "tools" / "lab-rag"
        shutil.copy(RAIZ / "metas.json", self.lab / "metas.json")
        (self.lab / "requirements.txt").write_text("pypdf==5.1.0\n", encoding="utf-8")
        (self.lab / "modelos").mkdir(exist_ok=True)
        self.reg = self.lab / "registro.jsonl"
        self.saida = self.base / "saida-repro"
        self.dev = self.ev2 / "dev-r2.json"
        self.ev_l = self.base / "evidence" / "lab-rag-lat"; self.ev_l.mkdir(parents=True, exist_ok=True)

    def montar(self, flip_base=(), tabela_errada=None, cache_flip=(2,), apagar_cache=()):
        """dev-r2.json with the 17 arms (base with `flip_base` positions set to 0), tables s2 to s5, the r2 line in the registry, dev-lat.json and the cache."""
        base_res = json.loads(self.dev.read_text(encoding="utf-8"))["base"]
        todos = {}
        for i, b in enumerate(BRACOS):
            res = [dict(r) for r in base_res["perguntas"]]
            if b != "base" and b != ESCOLHIDO:
                for r in res[:i]:
                    r["hit"] = 0
            if b == "base":
                for j in flip_base:
                    res[j]["hit"] = 0
            todos[b] = {"perguntas": res, "ram": 1000, "gasto_usd": 0.0}
        self.dev.write_text(json.dumps(todos, ensure_ascii=False, indent=1), encoding="utf-8")
        grupos = {"s2-r2-base.md": [b for b in BRACOS if b == "base"], "s3-r2-embed.md": [b for b in BRACOS if b.startswith("emb:")],
                  "s4-r2-chunker.md": [b for b in BRACOS if b.startswith("llm:")],
                  "s5-r2-rerank.md": [b for b in BRACOS if b.startswith("rr:")] + ["emb:Qwen/Qwen3-Embedding-8B:vetor"]}
        for nome, arms in grupos.items():
            linhas = ["# tabela", "", "| braço | n | hit@5 | IC |", "|---|---|---|---|"]
            for a in arms:
                res = todos[a]["perguntas"]; v = sum(r["hit"] for r in res) / len(res)
                if tabela_errada == a:
                    v += 0.012
                linhas.append(f"| {len(res)} | {pct(v)} | [0,0%; 1,0%] |" if a == "base" else f"| {a} | {len(res)} | {pct(v)} | [0,0%; 1,0%] |")
            linhas += ["", "| braço | língua | n | hit@5 |", "|---|---|---|---|", "| x | en | 33 | 50,0% |"]
            (self.ev2 / nome).write_text("\n".join(linhas) + "\n", encoding="utf-8")
        b, c = [r["hit"] for r in todos["base"]["perguntas"]], [r["hit"] for r in todos[ESCOLHIDO]["perguntas"]]
        g, lo, hi = ganho_mod.bootstrap(b, c)
        self.ganho = (round(g * 100, 1), round(lo * 100, 1), round(hi * 100, 1))
        registro.anexar(self.lab, self.base, {
            "id": "r2", "split": "final", "n": 100, "braco": ESCOLHIDO, "hit5": "95/100", "decisao": "aceita", "papel": "builder",
            "dev": {"n": 83, "base_hit5": f"{sum(b)}/83", "hit5": f"{sum(c)}/83",
                    "ganho": {"valor": self.ganho[0], "lo": self.ganho[1], "hi": self.ganho[2], "semente": 20261221}},
            "arquivos": {"evidence/lab-rag-r2/dev-r2.json": sha(self.dev)}}, historico=True)
        # level 3: latency cache of the s5 arm + dev-lat.json with the stored `hit`
        paginas = perguntas.carregar_paginas(self.base / "corpus-rpg")
        qs = rodada2.perguntas_dev83(self.ev, self.ev2)
        cache = self.lab / "indices" / "cache-consulta"; cache.mkdir(parents=True, exist_ok=True)
        frio = []
        for k, q in enumerate(qs):
            ouro = perguntas.ouro(q["ancora"], paginas)
            hit = 0 if k in cache_flip else 1
            outras = [p for p in sorted(paginas) if p not in ouro][:9]
            rank = ([list(ouro[0])] + [list(p) for p in outras]) if hit else [list(p) for p in outras]
            f = cache / (rodada_lat.chave_cache(ARM_LAT, q["pergunta"]) + ".json")
            if k not in apagar_cache:
                f.write_text(json.dumps({"ranking": rank}), encoding="utf-8")
            frio.append({"id": q["id"], "lingua": q["lingua"], "hit": hit, "mrr": 0.5, "t": 1.0})
        lat = {"1o:local": {"perguntas": frio}, f"s5:frio:{ARM_LAT}": {"perguntas": frio}, f"s5:quente:{ARM_LAT}": {"perguntas": frio}}
        (self.ev_l / "dev-lat.json").write_text(json.dumps(lat), encoding="utf-8")

    def repro(self, *extra):
        return self.run_lab("reproduzir-dev", "--saida", str(self.saida), *extra)

    def arvore(self, ignorar=()):
        r = {}
        for p in sorted(self.base.rglob("*")):
            if p.is_file() and not any(i in p.parts for i in ignorar):
                s = p.stat(); r[p.relative_to(self.base).as_posix()] = (s.st_size, s.st_mtime_ns)
        return r


class TestNiveis(BaseS3):
    def test_MV38_AC12_nivel1_17_de_17_e_ganho(self):
        """T-MV-38: level 1 recomputes the hit@5 of the 17 arms from the stored hits against the tables of s2-r2 to s5-r2 (17 of 17 with 0,0) and the base->chosen gain"""
        self.montar(flip_base=(3, 9))
        rc, out, err = self.repro()
        self.assertEqual(rc, 0, err)
        self.assertIn("nivel 1: 17 de 17 com diferença 0,0", out)
        self.assertRegex(out, r"(?m)^commit: \S+$")
        g = self.ganho
        self.assertIn(f"ganho base -> {ESCOLHIDO}: refeito {ponto(g[0] / 100)} [{ponto(g[1] / 100)}; {ponto(g[2] / 100)}], registrado "
                      f"{ponto(g[0] / 100)} [{ponto(g[1] / 100)}; {ponto(g[2] / 100)}], diferença 0,0", out)
        self.assertEqual(sum(1 for l in out.splitlines() if l.startswith("  ") and "diferença 0,0" in l), 17)

    def test_MV39_AC12_tabela_com_1_diferenca_conta_1(self):
        """T-MV-39: one table value changed by 1.2 points -> level 1 says 16 of 17 and names the arm"""
        self.montar(tabela_errada="emb:BAAI/bge-m3:vetor")
        rc, out, _ = self.repro()
        self.assertEqual(rc, 0)
        self.assertIn("nivel 1: 16 de 17 com diferença 0,0", out)
        self.assertIn("emb:BAAI/bge-m3:vetor: refeito", out)
        self.assertIn("M-2: nao", out)

    def test_MV40_AC12_sha_do_dev_diferente_do_registro_sai_2_sem_escrever(self):
        """T-MV-40: IF dev-r2.json differs from the sha256 on the r2 line THEN exit 2 and nothing under `--saida`"""
        self.montar()
        d = json.loads(self.dev.read_text(encoding="utf-8")); d["base"]["perguntas"][0]["hit"] ^= 1
        self.dev.write_text(json.dumps(d), encoding="utf-8")
        rc, _, err = self.repro()
        self.assertEqual(rc, 2); self.assertIn("sha256", err); self.assertFalse(self.saida.exists())

    def test_MV41_AC12_nivel2_base_refeito(self):
        """T-MV-41: level 2 rebuilds base locally: `base refeito x/83, registrado 64/83, itens diferentes k`, with ids, paired difference and IC when k > 0"""
        self.montar()
        _, out, _ = self.repro()
        self.assertIn("base refeito 83/83, registrado 83/83, itens diferentes 0", out)
        self.assertNotIn("diferença pareada", out)
        self.montar_outra = None

    def test_MV42_AC12_nivel2_com_k_maior_que_zero(self):
        """T-MV-42: 2 stored base hits turned to 0 -> `base refeito 83/83, registrado 81/83, itens diferentes 2`, ids, paired difference and its IC"""
        self.montar(flip_base=(3, 9))
        _, out, _ = self.repro()
        self.assertIn("base refeito 83/83, registrado 81/83, itens diferentes 2", out)
        ids = [q["id"] for q in rodada2.perguntas_dev83(self.ev, self.ev2)]
        self.assertIn(f"ids: {ids[3]}, {ids[9]}", out)
        g, lo, hi = ganho_mod.bootstrap([0 if i in (3, 9) else 1 for i in range(83)], [1] * 83)
        self.assertIn(f"diferença pareada (refeito - registrado): {ponto(g)} [{ponto(lo)}; {ponto(hi)}]", out)
        self.assertIn("M-2: sim" if lo <= 0 <= hi else "M-2: nao", out)

    def test_MV43_AC12_nivel3_cache_de_latencia(self):
        """T-MV-43: level 3 recomputes hit@5 of the cached latency arm from `indices/cache-consulta/` against `s5:frio` in dev-lat.json"""
        self.montar(cache_flip=(2, 5))
        _, out, _ = self.repro()
        self.assertIn(f"nivel 3: cache de latência ({ARM_LAT}): hit@5 refeito 81/83, s5:frio 81/83, itens diferentes 0", out)

    def test_MV44_AC12_nivel3_cache_ausente_ou_diferente_conta(self):
        """T-MV-44: a question with no cache file, or whose cached hit differs from `s5:frio`, counts as a different item"""
        self.montar(apagar_cache=(4,))
        _, out, _ = self.repro()
        self.assertIn("itens diferentes 1", out.split("nivel 3:")[1])

    def test_MV45_AC12_nao_refeito_a_us_0_para_cada_outro_braco(self):
        """T-MV-45: one line `nao refeito a US$ 0: <motivo>` for every other arm, the accepted r2 arm included"""
        self.montar()
        _, out, _ = self.repro()
        ls = [l for l in out.splitlines() if l.startswith("nao refeito a US$ 0:")]
        self.assertTrue(any(f"nao refeito a US$ 0: rerank pela API, sem cache [{ESCOLHIDO}]" == l for l in ls), ls)
        for b in BRACOS:
            if b != "base":
                self.assertEqual(sum(1 for l in ls if l.endswith(f"[{b}]")), 1, b)
        self.assertFalse(any(l.endswith("[base]") for l in ls))
        self.assertEqual(len(ls), 16 + 2)  # 16 r2 arms + `1o:local` and `s5:quente` from the latency round


class TestSomenteLeitura(BaseS3):
    def test_MV46_AC13_sem_chave_sem_rede_e_so_escreve_em_saida(self):
        """T-MV-46: with a fake key variable and a socket that fails, `reproduzir-dev` exits 0, never reads the variable, makes 0 connections, leaves `gasto.jsonl`, `indices/` and `modelos/` as they were and writes only under `--saida`"""
        self.montar()
        gasto = self.ev2 / "gasto.jsonl"; gasto.write_text('{"id":"x"}\n', encoding="utf-8")
        (self.lab / "modelos" / "m@1").mkdir(); (self.lab / "modelos" / "m@1" / "w.bin").write_bytes(b"w")
        antes = self.arvore()
        leituras, conexoes = [], []

        class Spy(dict):
            def __getitem__(s, k):
                if k == SPY_VAR: leituras.append(k)
                return super().__getitem__(k)
            def get(s, k, d=None):
                if k == SPY_VAR: leituras.append(k)
                return super().get(k, d)
            def __contains__(s, k):
                if k == SPY_VAR: leituras.append(k)
                return super().__contains__(k)
        env = Spy(os.environ); env[SPY_VAR] = "chave-falsa-do-teste"

        def falha(*a, **k):
            conexoes.append(a); raise OSError("sem rede no teste")
        with mock.patch.object(os, "environ", env), mock.patch.object(socket.socket, "connect", falha), \
                mock.patch.object(socket, "create_connection", falha), mock.patch.object(socket, "getaddrinfo", falha):
            rc, out, err = self.repro()
        self.assertEqual(rc, 0, err)
        self.assertEqual(leituras, []); self.assertEqual(conexoes, [])
        depois = self.arvore()
        novos = {k for k in depois if k not in antes}
        self.assertTrue(novos and all(k.startswith("saida-repro/") for k in novos), novos)
        self.assertEqual({k: v for k, v in depois.items() if k in antes}, antes)  # nothing changed, not even in `indices/`, `modelos/`, `gasto.jsonl`

    def test_MV47_AC13_a_fonte_nao_toca_na_variavel_da_chave(self):
        """T-MV-47: the source of reproducao.py never names the key variable nor reads os.environ"""
        src = (RAIZ / "reproducao.py").read_text(encoding="utf-8")
        self.assertNotIn(SPY_VAR, src); self.assertNotIn("environ", src); self.assertNotIn("getenv", src)

    def test_MV48_AC12_chave_do_cache_igual_a_do_rodada_lat(self):
        """T-MV-48: the cache key `reproducao.py` reads is the one `rodada_lat` writes"""
        import reproducao
        self.assertEqual(reproducao.chave_cache("a:b", "uma pergunta?"), rodada_lat.chave_cache("a:b", "uma pergunta?"))


class TestM2Tempo(unittest.TestCase):
    def test_MV49_AC14_regra_do_m2(self):
        """T-MV-49: M-2 `sim` when level 1 has 0 differences and level 2 has k = 0 or an IC that includes 0; else `nao` with the reason"""
        import reproducao
        self.assertEqual(reproducao.m2(0, 0, None), "M-2: sim")
        self.assertEqual(reproducao.m2(0, 2, (0.024, 0.0, 0.06)), "M-2: sim")  # k = 2, CI [0.0; +6.0] includes 0
        self.assertTrue(reproducao.m2(1, 0, None).startswith("M-2: nao: "))
        self.assertTrue(reproducao.m2(0, 3, (0.05, 0.04, 0.09)).startswith("M-2: nao: "))  # CI does not include 0

    def test_MV50_AC15_acima_de_15_min_grava_a_linha_e_nao_falha(self):
        """T-MV-50: IF the run takes more than 15 min THEN the minutes and the line `tempo acima do palpite de 15 min` are recorded, and exit stays 0"""
        import reproducao
        self.assertIn("tempo acima do palpite de 15 min", reproducao.linha_tempo(16.2))
        self.assertIn("16,2 min", reproducao.linha_tempo(16.2))
        self.assertNotIn("tempo acima", reproducao.linha_tempo(3.0))
        self.assertIn("3,0 min", reproducao.linha_tempo(3.0))


class TestTempoNoComando(BaseS3):
    def test_MV51_AC15_comando_imprime_minutos_e_sai_0_com_relogio_lento(self):
        """T-MV-51: with a clock that says 16 minutes passed, the command prints the minutes and the line, and exits 0"""
        import reproducao
        self.montar()
        t = iter([0.0, 16 * 60.0, 16 * 60.0, 16 * 60.0])
        with mock.patch.object(reproducao, "RELOGIO", lambda: next(t)):
            rc, out, _ = self.repro()
        self.assertEqual(rc, 0)
        self.assertIn("16,0 min", out); self.assertIn("tempo acima do palpite de 15 min", out)


def _unshare_funciona():
    try:
        return subprocess.run(["unshare", "--user", "--map-root-user", "--net", "true"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class TestRedeFechada(BaseS3):
    def test_MV52_AC40_K3_dentro_de_namespace_de_rede_so_com_loopback(self):
        """T-MV-52: reproduzir-dev on the test data inside a network namespace with loopback only -> exit 0 and 0 successful outside connections (skipped, never passed, when unshare fails)"""
        if not _unshare_funciona():
            self.skipTest("unshare --user --map-root-user --net não funciona neste ambiente")
        self.montar()
        script = textwrap.dedent(f"""
            import sys, json, socket
            sys.path.insert(0, {str(RAIZ)!r})
            import embed, lab
            from tests.test_s4_vetor import FakeEmb
            embed.FACTORY = lambda m: FakeEmb()
            rc = lab.main(["reproduzir-dev", "--saida", {str(self.saida)!r}], base={str(self.base)!r})
            ok = 0
            for n in (0x01010101, 0x08080808, 0x09090909):  # 3 public resolvers, as integers: the tree holds no address literal
                ip = socket.inet_ntoa(n.to_bytes(4, "big"))
                try:
                    socket.create_connection((ip, 53), timeout=1).close(); ok += 1
                except OSError:
                    pass
            print(json.dumps({{"rc": rc, "fora": ok}}))
        """)
        r = subprocess.run(["unshare", "--user", "--map-root-user", "--net", sys.executable, "-I", "-c", script], capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(res, {"rc": 0, "fora": 0})
        self.assertTrue((self.saida / "reproducao-dev.md").exists())


if __name__ == "__main__":
    unittest.main()
