# Threat model of a small retrieval lab

This page says what the lab does and does not do about eight kinds of risk. It was re-read on the public commit that added the code, `Add the retrieval lab code and its tests`, which has every file named in rows 1 to 8 except `leitor_isolado.py` and `modelos_agente.py`. `leitor_isolado.py` came later, in `Read each PDF in a child process with limits on memory, CPU, time and output`, and rows 4, 5 and 6 were rewritten then. `modelos_agente.py`, the files of the section [The data agent](#the-data-agent) and the key file in row 5 came later still, in the commits that added the data agent, starting with `Answer a data question with code run in a bwrap sandbox, with a fake model`; that section and row 5 were re-read against that code on 2026-12-28. It is a list of what is shown, not a claim of protection. The test column names the test in `tests/` that checks what the row shows; `none` means no test does.

Reading: 1 has, 6 partial, 1 has not.

| # | layer | state | what it shows | condition | file | test |
|---|---|---|---|---|---|---|
| 1 | process | has not | nothing isolates the process from the operating system | none; the lab runs with the same rights as its user | none | none |
| 2 | files | partial | the lab folder is private to its user; the reproduction command writes only under the folder it is given | holds only for that command; nothing stops other code from reading or writing elsewhere | reproducao.py | T-MV-46 |
| 3 | network and egress | partial | one module talks to the network and a test reads the source of every other module; the reproduction command ran with loopback only in a test | a source check is not an operating system block; the connection test passes whenever nobody listens on the port | api_braco.py | T-84 |
| 4 | resources | partial | each PDF is read in a child process with 1,024 MiB of virtual memory, 120 s of CPU, 180 s of wall clock, 0 bytes written to files and 64 MiB of output; its whole process group is killed when it ends; the memory of the run is still measured after it | the limits hold only for the PDF child; the rest of the run has no limit on time, processes or CPU, and the child still shares the same kernel | ram.py, leitor_isolado.py | T-82, T-LI-05 |
| 5 | secrets | partial | the search commands read the key from the process environment and the data agent reads it from the file named in `AGENTE_CHAVE_<APELIDO>_ARQUIVO`, with 1 warning when that file is open to group or others; the key is hidden from the printed form of the client; the PDF child gets an environment with only `LANG`, so the key is not in it | the child still reads the files of the same user, with any credential in them, and still has the network; an environment variable can still leak by other routes; the key is a real one with a spending limit | api_braco.py, modelos_agente.py, leitor_isolado.py | T-79, T-SB-29, T-SB-60, T-LI-02 |
| 6 | untrusted data | partial | only listed documents with a fixed checksum are read, model weights are checked against a list and are not loaded from the network, citations are checked against the passages; a PDF is parsed in a child process whose output is checked before use | the child has the network, the files of the same user and the same kernel; retrieved text goes to the prompt without an untrusted mark; the tests are limit tests, with no test of a hostile file | ingest.py, leitor_isolado.py | T-43, T-LI-07 |
| 7 | audit | partial | the run registry is append-only and every line holds the hash of the line before it | no log of what was retrieved for each question | registro.py | T-MV-15 |
| 8 | spend | has | a ledger that only grows, a price read on the day, ceilings, and an estimate below the real bill is an error | the real bill was not checked against the ledger | gasto.py | T-72 |

Layer 1 is the one the lab does not have, and the line below is the only place this page uses a protection word:

Layer 1, process: the lab has no OS sandbox. Nothing here claims it is secure.

That holds for the whole search lab: the commands that read PDFs, build indexes, search and score run with the rights of their user, and the table above stays as it is. The one exception is the data agent below, and only for the code a model writes for it.

## The data agent

`perguntar` and `comparar-modelos` ask a model for a short Python program that answers one question about two data files. The program runs inside `bwrap`, started by [sandbox_codigo.py](sandbox_codigo.py) with one fixed command line; the main program, which holds the key and talks to the provider, runs outside it. Each barrier has 1 test, and each test has a control that shows it would fail without the barrier. Where `bwrap` does not work, the commands exit with code 6 and these tests are skipped with the reason. The public test run fails where a plain clone skips: it sets `EXIGE_SANDBOX=1`, so a barrier test that cannot run is a failure there, and any skipped test turns the run red ([record 0010](docs/decisions/0010-barrier-tests-on-the-hosted-runner.md)).

| barrier | test | what it does not hold |
| --- | --- | --- |
| network: only `lo` inside; a local service, an abstract socket, an outside address and a DNS name all fail | T-SB-12 | the main program, which still has the network |
| files: the root holds only 8 approved names; `/etc`, `/home`, `/proc`, `/var` and the user's folder do not exist inside | T-SB-13 | `/usr`, which is mounted read-only and can be read |
| keys: the program sees only `LANG` and `PWD`, and no open file of the main program | T-SB-14 | a key the main program puts in the question or the prompt |
| disk: writing fails outside `/tmp` and stops at 16 MiB inside it; nothing is left after the run | T-SB-15 | what the program prints, which is checked as a value, not as text |
| limits: 512 MiB of memory, 5 s of CPU, 10 s of wall clock, 64 KiB of output, each named when it stops the run | T-SB-16 | a run that ends inside the limits with a wrong value |
| processes: creating a process or a thread, or raising its own limit, fails | T-SB-17 | the same kernel, shared with the main program |
| user rights: 0 capabilities, and no new user namespace | T-SB-18 | a fault in the kernel itself |
| clean end: after Ctrl+C or `kill -9` of the main program, 0 sandbox processes are left after 2 s | T-SB-19 | a process outside the sandbox group |

## What no barrier holds

- The same kernel: the program shares the kernel of the server, and there is no filter of system calls (seccomp).
- `/usr` is readable: the program can read the installed programs and libraries.
- A harmful instruction in the question: the question goes to the model as it was typed, and the model may follow it; the barriers above only limit what the code can reach.
- A wrong answer that runs without error: the value is checked for its shape, not for being right.
- The provider reads the question: the question, the column names, the code and the error type go to the model provider.
- Up to 16 bits per correction chosen by the code: when a run fails, the name of the error and its line go back to the model, so code that fails on purpose can pass a little of what it read. The line is sent only when it falls inside the code sent, of up to 3,000 bytes: 17 names times at most 3,001 lines stays under 16 bits.

## OWASP map

The data agent against the OWASP items closest to it: the Top 10 for LLM Applications (LLM) and the Top 10 for Agentic Applications (ASI). Each row says what limits the risk here, the tests that show it and what is missing.

| OWASP item | what limits it here | test | what is missing |
| --- | --- | --- | --- |
| LLM06 Excessive Agency | one task only; the program sees two data files, with no network, no key and no file of the user | T-SB-12, T-SB-13, T-SB-14, T-SB-18 | no person approves the code before it runs |
| LLM10 Unbounded Consumption | 3 attempts, 2,000 output tokens, 10,000 bytes per request, worst case checked against US$ 0.80 before the first send; limits of time and memory | T-SB-16, T-SB-24, T-SB-25, T-SB-36, T-SB-38 | the ceiling counts one ledger file; another file starts from zero |
| ASI05 Unexpected Code Execution | the code runs inside `bwrap`, with 0 capabilities, no new process and nothing left at the end | T-SB-15, T-SB-17, T-SB-18, T-SB-19 | no check of the code before it runs, no filter of system calls, and the code is shown on the screen but not kept |

## When to read it again

Read this page again when a change touches `sandbox_codigo.py`, `modelos_agente.py`, `agente_dados.py`, `leitor_isolado.py`, `api_braco.py`, `gasto.py`, `ram.py`, `reproducao.py`, `ingest.py`, `registro.py` or the test workflow, or when the code gets a new way out to the network.

Resumo em português: oito camadas, uma tem, seis são parciais e uma não tem. A página diz o que cada arquivo mostra e em que condição; não afirma proteção.
