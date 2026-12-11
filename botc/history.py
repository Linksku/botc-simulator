"""Hidden changes: what may have happened in the night without anyone saying so - a Fang Gu's
jump, a starpass, a Pit-Hag changing the Demon's type, a Barber's swap, a Goon turning, a quiet
Snake Charmer swap.

A hypothetical Grimoire is dealt as the game began (grimoire.Dealer: the claims were made
then), and then run forward night by night. On each night, every character in it may offer
hidden changes its rules allow, given what the table saw that night (Character.grim_night: a
Pit-Hag might have changed the Demon into a Vortox), and when the Demon died and the game
went on, the ways it could have (Character.grim_successors: a Minion caught the starpass, the
Fang Gu jumped into an Outsider, the Scarlet Woman took over). Each result is then checked
against the Grimoire as it was that night (grimoire.at_night), so one history can make the
Clockmaker's night-1 number false (a Vortox) and the Artist's day-2 answer true (the Pit-Hag
made it a No Dashii on night 2, which is why nobody died).

How the town picks histories to consider: rather than listing every combination, a few are
drawn for each Grimoire and the one that best explains what's been said in public is kept -
like a player who assumes "the Artist's right" and asks what must have happened for that.
The Grimoire's weight is corrected for the choice (it's an importance sample: weight times
the average fit of the histories drawn, over the fit of the one kept), so nothing is counted
twice; the full evidence then judges it as usual. Draws look first where the table's evidence
points: a night with fewer deaths than its Demon makes likely draws the changes that would
quiet it (a Goon the Demon chose; a Pit-Hag's new Demon) more often than their chances - each
history's weight then carries its chance over how often it was drawn (Run.log_ratio).
"""
import itertools
import math
import random

import numpy as np

from .characters.base import REGISTRY


_SERIALS = itertools.count()


class Seen:
    """What the table saw, night by night: who died when (night deaths apart from day ones),
    and what each player said."""

    def __init__(self, rec, nights):
        self.n, self.nights, self.day = rec.n, nights, rec.day
        self.dw = rec.death_window
        self.night_killed = rec.night_killed
        room = getattr(rec, "room", None)
        self.blocks = room.blocks if room is not None else {}
        self.taken = dict(getattr(rec, "abilities_taken", {}))  # (a Philosopher's announced choice, from when)
        self.yes_votes = list(getattr(rec, "yes_votes", ()))  # (day, voter, nominee)
        self.nominations = list(getattr(rec, "nominations", ()))  # (day, nominator, nominee)
        self.cfg = rec.meta.cfg
        self._memo = {}  # (the same lists for every run)

    def _list(self, key, make):
        if key not in self._memo:
            self._memo[key] = make()
        return self._memo[key]

    def alive_night(self, t):
        """Alive as night t began (whoever died in it included)."""
        return self._list(("an", t), lambda: [x for x in range(self.n) if self.dw[x] > t])

    def died_night(self, t):
        return self._list(("dn", t), lambda: [x for x in self.night_killed if self.dw[x] == t + 0.5])

    def alive_after(self, t):
        """Alive the morning after night t (whoever dies that day included: a night's death and
        the next day's share a death window)."""
        return self._list(("aa", t), lambda: [x for x in self.alive_night(t) if x not in self.died_night(t)])

    def died_day(self, d):
        return self._list(("dd", d), lambda: [x for x in range(self.n)
                                              if self.dw[x] == d + 0.5 and x not in self.night_killed])

    def result(self, speaker, kind, window):
        """What `speaker` said their `kind` ability showed on that night (None: nothing said)."""
        return next((st for st in self.blocks.get(speaker, ()) if st.kind == kind and st.window == window), None)


