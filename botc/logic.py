"""Hard logic over hypothetical Grimoires: what must hold, as a player checks a world they've
built. Every night's deaths must add up (deaths_ok) and every result said in public must be
explainable (logic_ok). Shared by the exact solver (solver.py: a puzzle, where every choice is
reported) and the town's reasoning (grimoire._weigh: a world that fails is worth less by a
measured ratio, Meta.logic_penalty)."""
import numpy as np

from .characters.base import DEMON_SLOT, REGISTRY, Character
from .grimoire import at_night, aura_poisoned, codes_with, in_codes, known_broken
from .statements import handler


def _alive(G, t):
    """n: alive as night t began (whoever died in it included)."""
    return G.alive_at(t)


def _sober(G, k, x, t, aura=None):
    """In Grimoire k, does seat x's ability work on night t (not the Drunk, not poisoned for good
    by then - a charmed Demon, a Widow's own - nor by a neighbour: a No Dashii's; `aura`, row k's
    of those, if at hand)? (Nightly poisonings are logic_ok's picks.)"""
    if aura is None:
        aura = aura_poisoned(G, t, mask=True)[k]
    return G.drunk[k] != x and not (G.hist is not None and G.hist.poisoned[k, x] <= t) and not aura[x]


def _arbitrary(G, k, t):
    """Were night t's deaths in Grimoire k the Storyteller's (a Pit-Hag's new Demon)?"""
    return G.hist is not None and bool(G.hist.flag("arbitrary", t)[k])


# ================================================================ deaths
class DeathContext:
    """What a night's deaths are judged against: `said` (public results), `gossip` [(day,
    speaker, about)], `died` / `day_died` (night or day -> seats), `complete` (every choice was
    reported: a puzzle), `revived` [(seat, night)]: seen dead, then alive again after that night."""

    def __init__(self, said, gossip, died, day_died, complete, revived=()):
        self.said, self.gossip, self.died, self.day_died, self.complete = said, gossip, died, day_died, complete
        self.revived = list(revived)
        self.spent = set()  # (Grimoire, seat): a once-a-game kill some night already needed (an Assassin's)


def death_context(rec, said, nights):
    """A game's DeathContext, from its public record (a Gossip's statements come with the
    morning's Night Deaths fact; a player seen dead and brought back still died then)."""
    died, day_died = {}, {}
    for x in range(rec.n):
        w = rec.death_window[x]
        if np.isfinite(w):
            (died if x in rec.night_killed else day_died).setdefault(int(w - 0.5), set()).add(x)
    revivals = getattr(rec, "revivals", ())
    for x, w, by_night, _ in revivals:
        (died if by_night else day_died).setdefault(int(w - 0.5), set()).add(x)
    gossip = [(st.window - 1, sp, about) for st in rec._facts.values() if st.kind == "Night Deaths" and st.args
              for sp, about in st.args]
    facts = list(getattr(rec, "_facts", {}).values())  # (public events too: an Al-Hadikhia's three)
    return DeathContext([st for sts in said.values() for st in sts] + facts, gossip, died, day_died, False,
                        [(x, t) for x, _, _, t in revivals])


def deaths_ok(G, ctx, nights, short=False):
    """K: do each night's deaths add up in each Grimoire (_night_deaths)? More deaths than
    anything there explains rule a Grimoire out; fewer than due (a true Gossip statement's) could
    be a killer drunk or poisoned that night: with `short`, also returns {night: K deaths
    missing} for logic_ok to cover with that night's picks - without, they rule it out too.
    Someone seen dead and then back needs a working reviver (_revivals_ok); a night of the
    Storyteller's arbitrary deaths isn't judged."""
    ok = _revivals_ok(G, ctx)
    for c in G.names:  # (a character's own rule on who can't have died: a Storm Catcher's favoured one)
        rule = REGISTRY[c].grim_deaths_ok(G, ctx)
        if rule is not None:
            ok &= rule
    missing = {}
    # (only characters with their own night-death rules have anything to say: the rest are skipped)
    ctx.relevant = np.array([type(REGISTRY[c]).grim_night_deaths is not Character.grim_night_deaths for c in G.names])
    ctx.from_grave = np.array([REGISTRY[c].acts_from_grave for c in G.names])
    ctx.unseated = next((REGISTRY[c] for c in G.names if not REGISTRY[c].seated), None)  # (Lil' Monsta)
    for t in range(2, nights + 1):
        before = at_night(G, t - 1)
        alive = np.flatnonzero(_alive(G, t)).tolist()
        recent = ctx.day_died.get(t - 1, set()) | ctx.died.get(t - 1, set())
        just_dead = [x for x in range(G.n) if x in recent]
        for k in np.flatnonzero(ok):
            if _arbitrary(G, k, t):
                continue
            ok[k], gap = _night_deaths(G, ctx, k, t, before, alive, just_dead)
            if gap:
                missing.setdefault(t, np.zeros(G.K, dtype=int))[k] = gap
    if short:  # (the solver checks these against its own poison picks)
        for d, gap in _executions_due_to_end(G, ctx, nights).items():
            missing[d] = missing.get(d, 0) + gap
        return ok, missing
    for gap in missing.values():
        ok &= gap == 0
    return ok


