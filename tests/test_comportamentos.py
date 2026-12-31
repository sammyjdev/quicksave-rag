"""The behaviours the suite protects, one test each (approved list of 30/12, rule in regra-de-testes).

Each test runs its checks, the anchor first, through tests.apoio_casos.rodar; a failing check
shows as a subTest named after it. A check is a `caso_*` method kept next to its helpers.
"""
import unittest

from tests.apoio_casos import rodar


class TestResposta(unittest.TestCase):
    """1. The answer path: ingest, search, answer, the data agent."""

    def test_B01a_ingest_accepts_checked_pdf(self):
        """Given a PDF whose sha and licence are checked, when it is ingested, then its pages with text become stored chunks."""
        rodar(self, [
            "test_s1_ingestao:TestIngestao.caso_T01_AC1_listado_e_lido",
            "test_corpus_s3:TestIngestaoLocal.caso_C12_AC12_13_doc_local_com_frase_na_pagina_2_e_lido_sem_tocar_o_srd",
            "test_corpus_s3:TestIngestaoLocal.caso_C14_AC12_doc_local_sai_como_local",
            "test_li_s5:TestLeitura.caso_LI11_mesmas_paginas_que_a_leitura_direta",
            "test_s1_ingestao:TestIngestao.caso_T06_AC2_jsonl_uma_linha_por_pagina",
            "test_s1_ingestao:TestJsonl.caso_T17_AC2_separador_unicode_dentro_do_texto_nao_quebra_linha",
            "test_s1_ingestao:TestNormalizacao.caso_T16_AC3_artefato_tab_cr_nbsp_vira_espaco",
        ])

    def test_B01b_ingest_refuses_wrong_sha_licence_or_unreadable_pdf(self):
        """Given a wrong sha, a licence off the list, an unreadable PDF or one without the attribution line, when it is ingested, then the command exits 2 and nothing is written."""
        rodar(self, [
            "test_s1_ingestao:TestIngestao.caso_T02_AC1_byte_mudado_exit2_nada_escrito",
            "test_li_s5:TestLimites.caso_LI08_pdf_ilegivel",
            "test_li_s5:TestIngerir.caso_LI12_ingerir_usa_o_leitor_e_para_sem_gravar",
            "test_s1_ingestao:TestIngestao.caso_T03_AC1_licenca_desconhecida_exit2",
            "test_s1_ingestao:TestIngestao.caso_T04_AC1_pdf_sem_linha_exit2_e_licenca_comprada_aceita",
            "test_s1_ingestao:TestIngestao.caso_T05_AC1_frase_de_atribuicao_precisa_estar_na_pagina",
        ])

    def test_B02_search_finds_gold_page_in_top_5(self):
        """Given a dev question, when the index is searched, then the gold page is in the top 5, and an empty page never enters the index."""
        rodar(self, [
            "test_s3_busca:TestAvaliar.caso_T42_AC13_AC14_pergunta_com_as_palavras_da_pagina_acerta",
            "test_filtro_s1:TestFiltroPagina.caso_TF01_AC1_pagina_so_com_texto_vira_chunk_na_ordem_de_entrada",
            "test_filtro_s1:TestFiltroPagina.caso_TF01_AC1_borda_20_e_as_paginas_de_T28_seguem_com_2_chunks",
            "test_filtro_s1:TestFiltroPagina.caso_TF01_AC1_chama_ingest_tem_texto_e_nao_copia_a_regra",
            "test_filtro_s1:TestFiltroPagina.caso_TF02_AC2_segue_ingest_MIN_TEXTO",
            "test_filtro_s1:TestFiltroPagina.caso_TF03_AC3_fixo_e_secao_nao_mudam_com_pagina_curta",
            "test_filtro_s1:TestIndexarFiltrado.caso_TF04_AC4_indexar_vetor_grava_so_as_paginas_com_texto_e_nao_mexe_no_texto",
            "test_lat_s2:TestTextoLat.caso_T131_AC12_modos_pagina_corte_e_trecho_de_maior_bm25",
            "test_r2_s4:TestCortar.caso_T104_AC17_resposta_valida_corta_nas_linhas_e_linha_1_sempre_abre",
            "test_r2_s4:TestCortar.caso_T105_AC17_resposta_invalida_vira_pagina_inteira_e_conta_fallback",
            "test_r2_s4:TestCortar.caso_T106_AC17_trecho_acima_de_400_palavras_parte_em_400",
            "test_r2_s5:TestPontuacao.caso_T111_AC19_ordena_por_nota_empate_fica_na_ordem_do_primeiro_estagio",
            "test_r2_s5:TestBracoRr.caso_T114_AC19_nota_reordena_as_k_paginas_e_mantem_o_resto",
            "test_s3_busca:TestChunks.caso_T28_AC12_pagina_um_chunk_por_pagina",
            "test_s3_busca:TestChunks.caso_T29_AC12_fixo_250_com_50_de_sobreposicao_cruza_paginas",
            "test_s3_busca:TestChunks.caso_T30_AC12_secao_corta_no_titulo_e_no_maximo_400_palavras",
            "test_s3_busca:TestChunks.caso_T31_AC12_secao_pagina_do_chunk_e_a_do_titulo_ate_a_do_fim",
            "test_s3_busca:TestBM25.caso_T32_AC12_bm25_k1_1_5_b_0_75",
            "test_s3_busca:TestMetricas.caso_T33_AC13_paginas_distintas_pela_primeira_aparicao",
            "test_s4_vetor:TestModelo.caso_T44_AC15_rrf_k60",
        ])

    def test_B03_answer_cites_doc_and_page_and_invents_no_source(self):
        """Given a search with results, when the answer is written, then it cites doc and page, stays within 80 words, and with no chunk it invents no source."""
        rodar(self, [
            "test_s5_resposta:TestResposta.caso_T52_AC20_limita_a_80_palavras_e_termina_em_citacoes",
            "test_s5_resposta:TestResposta.caso_T53_AC20_extrativo_cita_a_primeira_pagina_do_top1",
            "test_s5_resposta:TestEndToEnd.caso_T57_AC20_responder_dois_bracos",
        ])

    def test_B04_agent_returns_answer_computed_in_sandbox(self):
        """Given a valid data question, when the agent runs with a fake model, then it returns the answer computed in the sandbox and the spend total."""
        rodar(self, [
            "test_sb_s1:TestPonta.caso_SB01_total_gasto_de_ponta_a_ponta_num_processo_limpo",
            "test_sb_s1:TestPonta.caso_SB02_dias_com_memoria_abaixo_de_30",
        ])

    def test_B05_agent_turns_invalid_output_into_no_answer(self):
        """Given invalid code output, too large an input or an unknown option, when the agent runs, then nothing becomes an answer and it exits with the right code."""
        rodar(self, [
            "test_sb_s1:TestPonta.caso_SB05_texto_fora_do_bloco_e_descartado",
            "test_li_s5:TestLimites.caso_LI07_saida_invalida",
            "test_rc_s1:TestResposta.caso_RC06_parada_bytes_e_tempo_do_envio_respondido",
            "test_rc_s1:TestResposta.caso_RC07_cortada_pelo_limite_e_vazia",
            "test_sb_r1:TestInteiroGrande.caso_SB56_inteiro_enorme_falha_como_saida_invalida",
            "test_sb_s1:TestPonta.caso_SB06_saidas_invalidas_falham_de_verdade_no_sandbox",
            "test_sb_s1:TestSaida.caso_SB07_regra_da_saida",
            "test_sb_s1:TestSaida.caso_SB08_tela_sem_caracteres_de_controle",
            "test_sb_s1:TestEntrada.caso_SB09_arquivo_ausente_ilegivel_ou_grande_sai_com_2_sem_processo",
            "test_sb_s1:TestEntrada.caso_SB11_entrada_invalida_sai_com_2_sem_processo",
            "test_sb_s3:TestCorrecao.caso_SB24_tres_falhas_saem_com_7_com_o_motivo_de_cada",
        ])

