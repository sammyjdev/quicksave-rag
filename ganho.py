"""Paired hit@5 gain by percentile bootstrap."""
import random

N_REAMOSTRAS = 10000
SEMENTE = 20261221


def bootstrap(a, b):
    """a, b: hit@5 (0/1) per question, in the same order. Returns (`ganho`, ci_low, ci_high) of mean(b) - mean(a)."""
    n = len(a)
    d = [y - x for x, y in zip(a, b)]
    rng = random.Random(SEMENTE)
    medias = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(N_REAMOSTRAS))
    lo = medias[int(0.025 * N_REAMOSTRAS)]
    hi = medias[int(0.975 * N_REAMOSTRAS) - 1]
    return sum(d) / n, lo, hi
