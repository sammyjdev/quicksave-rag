# Spend: how each paid call is limited, recorded and checked

FinOps here means one small thing: knowing, before and after each paid call to the API, what it costs and how much of the limit is left. Two rounds of the lab called one API provider, named here only by its role: it served the embedding model, the passage cutter and the reranker ([decision record 0004](decisions/0004-search-and-reranker-through-an-api.md)). Every call went through the spend guard in [gasto.py](../gasto.py), and the guard writes one ledger, `gasto.jsonl`, that only gets new lines.

The report `relatorio-gasto` reads that ledger and prints the totals. It runs in a clean clone on the fictitious ledger [exemplos/gasto-ficticio.jsonl](../exemplos/gasto-ficticio.jsonl); the README shows the command and its output.

## Before the call

- The guard estimates the tokens of the call from the text length (`est_embed`, `est_rerank`, `est_chat`).
- It reads the price of the model from a price file, and only a price read today counts: another date stops the command with exit code 4.
- The three limits come from `metas.json` through [metas_r2.py](../metas_r2.py): development commands stop at US$ 0.60, a round at US$ 0.80, and the ceiling is US$ 1.00.
- Code: [gasto.py](../gasto.py). Tests: [tests/test_r2_s1.py](../tests/test_r2_s1.py) (estimates, prices of another day, limits).

## During the call

- The guard rereads the ledger under a lock, adds what was spent and the new estimate, and refuses the call when the sum passes the limit. A refusal is written to the ledger too.
- When the call may go, it writes two lines, `estimada` and `reservada`, before any byte leaves the machine. A reservation counts as spent until it is closed.
- Code: [gasto.py](../gasto.py) (`Guarda.reservar`). Tests: [tests/test_r2_s1.py](../tests/test_r2_s1.py) (refusal, lock, a line another thread is still writing).

## After the call

- The guard closes the reservation with the token count the API returned (`fechada`), or with the estimate when the API returned no count; a failed call is closed as `falhou` at its estimate.
- When the API counts more than 1.5 times the estimate, the command stops with exit code 4: the estimator is below the real cost.
- The report compares real and estimated cost of the closed calls, in US$ and in tokens, shows how much of each limit was used, and lists what to check: open reservations, closed calls without the API count, closed calls without a cost and unknown states.
- Code: [gasto.py](../gasto.py) (`Guarda.fechar`) and [relatorio_gasto.py](../relatorio_gasto.py). Tests: [tests/test_r2_s1.py](../tests/test_r2_s1.py) and [tests/test_fo_s3.py](../tests/test_fo_s3.py).

## What it found

The two real ledgers were read with the same command, from the lab's own ledger, on the day of this page; the provider's bill was not checked against the ledger.

| number | what | period | source | type |
| --- | --- | --- | --- | --- |
| US$ 0.3652 | spend of round 2: 3,775 closed calls; real against estimated cost 0.815 | 2026-12-21 | `relatorio-gasto` on the round 2 ledger | measured |
| US$ 0.4159 | spend of the latency round: 2,545 closed calls; real against estimated cost 0.842 | 2026-12-22 | `relatorio-gasto` on the latency round ledger | measured |
| US$ 0.0390 | total of the example ledger in this repository | none | [exemplos/gasto-ficticio.jsonl](../exemplos/gasto-ficticio.jsonl) | fictitious |

The round 2 ledger also holds 1 reservation that was never closed; the report lists it under what to check and counts it at its estimate, which is below US$ 0.0001 of the total.

In both rounds the real cost was below the estimate, so the estimator erred on the side of stopping early. These numbers say what the lab recorded, not what the account was charged.

## What it does not do

- It does not read the provider's bill or its usage page; a difference between the ledger and the bill would not show here.
- It does not know prices by itself: a price is whatever the price file says on that day.
- It guards one lab on one machine. It is not a budget for an account, a team or several services.
- It sends no alert and takes no action: the report is read by a person.
- The choice to build this instead of buying a tracing service is in [decision record 0006](decisions/0006-spend-ledger-instead-of-a-tracing-service.md).
