# Threat model of a small retrieval lab

This page says what the lab does and does not do about eight kinds of risk. It was re-read on the public commit that added the code, `Add the retrieval lab code and its tests`; every file named below is in that commit. It is a list of what is shown, not a claim of protection. The test column names the test in `tests/` that checks what the row shows; `none` means no test does.

Reading: 1 has, 6 partial, 1 has not.

| # | layer | state | what it shows | condition | file | test |
|---|---|---|---|---|---|---|
| 1 | process | has not | nothing isolates the process from the operating system | none; the lab runs with the same rights as its user | none | none |
| 2 | files | partial | the lab folder is private to its user; the reproduction command writes only under the folder it is given | holds only for that command; nothing stops other code from reading or writing elsewhere | reproducao.py | T-MV-46 |
| 3 | network and egress | partial | one module talks to the network and a test reads the source of every other module; the reproduction command ran with loopback only in a test | a source check is not an operating system block; the connection test passes whenever nobody listens on the port | api_braco.py | T-84 |
| 4 | resources | partial | memory is read before the run and the peak is measured after it | measured after the fact, so it does not contain the run; no limit on time, processes or CPU | ram.py | T-82 |
| 5 | secrets | partial | the key is read only from the process environment and is hidden from the printed form of the client | an environment variable can still leak by other routes; the key is a real one with a spending limit | api_braco.py | T-79 |
| 6 | untrusted data | partial | only listed documents with a fixed checksum are read, model weights are checked against a list and are not loaded from the network, citations are checked against the passages | documents are parsed in the same process; retrieved text goes to the prompt without an untrusted mark; no test of a hostile file | ingest.py | T-43 |
| 7 | audit | partial | the run registry is append-only and every line holds the hash of the line before it | no log of what was retrieved for each question | registro.py | T-MV-15 |
| 8 | spend | has | a ledger that only grows, a price read on the day, ceilings, and an estimate below the real bill is an error | the real bill was not checked against the ledger | gasto.py | T-72 |

Layer 1 is the one the lab does not have, and the line below is the only place this page uses a protection word:

Layer 1, process: the lab has no OS sandbox. Nothing here claims it is secure.

Resumo em português: oito camadas, uma tem, seis são parciais e uma não tem. A página diz o que cada arquivo mostra e em que condição; não afirma proteção.
