# Architecture

The lab is one command line, [lab.py](../lab.py), over plain Python modules in the repository root. Each module does one step and has tests in [tests/](../tests/). There is no server, no database and no background process: every step reads files, writes files and stops.

## From a document to the gate

```mermaid
flowchart TD
    A["PDF with a recorded license (ingest.py)"] --> B["page text, normalized (ingest.py)"]
    B --> C["passages: page, fixed size or section (busca.py, chunker.py)"]
    C --> D["indexes: keywords and vectors (busca.py, embed.py, api_r2.py)"]
    D --> E["search arms, optional reranker (busca.py, rerank.py, rerank_r2.py)"]
    E --> F["score on the fixed questions, paired gain (avaliacao.py, ganho.py, stats.py)"]
    F --> G["choice on the development split (escolha.py, escolha_r2.py, escolha_lat.py)"]
    G --> H["final split, scored once (s5.py, final_r2.py, final_lat.py)"]
    H --> I["registry line chained to the one before (registro.py)"]
    I --> J["gate against the last accepted run (portao.py)"]
    J --> K["human verdict"]
    S["spend guard: estimate, limit, ledger (gasto.py, estimar.py)"] -.-> D
    S -.-> E
    N["the only network module (api_braco.py)"] -.-> S
```

Every call that costs money goes through the spend guard before it reaches the network module, and every report ends with a line for a human verdict ([relatorio.py](../relatorio.py)).

## The data agent

