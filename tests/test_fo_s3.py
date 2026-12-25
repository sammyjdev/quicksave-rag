"""Spend report: `lab.py relatorio-gasto --livro <file> [--perguntas <n>]` reads a ledger and prints totals, limits and checks."""
import fcntl, hashlib, io, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import gasto, metas_r2  # noqa: E402

EXEMPLO = RAIZ / "exemplos" / "gasto-ficticio.jsonl"
ESTADOS = {"estimada", "estimativa", "reservada", "recusada", "falhou", "fechada"}


def _l(id_, estado, usd_est, slice_="S3", comando="avaliar", modelo="exemplo/embedder", nota="ficticio", **extra):
    d = {"t": "2026-01-31T12:00:00Z", "id": id_, "comando": comando, "slice": slice_, "modelo": modelo,
         "tokens_est": int(round(usd_est * 100000)), "usd_est": usd_est, "estado": estado}
    if nota is not None:
        d["nota"] = nota
    d.update(extra)
    return d


def caso_26():
    """The ledger of the example in the plan: 2 closed, 1 failed, 1 refused."""
    linhas = []
    for cid, est, real, tok in (("c0001", 0.0120, 0.0100, 1000), ("c0002", 0.0250, 0.0200, 1900)):
        linhas += [_l(cid, "estimada", est), _l(cid, "reservada", est),
                   _l(cid, "fechada", est, tokens_api=tok, usd_real=real)]
    linhas += [_l("c0003", "estimada", 0.0050, slice_="S4", comando="indexar", modelo="exemplo/reranker"),
               _l("c0003", "reservada", 0.0050, slice_="S4", comando="indexar", modelo="exemplo/reranker"),
               _l("c0003", "falhou", 0.0050, slice_="S4", comando="indexar", modelo="exemplo/reranker"),
               _l("c0004", "recusada", 0.5000, slice_="S4", comando="final", modelo="exemplo/llm")]
    return linhas


def gravar(pasta, linhas, nome="gasto.jsonl"):
    p = Path(pasta) / nome
    p.write_text("".join(json.dumps(l, ensure_ascii=False) + "\n" for l in linhas), encoding="utf-8")
    return p


def rodar(argv):
    """Runs `lab.main` in this process; returns (code, stdout, stderr)."""
    import lab
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        codigo = lab.main(argv)
    return codigo, out.getvalue(), err.getvalue()


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class TestExemplo(unittest.TestCase):
    def test_FO01_exemplo_no_formato_do_livro_e_marcado(self):
        """T-FO-01: the example ledger has the real format, `exemplo/` models, `"nota": "ficticio"` on every line, and an id ending in each of fechada, falhou, recusada, reservada and estimativa"""
        linhas = gasto.Livro(EXEMPLO).linhas()
        self.assertTrue(linhas)
        ultimo = {}
        for l in linhas:
            self.assertEqual(l.get("nota"), "ficticio", l)
            self.assertIn(l["estado"], ESTADOS, l)
            for k in ("t", "id", "comando", "slice", "usd_est", "estado"):
                self.assertIn(k, l)
            if "modelo" in l:
                self.assertTrue(l["modelo"].startswith("exemplo/"), l)
            ultimo[l["id"]] = l["estado"]
        self.assertLessEqual({"fechada", "falhou", "recusada", "reservada", "estimativa"}, set(ultimo.values()))


