# 0007 Fixed rules on a daily reading, not a monitoring service

Decided: 2026-12-25
Written: 2026-12-25

## Context

The server already took one reading a day. This record asks whether the signals on top of it should be built in the repository or bought as a hosted monitoring service, and writes down when buying would be the better answer.

## Need

- Count, for each rule, the days outside it, from a file anyone can read.
- Say plainly what one reading a day cannot see.
- Send no alert and take no action: a person decides.
- Run with no account, no key and no network, so that a clean clone shows it. Spend nothing on tools.

## Options

- Grafana Cloud, a hosted service for metrics, dashboards and alerts.
- Fixed rules and a report in the repository (this one).

## Buy

| option | plan and price | limits | read |
| --- | --- | --- | --- |
| Grafana Cloud | Free, US$ 0 a month, public price for a new account | 14 days of retention, 10,000 metric series a month | 2026-12-25, https://grafana.com/pricing/ |
| Grafana Cloud | Pro, from US$ 19 a month plus usage, public price for a new account | 13 months of metrics | 2026-12-25, https://grafana.com/pricing/ |

The free plan keeps 14 days; the real series has 20 days, so the free plan alone would already have dropped the first days of it.

## Build

- One module of about 150 lines, [operacao.py](../../operacao.py), with its tests, on top of the reading that already existed.
- Nothing to pay, and no new package.

## Decision

Build. The series is one reading a day of one server: a hosted service would add an agent, an account and a key to show a few numbers that a short report shows, and its free plan keeps less history than the lab has.

## When I would buy

- When readings come every minute, not once a day, from more than one server.
- When someone must be woken up by an alert, and the alert must reach them when the server itself is down.
- When more than one person needs to see the same dashboard without a clone of the repository.
- When the history needed is longer than a file can hold and still be read by hand.

## Consequences

- There is no screen and no alert: the report prints text.
- What happens between two readings is not seen; [docs/aiops.md](../aiops.md) says so.

## Evidence

- [operacao.py](../../operacao.py) and [tests/test_ao_s4.py](../../tests/test_ao_s4.py).
