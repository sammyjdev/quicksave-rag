# Plan: signals from daily readings, with a person deciding

Planned: 2026-12-25
Written: 2026-12-25

Summary of a private plan; this page was written during the build.

## Problem

The server took a reading every day, but nothing turned the readings into signals, and nothing said what one reading a day cannot see. No command for it ran in a clean clone.

## Must never

- Send an alert or take an action.
- Write a file or change the series.
- Publish an hour, a name, a version, a port, an id or the size of the machine.
- Publish a real count whose cause is not explained.

## Criteria

- Each rule is checked at its exact limit: 30.0 minutes is inside, 30.1 is outside (T-AO-01).
- The report gives days outside over days read, the minimum, median and maximum, the missing days, what the reading cannot see and the read-only line (T-AO-02).
- The module imports no network code and writes nothing (T-AO-04).
- Wrong input exits with code 2 and names the line; only a header gives 0 days read (T-AO-05).
- The example series has 30 dates, 1 missing day and every rule outside at least once (T-AO-08).
- The README output is the byte-exact output of a clean clone (T-VT-28).

## Out of scope

- A model, alerts, a screen or a hosted page.
- Reading the server's logs to find causes.

## What changed from the plan

- The real aggregates are not published: the causes of the events in them are not explained yet, so the page shows only the fictitious series.
