"""Exact reasoning, for puzzles: every world consistent with what's known - by hard logic, not
weights. The same rules as the town's sampled hypotheses (grimoire.py): the characters' own
grim_* hooks say what a working ability could report, history.py's hooks say what could have
changed in the night - but here every deal and every branch of the night is listed, and a result
must hold unless something explains it away:

  - its speaker was evil then (evil says anything)
  - its speaker is the Drunk (believing the character they claim)
  - its speaker was poisoned that night (a Poisoner poisons one player a night; its poison lasts
    the night and the next day)

and a Vortox alive and working makes a sober Townsfolk's result false. Good players' claims are
true (the Drunk claims what they believe). A world is the deal (who is what), any Drunk, the
hidden choices (a Fortune Teller's red herring, the Poisoner's picks) and the night's changes (a
starpass, a Scarlet Woman). The answer is certain when every surviving world agrees on it.
"""
import itertools
from dataclasses import dataclass, field

import numpy as np

from .characters.base import DEMON_SLOT, REGISTRY
from .config import SETUPS, Config
from .grimoire import Grims, at_night, aura_poisoned, codes_with, in_codes, known_broken
from .history import Branching, History, Seen
from .statements import Statement, handler
from .util import nearest
from .worlds import WorldSpace


@dataclass
class Table:
    """What's known: the script, who sits where, the claims, the deaths, the results."""
    script: list                       # characters that may be in play
    n: int
    claims: dict                       # seat -> claimed character (everyone's, for a puzzle)
    statements: list                   # Statements (window: the night - or, by day, that day's number)
    deaths: list = field(default_factory=list)   # (seat, night or day number, by_night)
    me: int = None                     # the solver's seat: not evil (may be the Drunk) - unless...
    me_evil: tuple = ()                # ...an evil character they could be without knowing (the Marionette)
    complete: bool = True              # every good player reported everything they learned (a puzzle)
    day_results: set = field(default_factory=set)    # ids of results learned by day (an Artist's, a Slayer's)
    storyteller: dict = field(default_factory=dict)  # Config overrides for the Storyteller's calls
    rec: object = None                 # a game's public record: drunk / poisoned causes it can place (an
    # announced Sailor's or Courtier's pick, a dead Sweetheart, a Philosopher's copy) - none in a puzzle
    minions: int = 1
    outsiders: int = None              # the Outsider count, if the puzzle fixes it (else the setup table's)
    changes: list = field(default_factory=list)  # (night, seat, was, now): characters good players said changed
    revived: list = field(default_factory=list)  # (seat, night): seen dead (their death in `deaths`), back that night


class _Seen(Seen):
    """history.Seen's view of the deaths, from a Table."""

    def __init__(self, table, nights):
        self.n, self.nights, self.day = table.n, nights, nights
        self.dw = np.full(table.n, np.inf)
        self.night_killed = set()
        back = {x for x, _ in table.revived}
        self.gone = []  # (seat, window, by night): the deaths of those brought back - alive since
        for x, t, by_night in table.deaths:
            if x in back:
                self.gone.append((x, t + 0.5, by_night))
                continue
            self.dw[x] = t + 0.5
            if by_night:
                self.night_killed.add(x)
        self.blocks, self.cfg, self._memo = {}, Config(**table.storyteller), {}
        for st in table.statements:  # (what each player said: a hook may read it - a Snake Charmer's)
            if st.speaker is not None:
                self.blocks.setdefault(st.speaker, []).append(st)
        self.complete = table.complete  # (every good player said everything: like the final 3)
        self.changes = sorted(table.changes)
        self.taken = {}

    def died_night(self, t):
        return super().died_night(t) + [x for x, w, night in self.gone if night and w == t + 0.5]

    def died_day(self, d):
        return super().died_day(d) + [x for x, w, night in self.gone if not night and w == d + 0.5]


def _histories(names, char, believed, evil, demon, seen, nights):
    """Every way the nights could have gone for this deal (a run per branch)."""
    out, plan = [], []
    while True:
        r = Branching(names, char, believed, evil, demon, seen, None, plan=plan)
        for t in range(1, nights + 1):
            for night, x, was, now in seen.changes:  # (a change a good player said happened that night -
                if night == t and r.char[x] == was and REGISTRY[was].kind != "D":  # a Demon's: a charm's swap)
                    r.become(t, x, now)
            r.step(t)
        r.day(nights)
        out.append(r)
        chosen = plan + [0] * (len(r.trace) - len(plan))
        j = max((j for j in range(len(r.trace)) if chosen[j] + 1 < r.trace[j]), default=None)
        if j is None:
            return out
        plan = chosen[:j] + [chosen[j] + 1]


