Written after the decision, from dated project records.

# 0001 A fixed question set, and a final split scored once

Decided: 2026-12-21
Written: 2026-12-25

## Context

The lab compares several ways of finding the right page for a question. If the same questions are used to choose an arm and to report its score, the score is tuned to those questions and says little about new ones.

## Options

Other options were not recorded. The records list this rule as already fixed before the round 1 plan, carried over from a measuring method approved earlier for another project, and not put to a question.

## Decision

The questions are split once: a development split to compare and choose, and a final split that is scored once, after the choice. Uncertainty is stated with a Wilson 95% interval and arms are compared paired, question by question. The owner approved the round 1 plan that holds the rule on 2026-12-21.

## Consequences

- The final command refuses to run when a final report already exists, so a second score needs a deliberate step.
- Round 2 used that step once: its final split was scored first with the base arm and then, after the owner wrote that a new test was authorized, with the API arm. The first report was kept, not overwritten.
- The latency round ran no final at all.
- The development split grew from 50 to 83 questions in round 2; at 83/83 it can only show that nothing got worse (see [numbers.md](../../numbers.md)).

## Evidence

- [numbers.md](../../numbers.md): the final and development scores, each with n, split and date.
- [stats.py](../../stats.py) and [ganho.py](../../ganho.py): the interval and the paired gain.
