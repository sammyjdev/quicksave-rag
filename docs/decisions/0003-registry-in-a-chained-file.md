Written after the decision, from dated project records.

# 0003 A run registry in a chained file, not a tracking server

Decided: 2026-12-23
Written: 2026-12-25

## Context

Each round ends with numbers that later rounds and the gate depend on. They need one place where a line, once written, cannot be changed without it showing.

## Options

- A study read eight open tools for experiment tracking and monitoring: DVC, MLflow, Evidently, Langfuse, Phoenix, Prometheus, Grafana and the OpenTelemetry Collector. None was recommended at the time.
- A signature or an external log for the registry: refused.
- A plain file in the repository, each line holding the hash of the line before it.

## Decision

The registry is one append-only file, `registro.jsonl`, and every line holds the sha256 of the bytes of the line before it. The owner approved the plan that holds it on 2026-12-23. The recorded reasons: the signature and the external log need a key or an account, outside the zero-cost limit and the rule on secrets; the self-hosted tracing tool asks for more machine (at least 4 cores and 16 GiB in its own example) than the lab had; a file and git add no new process.

## Consequences

- Any edit to an old line breaks the chain, and `conferir-registro` reports it.
- There is no dashboard and no query language: the registry is read as text.
- The memory and upkeep cost of the other tools was not measured; the comparison was left as a gap.

## Evidence

- [registro.py](../../registro.py) and its tests in [tests/test_mv_s1.py](../../tests/test_mv_s1.py).