def deals(table):
    """Every Grimoire the claims allow at the start: (char, believed, evil seats, demon, drunk).
    Good players are what they claim (the Drunk believes it); a Minion who believes it's good (the
    Marionette) claims a good character nobody holds; the setup counts must fit, every character's
    modifiers included (a Baron, a Balloonist)."""
    n, claims = table.n, dict(table.claims)
    charmed = None  # (an old Demon, good now, said it became the Snake Charmer: it was dealt that Demon -
    for night, x, was, now in sorted(table.changes, reverse=True):  # and the Demon now, the Snake Charmer)
        if claims.get(x) == now:
            claims[x] = was
        if REGISTRY[was].kind == "D" and REGISTRY[now].takes_demonhood:
            charmed = (x, was, now)
    pool = {k: [c for c in table.script if REGISTRY[c].kind == k] for k in "TOMD"}
    base = dict(zip("TOMD", SETUPS[n]))
    if table.outsiders is not None:
        base = {**base, "T": base["T"] + base["O"] - table.outsiders, "O": table.outsiders}
    disguise = next((c for c in table.script if REGISTRY[c].disguised), None)  # the Drunk
    deluded = next((c for c in table.script if REGISTRY[c].deluded_as), None)  # the Lunatic: believes it's a Demon
    turncoat = next((c for c in table.script if REGISTRY[c].may_turn_evil), None)  # the Goon: evil later, then lies
    seats = range(n)
    ws = WorldSpace.for_script(n, table.minions, [REGISTRY[c] for c in table.script])
    shaped = [c for c in pool["M"] if REGISTRY[c].world_shape]
    for w in range(ws.size):  # (each world shape: worlds.py - a Lord of Typhon's line, a Summoner's no Demon)
        demon, team = int(ws.demon[w]), tuple(int(x) for x in ws.minions[w] if x >= 0)
        shape = ws.shapes[ws.family[w]]
        if demon == table.me or (charmed is not None and demon != charmed[0]):
            continue
        evil = ((demon,) if demon >= 0 else ()) + team
        good = [x for x in seats if x not in evil]
        if any(REGISTRY[claims[x]].kind in "MD" for x in good if x in claims):
            continue
        drunks = [None] + ([x for x in good if REGISTRY[claims[x]].kind == "T"] if disguise else [])
        # (a Lunatic plays the Demon it believes it is: any good claimant, its claim a bluff)
        lunatics = [None] + ([x for x in good if x != table.me] if deluded else [])
        turned = [None] + ([x for x in good if x != table.me and claims[x] != turncoat] if turncoat else [])
        charmers = [None] if charmed is None else [x for x in good if x != table.me]  # (its claim: a hiding one)
        died_at_night = any(x == demon and night for x, _, night in table.deaths)
        # (the charmed Demon was dealt what it was then - or any Demon, if an Engineer, a Pit-Hag remade it)
        remade = any(REGISTRY[c].changes_characters for c in table.script)
        dcs = [None] if shape == "no demon" else \
            [c for c in pool["D"] if REGISTRY[c].world_shape == (None if shape == "usual" else shape)]
        for dc in (dcs if charmed is None or remade else [charmed[1]]):
            # (a Demon that jumps into its prey and dies doing it - a Fang Gu dead in the night: one
            # good claimant may have been that prey, evil now and lying - nobody says so)
            prey = REGISTRY[dc].preys_on if died_at_night and dc else None
            jumps = [None] + ([(x, c) for x in good if x != table.me for c in pool.get(prey, ())] if prey else [])
            # (the Minions' seats: Lil' Monsta's babysitter is one; a Summoner's team always has it; no
            # Marionette without a Demon player)
            minions = ((demon,) + team) if dc and not REGISTRY[dc].seated else team
            seated = dc is not None and REGISTRY[dc].seated
            mpool = [c for c in pool["M"] if (not REGISTRY[c].world_shape or REGISTRY[c].world_shape == shape)
                     and (seated or not REGISTRY[c].believes_good)]
            must = [c for c in shaped if REGISTRY[c].world_shape == shape]
            for mcs in itertools.permutations(mpool, len(minions)):
                if any(c not in mcs for c in must):
                    continue
                if table.me in minions and mcs[minions.index(table.me)] not in table.me_evil:
                    continue
                if not all(REGISTRY[c].grim_setup_ok(n, x, demon) for x, c in zip(minions, mcs)):
                    continue
                fooled = {x: claims[x] for x, c in zip(minions, mcs) if REGISTRY[c].believes_good}
                if any(REGISTRY[c].kind not in "TO" for c in fooled.values()):
                    continue
                for d, lu, sc, jp, tc in ((d, lu, sc, jp, tc) for d in drunks for lu in lunatics for sc in charmers
                                          for jp in jumps for tc in turned if _apart(d, lu, sc, jp and jp[0], tc)):
                    real = {x: claims[x] for x in good}
                    if d is not None:
                        real[d] = disguise
                    if lu is not None:
                        real[lu] = deluded
                    if sc is not None:
                        real[sc] = charmed[2]
                    if jp is not None:
                        real[jp[0]] = jp[1]
                    if tc is not None:  # (its claim a lie: it hid, then turned - its double claim allowed)
                        real[tc] = turncoat
                    held = list(real.values())
                    if len(set(held)) < len(held) or (d is not None and claims[d] in held) \
                            or any(c in held for c in fooled.values()) \
                            or (lu is not None and claims[lu] == deluded):  # (its bluff may double another's claim)
                        continue  # (two can't hold one character; what the Drunk believes isn't in play)
                    options = [{**base, "M": 0, "D": 0}]
                    fabled = [c for c in table.script if REGISTRY[c].kind == "F"]  # (a Sentinel: one more or fewer)
                    # (a Marionette's believed character changes the setup too - jinxes: a "Huntsman"'s Damsel)
                    for c in ((dc,) if dc else ()) + (*mcs, *set(held), *set(fooled.values()), *fabled):
                        options = [o2 for o in options for o2 in REGISTRY[c].count_options(o)]
                    t = sum(REGISTRY[c].kind == "T" for c in held)
                    o = sum(REGISTRY[c].kind == "O" for c in held)
                    if not any(t == c["T"] and o == c["O"] for c in options) and not (dc and REGISTRY[dc].chooses_minions):
                        continue  # (a Kazali's picks leave any number of Outsiders)
                    char = [real.get(x) for x in seats]
                    if dc and REGISTRY[dc].seated:
                        char[demon] = dc
                    for x, c in zip(minions, mcs):
                        char[x] = c
                    believed = list(char)
                    if d is not None:
                        believed[d] = claims[d]
                    for x, c in fooled.items():
                        believed[x] = c
                    for shown in ([c for c in pool[REGISTRY[deluded].deluded_as] if REGISTRY[c].seated]
                                  if lu is not None else [None]):
                        if shown is not None:
                            believed[lu] = shown
                        yield char, list(believed), evil, demon, d