class Run:
    """One hypothetical Grimoire being run forward: who is what (and believes it), who's evil,
    who's the Demon - and every change made, to rewind them for earlier nights."""

    def __init__(self, names, char, thinks, evil, demon, seen, rng, hooks=None):
        self.names, self.seen, self.rng = names, seen, rng
        self.hooks = hooks if hooks is not None else hooked(names)  # (characters with hidden choices)
        self.unseated = [REGISTRY[c] for c in names if not REGISTRY[c].seated]  # (Lil' Monsta)
        self.char, self.thinks = list(char), list(thinks)
        self.evil, self.demon = set(evil), demon
        self.events = []            # (night, seat, char, believed, evil): what the seat was before
        self.demons = [demon]       # the Demon after each night
        self.quiet, self.arbitrary = set(), set()  # nights the Demon didn't kill / deaths were the Storyteller's
        self.demon_poisoned = set()  # nights the Poisoner poisoned its own Demon (a Vortox switched off)
        self.poisoned = {}          # seat -> poisoned for good from this night (a charmed Demon)
        self.done = set()           # once-per-game things that happened
        self.dead_ok = False        # the Demon is dead and the game rightly goes on (a Mastermind's day; a Zombuul)
        self.acts = []              # (night, seat): abilities used that needed their holder sober then
        self.log_prior = 0.0        # how likely the forced choices were (a rare call: a Recluse catching a starpass)
        self.branched = False       # a choice was drawn (a different run could differ)
        self.tonight = 0            # the night being run
        self.log_ratio = 0.0        # its chance over how often it was drawn (quieting changes looked for first)

    def holders(self):
        return [(x, REGISTRY[c]) for x, c in enumerate(self.char)]

    def become(self, night, x, char, evil=None):
        self.events.append((night, x, self.char[x], self.thinks[x], x in self.evil))
        self.char[x] = self.thinks[x] = char
        if evil is True:
            self.evil.add(x)
        elif evil is False:
            self.evil.discard(x)

    def make_demon(self, night, x, char, arbitrary=False, evil=True):
        """x becomes the Demon, `char` - and evil, whatever they were (unless not: a Recluse)."""
        self.become(night, x, char, evil=evil or None)
        self.demon = x
        if arbitrary:
            self.arbitrary.add(night)

    def impossible(self):
        """This history can't be: the game would have ended (a Summoner dead before its summons)."""
        self.log_prior = -math.inf

    def goes_on(self):
        """The Demon stays dead (or seems to), and the game goes on anyway."""
        self.dead_ok = True

    def swap(self, night, a, b):
        """a and b swap characters (alignments stay); whoever holds the Demon now is it."""
        ca, cb = self.char[a], self.char[b]
        self.become(night, a, cb)
        self.become(night, b, ca)
        if self.demon in (a, b):
            self.demon = b if self.demon == a else a

    QUIET_DRAW = 0.35  # (how often a quieting change is drawn on a night that looks quiet - at least)

    def pick(self, options, forced):
        """Draw one of `options` [(weight, apply) or (weight, apply, quiets)]: if `forced`, one
        must happen (weights normalised); else each happens with its weight as a chance, or none.
        Changes that quiet the night (the Demon kills nobody) are drawn at least QUIET_DRAW of
        the time when the night was quieter than the Demon makes likely - weighed back by
        log_ratio."""
        options = [(o[0], o[1], len(o) > 2 and o[2]) for o in options if o[0] > 0]
        if not options:
            return
        total = sum(w for w, _, _ in options)
        if forced and total < 1:  # (weights are chances: only rare ways forward - that's how likely it was)
            self.log_prior += math.log(total)
        q = [w for w, _, _ in options]
        quieting = [i for i, o in enumerate(options) if o[2]]
        if not forced and quieting and self.quieter(self.tonight):
            for i in quieting:
                q[i] = max(q[i], self.QUIET_DRAW / len(quieting))
            if sum(q) > 0.95:
                q = [x * 0.95 / sum(q) for x in q]
        Q = sum(q)
        r = self.rng.random() * (Q if forced else 1.0)
        self.branched = True
        for (w, f, _), qi in zip(options, q):
            if r < qi:
                self.log_ratio += math.log(w / total * Q / qi) if forced else math.log(w / qi)
                f(self)
                return
            r -= qi
        self.log_ratio += math.log(max(1 - total, 1e-9) / (1 - Q))

    def quieter(self, night):
        """Were there fewer deaths on night `night` than this history's Demon makes likely - more
        likely had it killed nobody (as NightDeaths reads a quiet night)?"""
        seen = self.seen
        if night < 2 or self.demon < 0 or REGISTRY[self.char[self.demon]].kind != "D":
            return False
        k = len(seen.died_night(night))
        day_death, quiet_before = bool(seen.died_day(night - 1)), night > 2 and not seen.died_night(night - 1)
        return {0: 0.85, 1: 0.1}.get(k, 0.05) > REGISTRY[self.char[self.demon]].death_odds(k, day_death, quiet_before)

    def demon_died(self, night, by_night):
        """The Demon died and the game went on: who took over, as the characters' rules allow."""
        dead = self.demon
        options = []
        for x, c in self.holders():
            options += c.grim_successors(self, x, dead, night, by_night)
        self.pick(options, forced=True)

    def day(self, d):
        """Deaths on day d (an execution): the Demon's, carried on as the rules allow."""
        if self.demon in self.seen.died_day(d):
            self.demon_died(d + 1, by_night=False)

    def step(self, t):
        seen = self.seen
        self.tonight = t
        self.day(t - 1)
        if self.demon >= 0 and REGISTRY[self.char[self.demon]].kind != "D":  # (a babysitter: Lil' Monsta's, handed on)
            for c in self.unseated:
                self.pick(c.grim_night(self, self.demon, t), forced=False)
        late = []
        for x, name in list(enumerate(self.char)):  # tonight's hidden choices, in night order (each
            if name not in self.hooks:               # character once: as the night began)
                continue
            c = REGISTRY[name]
            if c.other_nights is None:
                late.append((x, c))
            else:
                self.pick(c.grim_night(self, x, t), forced=False)
        if self.demon in seen.died_night(t):
            self.demon_died(t, by_night=True)
        for x, c in late:                          # the Storyteller's, at the end of the night
            self.pick(c.grim_night(self, x, t), forced=False)
        self.demons.append(self.demon)


