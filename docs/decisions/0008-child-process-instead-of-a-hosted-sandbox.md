# 0008 A child process with limits, not a hosted sandbox

Decided: 2026-12-25
Written: 2026-12-25

## Context

The lab reads PDFs in the same process that holds the API key, with no limit on memory or time. This record asks whether the reader should move to a hosted sandbox, to an isolation layer run on the server, or to a child process with operating system limits, and writes down when buying would be the better answer.

## Need

- A PDF that spins or swells stops at a limit, with a clear message, and does not take the run with it.
- The reader does not get the API key.
- The pages read are the same as before, so the scores do not move.
- It runs in a clean clone with no account, no key and no network. Spend nothing.

## Options

- Modal, a hosted service that runs code in sandboxes.
- E2B, a hosted service of cloud sandboxes.
- gVisor or Firecracker, isolation layers run on the server itself.
- A child process with limits set by the operating system (this one).

## Buy

| option | plan and price | condition | read |
| --- | --- | --- | --- |
| Modal | Starter, US$ 0 a month plus compute, with US$ 30 of compute credit a month; sandbox CPU US$ 0.1419 per core per hour, memory US$ 0.024 per GiB per hour | public page, account type not stated | 2026-12-25, https://modal.com/pricing |
| E2B | Hobby, US$ 0 with a one-time credit of US$ 100; Pro, US$ 150 a month plus usage | public page, account type not stated | 2026-12-25, https://e2b.dev/pricing |
| gVisor | no price: open source, Apache-2.0 | needs to be installed and run on the server | 2026-12-23, https://github.com/google/gvisor |
| Firecracker | no price: open source, Apache-2.0 | needs to be installed and run on the server | 2026-12-23, https://github.com/firecracker-microvm/firecracker |

## Build

- One module of about 120 lines, [leitor_isolado.py](../../leitor_isolado.py), with its tests, and a change of a few lines in `ingest.py`.
- Nothing to pay, no new package and no account.

## Decision

Build. The documents are the lab's own, listed with a fixed checksum. What has to be contained is a reader that spins or swells, and limits on a child process do that. A hosted sandbox would send the documents to a third party and add an account and a key; gVisor or Firecracker would add a layer to install and keep up on the server. Neither is needed for documents the lab already trusts by checksum.

## When I would buy

- When the lab runs code from third parties, such as code written by a model.
- When it reads documents from strangers, not only its own listed documents.
- At that point the child process is not enough: it still has the network, the files of the same user and the same kernel, and a hosted sandbox or gVisor closes more of that.

## Consequences

- A PDF that goes past a limit stops the run with code 2 and a reason; no file is written.
- The child still has the network, the files of the same user, with any credential in them, and the same kernel; [docs/isolation.md](../isolation.md) says so.

## Evidence

- [leitor_isolado.py](../../leitor_isolado.py) and [tests/test_li_s5.py](../../tests/test_li_s5.py).
