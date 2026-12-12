"""Hypothetical Grimoires: reasoning about who is what, from the rules themselves.

A hypothesis is a whole Grimoire: who's evil and who's the Demon, which Minion each evil
player is, which Townsfolk and Outsiders are in play (with the Baron's two extra), who the
Drunk is and what they believe, and what every quiet player is. Hypotheses are drawn the way
the game deals - conditioned on what people have said - and then each piece of evidence is
checked against them by the characters' own rules (Character.grim_sober). Nothing here
knows about particular characters: the Outsider count, "a Saint claim needs a Baron", "two
good players can't both be the Chef", "the Virgin didn't fire, so someone's evil, drunk or
poisoned" all come out of dealing and checking.

How a Grimoire is drawn, given an alignment (who's evil, who's the Demon):
  1. the Minions' characters: any of the script's, at random (the Demon is the script's)
  2. how many Townsfolk and Outsiders: the setup table, as the Minions adjust it (a Baron)
  3. the good players: each one who claimed is what they claimed (good players tell the
     truth) - or the Drunk, believing it; the rest, anything left
  4. so the deal is a choice of which Townsfolk and Outsiders are in play and who the Drunk
     is: every way consistent with the claims is weighed by how many deals it covers (a
     counting argument, exact), and one is drawn

Evil players' claims are scored as bluffs: a character not in play is a safe bluff, one in
play only a risky improvisation. Players who say nothing are scored by how often each side
stays quiet.
"""
import itertools
import math
import random
from collections import Counter

import numpy as np

from .characters.base import REGISTRY
from .config import SETUPS
from .worlds import BIG


_LF = [math.lgamma(i + 1) for i in range(128)]  # log factorials


def _multiplicities(chars):
    return Counter(chars).values()


def _too_many(chars):
    """Claimed by more good players than copies of it can be in play (one, but a Legionary's three)?"""
    return any(k > 1 + max(REGISTRY[c].copies) for c, k in Counter(chars).items())


def _lcomb(a, b):
    if b < 0 or b > a:
        return -math.inf
    return _LF[a] - _LF[b] - _LF[a - b]


class Grims:
    """K hypothetical Grimoires as arrays. `char[k, p]` is player p's character in Grimoire k
    (codes: `code[name]`); `thinks` what they believe they are (the Drunk differs); `w` the
    alignment world (worlds.py) - who was dealt evil; `log_w` how much the drawing itself weighs
    each one. Who's evil and the Demon now (`evil`, `demon`) can differ from the deal after hidden
    changes (history.py: a Fang Gu's jump, a Goon turning): then `hist` rewinds them."""

    def __init__(self, ws, names, w, char, thinks, drunk, log_w, claims=None, evil=None, demon=None):
        self.ws, self.names, self.claims = ws, names, dict(claims or {})
        self.code = {c: i for i, c in enumerate(names)}
        self.w = w
        self.K, self.n = char.shape
        self.char, self.thinks, self.drunk, self.log_w = char, thinks, drunk, log_w
        self.evil = ws.is_evil[:, w].T if evil is None else evil   # K x n
        self.demon = ws.demon[w] if demon is None else demon      # K
        self.hist = None                        # hidden changes (history.History), if any
        self.kind = np.array([REGISTRY[c].kind for c in names])[char]   # K x n: "T", "O", "M", "D"
        self.death_window = None                # n: when each player died (inf: alive), set by the reasoner
        self.rates = None                       # the meta's rates (poisoning...), set by the reasoner

    def demon_type(self):
        """K: the Demon character's code in each Grimoire - its holder's; one no player holds (Lil'
        Monsta: whoever babysits it "is the Demon"); -1 with none (a Summoner's yet to come)."""
        if "_dtype" not in self.__dict__:
            rows, seat = np.arange(self.K), np.maximum(self.demon, 0)
            out = np.where(self.kind[rows, seat] == "D", self.char[rows, seat], -1)
            unseated = [self.code[c] for c in self.names if not REGISTRY[c].seated]
            if unseated:
                out = np.where(out < 0, unseated[0], out)
            self._dtype = np.where(self.demon >= 0, out, -1)
        return self._dtype

    def is_(self, name):
        """K x n: is each player that character, in each Grimoire?"""
        return self.char == self.code[name] if name in self.code else np.zeros((self.K, self.n), dtype=bool)

    def may_register(self, kind):
        """K x n: might each player register as a `kind` character they aren't (a Spy as a
        Townsfolk, a Recluse as a Minion or the Demon) - Character.also_registers."""
        lut = np.array([kind in REGISTRY[c].also_registers and REGISTRY[c].kind != kind for c in self.names], dtype=bool)
        out = lut[self.char[:, :self.n]]  # (some carry a padding column past the players)
        accused = [self.code[c] for c in self.names if kind in REGISTRY[c].accusers_register]
        rec = getattr(self, "rec", None)
        if accused and rec is not None:
            # (nominating it: a good player might register as it says, through the next night. Any
            # nomination: with no window here, the wider reading never rules the truth out)
            for d, a, t in rec.nominations:
                out[:, a] |= in_codes(self, self.char[:, t], accused) & ~self.evil[:, a]
        return out

    def reads_evil(self):
        """K x n: evil, as abilities reading alignment see it - less the players a character's rule makes
        register as good (Character.registers_good)."""
        if "_reads_evil" not in self.__dict__:
            out = self.evil.copy()
            for c in self.names:
                m = REGISTRY[c].grim_registers_good(self)
                if m is not None:
                    out &= ~m
            self._reads_evil = out
        return self._reads_evil

    def seems_good(self):
        """K x n: evil, but might register as good (a Spy)."""
        return self.evil & (self.may_register("T") | self.may_register("O"))

    def seems_evil(self):
        """K x n: good, but might register as evil (a Recluse)."""
        return ~self.evil & (self.may_register("M") | self.may_register("D"))

    def alive_at(self, t):
        """n: alive at time t (a night as it began: t; after a night's deaths: t + 0.5) - everyone,
        if the deaths aren't known."""
        return self.death_window > t if self.death_window is not None else np.ones(self.n, dtype=bool)

    def has(self, name):
        """K: is that character in play?"""
        return self.is_(name).any(axis=1)

    def moved(self):
        """K: Grimoires where who's evil or the Demon isn't as dealt (alignment world w) any more."""
        if "_moved" not in self.__dict__:
            self._moved = (self.evil != self.ws.is_evil[:, self.w].T).any(axis=1) | (self.demon != self.ws.demon[self.w])
        return self._moved