def _night_deaths(G, ctx, k, t, before, alive, just_dead):
    """Grimoire k, night t: (can the night's deaths add up, how many due didn't happen). Every
    character there, alive (or just dead: a Moonchild's pick) and sober, accounts for them
    (Character.grim_night_deaths): who must die by its rules, who may have died of it unseen, how
    many others it may kill and must. The Demon acting is whoever holds it tonight - one who took
    over by day (a Scarlet Woman), one that only seems dead (a Zombuul); one dead in the night used
    its kill on itself (a starpass, a jump); one poisoned that night, or retyped by a Pit-Hag, kills
    nobody."""
    died, hist = ctx.died.get(t, set()), G.hist
    demon = int(hist.demon[k, t - 1]) if hist is not None else int(G.demon[k])
    heir = None
    later = int(hist.demon[k, min(t, hist.nights)]) if hist is not None else demon
    if later != demon and (demon not in alive or at_night(G, t).kind[k, demon] != "D"):
        # (it died before tonight - executed - and another took over by day: a Scarlet Woman; or it was
        # charmed out of the Demonhood before its turn tonight: the new one kills - unlike a starpass or a
        # jump, where it dies the Demon)
        demon = heir = later
    quiet = hist is not None and bool(hist.flag("quiet", t)[k] or hist.flag("demon_poisoned", t)[k])
    undead = demon >= 0 and demon not in alive and REGISTRY[G.names[before.char[k, demon]]].seems_to_die
    # (a babysitter "is the Demon": its own ability as any Minion's, Lil' Monsta's kill besides)
    babysat = demon >= 0 and ctx.unseated is not None and \
        (at_night(G, t) if demon == heir else before).kind[k, demon] != "D"
    forced, maybe, most, least, once = set(), set(), 0, 0, []
    aura = aura_poisoned(G, t, mask=True)[k]
    row = before.char[k]
    grave = [y for y in range(G.n) if y not in alive and ctx.from_grave[row[y]]] if ctx.from_grave.any() else []
    for x in alive + [y for y in just_dead if y != demon] + ([demon] if undead else []) + grave:
        code = (at_night(G, t).char[k, x] if x == heir else row[x])
        if x != demon and not ctx.relevant[code]:
            continue  # (no night-death rules of its own)
        if not _sober(G, k, x, t, aura):
            continue
        c = REGISTRY[G.names[code]]
        if x in just_dead and not c.acts_dead and not (x == demon and undead) and not c.acts_from_grave:
            continue
        f, m, more, need = c.grim_night_deaths(G, k, x, t, ctx)
        if x == demon and not babysat:
            if quiet:
                more = 0
            if x in died:  # (its kill was itself)
                f, more = f | {x}, max(more - 1, 0)
        if c.kills_once and more:  # (its one shot: kept aside until a night needs it)
            if (k, x) not in ctx.spent:
                once.append(x)
            more = 0
        forced, maybe = forced | f, maybe | m
        most, least = most + more, least + need
    if babysat and not quiet:
        f, m, more, need = ctx.unseated.grim_night_deaths(G, k, demon, t, ctx)
        forced, maybe = forced | f, maybe | m
        most, least = most + more, least + need
    over = len(died - forced - maybe) - most
    ctx.spent.update((k, y) for y in once[:max(over, 0)])
    gap = len(forced - died) + max(least - len(died - forced), 0)
    return over <= len(once), gap


def _executions_due_to_end(G, ctx, nights):
    """{day: K}: executions that, sober, would have ended the game (a good Saint's) - it went on,
    so each needed its holder poisoned that day (one of that night's picks)."""
    out = {}
    for d in range(1, nights + 1):
        H = at_night(G, d)
        for y in ctx.day_died.get(d, ()):
            cost = np.array([REGISTRY[c].execution_cost > 0 for c in G.names])[H.char[:, y]]
            due = cost & ~H.evil[:, y] & (G.drunk != y)
            if due.any():
                out[d] = out.get(d, 0) + due.astype(int)
    return out


