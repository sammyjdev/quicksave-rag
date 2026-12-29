Written after the decision, from dated project records.

# 0005 No arm was swapped for a faster one

Decided: 2026-12-22
Written: 2026-12-25

## Context

The chosen arm pays for its quality with time. A latency round tried faster variants on the development split: smaller rerankers, fewer candidates, shorter passages, sending two requests and taking the first answer, and batches. The rule to accept a change was a tail latency of at most 1.6 s with at least 79 of 83 questions right.

## Options

The arms measured are recorded. The verdict was recorded as the second of the options put to the owner; what the other verdict options were is not recorded.

## Decision

On 2026-12-22 the owner accepted the verdict: nothing changes, the current arm stays. The recorded reasons: no arm met the development rule; the fastest arm got 78 of 83 right, below the floor; the arm that kept every answer right still had a tail latency of about 5.6 s and cost twice as much. The recorded cause is the variation of the network and the API: the embedding of the question alone passed 2 s at the tail. The 7.55 s in [numbers.md](../../numbers.md) is the current arm, which sends one request per call; the arm at about 5.6 s sent two requests and kept the first answer, at twice the cost, so it is left out of that figure (latency round result, 2026-12-22).

## Consequences

- The final split was not scored again, so no final number changed.
- The README states that in this lab quality and speed were not found together.

## Evidence

- [numbers.md](../../numbers.md): the latency figures with their dates.
- [escolha_lat.py](../../escolha_lat.py): the choice rules of the latency round.
