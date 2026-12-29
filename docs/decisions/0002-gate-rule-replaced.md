Written after the decision, from dated project records.

# 0002 The gate rule was replaced: upper end below zero, on 83 questions

Decided: 2026-12-22
Written: 2026-12-25

## Context

The gate compares a new development run with the last accepted one. The first written rule, in a study of how to run the lab like a product, failed a new run when the lower end of the paired interval was below zero, and its arithmetic used 33 questions.

## Options

Other options were not recorded. The records hold only the first rule and the one that replaced it.

## Decision

A review of the study found that the development results hold 83 questions per arm; the 33 lines were another file, the new Portuguese questions of round 2. The rule was rewritten on 2026-12-22: the gate fails a run only when the upper end of the paired interval is below zero, measured on the 83 questions. The recorded reason: the first rule would demand a significant gain from every new run, when the gate exists to catch a loss. When the interval touches zero, the gate asks for human review. The owner accepted the corrected study on 2026-12-22.

## Consequences

- The first rule is withdrawn and is not used for any published number; the README says so.
- With 83 questions one item is about 1.2 points: losing 4 items the accepted arm got right fails the gate, losing 3 asks for review (Group 2 of [numbers.md](../../numbers.md)).

## Evidence

- [portao.py](../../portao.py): the rule in code.
- [README.md](../../README.md), section "A retraction".
- [numbers.md](../../numbers.md), Group 2: the calculation of the limit.