class TestDinheiro(unittest.TestCase):
    """2. Money: the spend cap, prices and the spend ledger."""

    def test_D01a_lab_call_over_cap_is_not_sent(self):
        """Given a spend cap, when the next lab call would go over it, then the call is not sent; under the cap it is sent."""
        rodar(self, [
            "test_r2_s1:TestEstimativa.caso_T63_AC2_recusa_acima_da_parada_no_final_e_do_dev_no_dev",
            "test_fo_s3:TestRelatorio.caso_FO04_limites_lidos_de_metas_r2",
            "test_lat_s1:TestLivroPrecoTrava.caso_T121_AC2_livro_proprio_e_teto_de_dev",
            "test_lat_s2:TestBracos.caso_T135_AC14_previsao_de_braco_acima_de_0_20_para_antes_da_chamada",
            "test_r2_s1:TestMetas.caso_T61_AC1_metas_r2_valores_e_so_dali",
            "test_r2_s1:TestEstimativa.caso_T65_AC6_comando_pago_imprime_estimativa_e_sai_4_antes_da_primeira_chamada",
            "test_r2_s3:TestIndexarApi.caso_T100_AC15_modelo_fora_da_lista_chunk_llm_sem_indice_e_estimativa_acima_do_teto_sai_antes_de_chamar",
            "test_r2_s3:TestBracoEmb.caso_T103_AC16_gasto_do_braco_vem_do_livro_e_a_trava_persiste_entre_execucoes",
            "test_r2_s4:TestChunkLlm.caso_T108_AC17_sem_chave_ou_trava_de_gasto_sai_antes_de_chamar",
            "test_r2_s5:TestBracoRr.caso_T115_AC19_entradas_ruins_bloqueio_e_trava_saem_sem_chamada",
            "test_r2_s6:TestFinal.caso_T119_AC23_braco_de_api_sem_chave_sai_2_e_perto_da_parada_sai_4_antes_de_chamar",
        ])

    def test_D01b_agent_attempt_over_cap_stops_before_call(self):
        """Given the agent cap and the daily limit, when the next attempt would go over, then it stops (exit 4) before calling; under them it calls."""
        rodar(self, [
            "test_sb_s3:TestTeto.caso_SB38_perguntar_real_acima_do_teto_sai_com_4_sem_envio",
            "test_rc_s2:TestGastoEsforco.caso_RC11_teto_antes_do_primeiro_envio",
            "test_sb_s3:TestTeto.caso_SB39_fumaca_aceita_2_reenvios_do_gemini_e_recusa_o_3o",
            "test_sb_s4:TestOrdem.caso_SB47_limite_do_dia_do_gpt_oss",
            "test_sb_s4:TestResultados.caso_SB51_teto_da_fumaca_e_do_livro_antes_de_enviar",
        ])

    def test_D02_stale_or_incoherent_prices_are_refused(self):
        """Given a price file, when it is old, incoherent or has no cache price, then it is refused before any call; with today's coherent price it is accepted."""
        rodar(self, [
            "test_r2_s1:TestPrecos.caso_T72_AC5_preco_ausente_ou_de_outro_dia_sai_4_antes_da_chamada",
            "test_cp_s3:TestPrecoDoDia.caso_CP09_AC22_preco_sem_acessado_em_de_hoje_sai_4_sem_chamada",
            "test_lat_s1:TestLivroPrecoTrava.caso_T122_AC3_preco_de_outro_dia_sai_4_sem_chamada",
            "test_sb_publicar:PrecoCache.caso_SB64_leitura_mais_cara_que_entrada_e_gravacao_e_recusada",
            "test_sb_publicar:PrecoCache.caso_SB65_perguntar_com_leitura_incoerente_sai_com_4_sem_envio",
            "test_sb_publicar:PrecosPublicos.caso_SB67_ensaio_tem_precos_coerentes",
            "test_sb_s3:TestChaves.caso_SB31_modelo_real_pede_livro_e_precos",
            "test_sb_s3:TestReserva.caso_SB36_recusa_antes_de_enviar",
        ])

    def test_D03a_ledger_reserves_worst_case_and_closes_with_real_value(self):
        """Given a call, when it is reserved, then the worst case is reserved, it is closed with the real value, the ledger sums everything, and resuming does not pay again."""
        rodar(self, [
            "test_r2_s1:TestLivro.caso_T66_AC3_gasto_soma_fechada_falhou_e_reservada_aberta_e_vem_do_arquivo",
            "test_fo_s3:TestRelatorio.caso_FO03_total_vem_do_livro_somar",
            "test_lat_s1:TestLivroPrecoTrava.caso_T124_AC5_estimativa_impressa_e_gravada_antes_da_primeira_chamada",
            "test_r2_s1:TestEstimativa.caso_T62_AC2_formulas_de_estimativa",
            "test_r2_s1:TestEstimativa.caso_T64_AC6_estimar_conta_do_s5",
            "test_r2_s1:TestFechar.caso_T69_AC4_fecha_com_contagem_da_api_e_guarda_custo_bruto_sem_somar",
            "test_r2_s1:TestFechar.caso_T71_AC4_chat_soma_entrada_e_saida_com_precos_diferentes",
            "test_r2_s1:TestCliente.caso_T80_AC4_cliente_fecha_com_a_contagem_da_api_de_cada_tipo",
            "test_rc_correcao:TestCorrecao.caso_RC19_continuar_nao_reenvia_pergunta_paga",
            "test_rc_s1:TestEsforco.caso_RC01_esforco_e_limite_no_lugar_de_hoje",
            "test_rc_s1:TestRaciocinio.caso_RC05_saida_cobrada_e_o_maior_valor",
            "test_rc_s2:TestGastoEsforco.caso_RC13_envio_acima_do_pior_caso_para_antes_do_seguinte",
            "test_sb_s3:TestCache.caso_SB32_contagem_separa_cache_e_ausente_e_nao_informado",
            "test_sb_s3:TestCache.caso_SB33_livro_cobra_cada_parte_pelo_seu_preco",
            "test_sb_s3:TestCache.caso_SB34_sem_cache_o_livro_e_o_relatorio_ficam_iguais_byte_a_byte",
            "test_sb_s3:TestReserva.caso_SB35_reserva_usa_2_bytes_por_token_2000_de_saida_e_o_maior_preco",
        ])

    def test_D03b_broken_ledger_fails_closed(self):
        """Given an unreadable ledger, a broken line or a write error, when money is about to be spent, then it fails closed and spends nothing."""
        rodar(self, [
            "test_r2_s1:TestLivro.caso_T67_AC3_linha_truncada_ou_livro_sumido_com_relatorio_sai_4",
            "test_r2_s1:TestFechar.caso_T70_AC4_sem_contagem_fecha_pela_estimativa_e_acima_de_1_5x_sai_4",
            "test_rc_correcao:TestCorrecao.caso_RC18_contagem_gigante_para_com_codigo_4",
            "test_sb_r1:TestLivroAdulterado.caso_SB57_livro_com_nan_ou_negativo_para_com_4",
            "test_sb_s3:TestTeto.caso_SB41_ctrl_c_no_envio_deixa_a_reserva_contando",
        ])

    def test_D04_two_runs_cannot_pass_cap_together(self):
        """Given two runs at the same time with the same ledger, when both reserve, then the lock keeps them from going over the cap together."""
        rodar(self, [
            "test_sb_s3:TestTeto.caso_SB40_duas_copias_com_o_mesmo_livro",
            "test_fo_s3:TestRelatorio.caso_FO09_espera_a_trava",
            "test_lat_s1:TestLivroPrecoTrava.caso_T123_AC4_segunda_rodada_paga_sai_4",
            "test_r2_s1:TestLivro.caso_T68_AC3_livro_so_de_acrescimo_com_trava_fcntl",
            "test_r2_s1:TestLivro.caso_TCP15_leitura_espera_a_linha_que_outra_thread_escreve_sob_trava",
            "test_r2_s1:TestLivro.caso_TCP16_ler_dentro_da_propria_trava_nao_trava",
        ])

    def test_D05_provider_errors_retry_at_most_n_times_all_in_ledger(self):
        """Given a provider error, when the call is retried, then there are at most N attempts, all in the ledger, and a success is not retried."""
        rodar(self, [
            "test_r2_s1:TestCliente.caso_T75_AC7_429_tenta_3_vezes_com_esperas_de_1_e_2_s_e_depois_sai_5",
            "test_r2_s1:TestCliente.caso_T76_AC7_5xx_e_depois_ok_conta_uma_chamada_so",
            "test_rc_s2:TestGastoEsforco.caso_RC12_reenvio_so_se_couber",
            "test_sb_s3:TestReserva.caso_SB37_429_5xx_conexao_e_outro_erro",
        ])