def _apart(*seats):
    """Are the given seats (None: no one) all different?"""
    taken = [x for x in seats if x is not None]
    return len(set(taken)) == len(taken)


def solve(table):
    """The worlds that survive: (Grims of every deal and branch of the nights, K bool - does any
    choice of the hidden picks fit everything)."""
    nights = max([st.window for st in table.statements] + [t for _, t, _ in table.deaths] + [1])
    seen = _Seen(table, nights)
    names = list(table.script)
    code = {c: i for i, c in enumerate(names)}
    ws = WorldSpace.for_script(table.n, table.minions, [REGISTRY[c] for c in table.script])
    rows = []
    for char, believed, evil, demon, d in deals(table):
        for r in _histories(names, char, believed, evil, demon, seen, nights):
            rows.append((char, believed, evil, demon, d, r))
    if not rows:
        return None, np.zeros(0, dtype=bool)
    runs = [r for *_, r in rows]
    w = np.array([ws.index_of(demon, [x for x in evil if x != demon]) for _, _, evil, demon, _, _ in rows])
    G = Grims(ws, names, w, np.array([[code[c] for c in r.char] for r in runs], dtype=np.int16),
              np.array([[code[c] for c in r.thinks] for r in runs], dtype=np.int16),  # (now: changed, they know)
              np.array([-1 if row[4] is None else row[4] for row in rows]), np.zeros(len(rows)), table.claims,
              evil=np.array([[x in r.evil for x in range(table.n)] for r in runs]),
              demon=np.array([r.demon for r in runs]))
    G.hist = History(runs, code, table.n, nights)
    G.dealt_evil = ws.is_evil[:, w].T
    G.death_window = seen.dw
    G.rec, G.rates = table.rec, (table.rec.meta if table.rec is not None else None)
    # the game went on: the Demon is alive now (or the history explains it)
    alive = ~np.isfinite(np.append(seen.dw, np.inf)[G.demon]) | G.hist.dead_ok  # (-1: no Demon yet)
    told = np.ones(G.K, dtype=bool)
    bluffing = _believes_evil(G)  # (a Lunatic: good, but plays the Demon it believes it is)
    for x, c in table.claims.items():  # good now: they claim what they believe they are now (changed or not)
        told &= G.evil[:, x] | bluffing[:, x] | (G.thinks[:, x] == code[c])
    from .logic import DeathContext, deaths_ok
    died = {t: set(seen.died_night(t)) for t in range(1, nights + 1)}
    day_died = {d: set(seen.died_day(d)) for d in range(0, nights + 1)}
    gossip = [(st.window, st.speaker, st.args[0]) for st in table.statements if st.kind == "Gossip" and st.args]
    accounted = deaths_ok(G, DeathContext(table.statements, gossip, died, day_died, table.complete, table.revived),
                          nights)
    return G, alive & told & accounted & _explained(G, table, runs, seen, nights)


