# How it was built

The code was written by AI agents under my direction. What stayed with me: the request, the decisions, the limits (what may be spent, what may leave the machine, what must never happen) and the merge. Each step of the work had a written plan with criteria, a builder, a separate reviewer and my approval before anything was published.

| part | what was done | where to see it | what checks it |
|---|---|---|---|
| plan | each round started from written criteria; targets and spend limits were fixed before measuring | [metas.json](../metas.json), [metas.py](../metas.py), [decision records](decisions/) | [tests/test_mv_s1.py](../tests/test_mv_s1.py) holds the values of `metas.json` equal to the ones fixed at the start |
| architect | one command line over small modules, files instead of services, one network module | [architecture.md](architecture.md), [lab.py](../lab.py) | [tests/test_docs.py](../tests/test_docs.py) fails when a module has no row in the module table; [tests/test_s1_ingestao.py](../tests/test_s1_ingestao.py) reads the imports of every module |
| develop | ingestion, passage cutting, search arms, reranking, cited answers, spend guard | [ingest.py](../ingest.py), [busca.py](../busca.py), [gasto.py](../gasto.py) | the tests in [tests/](../tests/), one file per step of each round |
| validate | a fixed development split to choose and a final split scored once; a gate against the last accepted run | [portao.py](../portao.py), [registro.py](../registro.py), [numbers.md](../numbers.md) | [tests/test_mv_s1.py](../tests/test_mv_s1.py) for the registry chain; [tests/test_s1_ingestao.py](../tests/test_s1_ingestao.py) for the gate |
| test | tests on fake data in temporary folders, with no network and no key | [tests/](../tests/), [the test workflow](../.github/workflows/tests.yml) | the workflow runs the same suite as a clean clone on every pull request, after it prepares the sandbox (`bwrap` installed and the user namespace lock turned off), and it fails where a plain clone skips: a barrier test that cannot run there is a failure, and any skipped test turns the run red |
| document | an account of the results, the numbers with their conditions, a threat model and two summaries | [README.md](../README.md), [numbers.md](../numbers.md), [threat-model.md](../threat-model.md), [overview.md](overview.md) | [tests/test_docs.py](../tests/test_docs.py) checks links, the numbers of the summaries against `numbers.md` and the parts of each record |
| organize | dated decision records, an append-only spend ledger, a run registry chained by hash | [decision records](decisions/), [gasto.py](../gasto.py), [registro.py](../registro.py) | [tests/test_docs.py](../tests/test_docs.py) for the records; [tests/test_r2_s1.py](../tests/test_r2_s1.py) for the ledger |

What the agents did not decide: what to build, what to spend, what to publish and when. Those answers are dated in the decision records where they shaped the code.