class TestIsolamento(unittest.TestCase):
    """3. Isolation: the sandbox, the PDF reader, no network and no local text sent out."""

    def test_I01_sandbox_has_no_network(self):
        """Given code in the sandbox, when it tries the network, then it fails, and local computation still runs."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB12_rede_so_lo_e_nada_conecta",
        ])

    def test_I02a_sandbox_root_holds_only_what_was_mounted(self):
        """Given the sandbox, when code tries to read outside its root or inherit a descriptor, then it cannot, and it can read its input data."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB13_raiz_so_tem_o_que_foi_montado",
            "test_sb_s1:TestPonta.caso_SB03_arquivo_passa_por_descritor_sem_montar_a_pasta",
        ])

    def test_I02b_writes_only_inside_allowed_folder(self):
        """Given the sandbox or the PDF reader, when it tries to write outside its output folder, then it fails, and inside the allowed folder it writes."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB15_escrita_so_em_tmp_ate_16_mib_e_nada_fica_fora",
            "test_li_s5:TestLimites.caso_LI09_filho_nao_grava_arquivo",
        ])

    def test_I03_child_environment_is_clean(self):
        """Given the child process, when it runs, then its environment is clean: no key and no variable from the parent."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB14_ambiente_limpo_e_descritores_fechados",
            "test_li_s5:TestLimites.caso_LI02_ambiente_entrada_e_grupo_do_filho",
        ])

    def test_I04a_limits_kill_the_process_group(self):
        """Given code that goes over memory, CPU, time or output, when it runs, then it is killed at the limit; inside the limit it finishes."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB16_limites_encerram_o_grupo",
            "test_li_s5:TestLimites.caso_LI01_limites_em_constantes",
        ])

    def test_I04b_no_child_process_is_left(self):
        """Given an end, an error or Ctrl+C, when the parent ends, then no child process is left."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB19_ctrl_c_e_kill_9_nao_deixam_processo",
            "test_li_s5:TestLimites.caso_LI10_interromper_o_pai_mata_o_grupo",
            "test_li_s5:TestLimites.caso_LI15_neto_com_a_saida_aberta_e_grupo_morto_antes_de_colher",
        ])

    def test_I04c_hostile_pdf_stops_at_the_limit(self):
        """Given a hostile PDF (memory, CPU, time, output), when the child reader reads it, then it stops at the limit; a normal PDF is read in full."""
        rodar(self, [
            "test_li_s5:TestLimites.caso_LI03_memoria",
            "test_li_s5:TestLimites.caso_LI04_tempo_de_cpu",
            "test_li_s5:TestLimites.caso_LI05_tempo_de_relogio_e_grupo_inteiro",
            "test_li_s5:TestLimites.caso_LI06_saida_grande",
        ])

    def test_I05_sandbox_gains_no_privilege(self):
        """Given the sandbox, when code tries to gain a privilege (setuid, namespaces, more threads), then it cannot."""
        rodar(self, [
            "test_sb_s2:Barreira.caso_SB17_sem_processo_thread_nem_limite_maior",
            "test_sb_s2:Barreira.caso_SB18_zero_capacidades_e_sem_espaco_de_usuario",
        ])

    def test_I06a_agent_runs_only_the_approved_command(self):
        """Given a missing bwrap or a command line other than the approved one, when the agent runs, then it exits 6 without running code."""
        rodar(self, [
            "test_sb_s1:TestPonta.caso_SB04_comando_e_o_da_forma_aprovada",
            "test_sb_s1:TestEntrada.caso_SB10_sem_bwrap_sai_com_6_antes_de_pedir",
        ])

    def test_I06b_ci_fails_when_sandbox_cannot_run(self):
        """Given CI with EXIGE_SANDBOX=1, when the sandbox cannot run, then the test fails, never green by skipping."""
        rodar(self, [
            "test_sb_s2:TestPular.caso_SB20_sem_bwrap_pula_com_motivo_e_com_exige_falha",
            "test_aj_s1:TestIsolamentoNoCI.caso_isolamento_ci_roda_as_barreiras_sem_pular",
        ])

    def test_I06c_ci_summary_fails_on_skip_or_failure(self):
        """Given the test log, when the CI summary runs, then a skip or a failure shows and fails the job."""
        rodar(self, [
            "test_aj_s1:TestIsolamentoResumo.caso_isolamento_resumo_do_ci_fica_vermelho_se_um_teste_pula",
        ])

    def test_I07a_network_and_subprocess_only_in_allowed_modules(self):
        """Given the source code, when network or subprocess use is searched for, then it appears only in the allowed modules."""
        rodar(self, [
            "test_s1_ingestao:TestComum.caso_T13_AC24_fontes_sem_rede_nem_subprocess",
            "test_ao_s4:TestRelatorio.caso_AO04_somente_leitura_e_sem_rede",
            "test_lat_s1:TestRede.caso_T127_AC8_rede_so_em_api_braco_e_dependencias_intactas",
            "test_li_s5:TestImports.caso_LI13_subprocess_so_nos_tres_modulos",
            "test_r2_s1:TestComumR2.caso_T84_AC24_so_o_api_braco_importa_urllib_e_so_dentro_de_funcao_no_lab",
        ])

    def test_I07b_dev_reproduction_makes_no_network_call(self):
        """Given the dev reproduction, when it runs, then no network call goes out and it writes only to its output."""
        rodar(self, [
            "test_mv_s3:TestSomenteLeitura.caso_MV46_AC13_sem_chave_sem_rede_e_so_escreve_em_saida",
            "test_cp_s1:TestReproduzirSemRede.caso_CP01_AC5_base_antes_depois_ou_sem_base_nao_carrega_rede",
            "test_cp_s1:TestReproduzirSemRede.caso_CP02_AC5_outro_comando_ainda_carrega_rede",
            "test_mv_fix:TestSemRede.caso_MV79_AC13_reproduzir_dev_nao_carrega_modulo_de_rede_do_lab",
            "test_mv_fix:TestSemRede.caso_MV80_AC13_erro_de_api_ainda_sai_com_o_codigo_dele",
            "test_mv_s3:TestSomenteLeitura.caso_MV47_AC13_a_fonte_nao_toca_na_variavel_da_chave",
            "test_mv_s3:TestRedeFechada.caso_MV52_AC40_K3_dentro_de_namespace_de_rede_so_com_loopback",
            "test_s1_ingestao:TestComum.caso_T14_AC24_sem_rede_no_gate",
        ])

    def test_I07c_clean_clone_runs_offline_without_key(self):
        """Given a clean clone with no key, when the offline commands run, then they all work without network."""
        rodar(self, [
            "test_ao_s4:TestExemplo.caso_AO09_clone_limpo_sem_base_sem_chave_sem_rede",
            "test_corpus_s4:TestAvaliarSemGasto.caso_C15_AC16_17_indexar_e_avaliar_nao_criam_gasto_e_pontuam_so_o_split_dev",
            "test_fo_s3:TestRelatorio.caso_FO11_clone_limpo_sem_base_sem_chave_sem_rede",
            "test_rc_s2:TestEnsaioEsforco.caso_RC14_ensaio_com_200_envios_falsos",
            "test_sb_s4:TestEnsaio.caso_SB49_ensaio_num_clone_limpo",
        ])

    def test_I08a_local_corpus_text_never_goes_to_the_api(self):
        """Given local corpus text, when the lab uses the API, then that text never goes in the body of the call."""
        rodar(self, [
            "test_corpus_s1:TestSaidaNaLinha.caso_C01_AC1_saida_so_api_exato_e_7_colunas_vale_local",
            "test_corpus_s1:TestBarreira.caso_C02_AC2_lista_fixada_e_tres_condicoes",
            "test_corpus_s1:TestBarreira.caso_C03_AC2_so_passa_com_licenca_api_e_lista",
            "test_corpus_s1:TestBarreira.caso_C04_AC3_cada_metodo_sai_2_sem_chamada_e_sem_livro",
            "test_corpus_s1:TestBarreira.caso_C05_AC4_atribuicao_com_srd_api_e_doc_local_nos_4_metodos",
            "test_corpus_s1:TestSaidasDoLab.caso_C06_AC5_indexar_api_e_chunk_llm_saem_2_sem_texto_do_doc_local",
            "test_corpus_s1:TestSaidasDoLab.caso_C07_AC6_paginas_srd_so_de_docs_que_passam",
            "test_corpus_s2:TestBase.caso_C08_AC7_base_usa_as_3_pastas_da_base",
            "test_corpus_s2:TestBase.caso_C09_AC7_base_sem_valor_ou_pasta_inexistente_sai_2_sem_ler_nada",
            "test_lat_s2:TestBracos.caso_T134_AC14_texto_enviado_e_trecho_de_pagina_cc_by",
            "test_r2_s1:TestCliente.caso_T78_AC8_texto_de_outra_origem_sai_2_antes_de_qualquer_chamada",
        ])

    def test_I08b_agent_sends_only_question_and_aggregate(self):
        """Given the agent's data, when it calls the provider, then only the question and the aggregate result go; the raw data does not."""
        rodar(self, [
            "test_sb_s3:TestCorrecao.caso_SB23_marca_dos_dados_nunca_vai_ao_provedor",
            "test_sb_r1:TestCanalDaCorrecao.caso_SB59_linha_so_dentro_do_codigo_enviado",
            "test_sb_s3:TestCorrecao.caso_SB21_correcao_leva_so_pergunta_codigo_nome_do_erro_e_linha",
            "test_sb_s3:TestCorrecao.caso_SB22_keyerror_dos_dados_vira_so_keyerror_linha_7",
        ])

    def test_I09_only_listed_model_sha_is_loaded(self):
        """Given a local model, when it is loaded, then it loads only if its sha is listed; another sha is refused."""
        rodar(self, [
            "test_s4_vetor:TestModelo.caso_T43_AC15_so_carrega_modelo_listado_com_sha_conferido",
        ])

