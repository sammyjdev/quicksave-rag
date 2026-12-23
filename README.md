# A small retrieval lab, and what it can and cannot show

This is a short account of a hobby-scale retrieval-augmented question answering lab: a few hundred pages of Creative Commons rules text, 150 questions in English and Portuguese, and a handful of search arms compared on a fixed split. It is written to explain how results were decided, not to sell a system.

## What was built

- Search over page-sized passages, with keyword, vector and hybrid arms, and an optional reranker on the top results.
- A fixed development split (83 questions) to choose an arm and a fixed final split (100 questions) scored once.
- A run registry where every line holds the hash of the line before it, and a gate that compares a new run with the last accepted one.

Numbers are in `numbers.md`; each has its count, split and date.

## Results in one paragraph

The first round, with local models only, reached 67/100 on the final split. The second round added an API embedding model and an API reranker and reached 95/100 with a paired gain of +28.0 points. Both are one run on one question set.

## Trade-off: quality against latency

The best arm pays for its quality with time. Its p95 latency is 7.0847 s on the final split, with every API round trip counted. On the development set no arm reached a p95 of 1.6 s, and the arm with the shortest p95 among those that kept quality (at least 79 of 83) had 7.55 s. In this lab, quality and speed were not found together.

## A retraction

The first gate rule failed a new run when the lower end of the paired interval was below zero, measured on 33 questions. It was replaced by a rule that fails when the upper end of the interval is below zero, measured on 83 questions. The earlier rule is withdrawn and is not used for any number in this package.

## The development set is at its ceiling

The chosen arm scores 83/83 on the development set. An eval at 100% tracks regressions but provides no signal for improvement. So the development set can only tell us that nothing got worse, and further tuning has to be judged on new questions.

## Why the gain has no single cause

The step from 67 to 95 came from changing several things at once: the move from local to API models, the embedding model and the reranker. The runs were not set up to separate them, so there is no isolated cause for the gain. Anyone who reads "the reranker gave +28" is reading more than the lab measured.

## Reproduction

The command is `reproduzir-dev --saida <folder>`. It runs offline and costs nothing, in three levels:

1. Level 1 recomputes the tables of the development report from the saved per-question results and compares them with the registered numbers.
2. Level 2 rebuilds the base arm with the local embedding model and compares it item by item with the registry.
3. Level 3 reads the saved latency cache and recomputes its hit@5.

What does not reproduce without spending: the API arms, their latency, and anything that needs a new call to the API provider. Those are listed as "not redone" in the output, with the reason. The code is not public, so this section does not invite anyone to repeat the runs.

## Honest limits

- One question set, one run per arm; the intervals are the only statement of uncertainty.
- The questions come from one family of documents.
- The threat model in `threat-model.md` lists what the lab does not do about isolation.
- The documents behind the corpus are credited in `ATTRIBUTION.md`; the two models named are in `NOTICE.md`.

## Resumo em português

Laboratório pequeno de busca com resposta citada. A rodada 1, só com modelos locais, fez 67/100; a rodada 2, com busca por vetor e reranqueador por API, fez 95/100 (+28,0 pontos pareados). O texto traz uma troca entre qualidade e latência, uma retratação da regra do portão (de 33 para 83 perguntas, com o limite superior do intervalo abaixo de zero), o teto do conjunto de desenvolvimento (83/83), a frase de que o ganho de 67 para 95 não tem causa isolada e a seção de reprodução com `reproduzir-dev`. O código não é público.