def _believes_evil(G):
    """K x n: good, but believing they're an evil character they aren't - and so playing it (a
    Lunatic). (A good Demon - a Recluse that caught the starpass - knows it's good.)"""
    evil_codes = codes_with(G, lambda c: c.kind in "MD")
    return in_codes(G, G.thinks, evil_codes) & (G.thinks != G.char) & ~G.evil


def _pickers(G, k, nights, seen):
    """Row k's hidden picks: [(seat, nights it picks on, once?, delayed kill?, for good?, whom it
    can pick - None: anyone)] - a Poisoner (each night alive), a Widow (one pick, the first night,
    while it lives), a Pukka (each night; its pick dies the next), a Sweetheart dead (one player
    drunk from then on, for good), a Minion a Vigormortis killed (one of its nearest Townsfolk
    neighbours poisoned from then on). (A Philosopher's choice: a puzzle says it.)"""
    out = []
    for x in range(G.n):
        for once in (False, True):
            ns = []
            for t in range(1, nights + 1):
                c = REGISTRY[G.names[at_night(G, t).char[k, x]]]
                if (c.poisons_once if once else c.poisons_nightly) and (G.death_window[x] > t) != c.acts_from_grave:
                    ns.append(t)
            if ns:
                c = REGISTRY[G.names[at_night(G, ns[0]).char[k, x]]]
                out.append((x, tuple(ns[:1] if once else ns), once, c.delayed_kill, False, None))
        if REGISTRY[G.names[G.char[k, x]]].drunk_on_death and np.isfinite(G.death_window[x]):
            out.append((x, (int(G.death_window[x]),), True, False, True, None))
        if REGISTRY[G.names[at_night(G, 1).char[k, x]]].drunks_one:  # (a Puzzlemaster's: from the start)
            out.append((x, (1,), True, False, True, None))
        if np.isfinite(G.death_window[x]) and G.evil[k, x]:  # (a Minion killed - by night - by a Vigormortis)
            t = int(G.death_window[x])
            H = at_night(G, min(t, nights))
            d = int(H.demon[k])
            if d >= 0 and d != x and REGISTRY[G.names[H.char[k, d]]].keeps_killed_minions and x in seen.night_killed:
                near = tuple(sorted({_nearest(H, k, x, step, "T") for step in (-1, 1)} - {None}))
                if near:
                    out.append((x, (t,), True, False, True, near))
    return out


def _nearest(H, k, x, step, kind):
    """In Grimoire k, the nearest seat to x one way (step) holding a character of `kind` - or None."""
    return nearest(x, step, H.n, lambda y: H.kind[k, y] == kind)


