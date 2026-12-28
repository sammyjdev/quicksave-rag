# Threat model of a small retrieval lab

This page says what the lab does and does not do about eight kinds of risk. It was re-read on the public commit that added the code, `Add the retrieval lab code and its tests`, which has every file named below except `leitor_isolado.py`. That file came later, in `Read each PDF in a child process with limits on memory, CPU, time and output`, and rows 4, 5 and 6 were rewritten then. It is a list of what is shown, not a claim of protection. The test column names the test in `tests/` that checks what the row shows; `none` means no test does.

Reading: 1 has, 6 partial, 1 has not.

| # | layer | state | what it shows | condition | file | test |
|---|---|---|---|---|---|---|
| 1 | process | has not | nothing isolates the process from the operating system | none; the lab runs with the same rights as its user | none | none |
| 2 | files | partial | the lab folder is private to its user; the reproduction command writes only under the folder it is given | holds only for that command; nothing stops other code from reading or writing elsewhere | reproducao.py | T-MV-46 |
| 3 | network and egress | partial | one module talks to the network and a test reads the source of every other module; the reproduction command ran with loopback only in a test | a source check is not an operating system block; the connection test passes whenever nobody listens on the port | api_braco.py | T-84 |
| 4 | resources | partial | each PDF is read in a child process with 1,024 MiB of virtual memory, 120 s of CPU, 180 s of wall clock, 0 bytes written to files and 64 MiB of output; its whole process group is killed when it ends; the memory of the run is still measured after it | the limits hold only for the PDF child; the rest of the run has no limit on time, processes or CPU, and the child still shares the same kernel | ram.py, leitor_isolado.py | T-82, T-LI-05 |
| 5 | secrets | partial | the key is read only from the process environment and is hidden from the printed form of the client; the PDF child gets an environment with only `LANG`, so the key is not in it | the child still reads the files of the same user, with any credential in them, and still has the network; an environment variable can still leak by other routes; the key is a real one with a spending limit | api_braco.py, leitor_isolado.py | T-79, T-LI-02 |
| 6 | untrusted data | partial | only listed documents with a fixed checksum are read, model weights are checked against a list and are not loaded from the network, citations are checked against the passages; a PDF is parsed in a child process whose output is checked before use | the child has the network, the files of the same user and the same kernel; retrieved text goes to the prompt without an untrusted mark; the tests are limit tests, with no test of a hostile file | ingest.py, leitor_isolado.py | T-43, T-LI-07 |
| 7 | audit | partial | the run registry is append-only and every line holds the hash of the line before it | no log of what was retrieved for each question | registro.py | T-MV-15 |
| 8 | spend | has | a ledger that only grows, a price read on the day, ceilings, and an estimate below the real bill is an error | the real bill was not checked against the ledger | gasto.py | T-72 |

Layer 1 is the one the lab does not have, and the line below is the only place this page uses a protection word:

Layer 1, process: the lab has no OS sandbox. Nothing here claims it is secure.

Resumo em português: oito camadas, uma tem, seis são parciais e uma não tem. A página diz o que cada arquivo mostra e em que condição; não afirma proteção.
