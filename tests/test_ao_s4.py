"""Daily server readings: `lab.py relatorio-operacao --serie <csv>` turns a daily series into signals for a person to look at."""
import ast, csv, hashlib, io, os, shutil, subprocess, sys, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

EXEMPLO = RAIZ / "exemplos" / "operacao-ficticia.csv"
COLUNAS = ["data", "turno_parado_min", "memoria_disponivel_pct", "cpu_some_avg60", "fila_total", "oom_kill",
           "inicios_servico", "nota"]


def _linha(dia, turno=0.0, mem=60.0, cpu=1.0, fila=0, oom=0, inicios=0, nota="ficticio"):
    return [dia, turno, mem, cpu, fila, oom, inicios, nota]


def caso_37():
    """Readings from 01 to 10 January without the 4th; each rule is outside on exactly one day."""
    dias = [f"2026-01-{d:02d}" for d in range(1, 11) if d != 4]
    linhas = [_linha(d) for d in dias]
    linhas[1][1] = 45.0      # 02: stopped turn
    linhas[2][2] = 25.0      # 03: memory below 30 only
    linhas[3][2] = 15.0      # 05: memory below 30 and 20
    linhas[4][3] = 4.0       # 06: CPU pressure at the limit
    linhas[5][4] = 2         # 07: queue
    linhas[6][5] = 1         # 08: out of memory
    linhas[7][6] = 1         # 09: service started again
    return linhas


def gravar(pasta, linhas, nome="serie.csv", colunas=COLUNAS):
    p = Path(pasta) / nome
    with p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(colunas)
        w.writerows(linhas)
    return p


def rodar(argv):
    import operacao
    out, err = io.StringIO(), io.StringIO()
    codigo = operacao.main(argv, out, err)
    return codigo, out.getvalue(), err.getvalue()


def _sha_pasta(pasta):
    h = hashlib.sha256()
    for f in sorted(Path(pasta).rglob("*")):
        h.update(str(f.relative_to(pasta)).encode())
        if f.is_file():
            h.update(f.read_bytes())
    return h.hexdigest()


class TestRegras(unittest.TestCase):
    def test_AO01_limites_exatos(self):
        """T-AO-01: each rule at its exact limit: 30.0 min in, 30.1 out; memory 20.0% only outside the 30% rule; CPU 4.0 out"""
        import operacao
        self.assertEqual((operacao.TURNO_PARADO_MAX_MIN, operacao.MEMORIA_BAIXA_PCT, operacao.MEMORIA_CRITICA_PCT,
                          operacao.CPU_PRESSAO, operacao.FILA_MAX, operacao.OOM_MAX, operacao.INICIOS_MAX),
                         (30, 30, 20, 4, 0, 0, 0))
        r = {x.nome: x for x in operacao.REGRAS}
        self.assertEqual(list(r), ["turno parado > 30 min", "memória disponível < 30%", "memória disponível < 20%",
                                   "pressão de CPU >= 4", "fila > 0", "falta de memória (OOM) > 0",
                                   "reinício do serviço > 0"])
        turno, m30, m20, cpu = (r["turno parado > 30 min"], r["memória disponível < 30%"],
                                r["memória disponível < 20%"], r["pressão de CPU >= 4"])
        self.assertFalse(turno.fora(30.0)); self.assertTrue(turno.fora(30.1))
        self.assertTrue(m30.fora(20.0)); self.assertFalse(m20.fora(20.0)); self.assertTrue(m20.fora(19.9))
        self.assertFalse(m30.fora(30.0)); self.assertTrue(m30.fora(29.9))
        self.assertTrue(cpu.fora(4.0)); self.assertFalse(cpu.fora(3.99))
        for nome in ("fila > 0", "falta de memória (OOM) > 0", "reinício do serviço > 0"):
            self.assertFalse(r[nome].fora(0)); self.assertTrue(r[nome].fora(1))


