# Plan: the PDF reader has limits

Planned: 2026-12-25
Written: 2026-12-25

Summary of a private plan; this page was written during the build.

## Problem

The lab parsed PDFs in the same process that holds the API key, with no limit on memory, CPU or time. A PDF that made the reader spin or swell would take the whole run with it.

## Must never

- Pass the API key to the reader.
- Change the pages read, so that the scores move.
- Write a file when the reader stops.
- Leave a process of the reader alive after it stops.

## Criteria

- The limits are constants: 1,024 MiB, 120 s of CPU, 180 s of wall clock, 0 bytes written, 64 MiB of output (T-LI-01).
- The child sees only `LANG`; a fake key in the parent is not passed on (T-LI-02).
- Past the wall clock, the whole group, grandchild included, is gone 1 s later (T-LI-05).
- Output that is not one text per page gives `saída inválida` (T-LI-07).
- The child returns the same pages as the direct read (T-LI-11).
- `ingerir` exits with code 2 and writes 0 files when the reader stops (T-LI-12).

## Out of scope

- Blocking the network or the files of the same user.
- A hosted sandbox, gVisor or Firecracker.
- A test with a hostile PDF.

## What changed from the plan

- Nothing in the limits. The import check now allows `subprocess` in the reader module too.