A second path, apart from the search lab, answers one question about two data files. `lab.py perguntar "<question>"` asks a model for a short Python program, runs it in a sandbox (a closed place on the server where the program has no network, no files of the user, no key and fixed limits) through `bwrap`, checks the one value it prints and shows it with the code. `lab.py comparar-modelos --ensaio --saida <folder>` runs the 20-question comparison of the 5 models with fake senders. The main program holds the key and talks to the provider through the network module; the program written by the model never does. Where `bwrap` does not work, both exit with code 6; with no valid answer, `perguntar` exits with code 7. The barriers and their tests: [threat-model.md](../threat-model.md#the-data-agent); the choice of `bwrap`: [0009](decisions/0009-bubblewrap-for-model-written-code.md).

## Modules

| module | what it does | test that covers it |
|---|---|---|
| `agente_dados.py` | data agent: one question, code from a model, run in the sandbox, a checked value on the screen | tests/test_sb_s1.py, tests/test_sb_s3.py |
| `api_braco.py` | API client: the only module that talks to the network; for the search commands, address and key come only from the environment; the data agent passes it the key read from its file | tests/test_cp_s3.py |
| `api_r2.py` | round 2: API smoke test, indexing through the API with a cache, and the embedding arms | tests/test_r2_s3.py |
| `avaliacao.py` | `indexar` and `avaliar` on the development split | tests/test_s4_vetor.py |
| `busca.py` | passage cutting (page, fixed, section), keyword search and per-page metrics | tests/test_s3_busca.py |
| `chunker.py` | passage cutting by a language model through the API, and its hybrid arms | tests/test_r2_s4.py |
| `comparar_modelos.py` | the 20-question comparison: 1 model at a time from the lowest worst price, `gpt-oss` last with 60 s between sends and its daily limit read from the ledger, each answer graded right or wrong, results 1 line per question, `comparacao.md` with the winner; `--ensaio` runs it with 5 fake senders | tests/test_sb_s4.py |
| `embed.py` | local embedding, only with listed models whose weights match a checksum | tests/test_s4_vetor.py |
| `escolha.py` | choice of the round 1 configuration on the development split | tests/test_s5_resposta.py |
| `escolha_lat.py` | choice rules of the latency round | tests/test_lat_s5.py |
| `escolha_r2.py` | scoring and choice among the round 2 arms | tests/test_r2_s5.py |
| `estimar.py` | counts and estimates before spending, without calling the API | tests/test_r2_s1.py |
| `final_lat.py` | last step of the latency round | tests/test_lat_s6.py |
| `final_r2.py` | last step of round 2 | tests/test_r2_s6.py |
| `ganho.py` | paired gain by percentile bootstrap | tests/test_mv_s2.py |
| `gasto.py` | spend guard: estimate, limit check, ledger, close with the API's count, and for the data agent each cache part at its own price | tests/test_r2_s1.py, tests/test_sb_s3.py |
| `gerar.py` | local answer generator | tests/test_s5_resposta.py |
| `gitcheck.py` | git state read from the files of `.git`, without running git | tests/test_s5_resposta.py |
| `ingest.py` | PDF ingestion, only for documents whose license is recorded | tests/test_s1_ingestao.py |
| `lab.py` | command line: reads arguments and calls the modules | tests/test_cp_s4.py |
| `leitor_isolado.py` | reads one PDF in a child process with limits on memory, CPU, wall clock, file writes and output, and checks its output | tests/test_li_s5.py |
| `metas.py` | round 1 targets, fixed before measuring | tests/test_mv_s1.py |
| `metas_arquivo.py` | reads one section of `metas.json` | tests/test_mv_s1.py |
| `metas_lat.py` | targets and limits of the latency round | tests/test_lat_s1.py |
| `metas_r2.py` | targets and spend limits of round 2 | tests/test_r2_s1.py |
| `modelos_agente.py` | the models the data agent can ask for code: the fake model that costs nothing and 5 real models, each send reserved in the ledger under a US$ 0.80 ceiling, the key read from a file only at send time | tests/test_sb_s1.py, tests/test_sb_s3.py, tests/test_sb_s4.py |
| `operacao.py` | daily server readings: counts the days outside each fixed rule; writes nothing, sends nothing | tests/test_ao_s4.py |
| `perguntas.py` | page draw, question check, gold pages and reviewer sample | tests/test_s2_perguntas.py |
| `portao.py` | gate: a development arm against the last accepted one, on the same questions | tests/test_s1_ingestao.py |
| `ram.py` | memory ceiling per process and free memory at start | tests/test_s3_busca.py |
| `registro.py` | single run registry, one line per decision, chained by hash | tests/test_mv_s1.py |
| `relatorio.py` | reports, each ending with the human verdict line | tests/test_mv_s3.py |
| `relatorio_gasto.py` | spend report: reads one ledger and prints totals, states, real against estimated and the share of each limit, plus 1 cache line when the ledger has cache counts; writes nothing | tests/test_fo_s3.py, tests/test_sb_s3.py |
| `reproducao.py` | redoes the development check at no cost, read-only | tests/test_mv_s3.py |
| `rerank.py` | local reranker, only from the listed models | tests/test_r2_s5.py |
| `rerank_r2.py` | round 2 reranker arms and the arms of the final run | tests/test_r2_s5.py |
| `resposta.py` | answer with a page citation | tests/test_s5_resposta.py |
| `rodada2.py` | round 2: new Portuguese questions, reviewer sample and baseline | tests/test_r2_s3.py |
| `rodada_lat.py` | latency round: timing per stage, arms, cache and reports | tests/test_lat_s2.py |
| `s5.py` | round 1: reranker, cited answers, choice and final | tests/test_r2_s1.py |
| `sandbox_codigo.py` | runs the code a model wrote inside `bwrap`: no network, no user files, no keys, with limits | tests/test_sb_s1.py, tests/test_sb_s2.py |
| `stats.py` | Wilson 95% interval | tests/test_s2_perguntas.py |
| `texto_lat.py` | text of each rerank candidate: whole page or a cut | tests/test_lat_s2.py |

The rule for this table is checked by [tests/test_docs.py](../tests/test_docs.py): a new module in the root without a row here fails the tests.

## Why it is shaped this way

- Rules that change a result (counts, sums, limits, choices) live in modules the tests reach, not in scripts or notes.
- Files instead of services: the registry, the ledger and the reports are plain files that a reviewer can read with a text editor. The reasons are in [the decision records](decisions/).
- One module talks to the network, and a test reads the source of every other module to keep it that way.

## What this design does not do

- It does not isolate the process, except the PDF reader (see [isolation.md](isolation.md)) and the code a model writes for the data agent (see the [threat model](../threat-model.md#the-data-agent)): the lab runs with the rights of its user. The [threat model](../threat-model.md) lists this and seven other layers, with what each one shows and what it does not.
- It keeps no log of which passages were retrieved for each question.
- It runs on one machine, one command at a time; nothing here was built to serve users.