class TestRelatorio(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def test_AO02_relatorio_por_regra_e_dias_sem_leitura(self):
        """T-AO-02: for each rule, days outside over days read and the minimum, median and maximum; the missing day is listed; the report ends with what the daily reading cannot see and the read-only line"""
        p = gravar(self.d, caso_37())
        codigo, out, err = rodar(["--serie", str(p)])
        self.assertEqual(codigo, 0, err)
        linhas = out.splitlines()
        self.assertEqual(linhas[0], "DADOS FICTÍCIOS")
        self.assertIn(f"série: serie.csv (sha256 {hashlib.sha256(p.read_bytes()).hexdigest()})", linhas)
        self.assertIn("9 dias lidos, de 2026-01-01 a 2026-01-10", linhas)
        self.assertIn("dias sem leitura: 1 (04)", linhas)
        for esperado in ("  turno parado > 30 min: 1/9 dias (02); mínimo 0, mediana 0, máximo 45",
                         "  memória disponível < 30%: 2/9 dias (03, 05); mínimo 15, mediana 60, máximo 60",
                         "  memória disponível < 20%: 1/9 dias (05); mínimo 15, mediana 60, máximo 60",
                         "  pressão de CPU >= 4: 1/9 dias (06); mínimo 1, mediana 1, máximo 4",
                         "  fila > 0: 1/9 dias (07); mínimo 0, mediana 0, máximo 2",
                         "  falta de memória (OOM) > 0: 1/9 dias (08); mínimo 0, mediana 0, máximo 1",
                         "  reinício do serviço > 0: 1/9 dias (09); mínimo 0, mediana 0, máximo 1"):
            self.assertIn(esperado, linhas)
        i = linhas.index("O que a leitura diária não vê:")
        self.assertGreaterEqual(len(linhas) - i, 4)
        self.assertEqual(linhas[-1], "Somente leitura: 0 alertas, 0 ações")

    def test_AO03_decimal_com_virgula_e_mediana_par(self):
        """T-AO-03: values print with a decimal comma; an even count takes the mean of the 2 middle values"""
        linhas = [_linha("2026-01-01", mem=10.6, cpu=4.97), _linha("2026-01-02", mem=63.4, cpu=0.61)]
        codigo, out, _ = rodar(["--serie", str(gravar(self.d, linhas))])
        self.assertEqual(codigo, 0)
        self.assertIn("  memória disponível < 20%: 1/2 dias (01); mínimo 10,6, mediana 37, máximo 63,4", out.splitlines())
        self.assertIn("  pressão de CPU >= 4: 1/2 dias (01); mínimo 0,61, mediana 2,79, máximo 4,97", out.splitlines())
        self.assertIn("dias sem leitura: 0", out.splitlines())

    def test_AO04_somente_leitura_e_sem_rede(self):
        """T-AO-04: `operacao.py` imports nothing of network or `subprocess`, has no call that writes, and the command leaves the series and its folder unchanged"""
        t = ast.parse((RAIZ / "operacao.py").read_text(encoding="utf-8"))
        proibidos = {"socket", "urllib", "http", "requests", "httpx", "subprocess", "api_braco", "api_r2"}
        escreve = {"open", "write_text", "write_bytes", "mkdir", "unlink", "rename", "replace", "touch", "rmdir"}
        for n in ast.walk(t):
            if isinstance(n, ast.Import):
                self.assertFalse({a.name.split(".")[0] for a in n.names} & proibidos)
            elif isinstance(n, ast.ImportFrom):
                self.assertNotIn((n.module or "").split(".")[0], proibidos)
            elif isinstance(n, ast.Call):
                nome = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
                self.assertNotIn(nome, escreve)
        p = gravar(self.d, caso_37())
        antes = _sha_pasta(self.d)
        self.assertEqual(rodar(["--serie", str(p)])[0], 0)
        self.assertEqual(_sha_pasta(self.d), antes)

    def test_AO05_entrada_errada_sai_com_2_e_linha(self):
        """T-AO-05: missing file, missing column, repeated date or a value that is not a number exit 2 with the line number and print no count; only the header exits 0 with 0 days read"""
        casos = {
            "faltando": (None, None),
            "coluna": (COLUNAS[:-2] + ["nota"], "linha 1"),
            "repetida": (None, "linha 5"),
            "texto": (None, "linha 3"),
            "curta": (None, "linha 2"),
        }
        for nome, (colunas, linha) in casos.items():
            with self.subTest(caso=nome):
                d = self.d / nome; d.mkdir()
                base = [_linha("2026-01-01"), _linha("2026-01-02"), _linha("2026-01-03")]
                if nome == "faltando":
                    p = d / "nada.csv"
                elif nome == "coluna":
                    p = gravar(d, [l[:6] + l[7:] for l in base], colunas=colunas)
                elif nome == "repetida":
                    p = gravar(d, base + [_linha("2026-01-02")])
                elif nome == "texto":
                    base[1][2] = "muito"
                    p = gravar(d, base)
                else:
                    base[0] = base[0][:4]
                    p = gravar(d, base)
                antes = _sha_pasta(d)
                codigo, out, err = rodar(["--serie", str(p)])
                self.assertEqual(codigo, 2)
                self.assertEqual(out, "")
                self.assertTrue(err.startswith("erro: "), err)
                if linha:
                    self.assertIn(linha, err)
                self.assertEqual(_sha_pasta(d), antes)
        so = gravar(self.d, [])
        codigo, out, _ = rodar(["--serie", str(so)])
        self.assertEqual(codigo, 0)
        self.assertIn("0 dias lidos", out.splitlines())
        self.assertNotIn("DADOS FICTÍCIOS", out)
        self.assertEqual(out.splitlines()[-1], "Somente leitura: 0 alertas, 0 ações")

    def test_AO06_uso_errado(self):
        """T-AO-06: no `--serie`, an unknown option or `--base` exit 2 with the `uso:` line"""
        for argv in ([], ["--serie"], ["--outra", "x"], ["--base", "x", "--serie", "y"]):
            with self.subTest(argv=argv):
                codigo, out, err = rodar(argv)
                self.assertEqual(codigo, 2)
                self.assertEqual(out, "")
                self.assertTrue(err.startswith("uso: lab.py relatorio-operacao --serie <arquivo>"), err)

    def test_AO07_mistura_de_ficticio_e_real(self):
        """T-AO-07: a series where only some lines are marked `ficticio` exits 2 and prints no count"""
        linhas = caso_37()
        linhas[3][7] = ""
        codigo, out, err = rodar(["--serie", str(gravar(self.d, linhas))])
        self.assertEqual(codigo, 2)
        self.assertEqual(out, "")
        self.assertIn("mistura", err)
        linhas = [l[:7] + ["medido"] for l in caso_37()]
        codigo, out, _ = rodar(["--serie", str(gravar(self.d, linhas, nome="real.csv"))])
        self.assertEqual(codigo, 0)
        self.assertNotIn("DADOS FICTÍCIOS", out)

    def test_AO10_valor_nao_finito_negativo_ou_com_sublinhado(self):
        """T-AO-10: a reading of `nan`, `inf`, `-inf`, a negative number or a number written with `_` is not a valid number: exit 2 with the line and no count"""
        for valor in ("nan", "NaN", "inf", "-inf", "-5", "1_0"):
            with self.subTest(valor=valor):
                d = self.d / f"v{len(list(self.d.iterdir()))}"; d.mkdir()
                base = [_linha("2026-01-01"), _linha("2026-01-02"), _linha("2026-01-03")]
                base[1][2] = valor
                p = gravar(d, base)
                antes = _sha_pasta(d)
                codigo, out, err = rodar(["--serie", str(p)])
                self.assertEqual(codigo, 2)
                self.assertEqual(out, "")
                self.assertTrue(err.startswith("erro: "), err)
                self.assertIn("linha 3", err)
                self.assertEqual(_sha_pasta(d), antes)


class TestExemplo(unittest.TestCase):
    def test_AO08_serie_ficticia(self):
        """T-AO-08: the example series has 30 dates, 1 missing day, at least 1 day outside each rule, and `ficticio` on every line"""
        import operacao
        with EXEMPLO.open(encoding="utf-8", newline="") as f:
            linhas = list(csv.DictReader(f))
        self.assertEqual(list(linhas[0]), COLUNAS)
        datas = sorted(date.fromisoformat(l["data"]) for l in linhas)
        self.assertEqual(len(datas), 30)
        self.assertEqual(len(set(datas)), 30)
        self.assertEqual((datas[-1] - datas[0]).days + 1, 31)
        self.assertTrue(all(l["nota"] == "ficticio" for l in linhas))
        for regra in operacao.REGRAS:
            with self.subTest(regra=regra.nome):
                self.assertGreaterEqual(sum(regra.fora(float(l[regra.coluna])) for l in linhas), 1)
        codigo, out, err = rodar(["--serie", str(EXEMPLO)])
        self.assertEqual(codigo, 0, err)
        self.assertEqual(out.splitlines()[0], "DADOS FICTÍCIOS")
        self.assertIn("dias sem leitura: 1", out)

    def test_AO09_clone_limpo_sem_base_sem_chave_sem_rede(self):
        """T-AO-09: from a folder that is not the main checkout, with no `--base`, no key and an empty environment, `lab.py relatorio-operacao` exits 0 and loads no network module"""
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        copia = d / "clone"; copia.mkdir()
        for f in RAIZ.glob("*.py"):
            shutil.copy(f, copia / f.name)
        shutil.copy(RAIZ / "metas.json", copia / "metas.json")
        prog = ("import sys, runpy; sys.argv = ['lab.py', 'relatorio-operacao', '--serie', sys.argv[1]]; c = None\n"
                "try:\n    runpy.run_path(%r, run_name='__main__')\n"
                "except SystemExit as e:\n    c = e.code\n"
                "rede = sorted(m for m in ('socket', 'urllib.request', 'http.client', 'api_braco', 'api_r2', 'subprocess') if m in sys.modules)\n"
                "print('CODIGO', c, 'REDE', rede)\n") % str(copia / "lab.py")
        r = subprocess.run([sys.executable, "-I", "-c", prog, str(EXEMPLO)], capture_output=True, text=True,
                           env={"PATH": os.environ.get("PATH", ""), "LANG": "C.UTF-8"}, cwd=d, timeout=60)
        self.assertIn("CODIGO 0 REDE []", r.stdout, r.stderr)
        self.assertTrue(r.stdout.startswith("DADOS FICTÍCIOS\n"), r.stdout)


if __name__ == "__main__":
    unittest.main()
