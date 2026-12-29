Written after the decision, from dated project records.

# 0004 Search model and reranker through an API, not only local models

Decided: 2026-12-21
Written: 2026-12-25

## Context

Round 1 ran with local models only and reached 67/100 on the final split, with Portuguese questions at 12 of 33. The local reranker raised the development score but at a tail latency of about 12.4 s and close to 2 GiB of memory, outside the limits of the round. The default rule of round 1 was no key, local only, and the API not measured.

## Options

- Stay local only.
- Use an API provider for the embedding model, the passage cutter and the reranker.
- Among API models, three were set aside: one because its model page could not be read, one because it cuts input at 512 tokens, and one because no advantage for Portuguese was found in what was read.

## Decision

On 2026-12-21 the owner allowed an API provider for the embedding model, the passage cutter and the reranker, and wrote that data leaving the machine was not a concern as long as it was more performant and light. Spend was capped at US$ 1 for the round, and only text under the CC BY 4.0 license may be sent. While building, the owner asked to measure quality first.

## Consequences

- Round 2 reached 95/100 on the final split, with a paired gain of +28.0 points (see [numbers.md](../../numbers.md)).
- The round 1 rule said an API arm wins only if it is better on quality, latency and memory. The API arm missed the latency target, so it was kept by the owner's ruling to measure quality, not by that rule.
- Every paid call goes through the spend guard, and the gain has no single cause, because several things changed at once.

## Evidence

- [numbers.md](../../numbers.md), Group 1.
- [api_braco.py](../../api_braco.py) (the only network module) and [gasto.py](../../gasto.py) (the spend guard).
- [README.md](../../README.md), sections "What may leave the machine" and "Why the gain has no single cause".