def _statement_checks(G, table, nights):
    """Per public result, on the rows: can it be true / false (each value of a hidden fact), is its
    speaker free to say anything (evil, the Drunk, poisoned for reasons the public can place), the
    Vortox that falsifies it, whether it woke before the Demon."""
    K = G.K
    falsifiers = codes_with(G, "falsifies_info")
    snaps = {t: at_night(G, t) for t in range(1, nights + 1)}
    believes_evil = {t: _believes_evil(H) for t, H in snaps.items()}
    slots = {t: np.array([REGISTRY[c].slot(t) or np.inf for c in G.names]) for t in snaps}
    checks = []
    for st in table.statements:
        if st.speaker is None:
            continue  # (a public event - an Al-Hadikhia's three: the deaths read it)
        h, sp, t = handler(st.kind), st.speaker, st.window
        H = snaps[min(max(h.judged_at(st), 1), nights)]  # what it's about (a Flowergirl's: the day's vote)
        tt = min(max(t, 1), nights)
        Ht = snaps[tt]  # its speaker as they learned it: evil, drunk, poisoned, a Vortox
        lat = h.grim_latents(G, sp)
        prior, values = lat if lat is not None else (np.zeros((K, 1)), [None])
        S = h.grim_sober_matrix(H, st, values)
        aura = np.zeros(K, dtype=bool)
        for c in G.names:
            m = REGISTRY[c].grim_poisons(Ht, t)
            if m is not None:
                aura |= m[:, sp]
        vortox = np.full(K, -1)
        if falsifiers and h.info and not h.vortox_proof:
            living = in_codes(G, Ht.char, falsifiers) & (G.death_window > t)[None, :]
            vortox = np.where(living.any(axis=1) & (Ht.kind[:, sp] == "T"), living.argmax(axis=1), -1)
        liar = Ht.evil[:, sp] | (G.drunk == sp) | believes_evil[tt][:, sp]
        free = liar | aura | (G.hist.poisoned[:, sp] <= t)  # (a charmed Demon: for good)
        if G.rec is not None:  # (whatever else the public can place: an announced Sailor's pick...)
            free |= known_broken(G, sp, t, widow=False) > 0
        bo = h.broken_odds(st)  # (a broken ability's own outcome - a poisoned Slayer kills nobody - excuses only that)
        own = h.grim_lie(H, st) if lat is None else None  # (what a false one can be: a Savant's both false)
        lie = (S <= 0) if own is None else np.broadcast_to((own > 0)[:, None], S.shape)
        slot = slots[tt][Ht.thinks[:, sp]]
        checks.append(dict(sp=sp, t=t, early=(slot < DEMON_SLOT) & (not h.by_day),  # (woke before the Demon)
                           can=(S > 0) & np.isfinite(prior), lie=lie & np.isfinite(prior),
                           free=free, liar=liar, vortox=vortox,
                           latent=lat is not None, by_day=st.id in table.day_results,
                           excused=bo is None or bo > 0))
    return checks


class _Picks:
    """Every combination of one group of rows' hidden picks: C[c, j] - picker j's j-th pick. Only
    seats some check reads tell picks apart (`seats`: a speaker, the Demon, the dead, a picker
    itself, a Vortox); any other is the same choice, -1 ("someone else")."""

    def __init__(self, G, seen, pickers, seats):
        self.G, self.seen = G, seen
        self.dims = [(x, t, once, delayed, lasting) for x, ns, once, delayed, lasting, _ in pickers for t in ns]
        choices = [seats if cands is None else cands for _, ns, _, _, _, cands in pickers for _ in ns]
        self.C = np.array(list(itertools.product(*choices)), dtype=int).reshape(-1, len(self.dims)) \
            if self.dims else np.zeros((1, 0), dtype=int)

    def poisoned(self, seat, t, by_day=False, early=None):
        """(c,): was `seat` poisoned on night t (or the day after)? With `early` - rows: did they wake
        before the Demon? - rows x c (a poisoner the Demon killed tonight poisons only early wakers)."""
        C, G, seen = self.C, self.G, self.seen
        hit = np.zeros(len(C), dtype=bool)
        late = np.zeros(len(C), dtype=bool)
        for j, (x, tj, once, delayed, lasting) in enumerate(self.dims):
            if lasting:  # (a Sweetheart's: from its death on)
                hit |= (C[:, j] == seat) & (t >= tj)
                continue
            # (a poison lasts while its source lives: one that died in the night is gone by day)
            if by_day and x in seen.night_killed and G.death_window[x] == t + 0.5:
                continue
            if once:
                hit |= (C[:, j] == seat) & (G.death_window[x] > t)
            elif tj == t and not delayed and early is not None and x in seen.night_killed \
                    and G.death_window[x] == t + 0.5:
                late |= C[:, j] == seat
            elif tj == t or (delayed and tj == t - 1):
                hit |= C[:, j] == seat
        return hit if early is None else hit[None, :] | (late[None, :] & early[:, None])


