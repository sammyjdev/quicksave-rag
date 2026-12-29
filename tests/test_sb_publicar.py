"""Before publishing the data agent: key file mode warning, coherent cache prices, fictitious rehearsal prices,
dated price sources in the tests and the ignore rules for real run files (no paid call, no network)."""
import contextlib, io, json, os, re, subprocess, tempfile, unittest, uuid
from pathlib import Path
from unittest import mock
import agente_dados, comparar_modelos, gasto, modelos_agente
from tests import test_sb_s3
from tests.apoio_sandbox import RAIZ, ContaProcessos, exigir_sandbox

M, C = modelos_agente, comparar_modelos
VAR = "AGENTE_CHAVE_HAIKU_ARQUIVO"


class ChaveAberta(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.chave = "falsa-" + uuid.uuid4().hex
        getattr(M, "_AVISADAS", set()).clear()
        self.addCleanup(lambda: getattr(M, "_AVISADAS", set()).clear())

    def arquivo(self, modo, nome="k.chave"):
        arq = self.dir / nome
        arq.write_text(self.chave + "\n", encoding="utf-8")
        os.chmod(arq, modo)
        return arq

    def ler(self, caminho, envios=2):
        err = io.StringIO()
        with mock.patch.dict(os.environ, {VAR: str(caminho)}), contextlib.redirect_stderr(err):
            k = M.ChaveArquivo(VAR)
            lidas = [k() for _ in range(envios)]
        self.assertEqual(lidas, [self.chave] * envios)
        return [l for l in err.getvalue().splitlines() if l.strip()], err.getvalue()

    def test_SB60_arquivo_0644_avisa_1_vez_sem_caminho_nem_chave(self):
        """T-SB-60: a key file readable by group or others (0644) gives 1 stderr line with the variable and 0600, without path or content, across 2 sends, and the key is still read"""
        arq = self.arquivo(0o644)
        linhas, texto = self.ler(arq)
        self.assertEqual(len(linhas), 1, texto)
        self.assertIn(VAR, linhas[0])
        self.assertIn("0600", linhas[0])
        self.assertNotIn(str(arq), texto)
        self.assertNotIn(arq.name, texto)
        self.assertNotIn(str(self.dir), texto)
        self.assertNotIn(self.chave, texto)

    def test_SB61_arquivo_0600_ou_0400_nao_avisa(self):
        """T-SB-61: modes 0600 and 0400 give 0 warnings"""
        for modo in (0o600, 0o400):
            getattr(M, "_AVISADAS", set()).clear()
            linhas, texto = self.ler(self.arquivo(modo, f"k{modo:o}.chave"))
            self.assertEqual(linhas, [], oct(modo))

    def test_SB62_link_para_arquivo_0644_avisa(self):
        """T-SB-62: a symbolic link to a 0644 file gives 1 warning (the mode of the file it points to counts)"""
        alvo = self.arquivo(0o644)
        link = self.dir / "link.chave"
        link.symlink_to(alvo)
        linhas, texto = self.ler(link)
        self.assertEqual(len(linhas), 1, texto)
        self.assertNotIn(str(alvo), texto)
        self.assertNotIn(str(link), texto)

    def test_SB63_qualquer_bit_de_grupo_ou_outros_avisa(self):
        """T-SB-63: any group or other bit (st_mode & 0o077) warns: 0640, 0604, 0610 and 0601; 1 warning per variable"""
        for modo in (0o640, 0o604, 0o610, 0o601):
            getattr(M, "_AVISADAS", set()).clear()
            linhas, texto = self.ler(self.arquivo(modo, f"k{modo:o}.chave"), envios=1)
            self.assertEqual(len(linhas), 1, oct(modo))


class PrecoCache(unittest.TestCase):
    def precos(self, **troca):
        return gasto.Precos(test_sb_s3.precos(**troca)["modelos"], test_sb_s3.HOJE)

    def test_SB64_leitura_mais_cara_que_entrada_e_gravacao_e_recusada(self):
        """T-SB-64: a cache read price above the higher of input and cache write is refused with GastoError (exit 4); equal to the higher is accepted; `pior_envio` refuses too"""
        mid = M.MODELOS["haiku"][0]
        with self.assertRaises(gasto.GastoError) as e:
            self.precos(haiku={"usd_1m_cache_lido": 0.126}).preco_cache(mid)
        self.assertEqual(e.exception.codigo, 4)
        self.assertEqual(self.precos(haiku={"usd_1m_cache_lido": 0.125}).preco_cache(mid)["lido"], 0.125)
        gid = M.MODELOS["gpt-oss"][0]  # cache write charged as input: the higher is the input price
        with self.assertRaises(gasto.GastoError):
            self.precos(gpt_oss={"usd_1m_cache_lido": 0.34}).preco_cache(gid)
        self.assertEqual(self.precos(gpt_oss={"usd_1m_cache_lido": 0.33}).preco_cache(gid)["lido"], 0.33)
        guarda = mock.Mock(precos=self.precos(haiku={"usd_1m_cache_lido": 0.2}))
        with self.assertRaises(gasto.GastoError):
            M.pior_envio(guarda, "haiku")

    def test_SB65_perguntar_com_leitura_incoerente_sai_com_4_sem_envio(self):
        """T-SB-65: `perguntar` with an incoherent cache read price exits 4 with 0 sends, 0 processes and the ledger byte for byte the same"""
        exigir_sandbox(self)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        pasta = Path(d.name)
        livro, precos, arq = pasta / "gasto-agente.jsonl", pasta / "precos-agente.json", pasta / "k.chave"
        antes = (json.dumps({"t": "x", "id": "c0001", "estado": "fechada", "usd_real": 0.01}) + "\n").encode()
        livro.write_bytes(antes)
        precos.write_text(json.dumps(test_sb_s3.precos(haiku={"usd_1m_cache_lido": 0.2})), encoding="utf-8")
        arq.write_text("falsa-" + uuid.uuid4().hex, encoding="utf-8")
        os.chmod(arq, 0o600)
        envio = test_sb_s3.Envio(test_sb_s3.ok_anthropic("x"))
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(M, "enviador", lambda: envio), mock.patch.dict(os.environ, {VAR: str(arq)}), \
                mock.patch.object(gasto, "hoje_sp", lambda: test_sb_s3.HOJE), ContaProcessos() as c:
            rc = agente_dados.main([test_sb_s3.TOTAL, "--modelo", "haiku", "--livro", str(livro), "--precos", str(precos)], out, err)
        self.assertEqual(rc, 4, err.getvalue())
        self.assertEqual(envio.chamadas, [])
        self.assertEqual(livro.read_bytes(), antes)
        self.assertEqual([cmd for cmd in c.cmds if "bwrap" not in " ".join(cmd)], [])


FONTES = {  # nickname: the source as in the sandbox plan's facts, read 2026-12-26
    "deepseek": ("https://deepinfra.com/pricing", "https://docs.deepinfra.com/chat/prompt-cache-retention.md"),
    "luna": ("openrouter.ai",),
    "haiku": ("platform.claude.com",),
    "gpt-oss": ("https://console.groq.com/docs/prompt-caching", "https://console.groq.com/docs/rate-limits"),
    "gemini": ("https://ai.google.dev/gemini-api/docs/pricing", "https://ai.google.dev/gemini-api/docs/caching"),
}


class PrecosPublicos(unittest.TestCase):
    def test_SB66_precos_do_ensaio_diferentes_dos_reais(self):
        """T-SB-66: each of the 5 rehearsal models has an (input, output) pair different from the real price read on 2026-12-26"""
        self.assertEqual(set(C.PRECOS_ENSAIO), set(test_sb_s3.TABELA))
        for ap, linha in test_sb_s3.TABELA.items():
            self.assertNotEqual(tuple(C.PRECOS_ENSAIO[ap][:2]), tuple(linha[2:4]), ap)

    def test_SB67_ensaio_tem_precos_coerentes(self):
        """T-SB-67: the rehearsal prices pass `preco_cache` for every model"""
        p = gasto.Precos(C.precos_ensaio("2026-12-26")["modelos"], "2026-12-26")
        for ap in C.PRECOS_ENSAIO:
            p.preco_cache(M.MODELOS[ap][0])

    def test_SB68_cada_preco_real_dos_testes_tem_data_e_fonte(self):
        """T-SB-68: each real price line in test_sb_s3.py and test_sb_s4.py has the date 2026-12-26 and its source beside it, and 0 mentions of a plan"""
        for nome, padrao in (("test_sb_s3.py", r'^\s+"{ap}": \("'), ("test_sb_s4.py", r'^\s+"{ap}": \(\d')):
            texto = (RAIZ / "tests" / nome).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\bplan(o|'s|s)?\b", texto, re.IGNORECASE), nome)
            for ap, fontes in FONTES.items():
                linhas = [l for l in texto.splitlines() if re.match(padrao.format(ap=re.escape(ap)), l)]
                self.assertEqual(len(linhas), 1, (nome, ap))
                self.assertIn("2026-12-26", linhas[0], (nome, ap))
                for f in fontes:
                    self.assertIn(f, linhas[0], (nome, ap))


def _git(*args):
    return subprocess.run(["git", "-C", str(RAIZ), *args], capture_output=True, text=True)


class Ignorados(unittest.TestCase):
    def test_SB69_gitignore_cobre_os_nomes_de_dado_real(self):
        """T-SB-69: .gitignore ignores ledger, run, price, record and key file names, not the fictitious example ledger, and 0 tracked files are ignored"""
        ignorados = ["gasto-agente.jsonl", "gasto.jsonl", "sub/gasto-real.jsonl", "rodada-1.json", "rodada-1/x.md",
                     "precos-agente.json", "registro.jsonl", "a.chave"]
        for nome in ignorados:
            self.assertEqual(_git("check-ignore", "-q", "--no-index", nome).returncode, 0, nome)
        self.assertEqual(_git("check-ignore", "-q", "--no-index", "exemplos/gasto-ficticio.jsonl").returncode, 1)
        r = _git("ls-files", "-ci", "--exclude-standard")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")


def _ler(nome):
    return (RAIZ / nome).read_text(encoding="utf-8")


ANTIGAS = {  # file: sentences that were false for the data agent and must not come back
    "README.md": ("They read three variables from the process environment, and nothing else:",),
    "NOTICE.md": ("Models named in this package, with the license on the model card",),
    "threat-model.md": ("every file named below is in that commit", "the key is read only from the process environment",
                        "which has every file named below except"),
    "docs/plans/sandbox.md": ("The paid runs, which wait for their own go.",),
}
COMPARATIVO = "The comparison between the real models is not published here: it waits for more data."
RELEITURA = "2026-12-28"  # date of the re-read of the data agent section; change it here when the section is re-read


# criterion 7: a suite count, a pull request number, a branch name, a score out of 20 or a paid run result
CRITERIO_7 = r"(?i)\b\d{2,} (?:tests?|testes?)\b|\bPR ?#\d+|showcase/package-\d|\b\d+ ?/ ?20\b|resultado de rodada paga|paid run result"


class TextosPublicos(unittest.TestCase):
    def test_SB70_frases_antigas_nao_voltam(self):
        """T-SB-70: the old sentences of README.md:147, NOTICE.md:3, threat-model.md:3 and 13 and docs/plans/sandbox.md:34 are gone"""
        for nome, frases in ANTIGAS.items():
            texto = _ler(nome)
            for f in frases:
                self.assertNotIn(f, texto, nome)

    def test_SB71_textos_novos_dizem_o_que_o_agente_faz(self):
        """T-SB-71: the README names the agent's key file and its 0600 mode, the threat model dates the re-read of the data agent and names its key file in row 5, and NOTICE limits the license table to the search lab"""
        readme, tm, notice = _ler("README.md"), _ler("threat-model.md"), _ler("NOTICE.md")
        for trecho in ("AGENTE_CHAVE_<APELIDO>_ARQUIVO", "0600", ".chave", "--pedir-chaves", "modelos_agente.py"):
            self.assertIn(trecho, readme)
        linha3 = tm.splitlines()[2]
        self.assertIn("data agent", linha3)
        self.assertIn(RELEITURA, linha3)
        self.assertIn("rows 1 to 8 except `leitor_isolado.py` and `modelos_agente.py`", linha3)
        linha5 = next(l for l in tm.splitlines() if l.startswith("| 5 | secrets |"))
        self.assertIn("AGENTE_CHAVE_<APELIDO>_ARQUIVO", linha5)
        self.assertIn("modelos_agente.py", linha5)
        self.assertIn("search lab", notice.splitlines()[2])
        self.assertIn("the search lab has no sandbox", _ler("docs/overview.md"))
        self.assertIn("falta de sandbox no lab de busca", _ler("docs/resumo.md"))

    def test_SB72_frase_do_comparativo_uma_vez_sem_numero(self):
        """T-SB-72: the README says once that the comparison of the real models is not published, with 0 numbers, 0 winner and 0 costs"""
        readme = _ler("README.md")
        self.assertEqual(readme.count(COMPARATIVO), 1)
        frase = re.search(r"[^.:]*comparison between the real models[^.]*\.", readme)  # the sentence as the README has it
        self.assertIsNotNone(frase)
        self.assertIsNone(re.search(r"\d", frase.group(0)))
        paragrafo = next(p for p in readme.split("\n\n") if COMPARATIVO in p)
        self.assertIsNone(re.search(r"(?i)winner|vencedor|venceu|US\$|\$ ?\d", paragrafo))

    def test_SB73_md_sem_pacote_7_nem_esforco(self):
        """T-SB-73: no `.md` of the repository mentions the reasoning comparison option or a later package"""
        for md in sorted(RAIZ.rglob("*.md")):
            if {".git", ".venv", "modelos", "indices"} & set(md.relative_to(RAIZ).parts):
                continue
            texto = md.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"--comparar-esforco|(?i:package[- ]7|pacote 7)", texto), str(md.relative_to(RAIZ)))
            self.assertIsNone(re.search(CRITERIO_7, texto), str(md.relative_to(RAIZ)))

    def test_SB74_chave_do_agente_fora_do_paragrafo_da_busca(self):
        """T-SB-74: the README's paragraph on the search commands' variables does not hold the agent's key file, and the agent's paragraph says the program warns only about the mode"""
        readme = _ler("README.md")
        busca = next(p for p in readme.split("\n\n") if "read three variables from the process environment" in p)
        self.assertNotIn("AGENTE_CHAVE_<APELIDO>_ARQUIVO", busca)
        agente = next(p for p in readme.split("\n\n") if "AGENTE_CHAVE_<APELIDO>_ARQUIVO" in p)
        self.assertIn("the program warns only about the mode", agente)

    def test_SB75_notice_diz_id_e_apelido(self):
        """T-SB-75: NOTICE says, in English and in Portuguese, that the data agent's models are named by their API id or by the short name the code gives them"""
        linhas = _ler("NOTICE.md").splitlines()
        self.assertIn("by their API id or by the short name the code gives them", linhas[2])
        resumo = next(l for l in linhas if l.startswith("Resumo em português"))
        self.assertIn("pelo id da API ou pelo apelido do código", resumo)


if __name__ == "__main__":
    unittest.main()