class TestChaves(unittest.TestCase):
    """4. Keys: where the key goes, missing keys, the provider address and publishing."""

    def test_K01a_lab_key_only_in_header(self):
        """Given the key in the lab, when the API is called, then it goes only in the header, never in a log, the ledger, a report or an error."""
        rodar(self, [
            "test_r2_s1:TestCliente.caso_T74_AC7_urls_cabecalho_timeout_e_sem_service_tier",
            "test_lat_s1:TestLivroPrecoTrava.caso_T126_AC6_chave_e_proxy_nunca_aparecem_em_saida_nem_arquivo",
            "test_r2_s1:TestCliente.caso_T79_AC8_marcador_da_chave_sai_0_vezes_em_saida_livro_e_erros",
        ])

    def test_K01b_agent_key_only_in_header(self):
        """Given the key in the agent, when the provider is called, then it goes only in the header, and a provider error does not repeat it."""
        rodar(self, [
            "test_sb_s3:TestChaves.caso_SB29_chave_so_pelo_caminho_e_so_no_cabecalho",
            "test_sb_s3:TestPedidos.caso_SB26_redirecionamento_e_erro_sem_reenviar",
        ])

    def test_K02_no_key_means_no_call(self):
        """Given no key (or an empty one), when an API command runs, then it exits with the right code and makes 0 calls."""
        rodar(self, [
            "test_r2_s1:TestCliente.caso_T77_AC7_sem_chave_nao_ha_cliente_e_nenhuma_linha_no_livro",
            "test_cp_s3:TestAmbiente.caso_CP05_AC21_sem_cada_variavel_sai_2_diz_qual_e_abre_0_conexoes",
            "test_cp_s3:TestAmbiente.caso_CP06_AC21_llm_sem_modelo_sai_2",
            "test_cp_s3:TestLatS1.caso_CP11_AC21_lat_s1_sem_variavel_ou_sem_https_sai_2_e_diz_qual",
            "test_lat_s1:TestLivroPrecoTrava.caso_T125_AC6_sem_chave_sai_2_e_nao_mede_a_api",
            "test_r2_s3:TestFumaca.caso_T98_AC14_sem_chave_sai_2_sem_linha_no_livro",
            "test_sb_r1:TestChaveDigitada.caso_SB58_chave_digitada_vazia_sai_com_2",
            "test_sb_s3:TestChaves.caso_SB30_chave_ausente_vazia_ou_com_2_linhas_sai_com_2",
        ])

    def test_K03_provider_address_is_fixed_https(self):
        """Given the provider address, when a call is made, then only the fixed https address is used; another address is refused."""
        rodar(self, [
            "test_cp_s3:TestAmbiente.caso_CP07_AC21_base_sem_https_sai_2",
            "test_cp_s3:TestAmbiente.caso_CP08_AC21_o_endereco_vem_de_lab_api_base",
            "test_sb_s3:TestPedidos.caso_SB25_cinco_enderecos_ids_esforco_low_sem_temperature",
            "test_sb_s3:TestPedidos.caso_SB27_luna_fixa_o_provedor",
        ])

    def test_K04_open_key_file_warns(self):
        """Given a key file with open permissions, when it is read, then it warns once without path or key; with 0600 it does not warn."""
        rodar(self, [
            "test_sb_publicar:ChaveAberta.caso_SB60_arquivo_0644_avisa_1_vez_sem_caminho_nem_chave",
            "test_sb_publicar:ChaveAberta.caso_SB61_arquivo_0600_ou_0400_nao_avisa",
            "test_sb_publicar:ChaveAberta.caso_SB62_link_para_arquivo_0644_avisa",
            "test_sb_publicar:ChaveAberta.caso_SB63_qualquer_bit_de_grupo_ou_outros_avisa",
        ])

    def test_K05_publish_scan_catches_keys_and_real_data(self):
        """Given a commit, when the publish scan runs, then a key, a real-data file name (.env and *.pem included), an address or a phone number is caught; normal text passes."""
        rodar(self, [
            "test_sb_publicar:Ignorados.caso_SB69_gitignore_cobre_os_nomes_de_dado_real",
            "test_lat_s5:TestS5.caso_T147_AC20_cache_fora_do_git",
        ])

    def test_K06_workflows_read_only_without_secrets_and_pinned(self):
        """Given the workflows, when they are read, then they only read, use no secret, pin actions by sha and audit dependencies."""
        rodar(self, [
            "test_aj_s1:TestChavesNosWorkflows.caso_chaves_workflows_so_leem_sem_segredo_e_com_actions_fixas",
            "test_docs:TestDocsRepo.caso_VT10_workflow_de_testes",
            "test_docs:TestCasosPlantados.caso_VT18_workflow_errado",
        ])