def _delayed_kills_ok(G, table, seen, nights, ks, P, guards):
    """A delayed kill's pick (a Pukka's) dies the next night - unless executed first, kept alive (a
    guard in play), or the killer's dead - or it died unseen, brought back that night (a Professor's
    word)."""
    ok = np.ones((len(ks), len(P.C)), dtype=bool)
    for j, (x, tj, once, delayed, _) in enumerate(P.dims):
        if delayed and tj + 1 <= nights:
            gone = list(seen.died_night(tj + 1)) + [y for y in range(G.n) if G.death_window[y] <= tj + 1]
            gone += [st.args[0] for st in table.statements
                     if st.speaker is not None and handler(st.kind).revives and st.value and st.window == tj + 1]
            saved = in_codes(G, at_night(G, tj).char[ks], guards).any(axis=1) | (G.death_window[x] <= tj + 1)
            ok &= np.isin(P.C[:, j], gone)[None, :] | saved[:, None]
    return ok


def _widow_ping_ok(G, table, ks, P):
    """A Widow's ping reached a good player, who said so (a complete puzzle) - unless it poisoned itself."""
    ok = np.ones((len(ks), len(P.C)), dtype=bool)
    if not table.complete:
        return ok
    H1 = at_night(G, 1)
    said = np.zeros(len(ks), dtype=bool)
    for st in table.statements:
        if REGISTRY[st.kind].pings:
            said |= ~H1.evil[ks, st.speaker]
    pings = np.array([REGISTRY[c].pings for c in G.names])
    for j, (x, tj, once, delayed, lasting) in enumerate(P.dims):
        if once and not lasting:
            pinging = pings[H1.char[ks, x]]
            ok &= ~pinging[:, None] | (said[:, None] == (P.C[:, j] != x)[None, :])
    return ok


def _night_killers_ok(G, seen, nights, ks, P, through):
    """A night death needs a working killer: the Demon, sober that night; and one the Demon can't
    kill (a sober good Soldier) needed poisoning - unless something no protection stops was in play
    (an Assassin)."""
    ok = np.ones((len(ks), len(P.C)), dtype=bool)
    kills_codes = np.array([REGISTRY[c].other_nights is not None and not REGISTRY[c].delayed_kill for c in G.names])
    unkillable = np.array([REGISTRY[c].demon_kill_chance == 0 for c in G.names])
    for t in range(2, nights + 1):
        if not seen.died_night(t):
            continue
        H = at_night(G, t - 1)
        d = G.hist.demon[ks, t - 1]
        seat = np.maximum(d, 0)
        kills = kills_codes[H.char[ks, seat]] & (d >= 0) & (H.kind[ks, seat] == "D")  # (no Demon yet; a babysitter:
        # Lil' Monsta can't be poisoned)
        sober = ~np.stack([P.poisoned(x, t) for x in d]) & (G.drunk[ks] != d)[:, None]
        ok &= ~kills[:, None] | sober
        for y in seen.died_night(t):
            safe = unkillable[H.char[ks, y]] & ~H.evil[ks, y] & (G.drunk[ks] != y)
            ok &= ~(safe & ~through[ks])[:, None] | P.poisoned(y, t)[None, :]
    return ok


def _saints_ok(G, seen, nights, ks, P):
    """An executed good Saint (sober) ends the game - it went on, so it was poisoned that day."""
    ok = np.ones((len(ks), len(P.C)), dtype=bool)
    costly = np.array([REGISTRY[c].execution_cost > 0 for c in G.names])
    for d in range(1, nights + 1):
        for y in seen.died_day(d):
            H = at_night(G, d)
            cost = costly[H.char[ks, y]] & ~H.evil[ks, y] & (G.drunk[ks] != y)
            ok &= ~cost[:, None] | P.poisoned(y, d, by_day=True)[None, :]
    return ok


