# Numbers

Every number is one run of the lab on a fixed question set. The pairing seed, where there is one, is in the row. No number here is a promise about other data.

The lab numbers below were measured on text read with pypdf 5.1.0. The code now pins 7.4.2, and they were not measured again.

## Group 1: measured by the lab

| number | what | n | split | date | seed |
|---|---|---|---|---|---|
| 95/100 hit@5, Wilson 95% interval [88.8; 97.8] | best arm: embedding search, API reranker on the top 20, page passages | n=100 | final | 2026-12-21 | none |
| +28.0 points paired gain over the base arm, interval [+19.0; +37.0] | same arm against the base arm, 10 000 resamples | n=100 | final | 2026-12-21 | 20261221 |
| 7.0847 s p95 latency | same arm, every API round trip included | n=100 | final | 2026-12-21 | none |
| 67/100 = 67.0% hit@5 | first round, local models only, page passages with hybrid search | n=100 | final | 2026-12-21 | none |
| 64/83 and 83/83 hit@5 | base arm and chosen arm on the development set; the chosen arm is at the ceiling | n=83 | dev | 2026-12-21 | none |
| 7.55 s p95 latency | lowest-latency arm that kept quality, reranker on the top 20, page passages | n=83 | dev | 2026-12-22 | none |

## Group 2: simulation/calculation, not a lab run

| number | what | basis |
|---|---|---|
| limit of 4 items | if 4 questions the accepted arm gets right turn into misses, the paired change is -4.8 points, interval [-9.6; -1.2], so the gate fails | calculation on the 83-question development set |
| 3 items | with 3 lost items the interval is [-8.4; +0.0] and still touches 0, so the gate asks for human review | same calculation |
| +22.9 points, interval [+14.5; +32.5] | paired gain of the chosen arm over the base arm on the development set; the same figure is written by the lab itself | recomputed from the lab's development report, 83 questions |

Resumo em português: o grupo 1 traz medições do lab, cada uma com n, conjunto, data e semente; o grupo 2 é conta ou simulação, marcado como tal. Não há números de gasto.