class TestRelatorio(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.addCleanup(self._t.cleanup)
        self.d = Path(self._t.name)

    def test_FO02_valores_do_exemplo(self):
        """T-FO-02: c0001 closed 0.0100 (est. 0.0120), c0002 closed 0.0200 (est. 0.0250), c0003 failed est. 0.0050, c0004 refused est. 0.5000 -> total US$ 0.0350; real/estimated 0.811; 5,8% of 0,60, 4,4% of 0,80, 3,5% of 1,00"""
        p = gravar(self.d, caso_26())
        c, out, err = rodar(["relatorio-gasto", "--livro", str(p)])
        self.assertEqual(c, 0, err)
        self.assertIn("total: US$ 0.0350", out)
        self.assertIn("US$ 0.0300 real / 0.0370 estimado = 0.811", out)
        self.assertIn("tokens 2900 real / 3700 estimado = 0.784", out)
        self.assertIn("GASTO_DEV_USD 0,60: 5,8%", out)
        self.assertIn("GASTO_PARADA_USD 0,80: 4,4%", out)
        self.assertIn("TETO_USD 1,00: 3,5%", out)
        for parte in ("por slice:", "por comando:", "por modelo:", "ids por estado:"):
            self.assertIn(parte, out)
        self.assertIn("  S3: US$ 0.0300", out)
        self.assertIn("  S4: US$ 0.0050", out)
        self.assertIn("  recusada: 1 (c0004)", out)
        self.assertIn("  fechada: 2 (c0001, c0002)", out)
        self.assertIn("4 chamadas (10 linhas)", out)

    def test_FO03_total_vem_do_livro_somar(self):
        """T-FO-03: the total is `Livro.somar`, equal to `Livro.gasto()`; each breakdown adds up to it; an id in 3 lines counts once"""
        import relatorio_gasto
        linhas = caso_26()
        r = relatorio_gasto.resumir(linhas)
        self.assertEqual(r["total"], gasto.Livro.somar(linhas))
        self.assertEqual(r["total"], gasto.Livro(gravar(self.d, linhas)).gasto())
        for quebra in ("por_slice", "por_comando", "por_modelo"):
            self.assertLess(abs(sum(r[quebra].values()) - r["total"]), 0.0000005, quebra)
        self.assertEqual(r["chamadas"], 4)
        # no second count: whatever `Livro.somar` says is the total
        original = gasto.Livro.somar
        try:
            gasto.Livro.somar = staticmethod(lambda ls: 12.3456 if len(ls) == len(linhas) else original(ls))
            self.assertEqual(relatorio_gasto.resumir(linhas)["total"], 12.3456)
        finally:
            gasto.Livro.somar = staticmethod(original)

    def test_FO04_limites_lidos_de_metas_r2(self):
        """T-FO-04: the 3 limits come from `metas_r2` (read from `metas.json`), not from the report"""
        import relatorio_gasto
        self.assertEqual(relatorio_gasto.LIMITES, ("GASTO_DEV_USD", "GASTO_PARADA_USD", "TETO_USD"))
        antigo = metas_r2.TETO_USD
        try:
            metas_r2.TETO_USD = 0.07
            c, out, _ = rodar(["relatorio-gasto", "--livro", str(gravar(self.d, caso_26()))])
            self.assertIn("TETO_USD 0,07: 50,0%", out)
        finally:
            metas_r2.TETO_USD = antigo
        m = json.loads((RAIZ / "metas.json").read_text(encoding="utf-8"))["metas_r2"]
        self.assertEqual((m["GASTO_DEV_USD"], m["GASTO_PARADA_USD"], m["TETO_USD"]),
                         (metas_r2.GASTO_DEV_USD, metas_r2.GASTO_PARADA_USD, metas_r2.TETO_USD))

    def test_FO05_por_pergunta(self):
        """T-FO-05: `--perguntas 100` with total 0.0350 -> 0.000350 per question and 0.3500 per 1,000; without it, "não informado" """
        p = gravar(self.d, caso_26())
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(p), "--perguntas", "100"])
        self.assertEqual(c, 0)
        self.assertIn("por pergunta: US$ 0.000350 (100 perguntas); por 1.000 perguntas: US$ 0.3500", out)
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(p)])
        self.assertIn("por pergunta: não informado", out)

    def test_FO06_para_conferir(self):
        """T-FO-06: "Para conferir" counts open reservations, closed without the API count, closed without `usd_real` and unknown states, with up to 10 ids; nothing -> "nenhum" """
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(gravar(self.d, caso_26()))])
        sec = out.split("Para conferir:", 1)[1]
        for nome in ("reserva aberta", "fechada sem contagem da API", "fechada sem usd_real", "estado desconhecido"):
            self.assertIn(f"  {nome}: nenhum", sec)
        linhas = caso_26() + [_l("c0007", "estimada", 0.001), _l("c0007", "reservada", 0.001)]
        linhas += [_l(f"c01{i:02d}", "fechada", 0.001, usd_real=0.001) for i in range(12)]  # no tokens_api
        linhas += [_l("c0200", "fechada", 0.001, tokens_api=10), _l("c0201", "pausada", 0.001)]
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(gravar(self.d, linhas, "b.jsonl"))])
        sec = out.split("Para conferir:", 1)[1]
        self.assertIn("  reserva aberta: 1 (c0007)", sec)
        ids = ", ".join(f"c01{i:02d}" for i in range(10))
        self.assertIn(f"  fechada sem contagem da API: 12 ({ids}, ...)", sec)
        self.assertIn("  fechada sem usd_real: 1 (c0200)", sec)
        self.assertIn("  estado desconhecido: 1 (c0201)", sec)

    def test_FO07_erros_e_saidas(self):
        """T-FO-07: missing or unreadable ledger -> 4 and the message; unknown option, no `--livro` or a bad `--perguntas` -> 2 and `uso:`; 0 files written, ledger sha256 unchanged"""
        p = gravar(self.d, caso_26())
        ruim = self.d / "ruim.jsonl"; ruim.write_text(p.read_text(encoding="utf-8") + '{"id": "c9", "esta', encoding="utf-8")
        antes = {f.name: sha(f) for f in self.d.iterdir()}
        for argv in (["--livro", str(self.d / "nao-existe.jsonl")], ["--livro", str(ruim)], ["--livro", str(self.d)]):
            c, out, err = rodar(["relatorio-gasto"] + argv)
            self.assertEqual(c, 4, argv)
            self.assertIn("livro de gasto ausente ou corrompido", err)
            self.assertNotIn("US$", out)
        for argv in ([], ["--livro"], ["--livro", str(p), "--x"], ["--livro", str(p), "--perguntas", "0"],
                     ["--livro", str(p), "--perguntas", "abc"], ["--livro", str(p), "--perguntas"],
                     ["--livro", str(p), "--base", str(self.d)]):
            c, out, err = rodar(["relatorio-gasto"] + argv)
            self.assertEqual(c, 2, argv)
            self.assertTrue(err.startswith("uso:"), (argv, err))
        self.assertEqual({f.name: sha(f) for f in self.d.iterdir()}, antes)

    def test_FO12_linha_fora_do_formato_e_perguntas_nao_ascii(self):
        """T-FO-12: a line with a field of the wrong type (null or text cost, list id or state, text token count, no id) exits 4 with the message, not a traceback; a `--perguntas` of non-ASCII digits exits 2 with `uso:`"""
        p = gravar(self.d, caso_26())
        c, _, err = rodar(["relatorio-gasto", "--livro", str(p), "--perguntas", "²"])
        self.assertEqual(c, 2)
        self.assertTrue(err.startswith("uso:"), err)
        ruins = {
            "usd_real nulo": _l("c9", "fechada", 0.01, tokens_api=10, usd_real=None),
            "usd_real texto": _l("c9", "fechada", 0.01, tokens_api=10, usd_real="0.01"),
            "id lista": _l(["c9"], "fechada", 0.01, tokens_api=10, usd_real=0.01),
            "estado lista": _l("c9", ["fechada"], 0.01, tokens_api=10, usd_real=0.01),
            "tokens texto": _l("c9", "fechada", 0.01, tokens_api="10", usd_real=0.01),
            "sem id": {k: v for k, v in _l("c9", "fechada", 0.01, usd_real=0.01).items() if k != "id"},
        }
        for nome, linha in ruins.items():
            with self.subTest(caso=nome):
                q = gravar(self.d, caso_26() + [linha], nome="ruim.jsonl")
                antes = sha(q)
                c, out, err = rodar(["relatorio-gasto", "--livro", str(q)])
                self.assertEqual(c, 4)
                self.assertIn("livro de gasto ausente ou corrompido", err)
                self.assertNotIn("US$", out)
                self.assertEqual(sha(q), antes)

    def test_FO08_livro_vazio_e_repetir(self):
        """T-FO-08: a ledger of 0 lines -> exit 0, total 0.0000 and "0 chamadas"; running twice gives the same output"""
        p = self.d / "vazio.jsonl"; p.write_text("", encoding="utf-8")
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(p)])
        self.assertEqual(c, 0)
        self.assertIn("total: US$ 0.0000", out)
        self.assertIn("0 chamadas (0 linhas)", out)
        self.assertIn("sem chamadas fechadas", out)
        p2 = gravar(self.d, caso_26())
        self.assertEqual(rodar(["relatorio-gasto", "--livro", str(p2)]), rodar(["relatorio-gasto", "--livro", str(p2)]))

    def test_FO09_espera_a_trava(self):
        """T-FO-09: while another process writes under the ledger lock, the report waits and reads 0 half lines"""
        p = gravar(self.d, caso_26())
        nova = json.dumps(_l("c0009", "falhou", 0.0010)) + "\n"
        f = open(p, "a", encoding="utf-8")
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(nova[:20]); f.flush()
        res = {}
        t = threading.Thread(target=lambda: res.update(r=subprocess.run(
            [sys.executable, "-I", str(RAIZ / "lab.py"), "relatorio-gasto", "--livro", str(p)],
            capture_output=True, text=True, timeout=60)))
        t.start(); time.sleep(1.0)
        self.assertTrue(t.is_alive(), "the report did not wait for the lock")
        f.write(nova[20:]); f.flush(); fcntl.flock(f, fcntl.LOCK_UN); f.close()
        t.join(60)
        self.assertEqual(res["r"].returncode, 0, res["r"].stderr)
        self.assertIn("total: US$ 0.0360", res["r"].stdout)

    def test_FO10_ficticio(self):
        """T-FO-10: all lines `ficticio` -> first line "DADOS FICTÍCIOS"; only part of them -> exit 2 and 0 totals"""
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(gravar(self.d, caso_26()))])
        self.assertEqual(out.split("\n", 1)[0], "DADOS FICTÍCIOS")
        reais = [{k: v for k, v in l.items() if k != "nota"} for l in caso_26()]
        c, out, _ = rodar(["relatorio-gasto", "--livro", str(gravar(self.d, reais, "r.jsonl"))])
        self.assertEqual(c, 0)
        self.assertNotIn("FICTÍCIOS", out)
        c, out, err = rodar(["relatorio-gasto", "--livro", str(gravar(self.d, caso_26() + reais[:1], "m.jsonl"))])
        self.assertEqual(c, 2)
        self.assertEqual(out, "")
        self.assertIn("mistura", err)

    def test_FO11_clone_limpo_sem_base_sem_chave_sem_rede(self):
        """T-FO-11: from a folder that is not the main checkout, with no `--base`, no key and an empty environment, the command exits 0 and loads no network module"""
        copia = self.d / "clone"; copia.mkdir()
        for f in RAIZ.glob("*.py"):
            shutil.copy(f, copia / f.name)
        shutil.copy(RAIZ / "metas.json", copia / "metas.json")
        prog = ("import sys, runpy; sys.argv = ['lab.py', 'relatorio-gasto', '--livro', sys.argv[1]]; c = None\n"
                "try:\n    runpy.run_path(%r, run_name='__main__')\n"
                "except SystemExit as e:\n    c = e.code\n"
                "rede = sorted(m for m in ('socket', 'urllib.request', 'http.client', 'api_braco', 'api_r2') if m in sys.modules)\n"
                "print('CODIGO', c, 'REDE', rede)\n") % str(copia / "lab.py")
        r = subprocess.run([sys.executable, "-I", "-c", prog, str(EXEMPLO)], capture_output=True, text=True,
                           env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"}, cwd=self.d, timeout=60)
        self.assertIn("CODIGO 0 REDE []", r.stdout, r.stderr)
        self.assertTrue(r.stdout.startswith("DADOS FICTÍCIOS\n"), r.stdout)


if __name__ == "__main__":
    unittest.main()