def _results_ok(checks, ks, P):
    """Every result holds: its speaker evil, the Drunk, or poisoned then - or it's true (false, under
    a working Vortox, where only evil or the Drunk says anything). A red herring: one value for all
    the speaker's results."""
    ok = np.ones((len(ks), len(P.C)), dtype=bool)
    latent_ok = {}
    for ch in checks:
        sp, t = ch["sp"], ch["t"]
        broken = P.poisoned(sp, t, ch["by_day"], ch["early"][ks]) | ch["free"][ks][:, None]  # rows x combos
        if not ch["excused"]:  # (only evil makes it up)
            broken = np.broadcast_to(ch["liar"][ks][:, None], broken.shape)
        v = ch["vortox"][ks]
        working = (v[:, None] >= 0) & ~np.stack([P.poisoned(s, t) if s >= 0 else np.zeros(len(P.C), bool) for s in v])
        holds = np.where(working[:, :, None], ch["lie"][ks][:, None, :], ch["can"][ks][:, None, :])
        broken = np.where(working, ch["liar"][ks][:, None], broken)
        fine = broken[:, :, None] | holds                                                # rows x combos x L
        if ch["latent"]:
            latent_ok[sp] = latent_ok.get(sp, True) & fine
        else:
            ok &= fine[:, :, 0]
    for fine in latent_ok.values():
        ok &= fine.any(axis=2)
    return ok


def _acts_ok(G, runs, ks, P):
    """Abilities used in a row's history needed their holder sober (not a No Dashii's neighbour)."""
    ok = np.ones((len(ks), len(P.C)), dtype=bool)
    for i, k in enumerate(ks):
        for t, x in runs[k].acts:
            if G.drunk[k] == x or aura_poisoned(G, t, mask=True)[k, x]:
                ok[i] = False
            ok[i] &= ~P.poisoned(x, t)
    return ok


def _explained(G, table, runs, seen, nights):
    """K: is there a choice of the hidden picks (who was poisoned when; a red herring) under which
    every result holds - its speaker evil, the Drunk, or poisoned then, or the result true (false,
    under a working Vortox) - and the deaths, the Saints, the abilities used are all explained?
    Rows alike in their pickers and their Demon's seat night by night are checked together."""
    checks = _statement_checks(G, table, nights)
    out = np.zeros(G.K, dtype=bool)
    groups = {}
    for k in range(G.K):
        groups.setdefault((tuple(_pickers(G, k, nights, seen)), tuple(G.hist.demon[k])), []).append(k)
    speakers = {ch["sp"] for ch in checks}
    dead = {x for t in range(nights + 1) for x in seen.died_night(t) + seen.died_day(t)}
    guards = codes_with(G, "stops_night_death")
    through = np.zeros(G.K, dtype=bool)  # (something no protection stops: an Assassin)
    for c in G.names:
        if REGISTRY[c].kills_through:
            through |= G.has(c)
    for (pickers, demons), ks in groups.items():
        ks = np.array(ks)
        vortoxes = {int(v) for ch in checks for v in ch["vortox"][ks] if v >= 0}
        P = _Picks(G, seen, pickers, sorted(speakers | set(demons) | dead | {x for x, *_ in pickers} | vortoxes) + [-1])
        ok = (_delayed_kills_ok(G, table, seen, nights, ks, P, guards) & _widow_ping_ok(G, table, ks, P)
              & _night_killers_ok(G, seen, nights, ks, P, through) & _saints_ok(G, seen, nights, ks, P)
              & _results_ok(checks, ks, P) & _acts_ok(G, runs, ks, P))
        out[ks] = ok.any(axis=1)
    return out


def verdict(G, ok):
    """The answer, as far as logic gets: {"status": "certain" (one Demon / Minion pair left),
    "several" (more than one), or "unknown" (no world explains everything - better than a
    confident wrong answer), "pairs": the (Demon, Minions) as dealt, "now": who's the Demon now
    (after a starpass, say)}."""
    if G is None or not ok.any():
        return {"status": "unknown", "pairs": set(), "now": set()}
    rows = np.flatnonzero(ok)
    pairs = {(int(G.ws.demon[G.w[k]]), tuple(int(x) for x in G.ws.minions[G.w[k]] if x >= 0)) for k in rows}
    return {"status": "certain" if len(pairs) == 1 else "several", "pairs": pairs,
            "now": {int(G.demon[k]) for k in rows}}


def certain(G, ok, fn):
    """What fn(G) (K values) is in every surviving world - the set of answers left."""
    if G is None or not ok.any():
        return set()
    vals = fn(G)
    return {v if not isinstance(v, np.generic) else v.item() for v in vals[ok]}


def statement(kind, speaker, args, value, window):
    """A result for a Table (ids are only for caching: unique per call)."""
    statement.next = getattr(statement, "next", 10 ** 6) + 1
    return Statement(statement.next, kind, speaker, window, args, value, window=window)