def _revivals_ok(G, ctx):
    """K: everyone seen dead and then alive again had a working reviver that night - a Professor
    (for a Townsfolk), a Shabaloth Demon."""
    ok = np.ones(G.K, dtype=bool)
    revivers = codes_with(G, "revives")
    rec = getattr(G, "rec", None)
    if rec is not None and any(REGISTRY[c].revives for c in getattr(rec, "abilities_taken", {})):
        revivers += codes_with(G, "gains_abilities")  # (a Philosopher that took a Professor's)
    for p, t in ctx.revived:
        before, alive = at_night(G, t - 1), _alive(G, t)
        for k in np.flatnonzero(ok):
            if _arbitrary(G, k, t):
                continue
            ok[k] = any(REGISTRY[G.names[before.char[k, x]]].kind == "D" or before.kind[k, p] == "T"
                        for x in range(G.n) if before.char[k, x] in revivers and alive[x] and _sober(G, k, x, t))
    return ok


# ================================================================ results
def logic_ok(G, said):
    """K: can every result said in public be explained in each Grimoire - hard logic, night by
    night? A result that can't hold as a working ability's (_failures) must be covered by that
    night's unseen poisonings and drunkenness (_unseen_picks), as must each death due that didn't
    happen (deaths_ok); a Widow's one pick covers one speaker all game. A working Vortox makes the
    night's Townsfolk results false instead - unless it was poisoned that night (one of the
    picks). Cheap and a little lenient (picks aren't matched to who they'd have to be): a world
    it rules out has no explanation, one it keeps may still have none."""
    K, rec = G.K, getattr(G, "rec", None)
    fails, early = _failures(G, said)
    accounted, missing = np.ones(K, dtype=bool), {}
    if rec is not None and G.death_window is not None:
        n = int(max(rec.day, getattr(rec, "night", 0)))
        accounted, missing = deaths_ok(G, death_context(rec, said, n), n, short=True)
    nights = sorted({t for _, t in fails} | set(missing))
    if not nights:
        return accounted
    falsifiers = codes_with(G, "falsifies_info")
    picks = {t: _unseen_picks(G, t, fails) for t in nights}  # (all of them, and those from a poisoner killed that night)
    vortox = {t: (np.isin(at_night(G, t).char, falsifiers) & _alive(G, t)[None, :]).any(axis=1) for t in nights}

    def need(n_true, n_v, p, t):  # K: picks needed - under a working Vortox, fewer if one poisons it
        return np.where(vortox[t], np.minimum(n_v, np.where(p > 0, n_true + 1, np.inf)), n_true)

    def short_of(exempt=None, start=None):  # K: the worst night's shortfall of picks, `exempt`'s
        worst = np.zeros(K)                    # results from night `start` (K) on aside
        for t in nights:
            n_true = missing.get(t, np.zeros(K)).astype(float)  # (deaths due: resolved late in the night)
            n_v, l_true, l_v = n_true.copy(), n_true.copy(), n_true.copy()
            for (sp, s), (f_true, f_v) in fails.items():
                if s == t:
                    count = ~(t >= start) if sp == exempt else True
                    late = count & ~early[(sp, s)]
                    n_true, n_v = n_true + f_true * count, n_v + f_v * count
                    l_true, l_v = l_true + f_true * late, l_v + f_v * late
            p, dying = picks[t]
            # (a poisoner the Demon killed tonight poisons only who wakes before the Demon)
            worst = np.maximum(worst, np.maximum(need(n_true, n_v, p, t) - p, need(l_true, l_v, p - dying, t) - (p - dying)))
        return worst
    ok = short_of() <= 0
    for start in _one_drunk(G):
        for sp in sorted({sp for sp, _ in fails}):
            ok |= short_of(sp, start) <= 0
    return ok & accounted


def _one_drunk(G):
    """[K]: the night from which one unknown player is drunk or poisoned for good, in each
    Grimoire (inf: never) - a Widow's pick (alive the first night), a Sweetheart's death, a
    Puzzlemaster's drunk (from the start), a Philosopher's copy (its holder's drunk: from the first night it could choose). Each covers
    one speaker's results from then on."""
    out = []
    first = at_night(G, 1)
    for c in G.names:
        r = REGISTRY[c]
        if r.drunks_one:  # (a Puzzlemaster's: from the start)
            out.append(np.where(G.has(c), 1, np.inf))
        if r.poisons_once or r.gains_abilities:
            on = in_codes(G, first.char, [G.code[c]])[:, _alive(G, 1)].any(axis=1)
            out.append(np.where(on, 1, np.inf))
        if r.drunk_on_death and G.death_window is not None:
            dead = np.where(G.is_(c), G.death_window[None, :], np.inf).min(axis=1)  # (its death window)
            out.append(np.where(np.isfinite(dead), np.floor(dead), np.inf))
    return out