class Branching(Run):
    """A run that takes the night's choices from a plan (every branch, in turn), not by chance -
    and knows how likely its branch was (`log_p`: each choice's chance, or none's)."""

    def __init__(self, *a, plan=()):
        super().__init__(*a)
        self.plan, self.trace, self.log_p = list(plan), [], 0.0

    def pick(self, options, forced):
        options = [(o[0], o[1]) for o in options if o[0] > 0]
        if not options:
            return
        total = sum(w for w, _ in options)
        if forced and total < 1:  # (as Run: only rare ways forward - that's how likely it was)
            self.log_prior += math.log(total)
        i = len(self.trace)
        c = self.plan[i] if i < len(self.plan) else 0
        self.trace.append(len(options) + (0 if forced else 1))
        self.branched = True
        if c < len(options):
            self.log_p += math.log(options[c][0] / total if forced else options[c][0])
            options[c][1](self)
        else:
            self.log_p += math.log(max(1 - total, 1e-9))


def branches(make, nights, day, limit):
    """Every way the nights could have gone (a run per branch, each knowing its chance) - or None
    if there are more than `limit`."""
    out, plan = [], []
    while True:
        r = make(plan)
        for t in range(1, nights + 1):
            r.step(t)
        if day >= nights:
            r.day(nights)
        out.append(r)
        if len(out) > limit:
            return None
        chosen = plan + [0] * (len(r.trace) - len(plan))
        j = max((j for j in range(len(r.trace)) if chosen[j] + 1 < r.trace[j]), default=None)
        if j is None:
            return out
        plan = chosen[:j] + [chosen[j] + 1]


class History:
    """The hidden changes of K hypothetical Grimoires, as arrays: rewound for any earlier night."""

    def __init__(self, runs, code, n, nights):
        K = len(runs)
        self.nights = nights
        self.demon = np.array([r.demons + [r.demon] * (nights + 1 - len(r.demons)) for r in runs], dtype=int)
        self.quiet = np.zeros((K, nights + 1), dtype=bool)
        self.arbitrary = np.zeros((K, nights + 1), dtype=bool)
        self.demon_poisoned = np.zeros((K, nights + 1), dtype=bool)
        self.poisoned = np.full((K, n), np.inf)
        self.dead_ok = np.array([r.dead_ok for r in runs], dtype=bool)
        ev = []
        for k, r in enumerate(runs):
            for t in r.quiet:
                self.quiet[k, t] = True
            for t in r.arbitrary:
                self.arbitrary[k, t] = True
            for t in r.demon_poisoned:
                if t <= nights:
                    self.demon_poisoned[k, t] = True
            for x, t in r.poisoned.items():
                self.poisoned[k, x] = t
            ev += [(night, k, x, code[c], code[b], e) for night, x, c, b, e in r.events]
        self.events = sorted(ev, key=lambda e: e[0])
        self.last = max((e[0] for e in ev), default=0)

    def at(self, window):
        return min(max(int(window), 0), self.nights)

    def rewind(self, char, thinks, evil, window):
        """Undo (in place) the changes made after night `window`; the Demon then."""
        for night, k, x, c, b, e in reversed(self.events):
            if night <= window:
                break
            char[k, x], thinks[k, x], evil[k, x] = c, b, e
        return self.demon[:, self.at(window)]

    def flag(self, name, window):
        """K: was night `window` one where the Demon didn't kill ("quiet") / deaths were the
        Storyteller's ("arbitrary") / the Poisoner poisoned the Demon ("demon_poisoned")?"""
        w = int(window)
        if w < 0 or w > self.nights:
            return np.zeros(len(self.demon), dtype=bool)
        return getattr(self, name)[:, w]


def hooked(names):
    """The characters here that may make hidden changes on a night (grim_night)."""
    from .characters.base import Character
    return {c for c in names if type(REGISTRY[c]).grim_night is not Character.grim_night}


