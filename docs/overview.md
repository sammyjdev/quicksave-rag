# Overview

This repository is a small RAG (retrieval-augmented generation: a program that first finds the passages that answer a question and then answers from them, citing the page) lab that I directed from the first question to the last test. It is a hobby-scale lab, not a product, and it is written to show how the work was planned, built, measured and checked.

## What it does

The lab reads a few hundred pages of Creative Commons rules text, cuts them into passages, and compares several ways of finding the right page for a question in English or Portuguese. Every way of searching is scored on the same fixed questions, and the final questions are scored once, so the result cannot be tuned to them.

## What came out

- The first round, with local models only, found the right page for 67/100 final questions.
- The second round added a search model and a reranker reached through an API and found it for 95/100, a paired gain of +28.0 points over the base.
- The best arm pays with time: 7.0847 s of tail latency (the time under which nineteen of twenty answers arrive).
- On the development questions the chosen arm scores 83/83, so that set can only show that nothing got worse.

Each number has its count, split and date in [numbers.md](../numbers.md).

## How it was kept honest

- Targets and spend limits were written down before anything was measured.
- Every paid call is estimated, checked against three spend limits and recorded in a ledger that only grows. This is FinOps (keeping the cost of a system visible and inside a limit decided in advance).
- A run registry chains each line to the one before it, and a gate compares a new run with the last accepted one.
- A threat model lists what the lab does not protect against, starting with the fact that the search lab has no sandbox (a boundary that stops a program from reaching the rest of the machine).

## Where to go next

- [How it was built](how-it-was-built.md): seven parts of the work, each with the file that shows it and what checks it.
- [Architecture](architecture.md): the path from a document to the gate, and every module with its test.
- [Decisions](decisions/): why each main choice was made, with the dates.
- [Resumo em português](resumo.md).