class TestNumeros(unittest.TestCase):
    """5. Numbers: the registry, the gates, reproduction, the final run and published numbers."""

    def test_N01_registry_chain_change_is_caught(self):
        """Given the numbers registry, when a line breaks the hash chain, then it is caught; an intact registry passes."""
        rodar(self, [
            "test_mv_s1:TestCadeia.caso_MV14_AC34_linha_leva_configuracao_e_anterior",
            "test_mv_fix:TestRegistroBordas.caso_MV81_AC34_registro_vazio_falha_fechado_com_mensagem",
            "test_mv_fix:TestRegistroBordas.caso_MV82_AC34_sem_quebra_de_linha_final_falha_fechado",
            "test_mv_s1:TestCadeia.caso_MV15_AC34_byte_mudado_na_linha_2_sai_2_com_a_linha_3",
            "test_mv_s1:TestCadeia.caso_MV16_AC34_linha_apagada_sai_2",
            "test_mv_s1:TestCadeia.caso_MV17_AC34_conferir_registro_acusa_a_quebra",
            "test_mv_s2:TestPortao.caso_MV32_AC34_portao_leva_config_anterior_e_confere_a_cadeia",
        ])

    def test_N02_registry_line_reproduces_same_number(self):
        """Given a registry line, when it is reproduced, then it gives the same number."""
        rodar(self, [
            "test_mv_s1:TestRegistrar.caso_MV01_AC1_acrescenta_uma_linha_com_os_campos",
            "test_mv_s1:TestRegistrar.caso_MV02_AC1_id_repetido_sai_2_e_nao_escreve",
            "test_mv_s1:TestRegistrar.caso_MV03_AC1_papel_fora_da_lista_e_sha_diferente_saem_2",
            "test_mv_s1:TestIndice.caso_MV07_AC3_um_byte_em_indices_muda_so_o_indice",
            "test_mv_s1:TestIndice.caso_MV08_AC3_formula_do_indice",
            "test_mv_s1:TestIndice.caso_MV10_AC3_linha_traz_os_hashes_do_indice",
            "test_mv_s1:TestEvidencias.caso_MV11_AC4_manifesto_acusa_linha_a_mais",
            "test_mv_s1:TestAmbiente.caso_MV22_AC36_ambiente_lido_do_processo",
            "test_mv_s1:TestAmbiente.caso_MV23_AC36_um_byte_a_mais_em_requirements_muda_o_hash",
            "test_mv_s1:TestAmbiente.caso_MV24_AC36_opcao_para_digitar_a_versao_sai_2",
        ])

    def test_N03a_number_worse_than_gate_fails(self):
        """Given a new number worse than the gate, when it is compared, then it fails; equal or better passes."""
        rodar(self, [
            "test_mv_s2:TestPortao.caso_MV26_AC6_braco_aceito_contra_ele_mesmo",
            "test_mv_s2:TestPortao.caso_MV27_AC6_ganho_vem_do_bootstrap_do_lab",
            "test_mv_s2:TestPortao.caso_MV28_AC7_4_perdidas_saem_6_e_3_saem_0_com_revisao",
            "test_mv_s2:TestPortao.caso_MV31_AC10_dev_no_teto_imprime_a_linha",
            "test_mv_s2:TestJson.caso_MV33_AC37_json_dos_3_resultados",
            "test_s4_vetor:TestMedidas.caso_T46_AC17_ganho_bootstrap_pareado_semente_fixa",
            "test_s4_vetor:TestEndToEnd.caso_T49_AC15_hibrido_e_ganho_pareado",
        ])

    def test_N03b_accept_without_gate_is_refused(self):
        """Given an accept, when the gate did not run, then the accept is refused."""
        rodar(self, [
            "test_mv_s2:TestPortao.caso_MV30_AC9_aceita_exige_portao_passa_ou_revisao_com_revisado_por",
            "test_mv_s2:TestJson.caso_MV34_AC37_saida_2_nao_escreve_json",
        ])

    def test_N04a_level_1_reproduces_with_0_differences(self):
        """Given level 1, when it is reproduced without network, then there are 0 differences, and a difference is caught."""
        rodar(self, [
            "test_mv_s3:TestNiveis.caso_MV38_AC12_nivel1_17_de_17_e_ganho",
            "test_mv_s3:TestNiveis.caso_MV39_AC12_tabela_com_1_diferenca_conta_1",
            "test_mv_s3:TestNiveis.caso_MV40_AC12_sha_do_dev_diferente_do_registro_sai_2_sem_escrever",
        ])

    def test_N04b_levels_2_and_3_reproduce_inside_range(self):
        """Given levels 2 and 3, when they are reproduced, then the result falls inside the range; outside it is caught."""
        rodar(self, [
            "test_mv_s3:TestNiveis.caso_MV41_AC12_nivel2_base_refeito",
            "test_mv_s3:TestNiveis.caso_MV42_AC12_nivel2_com_k_maior_que_zero",
            "test_mv_s3:TestNiveis.caso_MV43_AC12_nivel3_cache_de_latencia",
            "test_mv_s3:TestNiveis.caso_MV44_AC12_nivel3_cache_ausente_ou_diferente_conta",
            "test_mv_s3:TestSomenteLeitura.caso_MV48_AC12_chave_do_cache_igual_a_do_rodada_lat",
        ])

    def test_N05a_final_runs_once_and_locks_with_commit(self):
        """Given the final set, when it runs, then it runs once and locks the result with a commit."""
        rodar(self, [
            "test_s5_resposta:TestEndToEnd.caso_T58_AC21_22_23_final_uma_vez_com_escolha_commitada",
            "test_lat_s6:TestEscolherLat.caso_T148_AC22_escolhe_o_menor_p95_que_passa_grava_e_comita",
            "test_lat_s6:TestFinalLat.caso_T151_AC23_travas_saem_2_sem_chamada",
            "test_lat_s6:TestFinalLat.caso_T152_AC23_AC24_final_unica_com_relatorio_e_as_4_linhas",
            "test_r2_s6:TestFinal.caso_T118_AC22_23_final_local_uma_vez_com_todas_as_travas",
            "test_s5_resposta:TestGit.caso_T55_AC23_arvore_limpa_suja_e_arquivo_no_ultimo_commit",
        ])

    def test_N05b_aborted_final_cannot_be_retried(self):
        """Given an aborted final run, when it is tried again, then it is refused."""
        rodar(self, [
            "test_lat_s6:TestFinalLat.caso_T154_AC25_falha_no_meio_escreve_abortada_e_trava_nova_tentativa",
            "test_r2_s6:TestFinal.caso_T120_AC23_braco_de_api_pontua_com_limite_de_parada_e_gasto_no_livro",
            "test_r2_s6:TestFinal.caso_T121_AC23_parada_no_meio_grava_abortada_sem_nota_e_exige_nova_tentativa",
        ])

    def test_N05c_final_questions_never_score_dev(self):
        """Given the final questions, when the dev set is tuned, then they are never used to score the dev set."""
        rodar(self, [
            "test_s3_busca:TestAvaliar.caso_T39_AC14_final_exit2_e_nada_gravado",
            "test_corpus_s4:TestAvaliarSemGasto.caso_C16_AC17_sem_final",
            "test_mv_s2:TestPortao.caso_MV29_AC8_final_split_ou_ids_diferentes_saem_2_sem_escrever",
            "test_r2_s2:TestAvaliarBase.caso_T94_AC13_split_final_sai_2_e_nao_pontua",
            "test_r2_s3:TestBracoEmb.caso_T102_AC16_sem_indexar_api_ou_split_final_ou_sha_velho_sai_2_sem_chamada",
        ])

    def test_N06_question_file_sha_change_is_refused(self):
        """Given the question file, when its sha changes, then the commands refuse."""
        rodar(self, [
            "test_s2_perguntas:TestRevisorESha.caso_T26_AC11_sha_do_state",
            "test_r2_s2:TestConferirR2.caso_T89_AC11_ok_imprime_resumo_e_sha",
            "test_r2_s2:TestAvaliarBase.caso_T95_AC11_sem_a_linha_de_sha_no_state_avaliar_sai_2",
            "test_s2_perguntas:TestConferir.caso_T20_AC7_ok_imprime_resumo_e_sha",
            "test_s3_busca:TestAvaliar.caso_T40_AC11_sha_diferente_do_state_exit2_antes_de_calcular",
        ])

    def test_N07a_published_numbers_match_numbers_md(self):
        """Given the published numbers, when they are compared with numbers.md, then they match, and a changed number is caught."""
        rodar(self, [
            "test_docs:TestDocsRepo.caso_VT02_resumos_so_com_numeros_de_numbers",
            "test_aj_s3:TestNumerosDoReadme.caso_numeros_do_readme_batem_com_numbers_md",
            "test_docs:TestCasosPlantados.caso_VT13_numero_fora",
        ])

    def test_N07b_readme_examples_match_byte_for_byte(self):
        """Given the README examples, when they are run, then the output matches byte for byte."""
        rodar(self, [
            "test_docs:TestDocsEtapas.caso_VT19_readme_mostra_o_comando_de_gasto",
            "test_ao_s4:TestExemplo.caso_AO08_serie_ficticia",
            "test_docs:TestDocsOperacao.caso_VT28_readme_mostra_o_comando_de_operacao",
            "test_fo_s3:TestRelatorio.caso_FO02_valores_do_exemplo",
        ])

    def test_N08_metrics_give_known_values(self):
        """Given small cases, when hit@5, MRR and Wilson are computed, then they give the known value."""
        rodar(self, [
            "test_s2_perguntas:TestStats.caso_T27_AC25_wilson",
            "test_r2_s5:TestPontuacao.caso_T112_AC21_pontuacao_067_en_033_pt_limites_e_desempate",
            "test_s3_busca:TestMetricas.caso_T34_AC13_hit5_e_mrr10",
            "test_s4_vetor:TestMedidas.caso_T45_AC16_percentil_por_posto_mais_proximo",
        ])

    def test_N09_fictitious_data_is_marked_and_never_summed_as_real(self):
        """Given fictitious data or a fictitious price, when a report is made, then it is marked and never summed as real."""
        rodar(self, [
            "test_ao_s4:TestRelatorio.caso_AO07_mistura_de_ficticio_e_real",
            "test_fo_s3:TestExemplo.caso_FO01_exemplo_no_formato_do_livro_e_marcado",
            "test_fo_s3:TestRelatorio.caso_FO10_ficticio",
            "test_sb_publicar:PrecosPublicos.caso_SB66_precos_do_ensaio_diferentes_dos_reais",
        ])

