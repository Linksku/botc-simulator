"""Public events that aren't anyone's ability result, given meaning like one: what a Demon
charmed into the Snake Charmer says, and an executed player surviving. Registered as
characters (statements are read by their "character"), but nobody plays them."""
import numpy as np

from ..grimoire import at_night, broken_at, in_codes
from .base import REGISTRY, Character, P


class Event(Character):
    """Not a character: something that happened in public (or a player's word about it), read
    like a result."""
    kind = "T"
    claimable = bluffable = False


class FormerDemon(Event):
    """Not a character anyone plays: what a Demon charmed into the Snake Charmer says - the
    Snake Charmer who swapped with it (now the Demon), if they claimed it, and its old Minions."""
    name = "Former Demon"
    base = 0.05

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        named, minions = st.args
        return float(all(x in evil and x != demon for x in minions) and (named is None or named == demon))

    def sober_vector(self, ws, st, claims, latent=None):
        named, minions = st.args
        ok = np.ones(ws.size, dtype=bool)
        for x in minions:
            ok &= ws.is_evil[x] & ~ws.is_demon[x]
        if named is not None:
            ok &= ws.is_demon[named]
        return ok.astype(float)

    def is_true(self, g, st):
        named, minions = st.args
        return all(x in g.minions for x in minions) and (named is None or named in g.demons)

    def describe(self, st):
        named, minions = st.args
        return (f"I was the Demon; the Minions are {', '.join(P(x) for x in minions) or 'none'}"
                + (f", and {P(named)} is the Demon now" if named is not None else ""))


class SurvivedExecution(Event):
    """Not a character: a public event - an executed player didn't die. What explains it is up
    to the characters' rules (grim_protects): their own (a Fool, a Sailor), a neighbour's (a Tea
    Lady), the Storyteller's mercy for a good player (a Pacifist), or evil covering a teammate (a
    Devil's Advocate)."""
    name = "Survived Execution"
    fact = True
    fact_q = 0.05

    def grim_sober(self, G, st, latent=None):
        x = st.args[0]
        rec = getattr(G, "rec", None)
        again = rec is not None and any(f.kind == self.name and f.args[0] == x and f.window == st.window - 1
                                        for f in rec._facts.values())  # (they survived yesterday too)
        miss = np.ones(G.K)
        for c in G.names:
            if again and REGISTRY[c].new_pick_nightly:
                continue  # (a Devil's Advocate can't choose them two nights running)
            p = REGISTRY[c].grim_protects(G, x, "execution", st.window + 0.5)  # (that day: after the night's deaths)
            if p is not None:
                miss = miss * (1 - p)
        return np.maximum(1 - miss, 0.01)

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return f"{P(st.args[0])} was executed and survived"


class MadeADemon(Event):
    """Not a character: a good player saying they've been made a Demon - by a Pit-Hag (it wasn't
    in play, so the evil Demon is some other one)."""
    name = "Made a Demon"
    base = 0.2

    def grim_sober(self, G, st, latent=None):
        made = st.args[0]
        if made not in G.code:
            return np.ones(G.K)
        return (G.demon_type() != G.code[made]).astype(float)

    def is_true(self, g, st):
        return all(g.char[d] != st.args[0] for d in g.demons if d in g.evil)

    def describe(self, st):
        return f"I was made the {st.args[0]} and I'm still good: the Demon is something else"


def stopped(G, night):
    """K: the chance the Demon's attack that night fell on someone who couldn't die - by the
    characters' own protection (grim_protects: an Innkeeper's announced picks, a Tea Lady's good
    neighbours, a sober Sailor) or their own nature (a Soldier). Its target is a living good
    player, the more killable (by claims and trust, as the public saw them that night) the
    likelier, as the Demon's measured choices go (meta.kill_rank): an Innkeeper's guests it
    picked for being unlikely kills are seldom the explanation."""
    if G.death_window is None:
        return np.zeros(G.K)
    H = at_night(G, night)
    alive = G.death_window > night
    rec = getattr(G, "rec", None)
    order = rec.kill_order.get(int(night)) if rec is not None and getattr(rec, "kill_order", None) else None
    share = G.rates.kill_rank if order and G.rates is not None else None
    pref = np.ones(G.n)
    if share is not None:
        pref = np.full(G.n, min(share))
        for r, x in enumerate(order):
            pref[x] = share[r] if r < len(share) else min(share)
    good = (~H.evil & alive[None, :]) * pref[None, :]
    guards = [c for c in G.names if type(REGISTRY[c]).grim_protects is not Character.grim_protects]
    dies = np.array([REGISTRY[c].demon_kill_chance for c in G.names])[H.char]  # K x n: if attacked
    total = np.zeros(G.K)
    for y in range(G.n):
        if not alive[y]:
            continue
        miss = dies[:, y].copy()
        for c in guards:
            p = REGISTRY[c].grim_protects(H, y, "demon", night)
            if p is not None:
                miss = miss * (1 - np.asarray(p, dtype=float))
        total += good[:, y] * (1 - miss)
    return total / np.maximum(good.sum(axis=1), 1e-9)