class Dealer:
    """Draws hypothetical Grimoires for one table: its script, its setup, what's been claimed -
    `claims` (seat -> character) and partial claims `kinds` (seat -> "T" or "O": "I'm a
    Townsfolk", "I'm an Outsider")."""

    def __init__(self, ws, script, claims, hide_good=0.4, hide_evil=0.2, random_claim=0.25, kinds=None,
                 evil_kind_T=0.8, misclaims=True, hints=None):
        self.ws, self.n, self.m = ws, ws.n, ws.m
        # each world shape's Demons and Minions (worlds.py: a Lord of Typhon's line; a Summoner's
        # game, with no Demon - the Summoner always among its Minions; a Marionette can't start then)
        shaped = {c.world_shape for c in script if c.world_shape}
        self.shape_demons = {sh: [c.name for c in script if c.kind == "D" and c.world_shape == (None if sh == "usual" else sh)]
                             for sh in ws.shapes}
        self.shape_demons["no demon"] = [None]
        self.shape_forced = {sh: [c.name for c in script if c.kind == "M" and c.world_shape == sh] for sh in ws.shapes}
        self.shape_minions = {sh: [c.name for c in script if c.kind == "M" and (not c.world_shape or c.world_shape == sh)
                                   and not (sh == "no demon" and c.believes_good)] for sh in ws.shapes}

        # {seat: Minion type} public statements point at (a twins claim: the Evil Twin) - drawn there
        # more often when that seat is a Minion (the weights corrected: only the sampling changes)
        self.hints = dict(hints or {})
        self.script = script
        self.names = [c.name for c in script]
        self.pool = {k: [c.name for c in script if c.kind == k] for k in "TOMD"}
        self.base = dict(zip("TOMD", SETUPS[self.n]))
        self.hide_good, self.hide_evil, self.random_claim = hide_good, hide_evil, random_claim
        self.disguise = next((c.name for c in script if c.disguised), None)   # the Drunk
        # good characters whose holders claim something else (a Lunatic, a Mutant, a Snake Charmer...)
        self.misclaimers = [c.name for c in script if c.misclaims] if misclaims else []
        self.bluffs = [c for c in self.pool["T"] + self.pool["O"] if REGISTRY[c].bluffable]
        # (evil favours some safe bluffs - a Saint, a Soldier: bluff_appeal; relative to the average)
        self.appeal = {c: REGISTRY[c].bluff_appeal for c in self.bluffs}
        mean = sum(self.appeal.values()) / max(len(self.appeal), 1)
        self.appeal = {c: a / mean for c, a in self.appeal.items()}
        self.nT = len(self.pool["T"])
        self.log_hide_evil, self.log_claim_evil = math.log(hide_evil), math.log(1 - hide_evil)
        n_safe = max(len(self.bluffs) - self.base["T"] - self.base["O"], 1)
        self.log_safe_bluff = math.log((1 - random_claim) / n_safe + random_claim / self.nT)
        # an evil player's partial claim is their bluff's type
        self.log_evil_kind = {"T": math.log(evil_kind_T), "O": math.log(1 - evil_kind_T)}
        self._fits = {}
        self.recount(claims, kinds)

    def recount(self, claims, kinds=None):
        """The same table, new claims (what's memoised by how claims repeat stays valid)."""
        self.claims = dict(claims)
        self.kinds = {x: k for x, k in (kinds or {}).items() if x not in self.claims}
        self.claim_kind = {x: REGISTRY[c].kind for x, c in self.claims.items()}
        self._opts, self._structs = {}, {}

    def deal(self, w_weights, K, rng, trusted=frozenset()):
        """K Grimoires: alignments drawn by `w_weights` (a proposal; log_w doesn't include it),
        the rest drawn exactly given the claims. `trusted` players are taken as good and sober."""
        ws = self.ws
        p = np.asarray(w_weights, dtype=float)
        if trusted:
            p = p * ~ws.is_evil[sorted(trusted)].any(axis=0)
        p = p / p.sum()
        w = rng.choice(ws.size, size=K, p=p)
        prng = random.Random(int(rng.integers(1 << 31)))  # small choices: Python's generator is faster
        names, code = self.names, {c: i for i, c in enumerate(self.names)}
        char = np.zeros((K, self.n), dtype=np.int16)
        thinks = np.zeros((K, self.n), dtype=np.int16)
        drunk = np.full(K, -1)
        log_w = np.zeros(K)
        for k in range(K):
            ok, chars, believes, d, lw = self._one(w[k], prng, trusted)
            if not ok:
                log_w[k] = -math.inf
                continue
            char[k] = [code[c] for c in chars]
            thinks[k] = [code[c] for c in believes]
            drunk[k], log_w[k] = d, lw
        G = Grims(ws, names, w, char, thinks, drunk, log_w, self.claims)
        G.kinds = dict(self.kinds)
        return G

    def _drunk_options(self, counts, claimed_T, claimed_O, partial_T, partial_O, n_quiet, n_good,
                       trusted=frozenset()):
        """Who the Drunk is (None: nobody), and for each choice the log share of all deals of
        the good players' characters that fit the claims with it - exact counting: the claimed
        characters are where the claimants sit, the rest of the Townsfolk and Outsiders in play
        are spread over the quiet players, a Townsfolk to each who said "Townsfolk" and an
        Outsider to each who said "Outsider"."""
        key = (tuple(claimed_T), tuple(claimed_O), tuple(partial_T), tuple(partial_O), n_quiet, n_good,
               counts["T"], counts["O"], tuple(x for x in claimed_T + partial_T if x in trusted))
        if key not in self._opts:
            self._opts[key] = self._count_drunk_options(counts, claimed_T, claimed_O, partial_T, partial_O,
                                                        n_quiet, n_good, trusted)
        return self._opts[key]

    def _count_drunk_options(self, counts, claimed_T, claimed_O, partial_T, partial_O, n_quiet, n_good, trusted):
        claims = self.claims
        # the Drunk believes they're a Townsfolk: a Townsfolk claimant, or someone who said
        # "Townsfolk"; a good player who claims something they aren't (a Lunatic believing it's the
        # Demon, a Mutant, a Snake Charmer or Goon hiding) may be any claimant (a quiet one is just
        # one of the quiet players' characters)
        drunks = [None] + ([x for x in claimed_T + partial_T if x not in trusted] if self.disguise else [])
        lunatics = [None] + [(x, mc) for x in claimed_T + claimed_O if x not in trusted
                             for mc in self.misclaimers if claims[x] != mc]
        options = [(d, lu) for d in drunks for lu in lunatics if d is None or lu is None or d != lu[0]]
        nT, nO = len(self.pool["T"]), len(self.pool["O"])
        weights = []
        for d, lu in options:
            full = d is not None and d in claims  # a full claim pins the Drunk's belief; a partial one doesn't
            seat, mc = lu if lu is not None else (None, None)
            forced_T = [claims[x] for x in claimed_T if x != d and x != seat] \
                + ([mc] if mc is not None and REGISTRY[mc].kind == "T" else [])
            forced_O = [claims[x] for x in claimed_O if x != seat] + ([self.disguise] if d is not None else []) \
                + ([mc] if mc is not None and REGISTRY[mc].kind == "O" else [])
            if _too_many(forced_T) or _too_many(forced_O) or (full and claims[d] in forced_T):
                weights.append(-math.inf)
                continue
            quiet = n_quiet - (1 if d is not None and not full else 0)
            pT = len(partial_T) - (1 if d is not None and not full else 0)
            pO = len(partial_O)
            rT, rO = counts["T"] - len(forced_T), counts["O"] - len(forced_O)
            if rT < pT or rO < pO or rT + rO != quiet:
                weights.append(-math.inf)
                continue
            availT = nT - len(set(forced_T)) - (1 if full else 0)   # the Drunk's belief isn't in play
            lw_d = (_lcomb(availT, rT) + _lcomb(nO - len(set(forced_O)), rO)
                    + _LF[rT] - _LF[rT - pT] + _LF[rO] - _LF[rO - pO] + _LF[quiet - pT - pO]
                    - _lcomb(nT, counts["T"]) - _lcomb(nO, counts["O"]) - _LF[n_good])
            if full:  # the Storyteller picks the Drunk's belief among Townsfolk not in play
                lw_d -= math.log(max(nT - counts["T"], 1))
            if lu is not None:  # their claim: a bluff, like evil's
                lw_d += self.log_safe_bluff
            weights.append(lw_d)
        return options, np.array(weights)

    def _modifiers(self, good_claims):
        """What changes the setup counts besides evil's characters: characters good players claim
        (a Balloonist's extra Outsider) - and the script's Fabled (a Sentinel's one more or fewer)."""
        base = {"T": 5, "O": 2, "M": 1, "D": 1}
        fabled = sorted(c.name for c in self.script if c.kind == "F" and c.count_options(base) != [base])
        return sorted(c for c in set(good_claims.values()) if REGISTRY[c].kind in "TO"
                      and REGISTRY[c].count_options(base) != [base]) + fabled

    def _team(self, w, dt):
        """World w with Demon type dt: (the Demon's seat - -1: none, or no player holds it - and the
        seats Minions' types go to: an unseated Demon's babysitter is one, Lil' Monsta's)."""
        demon, minions = int(self.ws.demon[w]), [int(x) for x in self.ws.minions[w] if x >= 0]
        if dt is not None and not REGISTRY[dt].seated:
            return -1, [demon] + minions
        return demon, minions

    def _type_sets(self, shape, dt, k):
        """Every ordered choice of k Minion types for a team of this shape (a Summoner's always has
        it), equally likely - its last seats more of the Demon itself, if it comes as several
        ([+1 Hannibal])."""
        pool, forced = self.shape_minions[shape], self.shape_forced[shape]
        if dt is not None and not REGISTRY[dt].seated:  # (no Marionette without a Demon player: Lil' Monsta's)
            pool = [c for c in pool if not REGISTRY[c].believes_good]
        copies = REGISTRY[dt].extra_copies if dt is not None else 0
        if not k:
            return [()]
        if not copies:
            return [ts for ts in itertools.permutations(pool, k) if all(f in ts for f in forced)]
        out = []  # (the copies at every choice of seats)
        for spots in itertools.combinations(range(k), min(copies, k)):
            for ts in itertools.permutations(pool, k - len(spots)):
                if all(f in ts for f in forced):
                    rest = iter(ts)
                    out.append(tuple(dt if i in spots else next(rest) for i in range(k)))
        return out

    def _brought(self, dt, types):
        """Characters the team's characters bring into play, in a Townsfolk's place (a Haruspex's
        Spartacus, a King's)."""
        return tuple(b for b in dict.fromkeys(REGISTRY[t].brings for t in list(types) + [dt] if t is not None)
                     if b is not None and b in self.pool.get(REGISTRY[b].kind, ()))



    def _count_options(self, shape="usual"):
        """The Townsfolk / Outsider counts the Minions' characters can make, with their chances
        (each set of Minion characters equally likely)."""
        memo = self.__dict__.setdefault("_count_memo", {})
        if shape in memo:
            return memo[shape]
        out = {}
        w0 = int(np.flatnonzero(self.ws.family == self.ws.shapes.index(shape))[0])
        combos = []
        for d in self.shape_demons[shape]:
            k = len(self._team(w0, d)[1])
            sets = {tuple(sorted(ts)) for ts in self._type_sets(shape, d, k)}
            combos += [(d, ts, 1 / len(self.shape_demons[shape]) / len(sets)) for ts in sorted(sets)]
        for demon, types, pr in combos:
            options = [{"T": self.base["T"], "O": self.base["O"], "M": 0, "D": 0}]
            for t in ((demon,) if demon else ()) + tuple(t for t in types if t != demon):
                options = [o2 for o in options for o2 in REGISTRY[t].count_options(o)]
            for counts in options:
                key = (counts["T"], counts["O"])
                out[key] = out.get(key, 0.0) + pr / len(options)
        memo[shape] = out
        return out

    def claims_ll(self, eps=0.01):
        """Per alignment world: log P(the claims | who's evil) - the same counting the deal does,
        summed over the Minions' characters and the Drunk. Good claimants say what they believe,
        so their claims must fit the setup (the Outsider count, a Baron or not; one Chef...);
        evil ones bluff characters that aren't in play, so a bluff someone good also claims is a
        slip. Floored at `eps` of the best: a good player may be baiting, an evil one improvising."""
        ws = self.ws
        claimers = sorted(self.claims) + sorted(self.kinds)
        if not claimers:
            return ws.zeros()
        bits = (1 << np.arange(len(claimers), dtype=np.int64))[:, None]
        mask = (ws.is_evil[claimers].astype(np.int64) * bits).sum(axis=0)
        mask = mask * len(ws.shapes) + ws.family  # (each world shape deals its own way)
        uniq, first, inv = np.unique(mask, return_index=True, return_inverse=True)
        vals = np.array([self._claims_fit({claimers[i] for i in range(len(claimers)) if int(u) // len(ws.shapes) >> i & 1},
                                          self._count_options(ws.shapes[ws.family[f]]), int(ws.n_good[f]))
                         for u, f in zip(uniq, first)])
        ll = vals[inv]
        top = ll.max()
        if not np.isfinite(top):
            return ws.zeros()
        return np.logaddexp(ll - top, math.log(eps))

    def _claims_fit(self, evil, counts_p, n_good):
        claims, kinds = self.claims, self.kinds
        good_claims = {x: c for x, c in claims.items() if x not in evil}
        if any(REGISTRY[c].kind in "MD" for c in good_claims.values()):
            return -math.inf
        claimed_T = [x for x, c in good_claims.items() if REGISTRY[c].kind == "T"]
        claimed_O = [x for x, c in good_claims.items() if REGISTRY[c].kind == "O"]
        partial_T = [x for x, k in kinds.items() if k == "T" and x not in evil]
        partial_O = [x for x, k in kinds.items() if k == "O" and x not in evil]
        n_quiet = n_good - len(good_claims)
        if n_quiet < 0:
            return -math.inf
        # the fit depends only on how the claims repeat, so it's shared across many worlds
        mods = self._modifiers(good_claims)
        if mods:  # (a good claimant's setup modifier: the counts branch further)
            spread = {}
            for (t, o), p in counts_p.items():
                opts = [{"T": t, "O": o, "M": 0, "D": 0}]
                for c in mods:
                    opts = [o2 for op in opts for o2 in REGISTRY[c].count_options(op)]
                for op in opts:
                    spread[(op["T"], op["O"])] = spread.get((op["T"], op["O"]), 0.0) + p / len(opts)
            counts_p = spread
        key = (tuple(mods), tuple(sorted(_multiplicities(good_claims[x] for x in claimed_T))),
               tuple(sorted(_multiplicities(good_claims[x] for x in claimed_O if good_claims[x] != self.disguise))),
               sum(good_claims[x] == self.disguise for x in claimed_O), len(partial_T), len(partial_O), n_quiet,
               tuple(sum(c == mc for c in good_claims.values()) for mc in self.misclaimers))  # (who could misclaim)
        fit = self._fits.get(key)
        if fit is None:
            terms = []
            for (t, o), p in counts_p.items():
                _, w = self._drunk_options({"T": t, "O": o}, claimed_T, claimed_O, partial_T, partial_O,
                                           n_quiet, n_good)
                if np.isfinite(w).any():
                    top = w.max()
                    terms.append(math.log(p) + top + math.log(np.exp(w - top).sum()))
            fit = self._fits[key] = (max(terms) + math.log(sum(math.exp(x - max(terms)) for x in terms))
                                     if terms else -math.inf)
        # the bluffs: one a good player also claims is in play - an improvisation, not a safe bluff
        # (unless it comes in copies: a Legionary)
        in_play = {c for c in good_claims.values() if not max(REGISTRY[c].copies)}
        n_safe = max(len(self.bluffs) - self.base["T"] - self.base["O"], 1)
        risky = math.log(self.random_claim / self.nT)
        seen = set()
        for x in evil:
            if x in kinds:
                fit += self.log_evil_kind[kinds[x]]
            c = claims.get(x)
            if c is None:
                continue
            fit += risky if c in in_play else \
                math.log((1 - self.random_claim) * self.appeal.get(c, 1.0) / n_safe + self.random_claim / self.nT)
            if c in seen:
                fit += math.log(0.02)
            seen.add(c)
        return fit

    def _structure(self, evil, counts, trusted):
        """What a deal with this evil team and these counts must look like, the same for every
        Grimoire that shares them (memoised): the good claimants and quiet players, who might be
        the Drunk and with what chance, and the log weight so far (or None: nothing fits)."""
        key = (evil, counts["T"], counts["O"], frozenset(trusted))
        hit = self._structs.get(key, False)
        if hit is not False:
            return hit
        claims, kind, kinds = self.claims, self.claim_kind, self.kinds
        good = [x for x in range(self.n) if x not in evil]
        out = None
        if not any(kind.get(x) in ("M", "D") for x in good):
            claimed_T = [x for x in good if kind.get(x) == "T"]
            claimed_O = [x for x in good if kind.get(x) == "O"]
            partial_T = [x for x in good if kinds.get(x) == "T"]
            partial_O = [x for x in good if kinds.get(x) == "O"]
            quiet = [x for x in good if x not in claims]
            lw = len(quiet) * math.log(self.hide_good) + (len(good) - len(quiet)) * math.log(1 - self.hide_good)
            lw += sum(self.log_evil_kind[kinds[x]] for x in evil if x in kinds)
            options, weights = self._drunk_options(counts, claimed_T, claimed_O, partial_T, partial_O,
                                                   len(quiet), len(good), trusted)
            if np.isfinite(weights).any():
                top = weights.max()
                lz = top + math.log(np.exp(weights - top).sum())
                out = (claimed_T, claimed_O, partial_T, partial_O, quiet, options,
                       np.exp(weights - lz).tolist(), lw + lz)
        self._structs[key] = out
        return out

    def _choices(self, w, trusted=frozenset()):
        """Every way alignment world w's Grimoire can be completed: (demon type, minion types,
        counts, (Drunk, misclaimer) option, log P(that choice)) - each with the chance the
        deal (_one) would draw it: types uniformly, the Storyteller's count choices evenly, the
        Drunk / misclaimer options by the deals each covers (exact counting)."""
        n, claims = self.n, self.claims
        shape = self.ws.shapes[self.ws.family[w]]
        evil = self.ws.evil_sets[w]
        mods = self._modifiers({x: c for x, c in claims.items() if x not in evil})
        out = []
        dts = self.shape_demons[shape]
        for dt in dts:
            demon, minions = self._team(w, dt)
            perms = self._type_sets(shape, dt, len(minions))
            for types in perms:
                if not all(REGISTRY[t].grim_setup_ok(n, x, demon) for x, t in zip(minions, types)):
                    continue
                lp = -math.log(len(dts)) - math.log(len(perms))
                branches = [({"T": self.base["T"], "O": self.base["O"], "M": 0, "D": 0}, 0.0)]
                brought = self._brought(dt, types)
                for c in ((dt,) if dt else ()) + (*(t for t in types if t != dt), *mods):  # (a copy of the Demon: once)
                    branches = [(o2, lc - math.log(len(opts))) for o, lc in branches
                                for opts in [REGISTRY[c].count_options(o)] for o2 in opts]
                for counts, lc in branches:
                    st = self._structure(evil, counts, trusted)
                    if st is None:
                        continue
                    for opt, pr in zip(st[5], st[6]):
                        if pr > 0:
                            out.append((dt, types, counts, opt, lp + lc + math.log(pr), brought))
        return out

    def _one(self, w, rng, trusted):
        """One Grimoire for world w: its setup (the Demon's and Minions' types, the Outsider count
        they make) drawn until one fits the claims - not failing on the first that doesn't (a third
        of the slots wasted, once the claims pile up) - weighed by how often a setup fits: draws
        continue to a second fit, and 1 / (draws after the first) estimates that, unbiased."""
        first, draws, fits = None, 0, 0
        while fits < 2 and draws < 64:
            draws += 1
            setup = self._setup(w, rng, trusted)
            if setup is not None:
                fits += 1
                first = first or setup
        if first is None:
            return False, None, None, -1, 0.0
        dt, types, counts, opt, fix, brought = first
        share = (fits - 1) / (draws - 1) if fits == 2 else fits / draws
        ok, chars, believes, d, lw = self._fill(w, dt, types, counts, opt, rng, trusted, brought)
        return ok, chars, believes, d, lw + fix + math.log(share)

    def _setup(self, w, rng, trusted):
        """A setup for world w drawn by the setup rules - (Demon type, Minion types, counts, the
        Drunk/Lunatic choice, log(prior / proposal) of the types) - or None if it can't fit the claims."""
        n, claims = self.n, self.claims
        shape = self.ws.shapes[self.ws.family[w]]
        evil = self.ws.evil_sets[w]
        dt = rng.choice(self.shape_demons[shape])
        demon, minions = self._team(w, dt)
        pool, forced = self.shape_minions[shape], self.shape_forced[shape]
        if dt is not None and not REGISTRY[dt].seated:
            pool = [c for c in pool if not REGISTRY[c].believes_good]
        if forced:  # (a Summoner's team: it's always one of them)
            types = forced + rng.sample([t for t in pool if t not in forced], len(minions) - len(forced))
            rng.shuffle(types)
        else:
            types = rng.sample(pool, len(minions)) if minions else []
        fix = 0.0  # log(prior / proposal) of the types drawn
        hinted = [i for i, x in enumerate(minions) if self.hints.get(x) in pool] if not forced else []
        if hinted:
            i, a = hinted[0], 0.5
            hint = self.hints[minions[i]]
            if rng.random() < a:
                rest = [t for t in pool if t != hint]
                others = rng.sample(rest, len(minions) - 1)
                types = others[:i] + [hint] + others[i:]
            fix = -math.log((1 - a) + a * len(pool) * (types[i] == hint))
        if dt is not None and REGISTRY[dt].extra_copies:  # [+1 Hannibal]: some of its extra seats hold more of itself
            c = REGISTRY[dt].extra_copies
            spots = set(rng.sample(range(len(types)), min(c, len(types))))  # (any of them, alike)
            rest = iter(types[:len(types) - len(spots)])
            types = [dt if i in spots else next(rest) for i in range(len(types))]
        counts = {"T": self.base["T"], "O": self.base["O"], "M": 0, "D": 0}
        if dt is not None:
            counts = rng.choice(REGISTRY[dt].count_options(counts))
        for seat, t in zip(minions, types):
            if not REGISTRY[t].grim_setup_ok(n, seat, demon):  # (a Marionette sits next to the Demon)
                return None
            if t != dt:  # (a copy of the Demon changed the setup once already)
                counts = rng.choice(REGISTRY[t].count_options(counts))
        for c in self._modifiers({x: c for x, c in claims.items() if x not in evil}):
            counts = rng.choice(REGISTRY[c].count_options(counts))  # (a good one changes the setup too: a Balloonist)
        brought = self._brought(dt, types)  # (in play, by its count_options: dealt anyway, or one more)
        st = self._structure(evil, counts, trusted)
        if st is None:
            return None
        # who's the Drunk and the Lunatic (if anyone): each choice weighed by the deals it covers
        options, probs = st[5], st[6]
        opt = options[0] if len(options) == 1 else rng.choices(options, weights=probs)[0]
        return dt, types, counts, opt, fix, brought

    def _fill(self, w, dt, types, counts, opt, rng, trusted, brought=()):
        """The Grimoire of one structure choice: claimants what they claim (the Drunk believing
        theirs), the quiet players dealt the rest at random; (ok, characters, beliefs, Drunk, log
        weight of how the claims fit it - not including the choice's own chance)."""
        n, claims = self.n, self.claims
        demon, minions = self._team(w, dt)
        evil = self.ws.evil_sets[w]
        chars = [None] * n
        if demon >= 0:
            chars[demon] = dt
        for seat, t in zip(minions, types):
            chars[seat] = t
        st = self._structure(evil, counts, trusted)
        if st is None:
            return False, None, None, -1, 0.0
        claimed_T, claimed_O, partial_T, partial_O, quiet, _, _, lw = st
        d, lu = opt
        seat, mc = lu if lu is not None else (None, None)
        if lu is not None:
            claimed_T, claimed_O = [x for x in claimed_T if x != seat], [x for x in claimed_O if x != seat]
        full = d is not None and d in claims
        # deal the rest: which Townsfolk / Outsiders are in play, and who the quiet ones are -
        # a Townsfolk to each who said "Townsfolk", an Outsider to each who said "Outsider"
        forced_T = {claims[x] for x in claimed_T if x != d} | ({mc} if mc is not None and REGISTRY[mc].kind == "T" else set())
        forced_O = {claims[x] for x in claimed_O} | ({self.disguise} if d is not None else set()) \
            | ({mc} if mc is not None and REGISTRY[mc].kind == "O" else set())
        # (seats, not characters: copies of one - Legionaries - fill a seat each)
        seats_T = sum(1 for x in claimed_T if x != d) + (1 if mc is not None and REGISTRY[mc].kind == "T" else 0)
        seats_O = len(claimed_O) + (1 if d is not None else 0) + (1 if mc is not None and REGISTRY[mc].kind == "O" else 0)
        rT, rO = counts["T"] - seats_T, counts["O"] - seats_O
        availT = [c for c in self.pool["T"] if c not in forced_T and (not full or c != claims[d])]
        availO = [c for c in self.pool["O"] if c not in forced_O]
        must = [b for b in brought if b not in forced_T and b not in forced_O]  # (brought: in play - unclaimed, among the rest)
        if not must:
            ts, os_ = rng.sample(availT, rT), rng.sample(availO, rO)
        else:
            mT = [b for b in must if REGISTRY[b].kind == "T" and b in availT][:rT]
            mO = [b for b in must if REGISTRY[b].kind == "O" and b in availO][:rO]
            if len(mT) + len(mO) < len(must):  # (no seat left for it: this deal can't be)
                return False, None, None, -1, 0.0
            ts = mT + rng.sample([c for c in availT if c not in mT], rT - len(mT))
            os_ = mO + rng.sample([c for c in availO if c not in mO], rO - len(mO))
            rng.shuffle(ts)
            rng.shuffle(os_)
        pT = [x for x in partial_T if x != d]
        for x, c in zip(pT, ts):
            chars[x] = c
        for x, c in zip(partial_O, os_):
            chars[x] = c
        rest = ts[len(pT):] + os_[len(partial_O):]
        rng.shuffle(rest)
        for x, c in zip([x for x in quiet if x != d and x not in self.kinds], rest):
            chars[x] = c
        for x in claimed_T + claimed_O:
            chars[x] = claims[x]
        if d is not None:
            chars[d] = self.disguise
        if lu is not None:
            chars[seat] = mc
        believes = list(chars)
        if lu is not None and REGISTRY[mc].deluded_as:
            believes[seat] = rng.choice([c for c in self.pool[REGISTRY[mc].deluded_as] if REGISTRY[c].seated])
        if full:
            believes[d] = claims[d]
        elif d is not None:  # said only "Townsfolk": believes some Townsfolk not in play
            believes[d] = rng.choice([c for c in self.pool["T"] if c not in set(chars)])
        for seat, t in list(zip(minions, types)) + ([(demon, dt)] if demon >= 0 and dt is not None else []):
            # a Minion or Demon that believes it's good (the Marionette, a Hannibal): what it claims
            if REGISTRY[t].believes_good:
                c = claims.get(seat)
                believes[seat] = c if c is not None and REGISTRY[c].kind in "TO" else \
                    rng.choice([x for x in self.pool["T"] if x not in set(chars)] or self.pool["T"])
        # evil players' claims: a character not in play is a safe bluff; one in play, a risky one - unless
        # it comes in copies (a Legionary: another is no slip)
        in_play = {c for c in chars if not max(REGISTRY[c].copies)}
        safe_weight = sum(self.appeal[c] for c in self.bluffs if c not in in_play)
        bluffed = set()
        for x in evil:
            c = claims.get(x)
            if c is None:
                lw += self.log_hide_evil
                continue
            if c in bluffed:  # the team shares out its bluffs: two of them on one is a slip
                lw += math.log(0.02)
            bluffed.add(c)
            p_safe = (self.appeal.get(c, 0.0) / safe_weight) if (safe_weight and c not in in_play) else 0.0
            lw += self.log_claim_evil + math.log((1 - self.random_claim) * p_safe + self.random_claim / self.nT + 1e-9)
        return True, chars, believes, (-1 if d is None else d), lw


# ================================================================ building every world
def build(dealer, rec, cap, trusted=frozenset()):
    """Every Grimoire the claims allow, when there are few enough to list (`cap`): each alignment
    world - each "P is the Demon, these the Minions" - completed every way it can be (Demon and
    Minion types, the counts, a Drunk or a misclaimer: Dealer._choices, each with its chance), the
    quiet players dealt the rest. Nothing is drawn, so nothing is missed, and a world that alone
    explains everything carries the picture by itself. None if there are too many (then they're
    drawn: Dealer.deal) or none at all."""
    ws = dealer.ws
    fit = rec.claims_ll if rec.claims_ll is not None else ws.zeros()
    rows = []
    for w in np.flatnonzero(np.isfinite(fit)):
        rows += [(int(w), c) for c in dealer._choices(int(w), trusted)]
        if len(rows) > cap:
            return None
    if not rows:
        return None
    prng = random.Random(int(rec.rng.integers(1 << 31)))
    code = {c: i for i, c in enumerate(dealer.names)}
    K, n = len(rows), dealer.n
    char, thinks = np.zeros((K, n), dtype=np.int16), np.zeros((K, n), dtype=np.int16)
    drunk, log_w = np.full(K, -1), np.full(K, -np.inf)
    for k, (w, (dt, types, counts, opt, lp, brought)) in enumerate(rows):
        ok, chars, believes, d, lw = dealer._fill(w, dt, types, counts, opt, prng, trusted, brought)
        if ok:
            char[k] = [code[c] for c in chars]
            thinks[k] = [code[c] for c in believes]
            drunk[k], log_w[k] = d, lw + lp
    G = Grims(ws, dealer.names, np.array([w for w, _ in rows]), char, thinks, drunk, log_w, dealer.claims)
    G.kinds, G.built = dict(dealer.kinds), True
    return G


def true_grims(g):
    """The true Grimoire as one hypothetical (a game's state now) - for measuring what the
    reasoning makes of the truth. None once characters have changed (it has no history) - unless
    every change is on the public timeline (record.changes: at_night undoes those)."""
    public = {(t, x, was, now) for t, x, was, now in g.record.changes}
    if g.state.get("changed") or g.state.get("realigned") or g.state.get("baby_moved") or not g.demons \
            or any(c not in public for c in g.state.get("all_changes", ())):
        return None
    names = [c.name for c in g.script]
    code = {c: i for i, c in enumerate(names)}
    ws = g.ws
    w = g.truth_world()
    if w is None or any(c not in code for c in g.char):
        return None
    demon = int(ws.demon[w])
    G = Grims(ws, names, np.array([w]), np.array([[code[c] for c in g.char]]),
              np.array([[code[c] for c in g.thinks]]), np.array([min(g.drunk) if g.drunk else -1]), np.zeros(1),
              dict(g.record.claims), evil=np.array([[x in g.evil for x in range(g.n)]]), demon=np.array([demon]))
    G.death_window, G.rec, G.rates = g.record.death_window, g.record, g.room.meta
    return G


def shuffled(G, rng):
    """G's Grimoire with everyone's seat shuffled (characters and alignments together): "another
    world", for measuring what a check tells apart."""
    perm = np.array(rng.sample(range(G.n), G.n))
    R = Grims(G.ws, G.names, G.w, G.char[:, perm], G.thinks[:, perm], np.array([-1]), np.zeros(1), G.claims,
              evil=G.evil[:, perm], demon=np.array([int(np.flatnonzero(perm == G.demon[0])[0]) if G.demon[0] >= 0 else -1]))
    R.death_window, R.rec, R.rates = G.death_window, G.rec, G.rates
    return R


# ================================================================ scoring evidence
FLOOR = 1e-6


def poison_odds(G, window, rates, by_day=False):
    """K: chance a given player was poisoned in this window - only in Grimoires with a nightly
    poisoner (a Poisoner, a Pukka) alive that night; for a result learned by day (`by_day`: an
    Artist's), alive the next day too - a poison ends when its source dies."""
    cache = G.__dict__.setdefault("_poison", {})
    key = (window, by_day)
    if key not in cache:
        poisoners = [G.code[c] for c in G.names if REGISTRY[c].poisons_nightly]
        if not poisoners or G.death_window is None or rates is None:  # (none to go on: exact logic picks itself)
            cache[key] = np.zeros(G.K)
        else:
            alive = G.death_window > window                   # n: alive that night
            rec = getattr(G, "rec", None)
            if by_day and rec is not None:                    # (and not killed in it)
                died_then = (G.death_window == window + 0.5) & np.isin(np.arange(G.n), sorted(rec.night_killed))
                alive = alive & ~died_then
            live = (np.isin(at_night(G, window).char, poisoners) & alive[None, :]).any(axis=1)
            cache[key] = np.where(live, rates.poison_given_poisoner, 0.0)
    return cache[key]


def broken_at(G, seats, window, rates):
    """K: chance the player in seats[k] (one per Grimoire: its Demon, say) was drunk or poisoned
    that night, as far as the public can place it (known_broken)."""
    out = np.zeros(G.K)
    for x in np.unique(seats):
        if x < 0:
            continue
        rows = seats == x
        out[rows] = known_broken(G, int(x), window)[rows]
    return out


CARRY = ("rates", "death_window", "proposal", "day", "kinds", "rec", "serial", "parent", "hist", "dealt_evil", "built")


def carry(G, H):
    """H, a variant of the Grimoires G, keeps what G knows of the table."""
    for attr in CARRY:
        if hasattr(G, attr):
            setattr(H, attr, getattr(G, attr))
    return H


def at_night(G, window):
    """The Grimoires as they were on night `window`: hidden changes made since (history.py: a
    starpass, a Fang Gu's jump) undone, and characters publicly said to have changed since (a
    Pit-Hag's victim: "I was the Oracle, now the Sage") still what they were then - so a result
    is checked against the Grimoire it came from. (`G.at`: these already are as of a night.)"""
    if getattr(G, "at", None) is not None:
        return G
    rec = getattr(G, "rec", None)
    later = [c for c in (rec.changes if rec is not None else []) if c[0] > window]
    hidden = G.hist is not None and G.hist.last > window
    if not later and not hidden:
        return G
    cache = G.__dict__.setdefault("_at", {})
    key = (window, len(later))
    if key not in cache:
        char, thinks, evil, demon = G.char.copy(), G.thinks.copy(), G.evil.copy(), G.demon
        if hidden:
            demon = G.hist.rewind(char, thinks, evil, window)
        for _night, x, was, now in sorted(later, reverse=True):
            if was in G.code and now in G.code:
                rows = ~evil[:, x] & (char[:, x] == G.code[now])
                char[rows, x] = thinks[rows, x] = G.code[was]
        H = carry(G, Grims(G.ws, G.names, G.w, char, thinks, G.drunk, G.log_w, G.claims, evil=evil, demon=demon))
        H.at = window
        cache[key] = H
    return cache[key]


EVIL_DRUNK = 0.1  # the Storyteller picking which of two is drunk: how often the Minion, not the good one (a guess)


def free_choice(G, hints, h, prob):
    """K: the chance `prob` that h's target is the one of two the Storyteller made drunk (a Sailor or
    its pick, an Innkeeper's guests), as its convention has it (townsfolk.drunk_of_two): never the
    Demon, rarely a Minion. The other one: the same choice's other hint (none: a Sailor's, unnamed)."""
    x = h["target"]
    others = [k["target"] for k in hints if k["target"] not in (None, x)
              and (k["night"], k["holder"], k["char"]) == (h["night"], h["holder"], h["char"])]
    demon, evil = G.demon == x, G.evil[:, x]
    none = np.zeros(G.K, dtype=bool)
    demon2, evil2 = (G.demon == others[0], G.evil[:, others[0]]) if others else (none, none)
    prob = np.where(evil & ~evil2, EVIL_DRUNK, np.where(evil2 & ~evil, 1 - EVIL_DRUNK, prob))
    return np.where(demon, 0.0, np.where(demon2, 1.0, prob))


def known_broken(G, speaker, window, widow=True, sweetheart=True):
    """_known_broken, memoised on these Grimoires - keyed by what of the record it reads (the drunk
    hints, the abilities taken, the night kills, the death windows). Read-only: don't modify it."""
    rec = getattr(G, "rec", None)
    dw = G.death_window.tobytes() if G.death_window is not None else None
    key = (speaker, window, widow, sweetheart, dw, len(getattr(rec, "drunk_hints", ())),
           len(getattr(rec, "abilities_taken", ()) or ()), len(getattr(rec, "night_killed", ()) or ()))
    cache = G.__dict__.setdefault("_known_broken", {})
    if key not in cache:
        cache[key] = _known_broken(G, speaker, window, widow, sweetheart)
    return cache[key]


def _known_broken(G, speaker, window, widow, sweetheart):
    """K: chance `speaker` was drunk or poisoned that night for reasons the public can place,
    beyond a Poisoner's pick: a passive poisoner beside them (a No Dashii); dying to a Demon whose
    victims are poisoned the night before (a Pukka); a Sweetheart dead before then (someone's
    drunk for good); the character they hold taken by a Philosopher (its holder is drunk); a
    working Sailor or Innkeeper having chosen them (announced the next day); a Minion executed
    with a working Minstrel; a Widow's one pick (unless `widow` is off: a logic check counts that
    pick itself - and a Sweetheart's one drunk, with `sweetheart` off)."""
    rec = getattr(G, "rec", None)
    out = aura_poisoned(G, window, mask=True)[:, speaker].astype(float)
    if G.hist is not None:  # (a Demon charmed into the Snake Charmer: poisoned for good)
        out = np.maximum(out, (G.hist.poisoned[:, speaker] <= window).astype(float))
    G = at_night(G, window)
    if rec is None or G.death_window is None:
        return out
    shift = [G.code[c] for c in G.names if REGISTRY[c].falsifies_after_death]
    if shift:  # (a character dead since the last night whose death makes tonight's Townsfolk information false)
        died = (G.death_window == window - 0.5)[None, :]
        hit = (in_codes(G, G.char, shift) & died).any(axis=1) & (G.kind[:, speaker] == "T")
        out = np.maximum(out, hit.astype(float))
    if speaker in rec.night_killed and G.death_window[speaker] == window + 1.5:  # (inf: brought back)
        delayed = np.array([REGISTRY[c].delayed_kill for c in G.names] + [False])[G.demon_type()]
        out = np.maximum(out, delayed.astype(float))
    elif speaker not in rec.night_killed and G.death_window[speaker] == window + 0.5 \
            and getattr(rec, "night", 0) >= window + 1 \
            and not any(G.death_window[x] == window + 1.5 for x in rec.night_killed):
        # executed the next day, and nobody died the night after: a Demon whose victims die a night
        # late (a Pukka) most likely chose them - poisoned that night
        delayed = np.array([REGISTRY[c].delayed_kill for c in G.names] + [False])[G.demon_type()]
        out = np.maximum(out, 0.7 * delayed)
    for c in G.names:
        if REGISTRY[c].poisons_once and widow:  # (one player, chosen the first night, while it lives)
            living = (G.is_(c) & (G.death_window > window)[None, :] & (np.arange(G.n) != speaker)[None, :]).any(axis=1)
            out = np.maximum(out, living / max(G.n - 1, 1))
        if (REGISTRY[c].drunk_on_death or REGISTRY[c].drunks_one) and sweetheart:
            if REGISTRY[c].drunks_one:  # (from the start, for good)
                died = G.is_(c)
            else:
                died = G.is_(c) & (G.death_window <= window + 0.5)[None, :]  # (from the night it died)
            # (almost always a Townsfolk - the almanac: one of them, as likely as any)
            n_t = G.__dict__.get("_n_townsfolk")
            if n_t is None:
                n_t = G.__dict__["_n_townsfolk"] = np.maximum((G.kind == "T").sum(axis=1), 1)
            share = np.where(G.kind[:, speaker] == "T", 1 / n_t, 0.02)
            if REGISTRY[c].drunks_one:  # (a Puzzlemaster's: any good player whose ability could show it)
                n_good = np.maximum(np.isin(G.kind, ["T", "O"]).sum(axis=1) - 1, 1)
                share = np.where(np.isin(G.kind[:, speaker], ["T", "O"]), 1 / n_good, 0.0)
            out = np.maximum(out, died.any(axis=1) * share)
        if REGISTRY[c].keeps_killed_minions and rec is not None:
            # its Minions killed at night keep their ability - and poison a Townsfolk neighbour (one of
            # the nearest each way: about half the time, this one)
            here = G.is_(c).any(axis=1)
            for m in rec.night_killed:
                if not (G.death_window[m] < window + 0.5):
                    continue
                minion = G.evil[:, m] & (G.demon != m) & here
                for step in (-1, 1):
                    y = (m + step) % G.n
                    while y != m and not (G.kind[:, y] == "T").all() and y != speaker:
                        y = (y + step) % G.n
                    if y == speaker:
                        out = np.maximum(out, 0.5 * (minion & (G.kind[:, speaker] == "T")))
    if rec.abilities_taken:
        takers = [c for c in G.names if REGISTRY[c].gains_abilities]
        taker_in = in_codes(G, G.char, [G.code[c] for c in takers]).any(axis=1) if takers else np.zeros(G.K, dtype=bool)
        for c, since in rec.abilities_taken.items():
            if since <= window and c in G.code:
                out = np.maximum(out, (G.is_(c)[:, speaker] & taker_in).astype(float))
    out = np.maximum(out, _unseen_demon_drunk(G, rec, speaker))
    for c in names_with(G.names, "eats_executees"):  # (its latest executee evil, in each Grimoire: poisoned)
        executed = [(G.death_window[x], x) for x in range(G.n) if x != speaker and np.isfinite(G.death_window[x])
                    and x not in rec.night_killed and G.death_window[x] < window]
        if executed:
            e = max(executed)[1]
            out = np.maximum(out, (G.is_(c)[:, speaker] & G.evil[:, e]).astype(float))
    for h in rec.drunk_hints:
        if h["night"] != window or h["char"] not in G.code:
            continue
        holder = h["holder"]
        if h["target"] is not None and h["target"] != speaker:
            continue
        if holder is None:  # (its holder unnamed: its pick passed it on - "I may have been drunk")
            cond = (G.is_(h["char"]) & ~G.evil).any(axis=1)
        else:
            cond = G.is_(h["char"])[:, holder] & ~G.evil[:, holder]
        if h["target_char"] is not None:
            cond = cond & (G.is_(h["target_char"])[:, speaker] if h["target_char"] in G.code else False)
        prob = h["prob"]
        if h.get("unless_townsfolk") is not None:
            prob = np.where(G.kind[:, h["kind_of"]] == "T", prob, h["unless_townsfolk"])
        if REGISTRY[h["char"]].drunks_nightly and h["target"] is not None:
            prob = free_choice(G, rec.drunk_hints, h, prob)
        out = np.maximum(out, prob * cond)
    return np.maximum(out, _minstrel_drunk(G, rec, speaker, window))


_HAVING = {}


def in_codes(G, arr, codes):
    """arr's character codes (G's), each: is it one of `codes`? (np.isin, by lookup - far faster.)"""
    lut = np.zeros(len(G.names), dtype=bool)
    lut[list(codes)] = True
    return lut[arr]


def names_with(names, test):
    """The characters among `names` that pass `test`: an attribute's name (cached - asked on every
    result) or a predicate on the character."""
    if callable(test):
        return [c for c in names if test(REGISTRY[c])]
    key = (tuple(names), test)
    if key not in _HAVING:
        _HAVING[key] = [c for c in names if getattr(REGISTRY[c], test)]
    return _HAVING[key]


def codes_with(G, test):
    """The codes of G's characters that pass `test` (names_with)."""
    return [G.code[c] for c in names_with(G.names, test)]


def _unseen_demon_drunk(G, rec, speaker):
    """K: the Demon (if `speaker` is it) drunk by a choice nobody announced - a Courtier in play
    who hasn't said what they chose."""
    out = np.zeros(G.K)
    for c in names_with(G.names, "drunks_demon_unseen"):
        rate = REGISTRY[c].drunks_demon_unseen
        said = {h["holder"] for h in rec.drunk_hints if h["char"] == c and h["holder"] is not None}
        quiet = G.is_(c) & ~np.isin(np.arange(G.n), sorted(said))[None, :]
        out = np.maximum(out, rate * (quiet.any(axis=1) & (G.demon == speaker)))
    return out


def _minstrel_drunk(G, rec, speaker, window):
    """K: a Minion executed the day before `window` with a working Minstrel alive - claimed or
    not - made everyone else drunk that night and day."""
    out = np.zeros(G.K)
    makers = names_with(G.names, "drunks_all_on_minion_execution")
    if not makers:
        return out
    executed = [x for x in range(G.n) if G.death_window[x] == window - 0.5 and x not in rec.night_killed]
    for c in makers:
        for m in executed:
            for x in range(G.n):
                if x in (speaker, m) or not G.death_window[x] > window:  # (alive: it ends when the Minstrel dies)
                    continue
                works = G.is_(c)[:, x] & ~G.evil[:, x] & (G.drunk != x)
                out = np.maximum(out, (works & G.evil[:, m] & (G.demon != m)).astype(float))
    return out


def chance_true(G, st):
    """How likely a result is to hold by chance - its share of the hypothetical Grimoires (as
    dealt). A made-up result (evil's, the Drunk's, a poisoned one's) fits the truth only this
    often: "P3 is the Poisoner" rarely, "0 evil neighbours" often."""
    from .statements import handler
    G = getattr(G, "parent", G)  # judged on what's public: whoever made it up didn't know my seat
    cache = G.__dict__.setdefault("_chance", {})
    if st.id not in cache:
        ok = np.isfinite(G.log_w)
        p = 0.5
        if ok.any():
            w = np.exp(G.log_w[ok] - G.log_w[ok].max())
            p = float((w * handler(st.kind).grim_sober(at_night(G, handler(st.kind).judged_at(st)), st)[ok]).sum() / w.sum())
        cache[st.id] = min(max(p, 0.01), 0.99)
    return cache[st.id]


def speaker_parts(G, speaker, sts, private, rates):
    """Everything `speaker` said, checked against each Grimoire: (K log-likelihood, {window: K
    log odds that that night's results were poisoned}). Evil: made up - partly built to fit
    what's public (as likely to hold as the truth would be: chance_true), partly arbitrary
    (holding as often as evil's inventions measurably do). The Drunk: whatever the Storyteller
    gives (storyteller_ll). Otherwise each result is true to the Grimoire unless
    poisoned that night (summed out, each night on its own), apart from a small residual q; a
    character's hidden fact (the Fortune Teller's red herring) is summed out too - as K x L
    arrays over its L values. The odds let the listener couple speakers (results_ll): the
    Poisoner picks one player a night. Each night is judged by what the speaker was then: a
    Goon or an Outsider the Fang Gu jumped into was honest before turning evil, a Demon charmed
    into the Snake Charmer made up everything it said before."""
    from .statements import handler
    from .characters.base import Character
    log_base = {st.id: math.log(chance_true(G, st)) for st in sts}
    rho = rates.cfg.fake_plausible
    made_up = {}
    for st in sts:
        h = handler(st.kind)
        if h.liar_says is not None or type(h).base_of is not Character.base_of:
            p = h.base_of(st)  # (its own liar model: a liar's safe "lived"; a revival it can't have staged)
        else:
            p = rho * math.exp(log_base[st.id]) + (1 - rho) * rates.fake_true.get(st.kind, 0.3)
        made_up[st.window] = made_up.get(st.window, 0.0) + math.log(p)
    nights = {}
    for st in sts:
        nights.setdefault(st.window, []).append(st)
    log_prior, values = np.zeros((G.K, 1)), [None]
    for st in sts:  # a speaker plays one character: the first with a hidden fact
        lat = handler(st.kind).grim_latents(G, speaker)
        if lat is not None:
            log_prior, values = lat
            break
    q = rates.residual_q
    sober, broken, mixed, told, lies = {}, {}, {}, {}, {}
    falsifiers = codes_with(G, "falsifies_info")
    false_codes = codes_with(G, "false_info")  # (a Bad Omen: every result false)
    rec = getattr(G, "rec", None)
    for window, night in nights.items():
        s = t = lie = 0.0
        for st in night:
            h = handler(st.kind)
            S = h.grim_sober_matrix(at_night(G, h.judged_at(st)), st, values)
            b = math.exp(log_base[st.id])
            term = np.log(np.maximum((1 - q) * S + q * b, FLOOR))
            s = s + term
            t = t + storyteller_ll(S, b, rates, st.kind, st)
            if falsifiers or false_codes:  # (only information the Storyteller gives can be false; a yes/no's only lie is the other answer)
                if h.info and not h.vortox_proof:
                    own = h.grim_lie(at_night(G, h.judged_at(st)), st)  # (a Savant's: both false)
                    if own is not None:
                        false = own[:, None]
                    else:
                        # a lie only where it's false here (S, a working ability's chance to report it, is 0):
                        # a yes/no's one lie; else one of the false results, about as likely as by chance
                        false = np.where(S > 0, 0.0, 1.0 if h.is_binary(st) else min(b / (1 - b), 1.0))
                    lie = lie + np.log(np.maximum(false, FLOOR))
                else:
                    lie = lie + term
        if falsifiers and G.death_window is not None:  # a Vortox alive that night: a Townsfolk's result is false
            alive = G.death_window > window
            then = at_night(G, window)
            living = in_codes(G, then.char, falsifiers) & alive[None, :]
            vortox = living.any(axis=1) & (then.kind[:, speaker] == "T")
            # ...if it works: a drunk or poisoned one (a Courtier's pick - or the Poisoner's own, to make
            # a night's information true) falsifies nothing
            off = broken_at(G, np.where(vortox, living.argmax(axis=1), -1), window, rates)
            if G.hist is not None:  # (poisoned that night in this history - one fact for every speaker)
                off = np.maximum(off, G.hist.flag("demon_poisoned", window))
            off = off[:, None]
            s = np.where(vortox[:, None], np.logaddexp(np.log(np.maximum(1 - off, FLOOR)) + lie,
                                                       np.log(np.maximum(off, FLOOR)) + s), s)
            # (a drunk or poisoned Townsfolk gets false information under it too - the Drunk, no
            # Townsfolk, doesn't: its kind here is the Drunk's)
            t = np.where(vortox[:, None], np.logaddexp(np.log(np.maximum(1 - off, FLOOR)) + lie,
                                                       np.log(np.maximum(off, FLOOR)) + t), t)
        # drunk or poisoned that night: for reasons the public can place (each speaker's own), or by
        # the Poisoner's one pick a night - `broken` is that pick, the part results_ll couples
        known = known_broken(G, speaker, window)[:, None]
        pick = poison_odds(G, window, rates, by_day=all(handler(st.kind).by_day for st in night))
        if G.hist is not None:  # (a night the Poisoner poisoned its own Demon: its pick was spent)
            pick = np.where(G.hist.flag("demon_poisoned", window), 0.0, pick)
        pick = pick[:, None]
        cured = made_sober(G, speaker, window)  # (a real Physician named them: sober and healthy that night)
        if cured.any():
            known = np.where(cured[:, None], 0.0, known)
            pick = np.where(cured[:, None], 0.0, pick)
        told[window] = t
        lies[window] = np.where(cured[:, None], s, lie) if cured.any() else lie  # (a cured night: true)
        unpicked = np.logaddexp(np.log(np.maximum(1 - known, FLOOR)) + s, np.log(np.maximum(known, FLOOR)) + t)
        sober[window] = np.log(np.maximum(1 - pick, FLOOR)) + unpicked
        with np.errstate(divide="ignore"):
            broken[window] = np.log(pick) + t
        mixed[window] = np.logaddexp(sober[window], broken[window])
    # honest that night: good then (or it's my own); else made up - or, believing they're good (the
    # Drunk, a Marionette), whatever the Storyteller gave
    fooled_codes = codes_with(G, "believes_good")
    told_only = (G.drunk == speaker) | (in_codes(G, G.char[:, speaker], fooled_codes) if fooled_codes else False)
    honest = {w: ~told_only & (private | ~at_night(G, w).evil[:, speaker]) for w in nights}
    part = {w: np.where(honest[w][:, None], mixed[w], made_up[w]) for w in nights}
    total = log_prior + sum(part.values())                        # K x L
    drunk = np.logaddexp.reduce(log_prior + sum(told.values()), axis=1)  # every result the Storyteller's
    if false_codes:  # ...or, a character whose information is always false (a Bad Omen), every one a lie
        falsely = in_codes(G, G.char[:, speaker], false_codes)
        drunk = np.where(falsely, np.logaddexp.reduce(log_prior + sum(lies.values()), axis=1), drunk)
        odd_codes = codes_with(G, "false_odd_nights")  # (false on odd nights, true on even ones)
        if odd_codes:
            odd = in_codes(G, G.char[:, speaker], odd_codes)
            mixed_ll = sum(lies[w] if int(w) % 2 == 1 else sober[w] for w in nights)
            drunk = np.where(odd, np.logaddexp.reduce(log_prior + mixed_ll, axis=1), drunk)
    odds = {}
    for window in nights:  # poisoned that night vs not, the other nights as they may be
        rest = total - part[window]
        lo = np.logaddexp.reduce(rest + broken[window], axis=1) - np.logaddexp.reduce(rest + sober[window], axis=1)
        odds[window] = np.where(honest[window], lo, -np.inf)
    return np.where(told_only, drunk, np.logaddexp.reduce(total, axis=1)), odds


def storyteller_ll(S, b, rates, kind, st=None):
    """log P(a drunk or poisoned player is told this) where a working ability would say it with
    chance S, and it holds by chance b: the Storyteller picks a false result with the measured
    rate f (its lean) - (1 - f) S, plus f times one false result's share where it's false here
    (S = 0: about b / (1 - b), at most 1; a yes/no's lie is the other answer). A true result is
    never one of its lies (a Dreamer's S is a fraction even when true: truth is S > 0)."""
    from .statements import handler
    fixed = handler(kind).broken_odds(st) if st is not None else None
    if fixed is not None:  # (the broken ability's own outcome, not the Storyteller's pick)
        return np.full(np.shape(S), math.log(max(fixed, FLOOR)))
    f = rates.broken_false.get(kind) if getattr(rates, "broken_false", None) else None
    if f is None or b >= 0.99:
        return np.full(np.shape(S), math.log(b))
    if handler(kind).is_binary(st):  # yes/no: lying means the other answer
        return np.log(np.maximum((1 - f) * S + f * (1 - S), FLOOR))
    # a false result only where it's false here (S = 0) - one of the false ones, about as likely as by
    # chance; never more likely than a working ability's own result (a probability: at most 1)
    lie = np.where(S > 0, 0.0, min(b / (1 - b), 1.0))
    return np.log(np.clip((1 - f) * S + f * lie, FLOOR, 1.0))


def death_parts(G, x, window, rates):
    """A night death, as evidence like a result (same form as speaker_parts): where x is a
    sober character the Demon can't (or often can't) kill - a Soldier, a Mayor - it needed x
    poisoned that night, or drunk (known_broken: an announced Innkeeper's pick, a Minstrel; or
    its own unannounced choice - a Sailor's), or to be the Drunk, or something else than they seem."""
    pi = poison_odds(G, window, rates)
    broken = known_broken(G, x, window)
    rec = getattr(G, "rec", None)
    if rec is None or not any(h["night"] == window and h["holder"] == x for h in rec.drunk_hints):
        own = np.array([REGISTRY[c].drunk_self for c in G.names])[at_night(G, window).char[:, x]]
        broken = np.maximum(broken, own)
    other = np.zeros(G.K)
    for c in G.names:  # killed by something no protection stops (an Assassin's shot)
        if REGISTRY[c].kills_through:
            other = 1 - (1 - other) * (1 - REGISTRY[c].kills_through * G.has(c))
    if G.hist is not None:  # (the Storyteller's arbitrary deaths)
        other = np.maximum(other, 0.5 * G.hist.flag("arbitrary", window))
    G = at_night(G, window)
    kc = np.array([REGISTRY[c].demon_kill_chance for c in G.names])[G.char[:, x]]
    kc = 1 - (1 - kc) * (1 - other) * (1 - broken)
    sober = (G.drunk != x) & ~G.evil[:, x] & (kc < 1)
    ll = np.where(sober, np.log(np.maximum((1 - pi) * kc + pi, FLOOR)), 0.0)
    odds = np.where(sober & (pi > 0), np.log(np.maximum(pi, FLOOR)) - np.log(np.maximum((1 - pi) * kc, FLOOR)), -np.inf)
    return ll, {window: odds}


def flipped(G, window):
    """K x n: players a nominator's ability made register as the opposing alignment through night
    `window` (a Glykon's nominees the day before - public nominations - where it is the Glykon)."""
    rec = getattr(G, "rec", None)
    out = np.zeros((G.K, G.n), dtype=bool)
    flippers = [c for c in G.names if REGISTRY[c].flips_nominees]
    if rec is None or not flippers:
        return out
    for d, a, t in rec.nominations:
        if d == window - 1:
            out[:, t] |= in_codes(G, G.char[:, a], [G.code[c] for c in flippers])
    return out


def made_sober(G, speaker, window):
    """K: did a real, working Physician-like ability make `speaker` sober and healthy that night -
    by what its claimant said publicly it chose (rec.sober_hints), in each Grimoire?"""
    rec = getattr(G, "rec", None)
    hints = [h for h in getattr(rec, "sober_hints", ()) if h[0] == window and speaker in h[2]] if rec is not None else ()
    out = np.zeros(G.K, dtype=bool)
    for _night, holder, _targets, char in hints:
        if char in G.code:
            out |= (at_night(G, window).char[:, holder] == G.code[char]) & ~G.evil[:, holder] & (G.drunk != holder)
    return out


def aura_poisoned(G, window, mask=False):
    """K x n: players a passive ability kept poisoned that night (a No Dashii's Townsfolk
    neighbours), in each Grimoire - as chances, or (`mask`) the cached booleans themselves."""
    cache = G.__dict__.setdefault("_aura", {})
    if window not in cache:
        out = np.zeros((G.K, G.n), dtype=bool)
        H = at_night(G, window)
        for c in G.names:
            m = REGISTRY[c].grim_poisons(H, window)
            if m is not None:
                out |= m
        cache[window] = out
    return cache[window] if mask else cache[window].astype(float)


def results_ll(G, parts):
    """K: every speaker's results together (speaker_parts). Each speaker's own nights are
    summed out as if they alone could be poisoned; but the Poisoner picks one player a night,
    so two speakers can't both have been poisoned the same night - if two results that night
    each need poisoning to be true, that's corrected here. With o_s the odds speaker s was
    poisoned that night: independently prod_s (1 + o_s), but in fact 1 + sum_s o_s."""
    total = np.zeros(G.K)
    windows = {}
    for ll, odds in parts:
        total = total + ll
        for window, o in odds.items():
            windows.setdefault(window, []).append(o)
    for os_ in windows.values():
        if len(os_) < 2:
            continue
        o = np.array(os_)
        one = np.logaddexp(0.0, np.logaddexp.reduce(o, axis=0))
        each = np.logaddexp(0.0, o).sum(axis=0)
        total = total + one - each
    return total


def alignment_sober(G, st):
    """Per alignment world: the chance a working ability reports st, by the hypothetical
    Grimoires - averaged within each alignment (good / Minion / Demon) of the players st is
    about. This is how a result about characters (a Washerwoman's pair, an Undertaker's
    character, a Virgin's nominator) reads when only alignments are considered: the Grimoires
    already know which claims fit, who might be the Drunk, what a Spy might register as."""
    from .statements import handler
    from .whispers import players_in
    cache = G.__dict__.setdefault("_align", {})
    if st.id in cache:
        return cache[st.id]
    ws = G.ws
    ok = np.isfinite(G.log_w)
    if not ok.any():
        out = np.full(ws.size, chance_true(G, st))
    else:
        w = np.where(ok, np.exp(G.log_w - G.log_w[ok].max()), 0.0)
        S = handler(st.kind).grim_sober(at_night(G, handler(st.kind).judged_at(st)), st)
        involved = sorted(players_in(st.args))[:3]
        role_k, role_w = np.zeros(G.K, dtype=int), np.zeros(ws.size, dtype=int)
        for i, z in enumerate(involved):
            role_k += 3 ** i * (G.evil[:, z].astype(int) + (G.demon == z))
            role_w += 3 ** i * (ws.is_evil[z].astype(int) + ws.is_demon[z])
        size = 3 ** len(involved)
        num = np.bincount(role_k, weights=w * S, minlength=size)
        den = np.bincount(role_k, weights=w, minlength=size)
        alpha = 2 * (w ** 2).sum() / w.sum()  # about two Grimoires' worth: thin cells lean on the average
        out = ((num + alpha * num.sum() / den.sum()) / (den + alpha))[role_w]
    cache[st.id] = out
    return out


def acts_ll(G, rec):
    """K log-weights: the public acts only some characters' rules allow, as the Storyteller
    enforces them (Game.nomination_rules) - a second nomination in a day, or one of a player
    already nominated that day, was made by a sober holder of a character allowing it;
    in any other Grimoire it couldn't have happened."""
    out = np.zeros(G.K)
    per_day = {}
    for d, a, t in rec.nominations:
        made, seen = per_day.setdefault(d, (Counter(), set()))
        made[a] += 1
        need = (made[a], t in seen)
        seen.add(t)
        if need == (1, False):
            continue
        ok = in_codes(G, G.char[:, a], codes_with(G, lambda c: c.nominations >= need[0] and (c.renominates or not need[1])))
        out[~ok | (G.drunk == a)] = -np.inf
    return out


def fact_ll(G, st):
    """K: log-likelihood of a public fact (a Slayer's kill, a Virgin's nomination)."""
    from .statements import handler
    return np.log(np.maximum(handler(st.kind).grim_sober(at_night(G, handler(st.kind).judged_at(st)), st), FLOOR))


# ================================================================ a player's picture
def grant_trust(trusted, w, sober_good, me, threshold):
    """Who else to take as good and sober: most trusted first, while everyone trusted together is
    still at least `threshold` likely good and sober (w: the Grimoires' weights; sober_good: K x n)."""
    trust = w @ sober_good
    together = sober_good[:, sorted(trusted)].all(axis=1) if trusted else np.ones(len(w), dtype=bool)
    out = set()
    for x in sorted(range(sober_good.shape[1]), key=lambda x: -trust[x]):
        if trust[x] < threshold:
            break
        if x == me or x in trusted:
            continue
        both = together & sober_good[:, x]
        if w @ both >= threshold:
            out.add(x)
            together = both
    return out


def picture(nb):
    """(P(demon), P(evil), world weights, support) for notebook `nb`, from the shared
    hypothetical Grimoires, or None if nothing fits (the caller falls back to the
    alignment-only beliefs). Support is how many Grimoires effectively carry the picture.
    Applies the player's blind trust: anyone they take as good and sober is good and sober in
    every Grimoire they consider (cfg.trust_doubt: or nearly) - for as long as the evidence still
    backs it (cfg.trust_keep), or until nothing fits."""
    rec = nb.rec
    G = rec.grims()
    if G is None or not np.isfinite(G.log_w).any():  # nothing dealt fits the claims
        return None
    endgame = np.isinf(rec.death_window).sum() <= 4  # the final 3/4: nobody is taken on trust any more
    if endgame:
        nb.trusted = set()
    shared = G
    for attempt in (0, 1):
        lw, G = _weigh(shared, nb)
        tau = rec.meta.cfg.grim_temper  # (tempered: several stories stay in play, not the one that fits best)
        lw = np.where(np.isfinite(lw), lw * tau, lw)
        if attempt == 0 and nb.trusted and np.isfinite(lw).any():
            # trust lasts only while the evidence backs it: checked each time on the picture without
            # it - anyone that puts below trust_keep is trusted no more (players revise; a bluffer kept
            # trusted would rule out the truth itself)
            free = np.exp(lw - lw[np.isfinite(lw)].max())
            free /= free.sum()
            good = free @ ((~G.evil) & (G.drunk[:, None] != np.arange(G.n)[None, :]))
            nb.trusted = {x for x in nb.trusted if good[x] >= rec.meta.cfg.trust_keep}
        if attempt == 0 and nb.trusted:
            # (taken as certain, as people do: a lucky evil team gets through - trust_doubt above 0 keeps
            # those Grimoires a little weight instead)
            bad = G.evil[:, sorted(nb.trusted)].any(axis=1) | np.isin(G.drunk, sorted(nb.trusted))
            doubt = rec.meta.cfg.trust_doubt
            lw = np.where(bad, lw + math.log(doubt) if doubt > 0 else -np.inf, lw)
        if not np.isfinite(lw).any():
            nb.trusted = set()
            continue
        w = np.exp(lw - lw[np.isfinite(lw)].max())
        w[~np.isfinite(lw)] = 0.0
        w /= w.sum()
        ess = 1 / (w ** 2).sum()
        if ess < 1.5 and attempt == 0 and nb.trusted:  # hardly anything fits: question the assumptions
            nb.trusted = set()
            continue
        if ess < rec.meta.cfg.grim_min_support:
            rec.thin = True  # (the next day's Grimoires are dealt afresh: knowledge.grims)
        sober_good = (~G.evil) & (G.drunk[:, None] != np.arange(G.n)[None, :])
        trust = w @ sober_good
        if not endgame and ess >= 2 * rec.meta.cfg.grim_min_support:
            # (only from a picture spread over enough Grimoires: one collapsed onto a story or two would
            # "confirm" whoever is good in it - a bluffing Fool locked in as trusted.) The threshold is
            # for everyone trusted together, most trusted first: with two Minions found, each of eight
            # others is 7 in 8 good - but one of them is the Demon, and trusting them all rules it out
            nb.trusted |= grant_trust(nb.trusted, w, sober_good, nb.me, rec.meta.cfg.trust_threshold)
        # taken as certain, but never exactly: decisions compare suspicions by ratio
        p_evil = np.maximum(w @ G.evil, 1e-4)
        has = G.demon >= 0  # (no Demon yet: a Summoner's)
        p_demon = np.maximum(np.bincount(G.demon[has], weights=w[has], minlength=G.n), 1e-4)
        p_drunk = np.bincount(G.drunk[G.drunk >= 0], weights=w[G.drunk >= 0], minlength=G.n)
        nb.grim_weights = (G, w)
        return p_demon, p_evil, np.bincount(G.w, weights=w, minlength=G.ws.size), ess, p_drunk
    return None


def share(nb, fn):
    """How much of notebook nb's picture has fn(G) (a K boolean) true - e.g. "a Baron is in
    play"; None if it has no Grimoire picture."""
    if nb.picture() is None or getattr(nb, "grim_weights", None) is None:
        return None
    G, w = nb.grim_weights
    return float(w @ fn(G))


def personal(G, me, known, random_claim):
    """The shared Grimoires as one player sees them. `known`: seat -> character code - their
    own (what they believe they are) and what others told them privately. Their own seat is
    certain; a teller's holds if the teller is good (an evil one bluffed). Where a Grimoire has
    a good one as something else, they swap characters with whoever quietly holds theirs - or,
    if nobody does, take it in place of their own (same type only); if a good claimant already
    holds it, that Grimoire is out. Then each is weighed as the Dealer weighs public claims: a
    good one had to be dealt it; an evil one chose it as a bluff, safe only if it isn't in play
    (so the public bluffs are re-judged too, now more is in play). Two players telling one
    character, a claim that contradicts a result, a result naming someone's real character -
    all follow."""
    key = (me, tuple(sorted(known.items())))
    cache = G.__dict__.setdefault("_personal", {})
    if key in cache:
        return cache[key]
    K, n = G.K, G.n
    char, thinks, drunk, log_w = G.char.copy(), G.thinks.copy(), G.drunk.copy(), G.log_w.copy()
    evil = getattr(G, "dealt_evil", G.evil)  # (claims are judged by who was evil when they were made)
    kinds = np.array([REGISTRY[x].kind for x in G.names])
    bluffable = np.array([REGISTRY[x].bluffable and REGISTRY[x].kind in "TO" for x in G.names])
    n_kind = {k: int((kinds == k).sum()) for k in "TOMD"}
    publicly = sorted(G.claims)
    # who said only "Townsfolk" / "Outsider": a swap must leave them that type
    said_kind = np.array([{"T": 0, "O": 1}.get(getattr(G, "kinds", {}).get(x), -1) for x in range(n)])
    kind_code = np.array([{"T": 0, "O": 1}.get(k, 2) for k in kinds])
    fixed = np.zeros((K, n), dtype=bool)  # good players whose character is settled
    fixed[:, publicly] = ~evil[:, publicly]
    for x, c in sorted(known.items(), key=lambda t: t[0] != me):  # my own seat first
        mine = x == me
        good = np.ones(K, dtype=bool) if mine else ~evil[:, x]
        if G.claims.get(x) == G.names[c]:
            continue  # dealt that way already
        if x in G.claims:  # a good public claimant of something else, telling the truth privately: baiting
            if not mine:
                log_w += np.where(good, math.log(0.05), 0.0)
        else:  # the chance the deal gave them it: it's in play among the quiet players, and it's theirs
            quiet = ~evil & ~fixed
            same = kinds[char] == kinds[c]
            avail = np.maximum(n_kind[kinds[c]] - (fixed & same).sum(axis=1), 1)
            p_hold = (quiet & same).sum(axis=1) / avail / np.maximum(quiet.sum(axis=1), 1)
            log_w += np.where(good, np.log(p_hold + 1e-12), 0.0)
        wrong = good & (thinks[:, x] != c)
        log_w[wrong & (drunk == x)] = -np.inf  # (the Drunk believing something else)
        holders = (char == c) & ~evil & ~fixed
        holders &= (said_kind[None, :] < 0) | (said_kind[None, :] == kind_code[char[:, x]][:, None])
        holders[:, x] = False
        has = holders.any(axis=1)
        rows = np.where(wrong & has)[0]
        s = holders[rows].argmax(axis=1)
        for arr in (char, thinks):
            arr[rows, x], arr[rows, s] = arr[rows, s], arr[rows, x].copy()
        rows = np.where(wrong & ~has)[0]  # nobody quietly holds it: theirs instead, if the counts allow
        taken = ((char[rows] == c) & ~evil[rows]).any(axis=1)  # a good claimant holds it
        same = kinds[char[rows, x]] == kinds[c]
        char[rows, x], thinks[rows, x] = c, c
        log_w[rows[~same | taken]] = -np.inf
        fixed[good, x] = True
    # the bluffs, against what's in play now
    appeal = np.array([REGISTRY[c].bluff_appeal for c in G.names])
    copies = np.array([max(REGISTRY[c].copies) > 0 for c in G.names])
    nT = n_kind["T"]
    if "_bluffs" not in G.__dict__:
        G._bluffs = _bluff_odds(G.char, bluffable, random_claim, nT, appeal, copies)
    before, after = G._bluffs, _bluff_odds(char, bluffable, random_claim, nT, appeal, copies)
    tellers = {x: c for x, c in known.items() if x != me}
    for y in publicly:
        c = G.code[G.claims[y]]
        log_w += np.where(evil[:, y], after[:, c] - before[:, c], 0.0)
    for x, c in tellers.items():
        log_w += np.where(evil[:, x], after[:, c], 0.0)
    # two evil players telling one character: the team shares out its bluffs, so it's a slip
    said = {**G.claims, **{x: G.names[c] for x, c in tellers.items()}}
    for x in tellers:
        for y in said:
            if y != x and said[y] == said[x] and (y not in tellers or y < x):
                log_w += np.where(evil[:, x] & evil[:, y], math.log(0.02), 0.0)
    P = carry(G, Grims(G.ws, G.names, G.w, char, thinks, drunk, log_w, G.claims, evil=G.evil, demon=G.demon))
    P.serial = (G.serial,) + key
    P.parent = G
    cache[key] = P
    return P


def _bluff_odds(char, bluffable, random_claim, nT, appeal, copies=None):
    """K x characters: log P(an evil player claims that character), as the Dealer has it - one
    of the safe bluffs (not in play - or that comes in copies: a Legionary), the more appealing
    more often (bluff_appeal: a Saint, a Soldier), or now and then any Townsfolk."""
    in_play = np.zeros((char.shape[0], len(bluffable)), dtype=bool)
    in_play[np.arange(char.shape[0])[:, None], char] = True
    if copies is not None:
        in_play &= ~copies[None, :]
    safe = (bluffable[None, :] & ~in_play) * appeal[None, :]
    total = np.maximum(safe.sum(axis=1, keepdims=True), 1e-9)
    return np.log((1 - random_claim) * safe / total + random_claim / nT + 1e-12)


def _weigh(G, nb):
    """K log-weights for notebook nb: the dealing, everything it heard checked against each
    Grimoire (its own seat and private claims included), and the alignment-level evidence
    (votes, demeanor, deaths) - over the proposal the Grimoires were drawn from."""
    rec = nb.rec
    known = {x: G.code[c] for x, c in nb.told.items() if c in G.code and G.claims.get(x) != c and x != nb.me}
    if nb.me is not None and nb.my_char in G.code:
        known[nb.me] = G.code[nb.my_char]
    if known:
        G = personal(G, nb.me, known, rec.meta.cfg.minion_random_claim)
    lw = G.log_w.copy()
    told = (len(rec.drunk_hints), len(rec.abilities_taken))  # (what the public can place: known_broken)
    parts = [rec.shared(("grim speaker", G.serial, told, speaker, tuple(s.id for s in sts), speaker == nb.me),
                        lambda: speaker_parts(G, speaker, sts, speaker == nb.me, rec.meta))
             for speaker, sts in nb.blocks.items() if sts]
    for x in sorted(rec.night_killed):  # deaths everyone saw: who could they have been?
        window = int(rec.death_window[x])
        parts.append(rec.shared(("grim death", G.serial, x, window), lambda: death_parts(G, x, window, rec.meta)))
    lw += results_ll(G, parts)
    for st in nb.facts:
        lw += rec.shared(("grim fact", G.serial, st.id), lambda: fact_ll(G, st))
    if rec.nominations:
        lw += rec.shared(("grim acts", G.serial, len(rec.nominations)), lambda: acts_ll(G, rec))
    # votes, demeanor, deaths: on who's evil and the Demon now (the alignment worlds can't hold
    # a team that grew - a Fang Gu's jump, a Goon); nominations and votes by the deal
    evil_row, demon_row = nb._rows()
    # a logic pass, as players check a built world: one nothing public explains is that much less
    # likely - by how often that happens to the true world (a hidden cause: an unclaimed Sailor's
    # pick) against any other (measured: Meta.logic_penalty)
    base = getattr(G, "parent", G)
    said = {sp: sts for sp, sts in rec.room.blocks.items() if sts}
    n_said = sum(len(v) for v in said.values())
    n_dead = int(np.isfinite(rec.death_window).sum()) + len(getattr(rec, "revivals", ()))
    if (n_said or n_dead) and rec.meta.logic_penalty < 1:  # (deaths alone can fail to add up)
        key = ("logic", base.serial, n_said, n_dead, rec.day, getattr(rec, "night", 0), len(rec.drunk_hints))
        from .logic import logic_ok  # (logic.py builds on this module)
        ok = rec.shared(key, lambda: logic_ok(base, said))
        lw = np.where(ok, lw, lw + math.log(rec.meta.logic_penalty))
    if rec.truthful_claims:  # (a puzzle's rule: good now, they claim what they believe they are now)
        for x, c in rec.claims.items():
            if c in G.code:
                lw = np.where(~G.evil[:, x] & (G.thinks[:, x] != G.code[c]), -np.inf, lw)
    if nb.me is not None:  # I'm not evil - unless as one who wouldn't know (the Marionette)
        fooled = codes_with(G, "believes_good")
        lw = np.where(G.evil[:, nb.me] & ~in_codes(G, G.char[:, nb.me], fooled), -np.inf, lw)
    dr = np.append(demon_row, 0.0)[G.demon]  # (-1: no Demon yet - nothing to read)
    if G.hist is not None:  # a dead Demon: only if the history explains the game going on (else none)
        dead = np.isfinite(np.append(G.death_window, np.inf)[G.demon]) if G.death_window is not None \
            else np.zeros(G.K, dtype=bool)
        # (the history explains a first death; a dead player executed again with the game going on
        # is no Demon at all - a seeming-dead Zombuul dies for good: rec.not_demon's hard facts)
        ruled_out = np.append(np.where(np.asarray(rec.not_demon) <= -BIG, -BIG, 0.0), 0.0)[G.demon]
        dr = np.where(dead, np.where(G.hist.dead_ok, np.append(nb.demon_facts, 0.0)[G.demon] + ruled_out, -BIG), dr)
    lw += nb.social[G.w] + G.evil @ np.asarray(evil_row) + dr - G.proposal
    if not G.ws.flat:  # (each world shape's share of the prior: a Lord of Typhon's line, a Summoner's no Demon)
        lw += G.ws.log_prior[G.w]
    return lw, G