def hooks_in(names):
    """Does anything on this script make hidden changes?"""
    from .characters.base import Character
    return bool(hooked(names)) or any(type(REGISTRY[c]).grim_successors is not Character.grim_successors
                                      for c in names)


def evolve(S, rec, rng, tries=4):
    """The dealt Grimoires S (as the game began), run forward to tonight: K Grimoires as they are
    now, each with its history (G.hist). `tries` histories are drawn for each; the one kept is
    chosen by how well it explains what's been said in public (the public observer's reading),
    with the weight corrected for that choice."""
    from .grimoire import Grims, _weigh
    nights = int(max(rec.day, getattr(rec, "night", 0)))  # (at night: the night under way)
    if nights < 1 or not hooks_in(S.names):
        return None
    seen = Seen(rec, nights)
    prng = random.Random(int(rng.integers(1 << 31)))  # small choices: Python's generator is faster
    code = S.code
    hooks = hooked(S.names)
    runs, group, branch_lp, of = [], [], [], []  # (of[k]: the indices of Grimoire k's histories)
    listed = getattr(S, "built", False)  # (every Grimoire listed: its histories too, where few enough)
    names = S.names
    for k in range(S.K):
        args = ([names[c] for c in S.char[k]], [names[c] for c in S.thinks[k]],
                np.flatnonzero(S.evil[k]).tolist(), int(S.demon[k]), seen, prng, hooks)
        every = branches(lambda plan: Branching(S.names, *args, plan=plan), nights, rec.day, 32) \
            if listed and np.isfinite(S.log_w[k]) else None
        if every is not None:
            of.append(range(len(runs), len(runs) + len(every)))
            runs += every
            group += [k] * len(every)
            branch_lp += [r.log_p for r in every]
            continue
        drawn = []
        for j in range(tries if np.isfinite(S.log_w[k]) else 1):
            r = Run(S.names, *args)
            for t in range(1, nights + 1):
                r.step(t)
            if rec.day >= nights:  # (by day: today's deaths so far)
                r.day(nights)
            drawn.append(r)
            if j == 0 and not r.branched:  # nothing was left to chance: one history is all there is
                break
        of.append(range(len(runs), len(runs) + len(drawn)))
        runs += drawn
        group += [k] * len(drawn)
        branch_lp += [r.log_ratio - math.log(len(drawn)) for r in drawn]  # (each: its chance over its draw's)
    group, branch_lp = np.array(group), np.array(branch_lp)
    X = _grims_from(S, runs, group, code, nights, Grims)
    if len(runs) > S.K:  # choose among each Grimoire's histories by the public reading
        X.serial = ("histories", next(_SERIALS))  # (a fresh name in the shared cache)
        lw, _ = _weigh(X, rec.room)
        keep, fix = [], np.zeros(S.K)
        for k in range(S.K):
            idx = np.array(of[k])
            if len(idx) == 1:
                keep.append(idx[0])
                continue
            v = lw[idx] + branch_lp[idx]  # (each history: its chance, and how well it fits)
            if not np.isfinite(v).any():
                keep.append(idx[0])
                continue
            top = v[np.isfinite(v)].max()
            p = np.where(np.isfinite(v), np.exp(v - top), 0.0)
            j = idx[prng.choices(range(len(idx)), weights=p.tolist())[0]]
            keep.append(j)
            fix[k] = top + math.log(p.sum()) - lw[j]   # (all its histories' worth, over the kept one's fit)
        runs = [runs[j] for j in keep]
        group = np.arange(S.K)
        X = _grims_from(S, runs, group, code, nights, Grims)
        X.log_w = X.log_w + fix
    return X


def _grims_from(S, runs, group, code, nights, Grims):
    char = np.array([[code[c] for c in r.char] for r in runs], dtype=S.char.dtype)
    prior = np.array([r.log_prior for r in runs])
    thinks = np.array([[code[c] for c in r.thinks] for r in runs], dtype=S.thinks.dtype)
    evil = np.zeros((len(runs), S.n), dtype=bool)
    for k, r in enumerate(runs):
        evil[k, sorted(r.evil)] = True
    demon = np.array([r.demon for r in runs], dtype=int)
    X = Grims(S.ws, S.names, S.w[group], char, thinks, S.drunk[group], S.log_w[group] + prior, S.claims,
              evil=evil, demon=demon)
    X.kinds = getattr(S, "kinds", {})
    X.hist = History(runs, code, S.n, nights)
    X.dealt_evil = S.evil[group]
    X.built = getattr(S, "built", False)
    for attr in ("rates", "death_window", "rec", "day"):
        if hasattr(S, attr):
            setattr(X, attr, getattr(S, attr))
    if hasattr(S, "proposal"):
        X.proposal = S.proposal[group]
    return X
