# Reading PDFs in a child process with limits

The lab reads its documents with pypdf. A PDF that makes the reader spin or swell used to take the whole run with it, in the same process that holds the API key. Now [leitor_isolado.py](../leitor_isolado.py) reads each PDF in a child process: a separate program started for that one file, with limits set by the operating system before it runs. `ingerir` calls it for every PDF. Its tests: [tests/test_li_s5.py](../tests/test_li_s5.py).

## How the child is started

- `python -I`: the child ignores the user's Python settings and the current folder.
- Its environment holds only `LANG`, so a key in the parent's environment is not passed on.
- Its input is closed, its working folder is `/`, and it runs in its own process group, so the whole group can be stopped at once.
- Its output is one JSON text: the pypdf version and a list of texts, one per page. The parent checks that shape before it uses any of it.
- When the child ends, the parent stops reading even if a program the child started still holds the output open, and it kills the group before it collects the child's exit (T-LI-15).
- A relative path is made absolute before the child gets it, because the child runs in `/` (T-LI-14).

## Limits

These are limit tests, not attack tests: each one makes a child go past one limit on purpose and checks that it stops. None of them tries a hostile PDF.

| limit | test | what it does not contain |
| --- | --- | --- |
| 1,024 MiB of virtual memory | T-LI-03 | the memory of the parent and of the rest of the run |
| 120 s of CPU | T-LI-04 | a child that waits without using the CPU; the wall clock covers that |
| 180 s of wall clock, then the whole process group is killed | T-LI-05, T-LI-10, T-LI-15 | work the child hands to another program outside its group |
| 0 bytes written to files | T-LI-09 | reading files: the child can read every file of the same user |
| 64 MiB of output | T-LI-06 | what the output says: a valid text can still be wrong |
| only `LANG` in the environment | T-LI-02 | a credential kept in a file of the same user |
| output checked before use: one text per page | T-LI-07 | the text inside each page, which still goes to the prompt |

When the child stops, `ingerir` exits with code 2, prints `erro: <file>: leitor parou (<reason>)` and writes no file. The reason is one of six: `memória` (memory), `tempo de CPU` (CPU time), `tempo de relógio` (wall clock), `saída grande` (large output), `saída inválida` (invalid output), `pdf ilegível` (unreadable PDF) (T-LI-12).

## What the child still has

- The network: nothing blocks a connection from the child.
- The files of the same user, with any credential in them: it can read them, though it cannot write to a file.
- The same kernel: a fault in the operating system reaches the child and the parent alike.

That is why the [threat model](../threat-model.md) keeps these layers at `partial`, and layer 1, process, at `has not`.

## What it measured

| number | what | period | source | type |
| --- | --- | --- | --- | --- |
| 767 | pages read by the child from the 2 PDFs of the lab | 2026-12-25 | a private comparison with the direct read of the earlier code | measured |
| 0 | pages different from the direct read, same order, same pypdf version | 2026-12-25 | same | measured |
| 222 MiB | peak resident memory of a child, against a limit of 1,024 MiB of virtual memory | 2026-12-25 | same | measured |
| 26.6 s | CPU of the 2 children together, against a limit of 120 s for each | 2026-12-25 | same | measured |
| 5 of 5 | limits that stopped a toy program before the reader was written: memory, CPU, wall clock, file size, process group | 2026-12-25 | a private toy program | measured |

The comparison and the toy program ran on one server, with Python 3.12 and pypdf 5.1.0. The text of the PDFs is not in this repository.

The memory limit is on virtual memory, while the 222 MiB above is resident memory, so the two do not compare directly. The one virtual figure is 230 MiB, measured once on 2026-12-25 on the same server before the reader was written, and not measured again; what was checked with the limit on is that both PDFs were read in full, with the same text.

Buying a hosted sandbox instead: [decisions/0008-child-process-instead-of-a-hosted-sandbox.md](decisions/0008-child-process-instead-of-a-hosted-sandbox.md).
