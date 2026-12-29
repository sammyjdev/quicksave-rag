# 0006 A spend ledger and a report of my own, not a tracing service

Decided: 2026-12-25
Written: 2026-12-25

## Context

The lab pays an API per call. The spend guard and its ledger already existed; this record asks whether the report on top of them should be built or bought, and writes down when buying would be the better answer.

## Need

- Stop a call before it is made when it would pass a limit, not only record it afterwards.
- Total, real against estimated cost and the share of each limit, from a file anyone can read.
- Run with no account, no key and no network, so that a clean clone shows it.
- Spend nothing on tools.

## Options

- Langfuse Cloud, a hosted tracing service that records the cost of each model call.
- Langfuse on the lab's own machine.
- A ledger and a report in the repository (this one).

## Buy

| option | plan and price | limits | read |
| --- | --- | --- | --- |
| Langfuse Cloud | Hobby, US$ 0 a month | 50,000 units a month, 30 days of data, 2 users | 2026-12-25, https://langfuse.com/pricing |
| Langfuse Cloud | Core, US$ 29 a month | 100,000 units a month, 90 days of data | 2026-12-25, https://langfuse.com/pricing |
| Langfuse on my machine | price not read | its own example asks for at least 4 cores, 16 GiB of memory and 100 GiB of disk | 2026-12-22, from the vendor's self-hosting page as read in an earlier study |

Whether the hosted service can refuse a call before a limit was not read.

## Build

- The guard and the ledger were already there, with their tests. The report adds one module of about 150 lines and its tests.
- It reads the ledger under the same lock the guard writes with, so it never sees half a line.
- Cost: nothing to pay, and no new package.

## Decision

Build. The need that matters most, refusing a call before it is made, sits in the guard, which runs where the call starts; a tracing service records what happened. The self-hosted option asks for more machine than the lab has, and the hosted one adds an account and a key for a lab that runs without both.

## When I would buy

- When several people or services spend on the same account and need one view across them.
- When the question is not only "how much" but "which request, prompt and answer", across many services: that is what tracing tools are for.
- When the ledger is too large to read and check by hand.
- When someone must see the numbers without a clone of the repository.

## Consequences

- The report has no screen: it prints text, and the README shows its output.
- The ledger is not compared with the provider's bill; [docs/finops.md](../finops.md) says so.

## Evidence

- [relatorio_gasto.py](../../relatorio_gasto.py) and [tests/test_fo_s3.py](../../tests/test_fo_s3.py).
- [gasto.py](../../gasto.py) and [tests/test_r2_s1.py](../../tests/test_r2_s1.py).
