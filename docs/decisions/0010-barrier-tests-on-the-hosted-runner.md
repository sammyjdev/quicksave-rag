# 0010 Barrier tests on the GitHub runner, with one Ubuntu lock turned off, instead of skipping them

Decided: 2026-12-28
Written: 2026-12-28

## Context

Record [0009](0009-bubblewrap-for-model-written-code.md) put the code a model writes inside `bwrap`, and gave each barrier a test. Where `bwrap` does not work, those tests are skipped with the reason, so a plain clone on a machine without it still runs the rest. The public test workflow ran on such a machine: the GitHub runner image does not install `bwrap`, and Ubuntu 24.04 blocks the user namespaces it needs. The run was green, and the barrier tests had not run. This record asks where they should run.

## Need

- The public test run shows that each barrier test ran, or it is red.
- It stays on the free runners of a public repository, with no secret, read-only rights and actions pinned by sha.
- It changes nothing on this server, on the repository settings or on any other machine.

## Options

- Keep the tests skipped on the runner, and only print how many were skipped, with a warning; the run stays green.
- Move to `ubuntu-latest`, now Ubuntu 26.04: its image does not install `bwrap` either, and it adds a profile that takes rights away from what runs inside `bwrap`.
- Run the job on an own machine, such as this server, registered as a runner: `bwrap` already works there.
- Keep the GitHub runner on `ubuntu-24.04`, install `bwrap` by apt and run it with the lock turned off, so a barrier test that cannot run is a failure (this one).

## Buy

| option | plan and price | condition | read |
| --- | --- | --- | --- |
| GitHub runner, `ubuntu-24.04` | US$ 0 for the standard runners in a public repository | public repository; a new machine for each job, with `sudo` and no password | 2026-12-28, https://docs.github.com/en/billing/concepts/product-billing/github-actions |
| GitHub runner, `ubuntu-latest` | US$ 0 for the standard runners in a public repository | now Ubuntu 26.04, with no report of `bwrap` working on it | 2026-12-28, https://github.com/actions/runner-images |
| own machine as a runner | hosted price not read; the machine is mine | code from a pull request would run on a machine that is kept between runs | 2026-12-28, https://docs.github.com/en/actions/concepts/runners/self-hosted-runners |

## Build

- [.github/workflows/tests.yml](../../.github/workflows/tests.yml) installs `bubblewrap`, runs `sysctl -w kernel.apparmor_restrict_unprivileged_userns=0` with `sudo`, and runs the tests with `EXIGE_SANDBOX=1` and their log written to a file.
- [tests/resumo_ci.py](../../tests/resumo_ci.py) reads that log and writes the summary of the run: the total and 0 skipped, or each skip with its reason and a red run.
- Nothing to pay, no new package and no account.

## Decision

Run the barrier tests on the GitHub runner with the lock turned off. `sudo` changes one Ubuntu setting only on that runner: the machine is new for each job and is deleted after it, so the setting does not reach the repository, this server or any other machine. Skipping with a warning keeps a green run that did not test the barriers. `ubuntu-latest` has no report of `bwrap` working. An own machine would run code from pull requests on a machine that is kept.

## When I would buy

- When the GitHub image stops letting the lock be turned off, or `bwrap` stops working on it: then the run stays red, and a runner of my own, for this repository only, is the next option.
- When the barriers need a kernel of their own to be tested: then a hosted sandbox, as record 0009 says.

## Consequences

- The public test run fails where a plain clone skips: with `EXIGE_SANDBOX=1`, a barrier test that cannot run is a failure, and the summary step turns any other skip red too, also the test of the reproduction command with loopback only.
- A plain clone without `bwrap` still skips those tests with the reason, as before.
- Whether this line of `bwrap` runs on the GitHub runner is shown only by the first run of the workflow there.

## Evidence

- [.github/workflows/tests.yml](../../.github/workflows/tests.yml), [tests/resumo_ci.py](../../tests/resumo_ci.py) and [tests/test_aj_s1.py](../../tests/test_aj_s1.py).
- Record [0009](0009-bubblewrap-for-model-written-code.md), unchanged.
- The test ids T-AJ-01 to T-AJ-14 named in the commit messages of this change were removed in the later test cut; four tests named for what they protect took their place, and the history was not rewritten.
- The block on the runner and the way out by `sysctl`: https://github.com/actions/runner-images/issues/10443, read on 2026-12-28.