class NightDeaths(Event):
    """Not a character: how many died last night (and whether anyone died the day before) - what
    each Demon's own rhythm makes likely (death_odds: a Shabaloth's two, a Po's nothing-then-
    three, a Zombuul's quiet night after a death), so the deaths point at the Demon's type; plus
    deaths other abilities add (grim_extra_deaths: a true Gossip statement - its args, the day
    before's (speaker, about) pairs), unless the Demon sank its own kill to hide them (as often
    as measured), so the count also says whether the Gossip was right."""
    name = "Night Deaths"
    fact = True
    fact_q = 0.0

    def grim_sober(self, G, st, latent=None):
        k, day_death = st.value
        H = at_night(G, st.window)  # (that night's Demon: a later one - a summoned one - didn't kill then)
        demon_type = H.demon_type()  # (-1: no Demon yet - the padding entry, no kills)
        rec = getattr(G, "rec", None)
        quiet_before = rec is not None and any(f.kind == self.name and f.window == st.window - 1 and f.value[0] == 0
                                               for f in getattr(rec, "_facts", {}).values())

        def own(j):  # K: P(the Demon's own deaths number j)
            if j < 0:
                return np.zeros(G.K)
            odds = np.array([REGISTRY[c].death_odds(j, day_death, quiet_before) if REGISTRY[c].kind == "D" else 0.0
                             for c in G.names] + [1.0 if j == 0 else 0.0])
            out = odds[demon_type]
            if G.death_window is not None:  # a Demon dead before tonight kills nobody (a Mastermind's day) -
                # unless it only seems dead (a Zombuul's first death)
                dead = np.append(G.death_window, np.inf)[H.demon] <= st.window - 0.5
                seems = np.array([REGISTRY[c].seems_to_die for c in G.names] + [False])[demon_type]
                out = np.where(dead & ~seems, 1.0 if j == 0 else 0.0, out)
            if G.hist is not None:  # a night the Demon didn't kill (a Pit-Hag changed it; it was poisoned), or the Storyteller chose
                quiet = G.hist.flag("quiet", st.window) | G.hist.flag("demon_poisoned", st.window)
                out = np.where(quiet, {0: 0.85, 1: 0.1}.get(j, 0.05), out)
                out = np.where(G.hist.flag("arbitrary", st.window), 0.3, out)
            # a drunk or poisoned Demon kills nobody (a Courtier's pick, a Sailor's, a Minstrel's night)
            return (1 - off) * out + off * {0: 0.9}.get(j, 0.05)
        off = np.zeros(G.K)
        if getattr(G, "rec", None) is not None and G.death_window is not None:
            off = broken_at(G, H.demon, st.window, G.rates)
        stop = stopped(G, st.window)

        def demons(j):  # ...and its attack may have fallen on someone kept alive: one death fewer
            return (1 - stop) * own(j) + stop * own(j + 1)
        dist = [np.ones(G.K)]  # P(e extra deaths), e = 0, 1, ...
        for c in G.names:
            x = REGISTRY[c].grim_extra_deaths(G, st.window, st.args or ())
            if x is not None:
                dist = [d * (1 - x) + (dist[e - 1] * x if e else 0) for e, d in enumerate(dist + [np.zeros(G.K)])]
        s = G.rates.sink if G.rates is not None else 0.5
        total = dist[0] * demons(k)
        for e in range(1, len(dist)):  # (the Demon may sink one kill to hide them)
            total = total + dist[e] * (s * demons(k - e + 1) + (1 - s) * demons(k - e))
        return np.maximum(total, 0.01)

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return f"{st.value[0]} died last night"


class Cursed(Event):
    """Not a character: a nominator died on the spot - a curse (the Witch's): it's in play, and
    the dead nominator was most likely good (it curses whoever would come after evil)."""
    name = "Cursed"
    fact = True
    fact_q = 0.05

    def grim_sober(self, G, st, latent=None):
        x, by = st.args
        return G.has(by) * np.where(G.evil[:, x], 0.1, 1.0)

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return f"{P(st.args[0])} nominated and died ({st.args[1]})"


class QuietDay(Event):
    """Not a character: a day with no execution, and the game went on - so no working Demon that
    wins on such a day (the Vortox) is alive."""
    name = "No Execution"
    fact = True
    fact_q = 0.0

    def grim_sober(self, G, st, latent=None):
        losers = [i for i, c in enumerate(G.names) if REGISTRY[c].loses_without_execution]
        alive = G.alive_at(st.window + 0.5)
        live = (in_codes(G, G.char, losers) & alive[None, :]).any(axis=1)
        return np.where(live, 0.02, 1.0)

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return "no execution, and the game went on"


