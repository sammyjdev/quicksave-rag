# A small retrieval lab, and what it can and cannot show

> **In one minute.** A one-person showcase of how results get decided: a search lab over Creative Commons rules text, with 100 questions kept for the final score. The best arm had the right page among its first 5 results for 95/100 (95% interval 88.8 to 97.8, one run, 2026-12-21). Next to it, a model writes a short Python program to answer a question about data, and the program runs behind barriers that each have a test; the public test run fails if one is skipped. The limits are in [threat-model.md](threat-model.md), the decisions in [docs/decisions/](docs/decisions/). To report a problem: [SECURITY.md](SECURITY.md). To suggest a fix: [CONTRIBUTING.md](CONTRIBUTING.md).

This is a short account of a hobby-scale retrieval-augmented question answering lab: a few hundred pages of Creative Commons rules text, 183 questions in English and Portuguese (150 in the first round, 33 Portuguese ones added to the development split in the second), and a handful of search arms compared on a fixed split. It is written to explain how results were decided, not to sell a system.

## Where to start

- Short read (about 3 minutes, no code): [docs/overview.md](docs/overview.md), or in Portuguese [docs/resumo.md](docs/resumo.md).
- Technical read: [docs/architecture.md](docs/architecture.md), then the decision records in [docs/decisions/](docs/decisions/) and the [threat-model.md](threat-model.md).
- Hands on: in a clean clone, run the spend report on a fictitious ledger, `.venv/bin/python -I lab.py relatorio-gasto --livro exemplos/gasto-ficticio.jsonl --perguntas 50` (see [Spend report](#spend-report)), the daily readings report on a fictitious series, `.venv/bin/python -I lab.py relatorio-operacao --serie exemplos/operacao-ficticia.csv` (see [Daily readings](#daily-readings)), or the tests, as in [Running the tests](#running-the-tests). None of them needs data, a key or the network.

## What was built

- Search over page-sized passages, with keyword, vector and hybrid arms, and an optional reranker on the top results.
- A fixed development split (83 questions) to choose an arm and a fixed final split (100 questions) scored once.
- A run registry where every line holds the hash of the line before it, and a gate that compares a new run with the last accepted one.

Numbers are in `numbers.md`; each has its count, split and date.

The code was written by AI agents under my direction. The names in the code, the command names and the program messages are in Portuguese; the comments are in English, and the glossary at the end translates the terms that recur.

## Results in one paragraph

The first round, with local models only, reached 67/100 on the final split. The second round added an API embedding model and an API reranker and reached 95/100 with a paired gain of +28.0 points. Both are one run on one question set.

## Trade-off: quality against latency

The best arm pays for its quality with time. Its p95 latency is 7.0847 s on the final split, with every API round trip counted. On the development set no arm reached a p95 of 1.6 s, and the arm with the shortest p95 among those that kept quality (at least 79 of 83) had 7.55 s. In this lab, quality and speed were not found together.

## A retraction

The first gate rule failed a new run when the lower end of the paired interval was below zero, measured on 33 questions. It was replaced by a rule that fails when the upper end of the interval is below zero, measured on 83 questions. The earlier rule is withdrawn and is not used for any number in this package.

## The development set is at its ceiling

The chosen arm scores 83/83 on the development set. An eval at 100% tracks regressions but provides no signal for improvement. So the development set can only tell us that nothing got worse, and further tuning has to be judged on new questions.

## Why the gain has no single cause

The step from 67 to 95 came from changing several things at once: the move from local to API models, the embedding model and the reranker. The runs were not set up to separate them, so there is no isolated cause for the gain. Anyone who reads "the reranker gave +28" is reading more than the lab measured.

## Reproduction

The command is `reproduzir-dev --saida <folder>`. It runs offline and costs nothing, in three levels:

1. Level 1 recomputes the tables of the development report from the saved per-question results and compares them with the registered numbers.
2. Level 2 rebuilds the base arm with the local embedding model and compares it item by item with the registry.
3. Level 3 reads the saved latency cache and recomputes its hit@5.

What does not reproduce without spending: the API arms, their latency, and anything that needs a new call to the API provider. Those are listed as "not redone" in the output, with the reason.

All three levels need private evidence: the saved per-question results, the registry and the latency cache. None of it is in this repository, so in a clean clone `reproduzir-dev` stops with exit code 2. The code and its tests are here; no corpus, indexes, weights or run records are included.

## Honest limits

- One question set, one run per arm; the intervals are the only statement of uncertainty.
- The questions come from one family of documents.
- The threat model in `threat-model.md` lists what the lab does not do about isolation.
- The documents behind the corpus are credited in `ATTRIBUTION.md`; the models named are in `NOTICE.md`.

## Resumo em português

Laboratório pequeno de busca com resposta citada. A rodada 1, só com modelos locais, fez 67/100; a rodada 2, com busca por vetor e reranqueador por API, fez 95/100 (+28,0 pontos pareados). O texto traz uma troca entre qualidade e latência, uma retratação da regra do portão (de 33 para 83 perguntas, com o limite superior do intervalo abaixo de zero), o teto do conjunto de desenvolvimento (83/83), a frase de que o ganho de 67 para 95 não tem causa isolada e a seção de reprodução com `reproduzir-dev`. O código e os testes estão neste repositório; o corpus, os índices, os pesos e os registros das rodadas não vêm junto.

## Running the tests

Python 3.12 on Linux. The tests use fake data in temporary folders and open no connection outside the machine.

```sh
git clone <repo-url> lab
cd lab
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
env -i PATH="$PATH" HOME="$HOME" LANG=C.UTF-8 .venv/bin/python -I -m unittest discover -s tests -t .
```

One test is skipped when `unshare` cannot cut the network of a child process.

This repository holds the code and its tests only: no corpus, indexes, weights or run records are included. The tests need none of them.

`modelos/MODELOS.md` is in Portuguese because the code reads it: it is the table of the local models, their pinned revisions and the sha256 of their weights. The first line of `requirements.txt` is a Portuguese comment about the CPU index for torch; that file is as the lab pinned it, except for one line: `pypdf` went from 5.1.0 to 7.4.2 because of published advisories. The retrieval numbers were measured on text read with 5.1.0 and were not measured again; in a private comparison of 767 pages, the two versions gave different text on 682.

## Folder layout

`lab.py` expects to sit at `tools/lab-rag/` inside a base folder. When it runs anywhere else, every command needs `--base <folder>`, and that folder must hold:

- `corpus-rpg/`: the PDF documents and `ATRIBUICAO.md`, the table of their licenses (your own corpus).
- `evidence/lab-rag/` (and `evidence/lab-rag-r2/`, `evidence/lab-rag-lat/` for the later rounds): questions, per-question results and run outputs.
- `tools/lab-rag/`: the price files, `metas.json`, the spend ledger and the saved choices.
- `cadeias/<id>/`: one folder per round (`rodada-1`, `rodada-2`, `rodada-latencia`), each with a state file that records the hash of the question set.

## Commands

Run as `.venv/bin/python -I lab.py <command> [options]`. In a clean clone, with no data, no key and no network, every command in the table below exits with code 2 and the message `erro: fora do checkout principal: use --base <pasta>`, before it reads any file or opens any connection: each one needs data that is not in this repository. The first steps are `relatorio-gasto` and `relatorio-operacao`, which read only the file they are given and run in a clean clone (see [Spend report](#spend-report) and [Daily readings](#daily-readings)).

| Command | Needs | Exit code in a clean clone |
|---|---|---|
| `ingerir`, `amostra`, `indexar`, `sortear` | needs your own corpus | 2 |
| `chunk-llm`, `indexar-api` | needs your own corpus, and the API variables | 2 |
| `conferir-perguntas`, `amostra-revisor`, `avaliar`, `responder`, `escolher`, `final`, `estimar`, `ganho` | needs your own corpus and private evidence | 2 |
| `sortear-r2`, `conferir-r2`, `amostra-revisor-r2`, `escolher-r2`, `avaliar-r2 --braco base` | needs your own corpus and private evidence | 2 |
| `fumaca-api`, `avaliar-r2 --braco emb:...\|rr:...\|llm:...` | needs your own corpus, private evidence and the API variables | 2 |
| `final-r2` | needs your own corpus, private evidence and, for an API arm, the API variables | 2 |
| `lat-s1` to `lat-s5`, `avaliar-lat`, `escolher-lat`, `final-lat` | needs your own corpus, private evidence and the API variables (without them `lat-s1` measures only the local arm; `escolher-lat` calls nothing) | 2 |
| `registrar`, `portao`, `conferir-registro`, `reproduzir-dev --saida <folder>` | needs private evidence (the registry and saved results) | 2 |

With `--base` pointing at a folder that lacks the data, every command exits with code 2 and a message that names what is missing (`erro: ...`), before any connection. The one exception is `conferir-registro`, which reports an empty registry and exits with code 0.

`ingerir` reads each PDF in a child process with limits on memory, CPU, wall clock, file writes and output, and with only `LANG` in its environment. If the child stops at a limit, crashes or returns output of the wrong shape, `ingerir` exits with code 2, prints `erro: <file>: leitor parou (<reason>)` and writes no file. What the child limits and what it still has: [docs/isolation.md](docs/isolation.md).

## The data agent

`perguntar` answers one question about two data files, the fictitious spend ledger and the fictitious daily readings of this repository, by asking a model for a short Python program and running it in a sandbox (a closed place on the server where the program has no network, no files of the user, no key and fixed limits). Only a checked value reaches the screen, with the code that computed it. With no `--modelo`, it uses a fake model that costs nothing and opens no connection:

```sh
.venv/bin/python -I lab.py perguntar "Quanto foi gasto no total?"
```

```text
DADOS FICTÍCIOS
pergunta: Quanto foi gasto no total?
resposta: 0.039
modelo falso: 0 chamadas, US$ 0
tentativas: 1 de 3
código que calculou a resposta (rodou no sandbox: sem rede, sem chave, sem arquivo do usuário):
...
```

`comparar-modelos --ensaio --saida <folder>` runs the 20-question comparison of the 5 models with fake senders and fictitious prices: it opens no connection, spends nothing, prints `ENSAIO: nenhum modelo real` first and writes `comparacao.md` in the folder. A run with real models needs `--rodada fumaca|completa`, `--livro` and `--precos`, and spends money; it is not part of this repository's tests. The comparison between the real models is not published here: it waits for more data.

```sh
.venv/bin/python -I lab.py comparar-modelos --ensaio --saida /tmp/ensaio
```

`--comparar-esforco` asks each question once in `low` and once in `medium` per model, and `comparacao.md` puts the 2 efforts side by side (output, reasoning, cost, time). Its rehearsal, with fake senders and no spending:

```sh
.venv/bin/python -I lab.py comparar-modelos --ensaio --comparar-esforco --saida /tmp/ensaio-esforco
```

| module | what it does | test |
|---|---|---|
| [sandbox_codigo.py](sandbox_codigo.py) | runs the program inside `bwrap` with one fixed command line and limits | [tests/test_sb_s2.py](tests/test_sb_s2.py) |
| [agente_dados.py](agente_dados.py) | the `perguntar` command: question, code, run, checked value, up to 3 attempts | [tests/test_sb_s1.py](tests/test_sb_s1.py) |
| [modelos_agente.py](modelos_agente.py) | the fake model and the 5 real models, each send reserved in the spend ledger | [tests/test_sb_s3.py](tests/test_sb_s3.py) |
| [comparar_modelos.py](comparar_modelos.py) | the `comparar-modelos` command: 20 questions, grading, order, daily limit and the rehearsal | [tests/test_sb_s4.py](tests/test_sb_s4.py) |

Where `bwrap` does not work, both commands exit with code 6 before a model is asked, and the barrier tests are skipped with the reason. When no attempt gives a valid answer, `perguntar` exits with code 7. Ctrl+C during a run exits with code 130. What each barrier holds, with its test, and what none holds: [threat-model.md](threat-model.md#the-data-agent). Why `bwrap` and not a hosted service: [docs/decisions/0009-bubblewrap-for-model-written-code.md](docs/decisions/0009-bubblewrap-for-model-written-code.md).

## API contract

Only the commands that call the API need it: `fumaca-api`, `indexar-api`, `chunk-llm`, `avaliar-r2 --braco emb:...|rr:...|llm:...`, `final-r2` (API arms only), `lat-s1` to `lat-s5`, `avaliar-lat` and `final-lat`. `estimar --slice S3|S4|S5|S6` prints the estimate per arm and calls nothing.

These search commands read three variables from the process environment:

- `LAB_API_BASE`: the base address of an OpenAI-compatible API. It must start with `https://`. The code appends `/openai/embeddings` and `/openai/chat/completions` to it, so give the base without those paths.
- `LAB_API_KEY`: the key, sent only in the `Authorization: Bearer` header.
- `LAB_LLM_MODELO`: the id of the chat model, needed by `chunk-llm` and `fumaca-api`.

If one is missing, or the address does not start with `https://`, `lab.py` exits with code 2, names the variable and opens no connection. For the search commands, set the key in the environment of one command only. Never `echo` it, never run with `set -x`, never pass it as an argument and never write it to a file.

The data agent does not take its key from these variables: `modelos_agente.py` reads it from the file named in `AGENTE_CHAVE_<APELIDO>_ARQUIVO`, or asks for it with `--pedir-chaves`. That file should be mode 0600, outside the repository, with a name ending in `.chave`; the program warns only about the mode.

## Spend limits

The limits live in `metas.json` and are read again before every call: commands on the development split stop at US$ 0.60, a round stops at US$ 0.80, and the ceiling is US$ 1.00. The data agent has its own ceiling of US$ 0.80, set in `modelos_agente.py`. The ledger `gasto.jsonl` only gets new lines, under a lock.

## Spend report

`relatorio-gasto --livro <file> [--perguntas <n>]` reads a spend ledger and prints the total, the total per slice, command and model, the ids in each state, real against estimated cost in US$ and in tokens, the share of each of the three limits above, the cost per question when `--perguntas` is given, and a part on what to check. It needs no `--base`, no key and no network, and writes no file. Exit codes: 0 ok; 2 wrong options, or a ledger that mixes fictitious and real lines (then it prints no total); 4 missing or unreadable ledger. How the ledger is written, and what this does not do: [docs/finops.md](docs/finops.md).

On the fictitious ledger of this repository (every line is marked `ficticio`, so the first line of the output says so):

```sh
.venv/bin/python -I lab.py relatorio-gasto --livro exemplos/gasto-ficticio.jsonl --perguntas 50
```

```text
DADOS FICTÍCIOS
livro: gasto-ficticio.jsonl (sha256 457264b967ed0795f8c9ee9935511550766ce1d679d91ad4e17406058ef5b225)
6 chamadas (13 linhas)
total: US$ 0.0390
por slice:
  S3: US$ 0.0300
  S4: US$ 0.0090
por comando:
  avaliar: US$ 0.0350
  estimar: US$ 0.0000
  final: US$ 0.0040
por modelo:
  (sem modelo): US$ 0.0000
  exemplo/embedder: US$ 0.0100
  exemplo/llm: US$ 0.0040
  exemplo/reranker: US$ 0.0250
ids por estado:
  estimativa: 1 (est-0001)
  reservada: 1 (c0005)
  recusada: 1 (c0004)
  falhou: 1 (c0003)
  fechada: 2 (c0001, c0002)
real contra estimado (chamadas fechadas):
  US$ 0.0300 real / 0.0370 estimado = 0.811
  tokens 2900 real / 3700 estimado = 0.784
parte usada dos limites (metas_r2, lidos de metas.json):
  GASTO_DEV_USD 0,60: 6,5%
  GASTO_PARADA_USD 0,80: 4,9%
  TETO_USD 1,00: 3,9%
por pergunta: US$ 0.000780 (50 perguntas); por 1.000 perguntas: US$ 0.7800
Para conferir:
  reserva aberta: 1 (c0005)
  fechada sem contagem da API: nenhum
  fechada sem usd_real: nenhum
  estado desconhecido: nenhum
```

## Daily readings

`relatorio-operacao --serie <file>` reads a series of daily server readings (columns `data, turno_parado_min, memoria_disponivel_pct, cpu_some_avg60, fila_total, oom_kill, inicios_servico, nota`) and prints, for each fixed rule, the days outside it over the days read, with the minimum, median and maximum, then the days with no reading and what one reading a day cannot see. It sends no alert, takes no action, needs no `--base`, no key and no network, and writes no file. Exit codes: 0 ok; 2 wrong options, a missing file, a missing column, a repeated date, a value that is not a number (the message names the line), or a series that mixes fictitious and real lines. Why fixed rules and no model: [docs/aiops.md](docs/aiops.md).

On the fictitious series of this repository:

```sh
.venv/bin/python -I lab.py relatorio-operacao --serie exemplos/operacao-ficticia.csv
```

```text
DADOS FICTÍCIOS
série: operacao-ficticia.csv (sha256 963e1e2bfc24b78d21f521037e50c120f330b3330138b24897076b0261a88af0)
30 dias lidos, de 2026-01-01 a 2026-01-31
dias sem leitura: 1 (04)
regras (dias fora / dias lidos; mínimo, mediana e máximo do valor medido):
  turno parado > 30 min: 2/30 dias (06, 30); mínimo 0, mediana 0, máximo 52,5
  memória disponível < 30%: 3/30 dias (12, 13, 25); mínimo 18, mediana 56,15, máximo 79,3
  memória disponível < 20%: 1/30 dias (13); mínimo 18, mediana 56,15, máximo 79,3
  pressão de CPU >= 4: 2/30 dias (09, 17); mínimo 0,73, mediana 1,89, máximo 4,6
  fila > 0: 1/30 dias (20); mínimo 0, mediana 0, máximo 3
  falta de memória (OOM) > 0: 1/30 dias (21); mínimo 0, mediana 0, máximo 1
  reinício do serviço > 0: 2/30 dias (24, 28); mínimo 0, mediana 0, máximo 1
O que a leitura diária não vê:
  - o que acontece entre duas leituras: um pico de memória, uma falta de memória ou uma fila que acaba antes da leitura seguinte
  - dois reinícios entre as mesmas duas leituras contam como um
  - a causa: a leitura mostra o que mudou, não por quê; cada sinal pede uma pessoa para investigar
  - o custo e o tempo de resposta de cada chamada, que ficam no livro de gasto
Somente leitura: 0 alertas, 0 ações
```

## Prices

Each paid search command reads its price file (`precos-r2.json`, or `precos-lat.json` for the latency commands) from `tools/lab-rag/`. A model whose `acessado_em` is not today's date makes the command exit with code 4 before any call. The example below is fictitious: the models, prices and address are invented.

```json
{"modelos": {
  "exemplo/embedder": {"usd_1m_entrada": 0.01, "usd_1m_saida": null, "fonte": "https://example.invalid/pricing", "acessado_em": "2026-01-31"},
  "exemplo/llm": {"usd_1m_entrada": 0.02, "usd_1m_saida": 0.04, "fonte": "https://example.invalid/pricing", "acessado_em": "2026-01-31"}
}}
```

## What may leave the machine

Only page text that meets all 3 conditions is sent: the license `CC-BY-4.0`, `api` in the 8th column of the document's line in `corpus-rpg/ATRIBUICAO.md` (a line with 7 columns counts as `local`), and the document id in `API_PERMITIDOS` of `api_braco.py`. Any other text makes `api_braco.py` exit with code 2 before the call. The questions of the lab and the fixed instructions in the code are the only other text sent. A page with fewer than 20 characters, not counting spaces, is not indexed.

The data agent sends no document text. With a real model, `perguntar` and `comparar-modelos` send to the model provider the question, the names of the columns of the two data files, which are in the fixed instructions, and, for a correction, the last code and the error type with its line. The values in the data files stay on the machine.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok (for `portao`, also `passa` and `revisao humana`) |
| 2 | wrong input, rule or text of another origin; missing variable or blocked command; broken registry chain; file outside the gate rules |
| 3 | RAM ceiling |
| 4 | spend ceiling, price not read today, missing or corrupt spend ledger, estimator below the real cost |
| 5 | the API failed (after 3 attempts) |
| 6 | `portao` failed the arm (`hi` < 0); for `perguntar` and `comparar-modelos`, the sandbox is not available (`bwrap` missing or not working) |
| 7 | `perguntar`: no valid answer after the attempts |

## Reporting a problem

For a vulnerability, follow [SECURITY.md](SECURITY.md). For a wrong number, a broken link or an unclear sentence, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Glossary

The Portuguese terms that recur in commands, files and messages:

| Term | Meaning |
|---|---|
| `amostra` | sample |
| `avaliar` | evaluate |
| `braço` | arm (one search configuration) |
| `cadeia` | chain (the folder of one round) |
| `chamada`, `chamadas` | call, calls |
| `chave` | key |
| `conferir` | check |
| `dias` | days |
| `dono` | owner |
| `escolher`, `escolha` | choose, choice |
| `estimar` | estimate |
| `falta` | missing |
| `fictício` | fictitious |
| `fila` | queue |
| `fumaça` | smoke test |
| `ganho` | gain |
| `gasto` | spend |
| `indexar` | index |
| `ingerir` | ingest |
| `leitor parou` | the reader stopped |
| `leitura` | reading |
| `livro` | ledger |
| `memória` | memory |
| `operação` | operations |
| `página` | page |
| `parada` | stop limit |
| `pdf ilegível` | unreadable PDF |
| `pergunta`, `perguntas` | question, questions |
| `portão` | gate |
| `preço`, `preços` | price, prices |
| `registro`, `registrar` | registry, register |
| `regra` | rule |
| `reinício` | restart |
| `relatório` | report |
| `reproduzir` | reproduce |
| `reserva`, `reservada` | reservation, reserved |
| `responder` | answer |
| `revisor` | reviewer |
| `rodada` | round |
| `saída` | output |
| `saída grande`, `saída inválida` | large output, invalid output |
| `série` | series |
| `sortear` | draw (at random) |
| `tempo de CPU`, `tempo de relógio` | CPU time, wall-clock time |
| `teto` | ceiling |
| `trecho` | passage |
| `turno parado` | stopped turn |
| `veredito humano` | human verdict |
