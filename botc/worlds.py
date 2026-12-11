"""The hypothesis space: every possible (demon, minions) assignment, as arrays.

A world is a demon and a few minions (index arrays). Per-player evidence (a row of
log-likelihoods, one per player) becomes per-world scores by looking up each world's evil
players, and per-world weights become per-player beliefs by summing them back the same way -
so inference costs a few array operations however many worlds there are (15 players: 5,460).

Some characters change the shape of the evil team (a script's `world_shape`): a Lord of Typhon's
team is a line with it in the middle and one Minion more ("line"); a Summoner's game has no Demon
until the third night ("no demon": the demon index is -1). Each shape is a family of worlds with
its share of the prior (log_prior); the minion slots are padded with -1 where a world has fewer.
Index -1 always reads a padding zero (rows are extended by one entry at the end).
"""
from itertools import combinations

import numpy as np

BIG = 1e6  # log-weight for a certainty


def shapes_of(script, m):
    """The world families a script needs besides the usual one: ((shape, P(that shape)), ...)
    from its characters (Character.world_shape), the way Setup.deal deals: a Demon at random, then
    its Minions (one more for some: a Lord of Typhon's) - one of them a shaped Minion as often as it's
    among them, replacing the Demon ([No Demon]: a Summoner); else the Demon's own shape, if any."""
    demons = [c for c in script if c.kind == "D"]
    minions = [c for c in script if c.kind == "M"]
    out = {}
    for d in demons:
        k = 0 if d.chooses_minions else m + d.extra_minions
        p_none = 0.0
        for c in minions:
            if c.world_shape:
                p = min(k / max(len(minions), 1), 1.0)
                out[c.world_shape] = out.get(c.world_shape, 0.0) + p / len(demons)
                p_none += p
        if d.world_shape:
            out[d.world_shape] = out.get(d.world_shape, 0.0) + max(1 - p_none, 0.0) / len(demons)
    return tuple(sorted(out.items()))


class WorldSpace:
    _cache = {}

    @classmethod
    def get(cls, n, m, shapes=()):
        key = (n, m, tuple(shapes))
        if key not in cls._cache:
            cls._cache[key] = cls(n, m, tuple(shapes))
        return cls._cache[key]

    @classmethod
    def for_script(cls, n, m, script):
        return cls.get(n, m, shapes_of(script, m))

    def __init__(self, n, m, shapes=()):
        self.n, self.m = n, m
        families = [(name, p) for name, p in [("usual", 1.0 - sum(p for _, p in shapes))] + list(shapes)
                    if p > 1e-9 and self._family(name, n, m)]  # (a shape no deal can make - every Demon a Lord
        # of Typhon: no usual worlds; a line longer than the table)
        worlds, fam = [], []
        for f, (name, _) in enumerate(families):
            for d, ms in self._family(name, n, m):
                worlds.append((d, ms))
                fam.append(f)
        self.size = len(worlds)
        self.shapes = [name for name, _ in families]
        self.family = np.array(fam)
        self.mcount = np.array([len(ms) for _, ms in worlds])                     # minions in each world
        self.mmax = int(self.mcount.max())
        self.demon = np.array([d for d, _ in worlds])                              # -1: no Demon
        self.minions = np.array([tuple(ms) + (-1,) * (self.mmax - len(ms)) for _, ms in worlds],
                                dtype=int).reshape(self.size, self.mmax)          # world x minion slot (-1: none)
        self.evil_sets = [frozenset(((d,) if d >= 0 else ()) + tuple(ms)) for d, ms in worlds]
        self.n_good = np.array([n - len(e) for e in self.evil_sets])
        self._index = {(d, frozenset(ms)): i for i, (d, ms) in enumerate(worlds)}
        # each family its share of the prior, spread evenly over its worlds (no shapes: all 0)
        sizes = np.bincount(self.family)
        share = np.array([p for _, p in families])
        self.log_prior = np.log(np.maximum(share[self.family], 1e-300) * self.size / sizes[self.family])
        self.flat = not shapes
        self._steps = None
        E = np.zeros((self.size, n), dtype=bool)
        for i, e in enumerate(self.evil_sets):
            E[i, list(e)] = True
        D = np.zeros((self.size, n + 1), dtype=bool)
        D[np.arange(self.size), self.demon] = True
        self.is_evil, self.is_demon = E.T.copy(), D[:, :n].T.copy()  # player x world: evil / the demon there
        nxt = np.roll(np.arange(n), -1)
        self.evil_pairs = (E & E[:, nxt]).sum(axis=1)       # adjacent evil pairs (the Chef's count)

    @staticmethod
    def _family(name, n, m):
        """Every (demon, minions) of one shape."""
        if name == "usual":
            return [(d, ms) for d in range(n) for ms in combinations([p for p in range(n) if p != d], m)]
        if name == "line":  # the Demon in a line of m + 1 Minions, never at its end
            return [(d, tuple((d - i) % n for i in range(1, left + 1)) + tuple((d + j) % n for j in range(1, m + 2 - left)))
                    for d in range(n) for left in range(1, m + 1)] if m + 2 < n else []
        if name == "no demon":  # m Minions (one makes the Demon later)
            return [(-1, ms) for ms in combinations(range(n), m)]
        if name.startswith("+"):  # k more evil seats besides the Demon's Minions (a second Hannibal: [+1 Hannibal])
            k = int(name[1:])
            return [(d, ms) for d in range(n) for ms in combinations([p for p in range(n) if p != d], m + k)] \
                if m + k + 1 < n else []
        raise ValueError(name)

    def index_of(self, demon, minions):
        """The world with this demon (-1: none) and these minions."""
        return self._index[(demon, frozenset(minions))]

    def has(self, demon, minions):
        return (demon, frozenset(minions)) in self._index

    def zeros(self):
        return np.zeros(self.size)

    def pad(self, row):
        """A per-player row with a 0 at index -1 (an empty minion slot, no Demon)."""
        return np.append(np.asarray(row, dtype=float), 0.0)

    def scores(self, base, evil_row, demon_row):
        """base[w] + sum of evil_row over w's evil players + demon_row[w's demon] (+ the prior)."""
        evil_row, demon_row = self.pad(evil_row), self.pad(demon_row)
        out = base + evil_row[self.minions].sum(axis=1) + (evil_row + demon_row)[self.demon]
        return out if self.flat else out + self.log_prior

    def marginals(self, scores):
        """Per-world log-weights -> (P(each player is the demon), P(each player is evil)) as lists."""
        ex = np.exp(scores - scores.max())
        ex /= ex.sum()
        has = self.demon >= 0
        p_demon = np.bincount(self.demon[has], weights=ex[has], minlength=self.n)
        slots = self.minions.ravel()
        filled = slots >= 0
        p_minion = np.bincount(slots[filled], weights=np.repeat(ex, self.mmax)[filled], minlength=self.n)
        return p_demon.tolist(), (p_demon + p_minion).tolist()

    def steps(self):
        """Per world: how many steps from the Demon to its nearest Minion (the Clockmaker's) -
        with no Demon, between the two nearest Minions (one of them is it: a Summoner, jinx)."""
        if self._steps is not None:
            return self._steps
        n = self.n
        out = np.full(self.size, n, dtype=int)
        for i, e in enumerate(self.evil_sets):
            d = int(self.demon[i])
            heads = [d] if d >= 0 else sorted(e)
            for h in heads:
                for x in e:
                    if x != h:
                        out[i] = min(out[i], (x - h) % n, (h - x) % n)
        self._steps = out if self.mmax else np.zeros(self.size, dtype=int)
        return self._steps
