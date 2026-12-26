# 0009 Bubblewrap on the server for code written by a model, not a hosted sandbox

Decided: 2026-12-26
Written: 2026-12-26

## Context

Record [0008](0008-child-process-instead-of-a-hosted-sandbox.md) chose a child process with limits for the PDF reader, and said when it would buy: when the lab runs code from third parties, such as code written by a model. The data agent does exactly that. It asks a model for a short Python program that answers one question about two data files, and runs it. This record asks where that program should run.

## Need

- The program has no network, no files of the user, no key and no way to start other processes.
- Memory, CPU, wall clock, disk and output each have a limit, and a run past one stops with the limit named.
- Each barrier has a test with a control that shows it would fail without the barrier.
- It runs on this server with no account, no new package and no money; where the tool is missing, the command stops with code 6 before the model is asked.

## Options

- Modal, a hosted service that runs code in sandboxes.
- E2B, a hosted service of cloud sandboxes.
- gVisor, an isolation layer with its own kernel in user space, run on the server.
- Bubblewrap (`bwrap`), already on the server: new namespaces for network, files, processes and users, with limits set before the program runs (this one).
- Firecracker was left out: it needs `/dev/kvm`, which this server does not have.

## Buy

| option | plan and price | condition | read |
| --- | --- | --- | --- |
| Modal | Starter, US$ 0 a month plus compute, with US$ 30 of compute credit a month; Team, US$ 250 a month with US$ 100 of credit; sandbox CPU US$ 0.1419 per core per hour, memory US$ 0.024 per GiB per hour | public page, account type not stated | 2026-12-26, https://modal.com/pricing |
| E2B | Hobby, US$ 0 with a one-time credit of US$ 100 and 10 sandboxes at once; Pro, US$ 150 a month plus usage; 1 vCPU US$ 0.000014 per second | public page; some new accounts are asked for a one-time card check of US$ 5 | 2026-12-26, https://e2b.dev/pricing |
| gVisor | no price: open source, Apache-2.0 | needs to be installed and run on the server | 2026-12-26, https://github.com/gvisor/gvisor |
| bubblewrap (built) | no price: open source, version 0.9.0 already installed on the server | needs user namespaces to work on the server | 2026-12-26, https://github.com/containers/bubblewrap |

## Build

- [sandbox_codigo.py](../../sandbox_codigo.py), about 210 lines, starts the program inside `bwrap` with one fixed command line, and [tests/test_sb_s2.py](../../tests/test_sb_s2.py) tests each barrier against a control.
- Nothing to pay, no new package and no account.

## Decision

Build with bubblewrap. A hosted sandbox would send the data files to a third party and add an account and a key, and the data agent already sends the question and the column names to a model provider; one more party is not needed for two small files. gVisor would close more of the kernel, but it is one more layer to install and keep up, and the tests below show what bubblewrap holds without it.

## When I would buy

- When the code runs on data that is not the lab's own, or for people other than its author.
- When a fault in the shared kernel would cost more than the hosted price: then gVisor, or a hosted sandbox with its own kernel.
- When the server loses user namespaces and `bwrap` stops working, so every run exits with code 6.

## Consequences

- The program runs with no network, an empty root with 8 approved names, no key and no new processes, under limits; [threat-model.md](../../threat-model.md) names the test for each barrier and what none of them holds.
- It still shares the kernel of the server, with no filter of system calls, and can read `/usr`.
- Where `bwrap` does not work, `perguntar` and `comparar-modelos` exit with code 6 and the barrier tests are skipped with the reason.

## Evidence

- [sandbox_codigo.py](../../sandbox_codigo.py), [tests/test_sb_s1.py](../../tests/test_sb_s1.py) and [tests/test_sb_s2.py](../../tests/test_sb_s2.py).
- Record [0008](0008-child-process-instead-of-a-hosted-sandbox.md), unchanged.