class Changed(Event):
    """Not a character: a player saying something changed their character in the night (a
    Pit-Hag): it's in play - as good as their word."""
    name = "Changed"
    base = 0.4

    def judged_at(self, st):
        return st.window - 1  # (in play as the night began: it may have changed itself that night - a Huntsman made the Farmer)

    def grim_sober(self, G, st, latent=None):
        return G.has(st.args[0]).astype(float)

    def is_true(self, g, st):
        return st.args[0] in g.setup_char or st.args[0] in g.char

    def describe(self, st):
        return f"my character was changed: there's a {st.args[0]}"


class Mad(Event):
    """Not a character: a player saying they were made mad (a Cerenovus): it's in play - as good
    as their word."""
    name = "Mad"
    base = 0.4

    def grim_sober(self, G, st, latent=None):
        return G.has(st.args[0]).astype(float)

    def is_true(self, g, st):
        return st.args[0] in g.setup_char

    def describe(self, st):
        return f"I was mad yesterday: there's a {st.args[0]}"


class Grandchild(Event):
    """Not a character: a claimant whose life is tied to another's (a Grandmother's grandchild)
    saw them die in the night, and died too or didn't. A real, working one dies with them (if the
    Demon killed them - most night deaths)."""
    name = "Grandchild"
    fact = True
    fact_q = 0.05

    def grim_sober(self, G, st, latent=None):
        gm, _child, char = st.args
        real = G.is_(char)[:, gm] & (G.drunk != gm)
        died = np.where(real, 0.85, 0.08)
        return died if st.value else 1 - died

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return f"{P(st.args[0])}'s grandchild {P(st.args[1])} died; she {'did too' if st.value else 'lived'}"


class NightVictims(Event):
    """Not a character: of last night's victims, which nominated the day before (with that day's
    nominators, out of the living) - where a Demon's kills fall on nominators (Cleopatra's), or a
    Storyteller copies one (a Hannibal's, on its script), nearly all will have; else as many as by
    chance. A result: (), value: (nominators, living, ((victim, nominated?), ...)) - counts, not seats,
    kept out of the arguments (read as seats)."""
    name = "Night Victims"
    fact = True
    fact_q = 0.02

    def grim_sober(self, G, st, latent=None):
        n_noms, n_alive, victims = st.value
        H = at_night(G, st.window)
        dt = H.demon_type()
        killer = np.array([REGISTRY[c].kills_nominators for c in G.names] + [False])[dt]
        copier = np.array([REGISTRY[c].mimics_nominator_kills for c in G.names] + [False])[dt] \
            & any(REGISTRY[c].kills_nominators for c in G.names)
        base = min(max(n_noms / max(n_alive, 1), 0.02), 0.98)
        out = np.ones(G.K)
        for _victim, nominated in victims:
            out = out * np.where(killer, 0.9 if nominated else 0.1,
                                 np.where(copier, 0.8 if nominated else 0.2, base if nominated else 1 - base))
        return out

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return "last night's victims: " + ", ".join(f"{P(v)}{' (nominated)' if n else ''}" for v, n in st.value[2])


class ToldEvil(Event):
    """Not a character: a player says another privately told them they're a character that is evil
    unknowingly (a Hannibal, a Marionette) - which only evil would know, true or not. A result:
    (teller, character), value True."""
    name = "Told Evil"

    def grim_sober(self, G, st, latent=None):
        return np.where(G.evil[:, st.args[0]], 1.0, 0.02)

    def is_true(self, g, st):
        return st.args[0] in g.evil

    def describe(self, st):
        return f"{P(st.args[0])} told me I'm the {st.args[1]}"


class Duel(Event):
    """Not a character: a Gladiator claimant's public challenge, and the next morning who of the two
    died (-1: nobody). A real, working one kills one of them; a fake's duel kills nobody - unless
    something else happens to kill one. A result: (gladiator, challenged), value: who died."""
    name = "Duel"
    fact = True
    fact_q = 0.02

    def grim_sober(self, G, st, latent=None):
        x, y = st.args
        real = (G.char[:, x] == G.code["Gladiator"]) & ~G.evil[:, x] & (G.drunk != x) if "Gladiator" in G.code \
            else np.zeros(G.K, dtype=bool)
        died = st.value in (x, y)
        return np.where(real, 0.9 if died else 0.1, 0.15 if died else 0.85)

    def is_true(self, g, st):
        return True

    def describe(self, st):
        return f"{P(st.args[0])}'s duel with {P(st.args[1])}: " + (f"{P(st.value)} died" if st.value >= 0 else "nobody died")