def _failures(G, said):
    """{(speaker, night): (K, K)}: does what they said that night fail as a working ability's /
    under a working Vortox (where a Townsfolk's must be false, so not certainly true) - with no
    excuse the public can place: evil then, the Drunk or a Marionette, known_broken (a No Dashii
    beside them, an announced Sailor's pick, a dead Sweetheart...). A hidden fact behind a
    speaker's results (a red herring: grim_latents) is chosen to fit - they fail only if they
    fail for every choice. And {(speaker, night): K}: did they wake before the Demon then (in
    the night order, as what they believe they are)?"""
    K = G.K
    falsifiers = codes_with(G, "falsifies_info")
    fooled = codes_with(G, "believes_good")
    deluded = codes_with(G, lambda c: c.kind in "MD")  # (believed, not held: a good player playing evil - a Lunatic)
    out, early = {}, {}
    for sp, sts in said.items():
        lat = next((x for x in (handler(st.kind).grim_latents(G, sp) for st in sts) if x is not None), None)
        prior, values = lat if lat is not None else (np.zeros((K, 1)), [None])
        allowed = np.isfinite(prior)
        mats = {}
        for st in sts:
            h, t = handler(st.kind), st.window
            H = at_night(G, h.judged_at(st))  # what it's about (a Flowergirl's: the day's vote)
            Ht = at_night(G, t)  # its speaker as they learned it: evil, drunk, a Vortox
            S = h.grim_sober_matrix(H, st, values)
            liar = Ht.evil[:, sp] | (G.drunk == sp) | in_codes(G, G.char[:, sp], fooled) \
                | (in_codes(G, Ht.thinks[:, sp], deluded) & (Ht.thinks[:, sp] != Ht.char[:, sp]))
            free = liar | (known_broken(G, sp, t, widow=False, sweetheart=False) > 0)
            bad_true = (~(S > 0) | ~allowed) & ~free[:, None]
            bad_v = bad_true
            if falsifiers and h.info and not h.vortox_proof:
                flips = (in_codes(G, Ht.char, falsifiers) & _alive(G, t)[None, :]).any(axis=1) & (Ht.kind[:, sp] == "T")
                own = h.grim_lie(H, st) if lat is None else None  # (what a false one can be: a Savant's both false)
                cant_lie = ~(S < 1) if own is None else ~np.broadcast_to((own > 0)[:, None], S.shape)
                bad_v = np.where(flips[:, None], (cant_lie | ~allowed) & ~liar[:, None], bad_true)
            a, b = mats.get(t, (False, False))
            mats[t] = (a | bad_true, b | bad_v)
            slot = np.array([REGISTRY[c].slot(t) or np.inf
                             for c in G.names])[Ht.thinks[:, sp]]
            early[(sp, t)] = (slot < DEMON_SLOT) & (not h.by_day) & early.get((sp, t), True)
        for t, pair in mats.items():
            out[(sp, t)] = tuple(m.all(axis=1) if lat is not None else m[:, 0] for m in pair)
    return out, early


def _unseen_picks(G, t, fails):
    """K: how many failing results night t's unseen picks can cover: one per living nightly
    poisoner (a Poisoner); a Pukka's - if someone died the next night, only if that was a speaker
    whose result fails, or something there could have kept its pick alive; one per Sailor or
    Innkeeper whose pick that night nobody announced (one said is known_broken's). And K: how
    many of those are a poisoner's killed that night (its poison gone before the Demon's turn)."""
    H, alive, rec = at_night(G, t), _alive(G, t), getattr(G, "rec", None)

    def count(codes, seats):
        return in_codes(G, H.char, codes)[:, seats].sum(axis=1) if codes else np.zeros(G.K, dtype=int)
    poisoners = codes_with(G, lambda c: c.poisons_nightly and not c.delayed_kill)
    picks = count(poisoners, alive) + count(codes_with(G, "acts_from_grave"), ~alive)  # (a dead Plague Doctor's)
    killed = np.array([rec is not None and x in rec.night_killed and G.death_window[x] == t + 0.5 for x in range(G.n)])
    dying = count(poisoners, alive & killed)
    drunkers = [c for c in G.names if REGISTRY[c].drunks_nightly]
    hints = rec.drunk_hints if rec is not None else ()
    said = {h["holder"] for h in hints if h["night"] == t and h["char"] in drunkers and h["holder"] is not None}
    picks = picks + count([G.code[c] for c in drunkers], alive & ~np.isin(np.arange(G.n), sorted(said)))
    pukkas = count(codes_with(G, lambda c: c.poisons_nightly and c.delayed_kill), alive)
    victims = [x for x in rec.night_killed if G.death_window[x] == t + 1.5] if rec is not None else []
    if victims:  # (or its pick lived: something there stops night deaths - an Innkeeper, a Tea Lady)
        hit = in_codes(G, H.char, codes_with(G, "stops_night_death")).any(axis=1)
        for x in victims:
            if (x, t) in fails:
                hit |= fails[(x, t)][0]
        pukkas = np.where(hit, pukkas, 0)
    return picks + pukkas, dying
