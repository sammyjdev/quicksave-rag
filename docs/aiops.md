# Daily server readings: fixed rules, and a person decides

The lab runs on one small server. Once a day, a reading records how long a work turn stood still, how much memory was free, the CPU pressure, the queue, out-of-memory kills and whether the service had started again. [operacao.py](../operacao.py) turns those readings into signals for a person to look at. It sends no alert and takes no action. Its tests: [tests/test_ao_s4.py](../tests/test_ao_s4.py).

## Why fixed rules and no model

These are fixed rules, with no model. The real series behind this page is 20 days of one server, with few events of each kind: too few to train a model, and too few to test one, because a test needs events the model has not seen. A fixed rule can be read, argued with and checked at its exact limit; each limit is a constant in [operacao.py](../operacao.py) with a test at the limit.

| rule | outside when |
| --- | --- |
| stopped turn | more than 30 minutes |
| low memory | less than 30% free |
| very low memory | less than 20% free |
| CPU pressure | 4 or more |
| queue | more than 0 |
| out of memory | more than 0 kills |
| service started again | more than 0 |

## Try it

```sh
.venv/bin/python -I lab.py relatorio-operacao --serie exemplos/operacao-ficticia.csv
```

It needs no `--base`, no key and no network, writes no file and leaves the series unchanged. A missing column, a repeated date or a value that is not a valid number (not a number, not finite, negative or written with `_`) exits with code 2 and names the line; a missing file exits with code 2 and says the series is missing or unreadable. The README shows the whole output.

## What it found

On the fictitious series of this repository, January 2026 with one day missing:

| number | what | period | source | type |
| --- | --- | --- | --- | --- |
| 30 | days read | 2026-01-01 to 2026-01-31, fictitious | `relatorio-operacao` on `exemplos/operacao-ficticia.csv` | fictitious |
| 1 | day with no reading | 2026-01-01 to 2026-01-31, fictitious | same | fictitious |
| 2 of 30 | days with a stopped turn over 30 minutes | 2026-01-01 to 2026-01-31, fictitious | same | fictitious |
| 3 of 30 | days below 30% free memory | 2026-01-01 to 2026-01-31, fictitious | same | fictitious |
| 1 of 30 | days below 20% free memory | 2026-01-01 to 2026-01-31, fictitious | same | fictitious |
| 2 of 30 | days with the service started again | 2026-01-01 to 2026-01-31, fictitious | same | fictitious |

The real readings are not in this repository. The command was run on them in private, and its counts matched an earlier count by a different script with no difference. They stay out until the cause of the events in them is explained, because a count without a cause invites the wrong conclusion.

## One case

This case uses the fictitious series.

- Signal: on day 13, free memory was 18%, below both memory rules.
- Hypothesis: a large job ran close to the time of the reading.
- Not measured: which process held the memory, and whether it stayed low between the readings.
- Decision by a person: look at what ran that day before changing any limit; nothing is restarted or changed by the report.

## What the daily reading cannot see

- What happens between two readings: a peak of memory, an out-of-memory kill or a queue that ends before the next reading.
- Two restarts between the same two readings count as one.
- The cause: the reading shows what changed, not why.
- The cost and the response time of each call; those are in the spend ledger, see [finops.md](finops.md).

Read only: 0 alerts, 0 actions. Buying a monitoring service instead: [decisions/0007-fixed-rules-instead-of-a-monitoring-service.md](decisions/0007-fixed-rules-instead-of-a-monitoring-service.md).
