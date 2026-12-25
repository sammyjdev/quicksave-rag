# Plan: a spend report anyone can run

Planned: 2026-12-25
Written: 2026-12-25

Summary of a private plan; this page was written during the build.

## Problem

The lab limits and records every paid call, but nothing turned the ledger into an answer: how much a round cost, how much of each limit it used, whether the estimate was honest and what one question costs. And no command ran in a clean clone.

## Must never

- Count a call twice, or add spend in a second place: the total comes only from `Livro.somar`.
- Write to the ledger or create a file.
- Print real and fictitious lines as one total.
- Need a key, the network or private data.

## Criteria

- The example ledger has the real format, invented models and the fictitious mark on every line (T-FO-01).
- On the worked example the total is US$ 0.0350, real against estimated 0.811, and the limit shares are 5,8%, 4,4% and 3,5% (T-FO-02).
- The total equals `Livro.gasto()` and every breakdown adds up to it (T-FO-03).
- A missing or broken ledger exits with code 4, wrong options with code 2, and no file changes (T-FO-07).
- A fully fictitious ledger is marked on the first line; a mixed one prints no total (T-FO-10).
- The README output is the byte-exact output of a clean clone (T-VT-19).

## Out of scope

- Reading the provider's bill.
- Alerts, a screen or a hosted page.
- Changing the guard, the limits or `numbers.md`.

## What changed from the plan

- The example ledger also holds an open reservation, so that the checks part has something to show. Its total is US$ 0.0390, not the US$ 0.0350 of the worked example, which stays as a test case.
- The report prints the ledger's file name and sha256, not its path.
