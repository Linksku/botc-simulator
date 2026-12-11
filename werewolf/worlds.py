"""The hypothesis space: every possible set of wolves."""
import math
from itertools import combinations

BIG = 1e6  # log-weight for a certainty


class WorldSpace:
    """All C(n, k) wolf sets, plus fast helpers for log-weights over them."""
    _cache = {}

    @classmethod
    def get(cls, n, k):
        if (n, k) not in cls._cache:
            cls._cache[(n, k)] = cls(n, k)
        return cls._cache[(n, k)]

    def __init__(self, n, k):
        self.n, self.k = n, k
        self.worlds = list(combinations(range(n), k))
        self.sets = [frozenset(w) for w in self.worlds]
        self.size = len(self.worlds)
        self.containing = [[] for _ in range(n)]  # player -> indices of worlds where they're a wolf
        for i, w in enumerate(self.worlds):
            for t in w:
                self.containing[t].append(i)

    def add_row(self, base, row):
        """base[i] + sum(row[t] for t in world i) - unrolled for speed."""
        W = self.worlds
        if self.k == 1:
            return [b + row[x] for b, (x,) in zip(base, W)]
        if self.k == 2:
            return [b + row[x] + row[y] for b, (x, y) in zip(base, W)]
        if self.k == 3:
            return [b + row[x] + row[y] + row[z] for b, (x, y, z) in zip(base, W)]
        if self.k == 4:
            return [b + row[x] + row[y] + row[z] + row[u] for b, (x, y, z, u) in zip(base, W)]
        return [b + sum(row[t] for t in w) for b, w in zip(base, W)]

    def marginals(self, scores):
        """Per-world log-weights -> P(each player is a wolf)."""
        m = max(scores)
        ex = [math.exp(s - m) for s in scores]
        tot = sum(ex)
        return [sum([ex[i] for i in idx]) / tot for idx in self.containing]
