"""Lab RAG: command line. Only reads arguments and calls the modules."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # python -I does not put the script folder on the path

DEFAULT_BASE = Path(__file__).resolve().parent.parent.parent  # two folders above `tools/lab-rag`
PASTA = Path(__file__).resolve().parent
PRINCIPAL = DEFAULT_BASE / "tools" / "lab-rag"  # the main checkout; any other folder needs --base


def _opcao(argv, nome):
    return argv[argv.index(nome) + 1] if nome in argv and argv.index(nome) + 1 < len(argv) else None


def _tirar_base(argv):
    """Removes `--base <pasta>` from argv; returns (argv without it, folder or None, requested). With no value: requested and folder None."""
    if "--base" not in argv:
        return argv, None, False
    i = argv.index("--base")
    valor = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
    return argv[:i] + argv[i + 2 if valor is not None else i + 1:], valor, True


def _usa_llm(cmd, argv):
    """None: the command may run without the API. False: it needs `LAB_API_BASE` and `LAB_API_KEY`. True: also `LAB_LLM_MODELO`."""
    if cmd in ("chunk-llm", "fumaca-api"):
        return True
    if cmd in ("indexar-api", "lat-s2", "lat-s3", "lat-s4", "lat-s5", "avaliar-lat", "final-lat"):
        return False
    if cmd == "avaliar-r2" and (_opcao(argv, "--braco") or "").startswith(("emb:", "rr:", "llm:")):
        return False
    return None


def main(argv, base=None):
    argv = list(argv)
    if argv[:1] == ["relatorio-gasto"]:  # reads only the ledger it is given: no --base, no key, no network
        import relatorio_gasto
        return relatorio_gasto.main(argv[1:], sys.stdout, sys.stderr)
    if argv[:1] == ["relatorio-operacao"]:  # reads only the series it is given: no --base, no key, no network
        import operacao
        return operacao.main(argv[1:], sys.stdout, sys.stderr)
    if argv[:1] == ["perguntar"]:  # the data agent: the code it gets runs only in the sandbox; no --base
        import agente_dados
        return agente_dados.main(argv[1:], sys.stdout, sys.stderr)
    if argv[:1] == ["comparar-modelos"]:  # the 5 models on 20 questions; --ensaio uses fake senders; no --base
        import comparar_modelos
        return comparar_modelos.main(argv[1:], sys.stdout, sys.stderr)
    argv, pasta, pediu = _tirar_base(argv)
    if pediu:
        if pasta is None or not Path(pasta).is_dir():
            print("erro: --base precisa de uma pasta que exista", file=sys.stderr)
            return 2
        base = pasta
    elif base is None and PASTA != PRINCIPAL:
        print("erro: fora do checkout principal: use --base <pasta>", file=sys.stderr)
        return 2
    import ingest, perguntas, rodada2, avaliacao, ram, embed, s5, gitcheck, gasto, estimar, registro, portao
    if argv[:1] != ["reproduzir-dev"]:  # `reproduzir-dev` loads no lab network module
        import api_r2, api_braco, chunker, rerank_r2, final_r2
    # `registro.jsonl` lives in the checkout where lab.py runs; only main(argv, base=...) without --base, used by the tests, points to `<base>/tools/lab-rag`
    raiz_lab = PASTA if pediu or not base else Path(base) / "tools" / "lab-rag"
    base = Path(base) if base else DEFAULT_BASE
    corpus = base / "corpus-rpg"
    ev = base / "evidence" / "lab-rag"
    ferramenta = base / "tools" / "lab-rag"
    cmd = argv[0] if argv else ""
    try:
        llm = _usa_llm(cmd, argv)
        if llm is not None:  # the API contract is checked before any file, price or connection
            api_braco.ambiente(llm=llm)
        if cmd == "ingerir":
            ingest.ingerir(corpus, ev)
        elif cmd == "amostra":
            if "--fechar" in argv:
                ingest.fechar_amostra(ev)
            else:
                ingest.amostra(corpus, ev)
        elif cmd == "sortear":
            perguntas.sortear(corpus, ev)
        elif cmd == "conferir-perguntas":
            resumo, sha = perguntas.conferir(corpus, ev)
            print(resumo)
            print(f"sha256 {sha}")
        elif cmd == "amostra-revisor":
            if "--fechar" in argv:
                print(perguntas.fechar_revisor(ev))
            else:
                perguntas.amostra_revisor(ev)
        elif cmd == "indexar":
            n = avaliacao.indexar(corpus, ferramenta, _opcao(argv, "--chunk"), _opcao(argv, "--busca") or "bm25")
            print(f"indexado: {n} chunks")
        elif cmd == "avaliar":
            outs = avaliacao.avaliar(corpus, ev, ferramenta, base, _opcao(argv, "--split"), _opcao(argv, "--busca") or "bm25", _opcao(argv, "--chunk"), "--rerank" in argv)
            for o in outs:
                print(f"gravado {o}")
        elif cmd == "responder":
            for o in s5.responder(corpus, ev, ferramenta, base, _opcao(argv, "--split"), _opcao(argv, "--busca") or "bm25", _opcao(argv, "--chunk"), "--rerank" in argv):
                print(f"gravado {o}")
        elif cmd == "escolher":
            e = s5.escolher_cmd(ev, ferramenta)
            print(f"escolha: {e['chunk']}+{e['busca']}{' + rerank' if e['rerank'] else ''} (hit@5 do dev {e['hit5'] * 100:.1f}%); faça o commit de escolha.json")
        elif cmd == "final":
            print(f"gravado {s5.final(corpus, ev, ferramenta, base)}")
        elif cmd == "estimar":
            sl = _opcao(argv, "--slice")
            if sl not in estimar.FATIAS:
                raise perguntas.PerguntasError("--slice precisa ser S3, S4, S5 ou S6")
            precos = gasto.carregar_precos(ferramenta / "precos-r2.json")
            brutas = list(perguntas._paginas_brutas(corpus).values())
            if not brutas:
                raise perguntas.PerguntasError(f"estimar: nenhuma página em {corpus}: precisa do seu próprio corpus")
            st = estimar.estatisticas(brutas)
            linhas, total = estimar.FATIAS[sl](st, precos)
            print(estimar.relatorio(sl, linhas, total))
        elif cmd == "sortear-r2":
            ev1, ev2 = rodada2.pastas(base)
            rodada2.sortear_r2(corpus, ev1, ev2)
        elif cmd == "conferir-r2":
            ev1, ev2 = rodada2.pastas(base)
            resumo, sha = rodada2.conferir_r2(corpus, ev1, ev2)
            print(resumo)
            print(f"sha256 {sha}")
        elif cmd == "amostra-revisor-r2":
            ev1, ev2 = rodada2.pastas(base)
            if "--fechar" in argv:
                print(rodada2.fechar_revisor_r2(ev2))
            else:
                rodada2.amostra_revisor_r2(ev2)
        elif cmd == "fumaca-api":
            ev1, ev2 = rodada2.pastas(base)
            print(f"gravado {api_r2.fumaca(corpus, ev1, ev2, ferramenta, base)}")
        elif cmd == "indexar-api":
            ev1, ev2 = rodada2.pastas(base)
            n = api_r2.indexar_api(corpus, ev1, ev2, ferramenta, base, _opcao(argv, "--modelo"), _opcao(argv, "--chunk"))
        elif cmd == "chunk-llm":
            ev1, ev2 = rodada2.pastas(base)
            chunker.chunk_llm(corpus, ev1, ev2, ferramenta, base)
        elif cmd == "escolher-r2":
            ev1, ev2 = rodada2.pastas(base)
            e = final_r2.escolher(ev2, ferramenta)
            print(f"escolha: {e['braco']} (pontuação do dev {e['pontuacao_dev']:.4f}); faça o commit de escolha-r2.json")
        elif cmd == "final-r2":
            ev1, ev2 = rodada2.pastas(base)
            print(f"gravado {final_r2.final_r2(corpus, ev1, ev2, ferramenta, base)}")
        elif cmd == "avaliar-r2":
            ev1, ev2 = rodada2.pastas(base)
            braco = _opcao(argv, "--braco") or ""
            if braco == "base":
                print(f"gravado {rodada2.avaliar_base(corpus, ev1, ev2, ferramenta, base, _opcao(argv, '--split'))}")
            elif braco.startswith("emb:"):
                print(f"gravado {api_r2.avaliar_emb(corpus, ev1, ev2, ferramenta, base, braco, _opcao(argv, '--split'))}")
            elif braco.startswith("rr:"):
                print(f"gravado {rerank_r2.avaliar_rr(corpus, ev1, ev2, ferramenta, base, braco, _opcao(argv, '--split'))}")
            elif braco.startswith("llm:"):
                print(f"gravado {chunker.avaliar_llm(corpus, ev1, ev2, ferramenta, base, braco, _opcao(argv, '--split'))}")
            else:
                raise perguntas.PerguntasError("--braco: base, emb:<modelo>:vetor|hibrido ou llm:<embedder>:hibrido ou rr:<reranker>:<K>")
        elif cmd == "lat-s1":
            import rodada_lat
            print(f"gravado {rodada_lat.lat_s1(base)}")
        elif cmd in ("lat-s2", "lat-s3", "lat-s4", "lat-s5"):
            import rodada_lat
            print(f"gravado {getattr(rodada_lat, cmd.replace('-', '_'))(base)}")
        elif cmd == "avaliar-lat":
            import rodada_lat
            print(f"gravado {rodada_lat.avaliar_lat(base, _opcao(argv, '--braco') or '', _opcao(argv, '--conexao') or 'persistente', '--cache' in argv)}")
        elif cmd == "escolher-lat":
            import final_lat
            final_lat.escolher_lat(base)
        elif cmd == "final-lat":
            import final_lat
            print(f"gravado {final_lat.final_lat(base)}")
        elif cmd == "registrar":
            print(registro.registrar_cmd(raiz_lab, base, argv[1:]))
        elif cmd == "portao":
            texto, codigo = portao.portao_cmd(raiz_lab, base, argv[1:])
            print(texto)
            return codigo
        elif cmd == "reproduzir-dev":
            import reproducao
            saida = _opcao(argv, "--saida")
            if not saida:
                raise registro.RegistroError("reproduzir-dev: falta --saida <pasta>")
            print(reproducao.reproduzir(raiz_lab, base, ferramenta, saida))
        elif cmd == "conferir-registro":
            print(registro.conferir_cmd(raiz_lab, base))
        elif cmd == "ganho":
            if len(argv) < 3 or argv[1].startswith("--") or argv[2].startswith("--"):
                raise perguntas.PerguntasError("uso: lab.py ganho <braço a> <braço b> [--split dev]")
            print(avaliacao.ganho(ev, argv[1], argv[2], _opcao(argv, "--split")))
        else:
            print("uso: lab.py perguntar|comparar-modelos|relatorio-gasto|relatorio-operacao|ingerir|amostra|sortear|conferir-perguntas|amostra-revisor|sortear-r2|conferir-r2|amostra-revisor-r2|avaliar-r2|fumaca-api|indexar-api|chunk-llm|escolher-r2|final-r2|lat-s1|lat-s2|lat-s3|lat-s4|lat-s5|avaliar-lat|escolher-lat|final-lat|indexar|avaliar|ganho|responder|escolher|final|estimar|registrar|conferir-registro|portao|reproduzir-dev", file=sys.stderr)
            return 2
    except gasto.GastoError as e:
        print(f"erro: {e}", file=sys.stderr)
        return e.codigo
    except registro.RegistroError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    except ram.RamError as e:
        print(f"erro: {e}", file=sys.stderr)
        return 3
    except (ingest.IngestError, perguntas.PerguntasError, embed.ModeloError) as e:
        print(f"erro: {e}", file=sys.stderr)
        return 2
    except FileNotFoundError as e:  # data that is not in the repository: a message, not a Python error
        if e.filename:
            print(f"erro: falta {e.filename}: este comando precisa de dados que não vêm no repositório (corpus próprio ou evidência privada)", file=sys.stderr)
        else:
            print(f"erro: arquivo ausente: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # ApiError without importing `api_braco` on the `reproduzir-dev` path
        api = sys.modules.get("api_braco")
        if api is not None and isinstance(e, api.ApiError):
            print(f"erro: {e}", file=sys.stderr)
            return e.codigo
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
