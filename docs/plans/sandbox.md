# Plan: a data agent whose code runs in a sandbox

Planned: 2026-12-25
Written: 2026-12-26

Summary of a private plan; this page was written during the build.

## Problem

A question about the spend ledger or the daily readings needed someone to write code. A model can write it, but that is code from a third party: run as the user, it reaches the network, the key and the user's files.

## Must never

- Run code from a model outside the sandbox, or offer an option to switch it off.
- Let that code see a key, the environment, a file of the user or the network.
- Send a line of the data files to a provider.
- Show an answer that no code computed.
- Spend more than US$ 1 in total, or spend at all without a separate go.

## Criteria

- Without a working `bwrap`, the command exits with code 6 before the model is asked (T-SB-10).
- Inside, a local service, an outside address and a DNS name all fail; the control connects (T-SB-12).
- The code sees only `LANG` and `PWD`, and no open file of the main program (T-SB-14).
- Memory, CPU, wall clock and output each stop the run with the limit named, with 0 processes left (T-SB-16).
- The ledger plus the worst case left must fit in US$ 0.80 before a send (T-SB-51).
- The rehearsal of the comparison uses 5 fake models, opens 0 connections and exits with 0 (T-SB-49).

## Out of scope

- The PDF reader, which keeps its child process.
- A hosted sandbox, gVisor or Firecracker.
- A filter of system calls.
- The results of the paid runs, which wait for more data.

## What changed from the plan

- Nothing in the criteria. The import check allows `subprocess` in `sandbox_codigo.py`, as planned.
