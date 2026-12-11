"""Information Townsfolk: what each one's ability looks at, what it can be told, what evil
invents when bluffing it, and what each result means (per alignment world, if it's about
alignment alone; per hypothetical Grimoire, always).

Information abilities share one flow (abilities.py): the true result and the results the
Spy/Recluse's registration allows are offered to the Storyteller - or, if the player is drunk or
poisoned, anything plausible (and, under a Vortox, something false) - and the result is held
privately, then shared the next day.
"""
import math

import numpy as np

from ..grimoire import at_night
from .base import REGISTRY, Character, P
class Info(Character):
    kind = "T"
    info = True


# ======================================================== first-night pair info
class PairInfo(Info):
    """Learns one of two players is a particular character of a type (`shown_kind`): the truth,
    or anyone who might register as that type; one of the pair is a decoy."""
    shown_kind = None

    def night(self, g, p):
        rng = g.rng
        real = [x for x in range(g.n) if g.kind_of(x) == self.shown_kind]  # may include p themself
        shown = [x for x in range(g.n) if self.shown_kind in g.might_register(x)]
        pool = g.script_chars(self.shown_kind)
        sober = g.pair_options(p, shown, lambda x: g.char[x] if x in real else rng.choice(pool))
        def true(o):  # a pair member really is the character shown
            return o[0] is None and not real or o[0] is not None and any(
                z in real and g.char[z] == o[0][2] for z in o[0][:2])
        natural = next((o for o in sober if true(o)), None)
        sober, natural = self.no_one(sober, natural, real)
        o = g.info_outcome(p, self.name, natural, sober, sober + self.lies(g, p))
        if o is None:  # (nothing it could be shown - the Storyteller has no legal pair)
            return
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def no_one(self, sober, natural, real):
        return sober, natural

    def is_true(self, g, st):
        if st.args is None:  # "no one of that type in play"
            return not any(g.kind_of(x) == self.shown_kind for x in range(g.n))
        return any(g.char[z] == st.args[2] for z in st.args[:2])

    def lies(self, g, p):
        """Extra results the Storyteller may give a drunk or poisoned player."""
        return []

    def describe(self, st):
        a = st.args
        return f"no {self.shown_kind_name} in play" if a is None else f"one of {P(a[0])}, {P(a[1])} is the {a[2]}"


class GoodPairInfo(PairInfo):
    """Shown a good character: one of the pair is it (or a Spy registering as it)."""

    def grim_sober(self, G, st, latent=None):
        if st.args is None:  # "no Outsiders in play"
            return (~(G.kind == "O").any(axis=1)).astype(float)
        x, y, char = st.args
        hit = G.is_(char)[:, [x, y]].any(axis=1)
        spy = G.may_register(self.shown_kind)[:, [x, y]].any(axis=1)  # might register as any of the type shown
        shown = sum(1 for c in G.names if REGISTRY[c].kind == self.shown_kind)
        return np.where(hit, 1.0, np.where(spy, 1.0 / max(shown, 1), 0.0))


class Washerwoman(GoodPairInfo):
    name = "Washerwoman"
    timing, confirms_good, confirmable = "first_night", True, True
    first_night = 30
    shown_kind, shown_kind_name = "T", "Townsfolk"

    def lies(self, g, p):
        # e.g. vouch for the Demon as the character it's bluffing
        rng = g.rng
        others = [x for x in range(g.n) if x not in (p, g.demon)]
        bluff = g.bluff_of.get(g.demon)
        if bluff is None or g.registry[bluff].kind != "T":
            bluff = rng.choice(g.script_chars("T"))
        return [((g.demon, x, bluff), True) for x in rng.sample(others, 2)]

    def fake(self, g, e):
        if g.night_no != 1:
            return
        rng = g.rng
        _, fe = g.evil_story_of(e)
        others = [x for x in range(g.n) if x != e]
        mates = [x for x in g.evil if x != e and g.knows_team and g.bluff_of.get(x) in g.script_chars("T")]
        if g.demon in mates and g.defends(e):
            mates = [g.demon]  # confirm the Demon's claim
        s = rng.choice(mates) if mates else rng.choice([x for x in others if x not in fe])
        char = g.bluff_of[s] if s in mates else rng.choice(g.script_chars("T"))
        g.hold(e, g.statement(self.name, e, (s, rng.choice([x for x in others if x != s]), char), True))


class Librarian(GoodPairInfo):
    name = "Librarian"
    timing, confirms_good, confirmable = "first_night", True, True
    first_night = 31
    shown_kind, shown_kind_name = "O", "Outsiders"

    def no_one(self, sober, natural, real):
        if not real:
            return sober + [(None, True)], (None, True)
        return sober, natural

    def lies(self, g, p):
        return [(None, True)]

    def fake(self, g, e):
        """A pair one of whom "is" an Outsider nobody claims (the Drunk) - the team's own Outsider
        bluff if it has one; "no Outsiders" (which any Outsider claim disproves) only failing both."""
        if g.night_no != 1:
            return
        rng, team = g.rng, g.teammates(e)
        mates = [x for x in team if x != e and g.knows_team and g.bluff_of.get(x) in g.script_chars("O")]
        hidden = self.unclaimable(g, "O")
        others = [x for x in range(g.n) if x not in team]
        if mates or (hidden and len(others) >= 2):
            a = rng.choice(mates) if mates else rng.choice(others)
            char = g.bluff_of[a] if a in mates else rng.choice(hidden)
            b = rng.choice([x for x in range(g.n) if x not in (a, e)])
            g.hold(e, g.statement(self.name, e, (a, b, char), True))
        else:
            g.hold(e, g.statement(self.name, e, None, True))


class Investigator(PairInfo):
    name = "Investigator"
    timing, accuses = "first_night", True
    first_night = 32
    shown_kind, shown_kind_name = "M", "Minions"

    def lies(self, g, p):
        # frame two good players
        rng = g.rng
        goods = [x for x in range(g.n) if x not in g.evil and x != p]
        if len(goods) < 2:
            return []
        return [((a, b, rng.choice(g.script_chars("M"))), True)
                for a, b in [tuple(rng.sample(goods, 2)) for _ in range(3)]]

    def fake(self, g, e):
        if g.night_no != 1:
            return
        rng = g.rng
        fd, fe = g.evil_story_of(e)
        others = [x for x in range(g.n) if x != e]
        fm = [x for x in fe if x != fd] or [fd]
        a, b = rng.choice(fm), rng.choice([x for x in others if x not in fm])
        g.hold(e, g.statement(self.name, e, (a, b, rng.choice(g.script_chars("M"))), True))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        x, y = st.args[0], st.args[1]
        return float((x in evil and x != demon) or (y in evil and y != demon))

    def sober_vector(self, ws, st, claims, latent=None):
        a, E, D = st.args, ws.is_evil, ws.is_demon
        return ((E[a[0]] & ~D[a[0]]) | (E[a[1]] & ~D[a[1]])).astype(float)

    def grim_sober(self, G, st, latent=None):
        x, y, char = st.args
        hit = G.is_(char)[:, [x, y]].any(axis=1)
        recluse = G.may_register("M")[:, [x, y]].any(axis=1)  # might register as any Minion
        minions = sum(1 for c in G.names if REGISTRY[c].kind == "M")
        return np.where(hit, 1.0, np.where(recluse, 1.0 / minions, 0.0))


# ============================================================== counting info
def _evil_pairs(evil, n):
    return sum(1 for i in range(n) if i in evil and (i + 1) % n in evil)


class Chef(Info):
    """How many pairs of evil players sit next to each other."""
    name = "Chef"
    timing = "first_night"  # a count: it names nobody
    first_night = 33
    base = 1 / 3

    def night(self, g, p):
        n = g.n
        natural = (None, _evil_pairs(g.evil, n))
        regs = [x for x in range(n) if g.might_register(x) != {g.kind_of(x)}]
        counts = {_evil_pairs(e, n) for e, _ in g.registrations(regs)}
        # (one that might register either way can for one pair and not the other - the almanac's
        # Recluse between the Imp and the Poisoner: a 1 - so anything in between)
        sober = [(None, v) for v in range(min(counts), max(counts) + 1)]
        free = [(None, v) for v in range(0, g.cfg.minions + 1)]
        o = g.info_outcome(p, self.name, natural, sober, free)
        g.deliver(p, g.statement(self.name, p, None, o[1]))

    def fake(self, g, e):
        """Never the real number (evil knows where its team sits - the real number tells good
        something true): the story's, if it differs, else another a real Chef often gets."""
        if g.night_no == 1:
            _, fe = g.evil_story_of(e)
            g.hold(e, g.statement(self.name, e, None, self.fake_value(
                g, _evil_pairs(fe, g.n), _evil_pairs(g.teammates(e), g.n) if g.knows_team else None, (0, 1, 2))))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(_evil_pairs(evil, n) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        return (ws.evil_pairs == st.value).astype(float)

    def grim_sober(self, G, st, latent=None):
        # the Spy may register good, the Recluse evil: any count in between can be given
        lo = G.evil & ~G.seems_good()
        hi = G.evil | G.seems_evil()
        nxt = np.roll(np.arange(G.n), -1)
        lo_n, hi_n = (lo & lo[:, nxt]).sum(axis=1), (hi & hi[:, nxt]).sum(axis=1)
        return np.where((st.value >= lo_n) & (st.value <= hi_n), 1.0 / (hi_n - lo_n + 1), 0.0)

    def describe(self, st):
        return f"{st.value} evil pair(s)"


class Empath(Info):
    """How many of their two living neighbours are evil, each night."""
    name = "Empath"
    timing, accuses, confirms_good = "nightly", True, True
    first_night, other_nights = 34, 41
    base = 1 / 3

    def night(self, g, p):
        nb = tuple(g.alive_neighbours(p))
        natural = (nb, sum(x in g.evil for x in nb))
        sober = sorted({(nb, sum(x in e for x in nb)) for e, _ in g.registrations(nb)})
        o = g.info_outcome(p, self.name, natural, sober, [(nb, v) for v in (0, 1, 2)])
        g.deliver(p, g.statement(self.name, p, nb, o[1]))

    def drunk_value(self, g, p):
        # a sober Empath next to the Demon would point straight at it
        nb = g.alive_neighbours(p)
        return self.poison_value(g) + 2 * (g.demon in nb)  # sober, they'd point at the Demon

    def fake(self, g, e):
        # the story's scapegoats are the only "evil" - so next to the Demon, a reassuring 0
        _, fe = g.evil_story_of(e)
        nb = tuple(g.alive_neighbours(e))
        frames = g.state.setdefault("empath_frame", {})
        if e not in frames or frames[e] not in nb:  # (decided afresh when the framed neighbour's gone)
            goats = [x for x in nb if x not in g.teammates(e)]
            frames[e] = g.rng.choice(goats) if goats and not any(x in fe for x in nb) and g.rng.random() < 0.5 else None
        story = sum(x in fe or x == frames[e] for x in nb)
        true = sum(x in g.teammates(e) for x in nb) if g.knows_team else None  # (evil knows where its team sits)
        g.hold(e, g.statement(self.name, e, nb, self.fake_value(g, story, true, (0, 1, 2))))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(sum(x in evil for x in st.args) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        a, E = st.args, ws.is_evil
        return (E[a[0]].astype(int) + E[a[1]] == st.value).astype(float)

    def grim_sober(self, G, st, latent=None):
        nb = list(st.args)
        lo = (G.evil & ~G.seems_good())[:, nb].sum(axis=1)
        hi = (G.evil | G.seems_evil())[:, nb].sum(axis=1)
        return np.where((st.value >= lo) & (st.value <= hi), 1.0 / (hi - lo + 1), 0.0)

    def describe(self, st):
        return f"{st.value} evil among {P(st.args[0])}, {P(st.args[1])}"


class FortuneTeller(Info):
    """Picks two players each night: is either the Demon? One good player (the red herring)
    also registers as the Demon."""
    binary = True
    name = "Fortune Teller"
    timing, accuses, confirms_good = "nightly", True, True
    first_night, other_nights = 35, 42

    def red_herring(self, g):
        if "red_herring" not in g.state:
            g.state["red_herring"] = g.rng.choice([x for x in range(g.n) if x not in g.evil])
        return g.state["red_herring"]

    def night(self, g, p):
        pair = tuple(self.pick(g, p))
        herring = self.red_herring(g)
        natural = (pair, any(g.kind_of(x) == "D" for x in pair) or herring in pair)  # a dead Imp too
        sober = sorted({(pair, d in pair or herring in pair) for _, d in g.registrations(pair)})
        o = g.info_outcome(p, self.name, natural, sober, [(pair, True), (pair, False)])
        g.deliver(p, g.statement(self.name, p, pair, o[1]))

    def pick(self, g, p):
        """My top Demon suspect and one of the next few - or, often, myself (a "yes" with me in it
        can only be the other or my red herring: it isolates the red herring)."""
        p_demon = g.decide_beliefs(p)[0]
        cands = sorted([x for x in g.alive if x != p], key=lambda x: (-p_demon[x], g.rng.random()))
        if len(cands) > 1 and g.rng.random() < 0.3:  # (rough)
            return cands[0], p
        return cands[0], g.rng.choice(cands[1:4]) if len(cands) > 1 else cands[0]

    def fake(self, g, e):
        rng = g.rng
        fd, _ = g.evil_story_of(e)
        alive = [x for x in g.alive if x != e]
        if g.defends(e):  # a minion "checks" the Demon: no
            g.hold(e, g.statement(self.name, e, (g.demon, rng.choice([x for x in alive if x != g.demon])), False))
            return
        pair = tuple(rng.sample(alive, 2)) if rng.random() < 0.75 or fd not in g.alive else \
            (fd, rng.choice([x for x in alive if x != fd]))
        g.hold(e, g.statement(self.name, e, pair, fd in pair))

    def true_latent(self, g):
        return g.state.get("red_herring")

    def grim_latents(self, G, speaker):
        n_good = G.ws.n_good[G.w][:, None]  # the red herring: one good player (at the start), the same for every result
        return np.where(getattr(G, "dealt_evil", G.evil), -np.inf, -np.log(n_good)), list(range(G.n))

    def grim_sober_matrix(self, G, st, values):
        x, y = st.args
        herring = np.isin(np.array(values), (x, y))[None, :]                   # 1 x L
        hit = ((G.demon == x) | (G.demon == y))[:, None] | herring             # K x L
        recluse = G.may_register("D")[:, [x, y]].any(axis=1)[:, None]
        p_yes = np.where(hit, 1.0, np.where(recluse, 0.5, 0.0))
        return p_yes if st.value else 1 - p_yes

    def grim_sober(self, G, st, latent=None):
        x, y = st.args
        if latent is None:
            return super().grim_sober(G, st)
        hit = (G.demon == x) | (G.demon == y) | (latent in (x, y))
        recluse = G.may_register("D")[:, [x, y]].any(axis=1)   # might register as the Demon
        p_yes = np.where(hit, 1.0, np.where(recluse, 0.5, 0.0))
        return p_yes if st.value else 1 - p_yes

    def latents(self, ws, speaker):
        # the red herring: one good player, the same for every result
        n_good = np.maximum(ws.n_good, 1)
        return [(np.where(ws.is_evil[r], -np.inf, -np.log(n_good)), r) for r in range(ws.n)]

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        x, y = st.args
        if latent is not None:
            p = float(demon in (x, y) or latent in (x, y))
        else:  # averaged over the red herring, some good player
            p = 1.0 if demon in (x, y) else sum(1 for z in (x, y) if z not in evil) / max(n - 1 - m, 1)
        return p if st.value else 1 - p

    def sober_vector(self, ws, st, claims, latent=None):
        a, E, D = st.args, ws.is_evil, ws.is_demon
        if latent is not None:
            p = (D[a[0]] | D[a[1]] | (latent in a)).astype(float)
        else:
            p = np.where(D[a[0]] | D[a[1]], 1.0, ((~E[a[0]]).astype(float) + ~E[a[1]]) / np.maximum(ws.n_good, 1))
        return p if st.value else 1 - p

    def describe(self, st):
        return f"{P(st.args[0])} or {P(st.args[1])} {'IS' if st.value else 'is not'} the Demon"


# ========================================================== learn a character
class LearnsCharacter(Info):
    """Learns one player's character (value: whether it's an evil one)."""

    def learn(self, g, p, target):
        rng = g.rng
        sober = [((target, c), e) for c, e in g.shown_as(target)]
        natural = sober[0]
        # a broken ability's lie must fit what the table believes: the target's own claim,
        # a Minion, or a disguise that explains a claim away (the Drunk)
        free = sober + [((target, rng.choice(g.script_chars("M"))), True)]
        if g.record.claims.get(target):
            free.append(((target, g.record.claims[target]), False))
        free += [((target, c.name), False) for c in g.script if c.disguised]
        o = g.info_outcome(p, self.name, natural, sober, free)
        g.deliver(p, g.statement(self.name, p, o[0], o[1]))

    def is_true(self, g, st):
        return g.char[st.args[0]] == st.args[1]

    def grim_sober(self, G, st, latent=None):
        t, shown = st.args
        seen = REGISTRY[shown]
        hit = G.is_(shown)[:, t]
        evil_kinds = sum(1 for c in G.names if REGISTRY[c].kind in "MD")
        good_kinds = sum(1 for c in G.names if REGISTRY[c].kind in "TO")
        recluse = G.may_register(seen.kind)[:, t] & (seen.kind in "MD")     # registering as evil
        spy = G.may_register(seen.kind)[:, t] & (seen.kind in "TO")         # registering as good
        # (a Demon before a starpass is still the Imp, dead: the Grimoire's history has it)
        return np.where(hit, 1.0, np.where(recluse, 1.0 / evil_kinds, np.where(spy, 1.0 / good_kinds, 0.0)))

    def describe(self, st):
        return f"{P(st.args[0])} is the {st.args[1]}"


class Undertaker(LearnsCharacter):
    """Each night, the character of whoever was executed today."""
    name = "Undertaker"
    timing, accuses = "nightly", True
    other_nights = 43

    def wakes(self, g, p):
        return p in g.alive and g.executed_today is not None

    def night(self, g, p):
        self.learn(g, p, g.executed_today)

    def fake(self, g, e):
        x = g.executed_today
        if x is None:
            return
        _, fe = g.story[e] if e in g.story else g.evil_story_of(e)  # the story as it was when they were executed (a late convert: its own)
        known = g.evil_known.get(x) or g.record.claims.get(x)  # (what evil learned privately, else the claim)
        drunks = [c for c in self.unclaimable(g, "O") if g.registry[c].disguised]
        if x in fe:  # a scapegoat: "confirmed" evil
            shown, evil = g.rng.choice(g.script_chars("M")), True
        elif known:
            shown, evil = known, False
        else:  # nobody knows what they were: the Drunk, which nobody can disprove - else a guess
            shown, evil = g.rng.choice(drunks or g.script_chars("T")), False
        g.hold(e, g.statement(self.name, e, (x, shown), evil))


class Ravenkeeper(LearnsCharacter):
    """Killed at night: wakes to learn the character of a player of their choice."""
    name = "Ravenkeeper"
    timing, accuses = "on_death", True
    bluff_appeal = 1.5  # (evil's: a claim that keeps the Demon off - and a Demon's never killed to test it)
    wakes_on_night_death = True
    other_nights = 40

    def wakes(self, g, p):
        return p in g.died_tonight

    def night(self, g, p):
        p_demon = g.view(p).beliefs()[0]  # (a Spy bluffing it, seeing the Grimoire: the room's)
        self.learn(g, p, g._argmax([x for x in range(g.n) if x != p], lambda x: p_demon[x]))

    def fake(self, g, e):
        """An evil "Ravenkeeper" killed in the night: one of its story's scapegoats is a Minion -
        or someone's claim checks out."""
        _, fe = g.evil_story_of(e)
        goats = [x for x in fe if x != e and x not in g.teammates(e)]
        if goats:
            x = g.rng.choice(goats)
            g.hold(e, g.statement(self.name, e, (x, g.rng.choice(g.script_chars("M"))), True))
            return
        others = [x for x in g.record.claims if x != e and x not in g.teammates(e)]
        if others:
            x = g.rng.choice(others)
            g.hold(e, g.statement(self.name, e, (x, g.record.claims[x]), False))


# ================================================================ Bad Moon Rising
class Grandmother(LearnsCharacter):
    """First night: learns a good player and their character. If the Demon kills that player,
    the Grandmother dies too. (In public it says only the character - "my grandchild is the
    Chef" - vouching for that claimant without telling the Demon whom to kill for two.)"""
    name = "Grandmother"
    timing, confirms_good, confirmable = "first_night", True, True
    first_night = 26

    def swap_partner(self, g, p):
        t = g.state.get(("grandchild", p))  # (she tells them, privately: "I'm your Grandmother")
        return t if t is not None and t not in g.evil and g.thinks[t] == g.char[t] else None

    def unnamed(self, g, p):
        """Its result to be shared - the grandchild's character only (it keeps the seat itself)."""
        g.pending[p] = [g.statement(self.name, p, (None, st.args[1]), st.value) if st.kind == self.name else st
                        for st in g.pending[p]]

    def is_true(self, g, st):
        if st.args[0] is None:  # (someone good is that character)
            return any(g.char[y] == st.args[1] and y not in g.evil for y in range(g.n) if y != st.speaker)
        return super().is_true(g, st)

    def grim_sober(self, G, st, latent=None):
        if st.args[0] is None:
            if st.args[1] not in G.code:
                return np.zeros(G.K)
            mask = G.is_(st.args[1]) & ~G.evil
            mask[:, st.speaker] = False
            return mask.any(axis=1).astype(float)
        return super().grim_sober(G, st, latent)

    def describe(self, st):
        if st.args[0] is None:
            return f"my grandchild is the {st.args[1]}"
        return super().describe(st)

    def night(self, g, p):
        good = [x for x in range(g.n) if x != p and x not in g.evil]
        if not good:
            return
        t = g.rng.choice(good)
        g.state[("grandchild", p)] = t
        if g.broken(p):  # anyone, as a good character - an evil player as its bluff, say
            x = g.rng.choice([y for y in range(g.n) if y != p])
            g.state[("grandchild", p)] = x  # (the grandchild is whoever she was shown)
            shown = g.bluff_of.get(x) or g.rng.choice(g.script_chars("T"))
            g.deliver(p, g.statement(self.name, p, (x, shown), False))
            self.unnamed(g, p)
            return
        self.learn(g, p, t)
        self.unnamed(g, p)

    def fake(self, g, e):
        if g.night_no != 1:
            return
        mates = [x for x in g.teammates(e) if x != e and g.bluff_of.get(x)]
        t = g.rng.choice(mates) if mates and g.rng.random() < 0.5 else g.rng.choice([x for x in range(g.n) if x != e])
        shown = g.bluff_of.get(t) or g.record.claims.get(t) or g.rng.choice(g.script_chars("T"))
        g.hold(e, g.statement(self.name, e, (None, shown), False))

    def day_start(self, g):
        """Public: a Grandmother claimant's grandchild died in the night - did she die with them?
        (A real, working one does, if it was the Demon.)"""
        for gm, c in list(g.record.claims.items()):
            if c != self.name:
                continue
            named = [st.args[0] for st in g.results.get(gm, []) if st.kind == self.name]
            for child in named[:1]:
                if child in g.died_tonight and child in g.record.night_killed:
                    g.announce(g.statement("Grandchild", None, (gm, child, self.name), gm in g.died_tonight))
        return None

    def grim_night_deaths(self, G, k, holder, night, ctx):
        # (her grandchild dying tonight may have taken her with them - if it was the Demon; the
        # grandchild's seat from the public fact, her shared result naming only the character)
        st = self.own_report(ctx, holder)
        child = st.args[0] if st is not None else None
        if child is None:
            child = next((f.args[1] for f in ctx.said if f.kind == "Grandchild" and f.args and f.args[0] == holder), None)
        return set(), ({holder} if child is not None and child in ctx.died.get(night, ()) else set()), 0, 0

    def after_death(self, g, holder, p, cause):
        if cause == "demon" and g.state.get(("grandchild", holder)) == p and holder in g.alive \
                and g.works(holder, self.name):
            g.log(f"  {g.name(holder)} (Grandmother) dies of grief.")
            g.kill(holder, "ability")


class Chambermaid(Info):
    """Each night, chooses 2 alive players (not themself): learns how many of them woke tonight
    because of their own ability."""
    name = "Chambermaid"
    picks_players = True
    timing = "nightly"
    first_night, other_nights = 45, 45
    base = 1 / 3

    def night(self, g, p):
        cands = [x for x in g.alive if x != p]
        if len(cands) < 2:
            return
        p_evil = g.view(p).beliefs()[1]
        claimed = [x for x in cands if g.record.claims.get(x)]  # checking claims: does a passive one wake?
        pool = claimed if len(claimed) >= 2 else cands
        a, b = sorted(pool, key=lambda x: (-p_evil[x], g.rng.random()))[:2]
        if not (g.chosen(p, a) and g.chosen(p, b)):
            return
        pair = tuple(sorted((a, b)))
        # (jinx: a Mathematician that will wake later tonight counts too)
        n = sum(x in g.woke or (g.acts_as(x).name == "Mathematician" and g.acts_as(x).wakes(g, x)) for x in pair)
        o = g.info_outcome(p, self.name, (pair, n), [(pair, n)], [(pair, v) for v in (0, 1, 2)])
        g.deliver(p, g.statement(self.name, p, pair, o[1]))

    def fake(self, g, e):
        cands = [x for x in g.alive if x != e]
        if len(cands) >= 2:
            attr = "first_night" if g.night_no == 1 else "other_nights"

            def wakes(x):  # (as they claim - a teammate's bluff as evil knows it)
                c = g.bluff_of.get(x) if x in g.teammates(e) else g.record.claims.get(x)
                return c is not None and getattr(g.registry[c], attr) is not None
            _, fe = g.evil_story_of(e)
            goats = [x for x in cands if x in fe and x not in g.teammates(e) and g.record.claims.get(x) and not wakes(x)]
            if goats and g.rng.random() < 0.5:  # a scapegoat "woke": their claim doesn't - evil (or a Goon) would
                x = g.rng.choice(goats)
                pair = tuple(sorted((x, g.rng.choice([y for y in cands if y != x]))))
                n = sum(1 for y in pair if y == x or wakes(y))
            else:
                pair = tuple(sorted(g.rng.sample(cands, 2)))
                n = sum(1 for y in pair if wakes(y))
            g.hold(e, g.statement(self.name, e, pair, n))

    def is_true(self, g, st):
        return sum(x in g.woke for x in st.args) == st.value

    def grim_sober(self, G, st, latent=None):
        """Each of the two wakes as what they believe they are (a Drunk, a Lunatic too), as likely
        as that character wakes that night (wake_chance)."""
        a, b = (self._wake(G, x, st.window) for x in st.args)
        return {0: (1 - a) * (1 - b), 1: a * (1 - b) + (1 - a) * b, 2: a * b}.get(st.value, np.zeros(G.K))

    @staticmethod
    def _wake(G, x, night):
        """K: did seat x wake that night - as the character it believes it is (grim_wake_chance) -
        not if it was brought back that night (dead at its turn: a Professor wakes late)."""
        rec = getattr(G, "rec", None)
        if any(r[0] == x and r[3] == night for r in getattr(rec, "revivals", ())):
            return np.zeros(G.K)
        out = np.zeros(G.K)
        for code in np.unique(G.thinks[:, x]):
            rows = G.thinks[:, x] == code
            out[rows] = REGISTRY[G.names[code]].grim_wake_chance(G, x, night)[rows]
        return out

    def describe(self, st):
        return f"{st.value} of {P(st.args[0])}, {P(st.args[1])} woke"


class Exorcist(Info):
    """Each night (not the first), chooses a player (not last night's): if it's the Demon, the
    Demon learns who the Exorcist is and doesn't wake tonight. What the Exorcist can tell: a
    night with nobody dead after choosing someone points at them (other things stop deaths
    too: protection, a Po holding back, a Zombuul after a death)."""
    picks_players = True
    binary = vortox_proof = True
    name = "Exorcist"
    timing, accuses = "nightly", True
    other_nights = 13
    stops_night_death = True

    def night(self, g, p):
        last = g.state.get(("exorcist", p))
        cands = [x for x in g.alive if x != p and x != last]
        if not cands:
            return
        t = g.top_suspect(p, cands)
        g.state[("exorcist", p)] = t
        g.state[("exorcist_night", p)] = g.night_no
        if g.chosen(p, t) and not g.broken(p) and g.registers(t, "D", evil_wants=False):
            g.state["exorcised"] = (g.night_no, t)
            g.evil_known.setdefault(p, self.name)

    def storyteller_night(self, g, holder):
        if g.state.get(("exorcist_night", holder)) == g.night_no and holder in g.alive:
            t = g.state[("exorcist", holder)]
            g.deliver(holder, g.statement(self.name, holder, (t,), not g.died_tonight))

    def is_true(self, g, st):
        return (st.args[0] in g.demons) == st.value

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        p = 0.85 if st.args[0] == demon else 0.15  # P(nobody died)
        return p if st.value else 1 - p

    def sober_vector(self, ws, st, claims, latent=None):
        p = np.where(ws.is_demon[st.args[0]], 0.85, 0.15)
        return p if st.value else 1 - p

    def describe(self, st):
        return f"chose {P(st.args[0])}: {'nobody' if st.value else 'someone'} died"


class Gambler(Info):
    """Each night (not the first), chooses a player and guesses their character: if wrong, the
    Gambler dies. (It tests the most suspicious claim it hasn't yet - surviving clears them, a lie
    kills it - or, with none, itself; a bold guess that its top suspect is a Demon only when fairly
    sure of who and of which Demon. A liar always "lives" (liar_says): one surviving night after
    night is suspicious.)"""
    picks_players = True
    liar_says = True
    name = "Gambler"
    quiet_tells = True  # (a wrong guess kills: living through the night says it was right)
    vortox_proof = True  # (living through a guess isn't information the Storyteller gives)
    timing = "nightly"
    other_nights = 6
    confirms_good = True
    base = 0.3
    broken_value = True  # (drunk or poisoned, a wrong guess doesn't kill)

    def night(self, g, p):
        nb = g.know(p) or g.room
        p_demon, p_evil = nb.beliefs()
        # (a test of a suspicious claim - its truth clears them, a lie kills the Gambler: it gambles)
        claimed = [x for x in g.alive if x != p and g.record.claims.get(x) and p_evil[x] >= 0.2
                   and not any(st.kind == self.name and st.args[0] == x for st in g.results[p])]
        top = g._argmax([x for x in g.alive if x != p] or [p], lambda x: p_demon[x])
        if p_demon[top] >= 0.6 and g.rng.random() < 0.5:
            t, guess = top, g.likeliest_demon_type(p)
        elif claimed:
            t = g._argmax(claimed, lambda x: p_evil[x])
            guess = g.record.claims[t]
        else:  # (nothing it trusts: itself, safely)
            t, guess = p, g.thinks[p]
        if not g.chosen(p, t):
            return
        right = g.char[t] == guess
        if not right and not g.broken(p) and g.char[p] == self.name:
            g.kill(p, "ability")  # (kept alive - a Tea Lady's neighbour - it lived)
        g.deliver(p, g.statement(self.name, p, (t, guess), p in g.alive))  # (dead: said tomorrow)

    def fake(self, g, e):
        mates = [x for x in g.teammates(e) if x != e and x in g.alive and g.bluff_of.get(x)]
        if mates:
            t = g.rng.choice(mates)
            g.hold(e, g.statement(self.name, e, (t, g.bluff_of[t]), True))

    def grim_night_deaths(self, G, k, holder, night, ctx):
        if night < 2:
            return set(), set(), 0, 0
        st = self.own_report(ctx, holder, night)  # (the guess is only ever its own report)
        return self.self_kill(ctx, holder, st, st is not None
                              and at_night(G, night).char[k, st.args[0]] != G.code.get(st.args[1], -1))

    def is_true(self, g, st):
        return (g.char[st.args[0]] == st.args[1]) == st.value

    def grim_sober(self, G, st, latent=None):
        hit = G.is_(st.args[1])[:, st.args[0]].astype(float)
        if not st.value:
            return 1 - hit
        # lived: a right guess - or a wrong one that something kept them alive through
        speaker = st.speaker
        miss = np.ones(G.K)
        for c in G.names:
            p = REGISTRY[c].grim_protects(G, speaker, "ability", st.window) if speaker is not None else None
            if p is not None:
                miss = miss * (1 - p)
        return hit + (1 - hit) * (1 - miss)

    def describe(self, st):
        return f"guessed {P(st.args[0])} is the {st.args[1]} and {'lived' if st.value else 'died'}"


# ================================================================ Sects & Violets
def _steps(demon, minions, n):
    """How many steps from the Demon to the nearest Minion, either way round."""
    return min((min((m - demon) % n, (demon - m) % n) for m in minions), default=0)


class Clockmaker(Info):
    """First night: learns how many steps from the Demon to its nearest Minion."""
    name = "Clockmaker"
    timing, accuses = "first_night", True
    first_night = 27
    base = 1 / 3

    def night(self, g, p):
        head = g.demon if g.demons else g.last_demon  # (no Demon yet: the Summoner registers as it - jinx)
        natural = (None, _steps(head, set(g.minions) - {head}, g.n))
        free = [(None, v) for v in range(1, g.n // 2 + 1)]
        o = g.info_outcome(p, self.name, natural, [natural], free)
        g.deliver(p, g.statement(self.name, p, None, o[1]))

    def fake(self, g, e):
        if g.night_no == 1:
            fd, fe = g.evil_story_of(e)
            g.hold(e, g.statement(self.name, e, None, max(_steps(fd, fe - {fd}, g.n), 1)))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(_steps(demon, set(evil) - {demon}, n) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        return (ws.steps() == st.value).astype(float)

    def describe(self, st):
        return f"the Demon is {st.value} step(s) from a Minion"


class Dreamer(Info):
    """Each night, chooses a player (not themself): learns a good and an evil character, one of
    which is theirs. Early it catches bluffs: an evil player who hasn't claimed yet can't be shown
    their bluff, so they're shown something they'll never claim. Good players are usually shown
    with a Demon (it frames them)."""
    name = "Dreamer"
    picks_players = True
    timing, accuses, confirms_good = "nightly", True, True
    first_night, other_nights = 28, 44

    def night(self, g, p):
        # any player, dead too - someone not dreamt about yet, if possible
        seen = g.state.setdefault(("dreamt", p), set())
        cands = [x for x in range(g.n) if x != p and x not in seen] or [x for x in range(g.n) if x != p]
        if not cands:
            return
        t = g.top_suspect(p, cands)
        seen.add(t)
        if not g.chosen(p, t):
            return
        real = g.char[t]
        goods = [c for c in g.script_chars("T") + g.script_chars("O") if c != real]
        evils = [c for c in g.script_chars("M") + g.script_chars("D") if c != real]
        if g.kind_of(t) in ("M", "D"):  # (an evil character - a good Demon too; by character, not alignment)
            # the good one shown: their bluff - if the Storyteller knows it (claimed publicly or
            # privately); early on it may not, and shows something they'll never claim
            known = g.record.claims.get(t) or (g.bluff_of.get(t) if t in g.state.get("whispered", ()) else None)
            sober = [((t, gc, real), True) for gc in ([known] if known in goods else []) + g.rng.sample(goods, min(3, len(goods)))]
        else:  # the evil one shown: usually a Demon (framing them)
            demons = [c for c in g.script_chars("D") if c != real]
            sober = [((t, real, ec), True) for ec in g.rng.sample(demons, min(2, len(demons)))
                     + g.rng.sample(evils, min(2, len(evils)))]
        free = [((t, gc, ec), True) for gc, ec in zip(g.rng.sample(goods, min(3, len(goods))),
                                                       g.rng.sample(evils, min(3, len(evils))))]
        o = g.info_outcome(p, self.name, sober[0], sober, free + sober)
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        cands = [x for x in g.alive if x != e]
        if not cands:
            return
        fd, fe = g.evil_story_of(e)
        t = g.rng.choice(cands)
        goods = g.script_chars("T") + g.script_chars("O")
        gc = g.bluff_of.get(t) or g.record.claims.get(t) or g.rng.choice(goods)
        if gc not in goods:
            gc = g.rng.choice(goods)
        # the evil one shown fits the story: the scapegoat Demon with a Demon, its "Minions" with a Minion
        ec = g.rng.choice(g.script_chars("D") if t == fd else g.script_chars("M") if t in fe else
                          g.script_chars("M") + g.script_chars("D"))
        g.hold(e, g.statement(self.name, e, (t, gc, ec), True))

    def is_true(self, g, st):
        t, gc, ec = st.args
        return g.char[t] in (gc, ec)

    def grim_sober(self, G, st, latent=None):
        """A good player is shown with a Demon, usually (it frames them); an evil one with some
        good character (the bluff, once the Storyteller knows it)."""
        t, gc, ec = st.args
        demons = sum(1 for c in G.names if REGISTRY[c].kind == "D")
        minions = sum(1 for c in G.names if REGISTRY[c].kind == "M")
        goods = sum(1 for c in G.names if REGISTRY[c].kind in "TO")
        shown_evil = (0.7 / max(demons, 1)) if REGISTRY[ec].kind == "D" else (0.3 / max(minions, 1))
        return np.where(G.is_(gc)[:, t], shown_evil, np.where(G.is_(ec)[:, t], 3.0 / max(goods, 1), 0.0))

    def describe(self, st):
        return f"{P(st.args[0])} is the {st.args[1]} or the {st.args[2]}"


class SnakeCharmer(Info):
    """Each night, chooses an alive player: a chosen Demon swaps characters and alignments with
    the Snake Charmer, and is then poisoned. (Nothing happening means they weren't the Demon.)"""
    picks_players = True
    binary = vortox_proof = True
    name = "Snake Charmer"
    secret = misclaims = takes_demonhood = True  # (keeps it from the Demon: claims another good role till pressed)
    timing, accuses = "nightly", True
    first_night, other_nights = 6, 7
    broken_value = False  # (drunk or poisoned, it swaps with nobody)

    def night(self, g, p):
        if g.plays_evil(p):  # an evil Snake Charmer (a Pit-Hag that made itself one): moves the Demon
            t = g.demon_of(p)
            if t not in g.alive or t == p:
                return
        else:
            if g.night_no == 1:
                return  # not night 1: the Minions have no bluffs yet - a charmed Demon could troll them
            tried = g.state.setdefault(("charmed", p), set())
            cands = [x for x in g.alive if x != p and x not in tried] or [x for x in g.alive if x != p]
            if not cands:
                return
            # mostly at random; near the end (6 alive or fewer), the top suspect
            t = g.top_suspect(p, cands) if len(g.alive) <= 6 else g.rng.choice(cands)
            tried.add(t)
        if not g.chosen(p, t):
            return
        if t in g.demons and g.broken(p) and p not in g.state.get("charmed_poisoned", set()):
            g.malfunctioned(p)  # (a poisoned Snake Charmer's swap didn't happen - unless its own poison)
        if t in g.demons and not g.broken(p) and g.plays_evil(p):
            demon_char = g.char[t]
            g.log(f"  The (evil) Snake Charmer {g.name(p)} charms its Demon {g.name(t)}: the Demon moves.")
            g.change(p, demon_char, quiet=True)
            g.change(t, self.name, quiet=True)
            g.add_effect(t, "poisoned", None, until=None, tied=False)
            return None
        if t in g.demons and not g.broken(p):
            team = g.evil
            demon_char = g.char[t]
            mine_char = g.char[p]  # (a Philosopher with the Snake Charmer's ability: the Demon gets the Philosopher)
            g.log(f"  The Snake Charmer {g.name(p)} charms the Demon {g.name(t)}: they swap.")
            g.state.setdefault("knew_team", {})[t] = team
            # nobody tells the Minions: they still think their Demon is the old one (now good) - and
            # the new Demon doesn't know them
            evil_demon = t in g.evil  # (a good Demon - a Pit-Hag's - swaps with a good Snake Charmer: both stay good)
            if evil_demon:
                for m in team - {t}:
                    g.set_team_view(m, g.teammates(m), g.demon_of(m))
            mine = "evil" if p in g.evil else "good"
            g.change(p, demon_char, alignment="evil" if evil_demon else "good", quiet=True)
            g.change(t, mine_char, alignment=mine, quiet=True)
            if mine_char != self.name:
                g.used.add((mine_char, t))  # (its choice is spent)
            if evil_demon:
                g.set_team_view(p, [p], p)
                g.set_team_view(t, None, None)
            else:
                return None
            g.add_effect(t, "poisoned", None, until=None, tied=False)
            g.state.setdefault("charmed_poisoned", set()).add(t)
            g.state["charmed_swap"] = (t, p, sorted(team - {t}))
            g.stats["charmed"] = g.stats.get("charmed", 0) + 1
            return None
        g.deliver(p, g.statement(self.name, p, (t,), False))

    def fake(self, g, e):
        cands = [x for x in g.alive if x != e and x not in g.teammates(e)]
        if cands:
            g.hold(e, g.statement(self.name, e, (g.rng.choice(cands),), False))

    def grim_night(self, run, holder, night):
        """A charm nobody owned up to: the (good) Snake Charmer chose the Demon - they swapped, and
        the old Demon, good now and poisoned for good, kept quiet. If the Snake Charmer said whom
        they chose that night, only that player could have been it."""
        d = run.demon
        alive = run.seen.alive_night(night)
        if holder == d or holder not in alive or d not in alive \
                or run.poisoned.get(holder, night + 1) <= night:  # (a charmed Demon, poisoned for good)
            return []
        if holder in run.evil:  # (a Pit-Hag that made itself one: it moves the Demon into itself)
            def move(r):
                demon_char = r.char[d]
                r.acts.append((night, holder))
                r.make_demon(night, holder, demon_char)
                r.become(night, d, self.name)  # (still evil, poisoned for good)
                r.poisoned[d] = night
            return [(1.0, move)]
        quiet = 1 - run.seen.cfg.charmed_reveal
        said = run.seen.result(holder, self.name, night)
        if getattr(run.seen, "complete", False):  # (everything said, as at the final 3: no charm unsaid -
            # the Snake Charmer's own result, or the old Demon, good now, saying it's the Snake Charmer)
            told = (night, d, run.char[d], self.name) in getattr(run.seen, "changes", ())
            p = 1.0 if told or (said is not None and said.value and said.args[0] == d) else 0.0
        elif said is not None:
            p = 0.8 * quiet if said.args[0] == d else 0.0
        else:
            p = quiet / max(len(alive) - 1, 1)

        def charm(r):
            demon_char = r.char[d]
            r.acts.append((night, holder))  # (a drunk or poisoned Snake Charmer swaps with nobody)
            r.make_demon(night, holder, demon_char)
            r.become(night, d, self.name, evil=False)
            r.poisoned[d] = night
        return [(p, charm)]

    def day_start(self, g):
        """The morning after a charm: the charmed Demon - good now - usually explains it all (the
        Minions then know too); or quietly steers its old Minions, who still follow it, against
        the new Demon. And now and then an evil player pretends to have been charmed."""
        swap = g.state.pop("charmed_swap", None)
        if swap is not None and not g.plays_evil(swap[0]):  # (still evil - a good Demon's charm: nothing)
            former, new_demon, minions = swap
            named = new_demon if g.record.claims.get(new_demon) == self.name else None
            if g.rng.random() < g.cfg.charmed_reveal:
                # usually: explain it all at once - the Minions now know too (and protect the new Demon)
                self.public_charm(g, former, named, minions)
                for m in minions:
                    g.set_team_view(m, None, None)
            else:
                # or quietly: the Minions still follow them - steer them against the new Demon
                nb = g.know(former)
                for m in minions:
                    nb.evil_facts[m] = 10.0
                if named is not None:
                    nb.evil_facts[named] = nb.demon_facts[named] = 10.0
                    nb.version += 1
        self.fake_charm(g)
        return None

    def public_charm(self, g, former, named, minions):
        """"I was the Demon - the Snake Charmer (`named`) got me; my Minions were these": everyone
        hears it and re-reads what the two said before (the old Demon's made up, the Snake
        Charmer's honest) - true, or an evil player pretending (it can't be told apart)."""
        g.announce(g.statement("Former Demon", former, (named, tuple(minions)), True))
        g.record.claims[former] = self.name
        g.hidden.discard(former)
        g.update_claims()
        for nb in g.listeners():
            nb.re_read(former, g.night_no, was_good=False)
            if named is not None:
                nb.re_read(named, g.night_no, was_good=True)

    def fake_charm(self, g):
        """Now and then a Minion pretends to have been the Demon, charmed away: it frames good
        players as its "Minions" (and a Snake Charmer claimant, if any, as the new Demon)."""
        if "fake_charm" in g.state or g.rng.random() >= g.cfg.fake_charm:
            return
        sc = [x for x, c in g.record.claims.items() if c == self.name and x in g.alive and x not in g.evil]
        minions = [m for m in sorted(g.alive & g.minions) if g.knows_team]
        if not minions or g.day < 2:
            return
        e = g.rng.choice(minions)
        good = [x for x in g.alive if x not in g.evil and x not in sc]
        framed = tuple(sorted(g.rng.sample(good, min(len(minions), len(good)))))
        g.state["fake_charm"] = True
        g.log(f"  {g.name(e)} pretends to have been the charmed Demon.")
        self.public_charm(g, e, sc[0] if sc else None, framed)  # (naming a Snake Charmer claimant, if any)

    def is_true(self, g, st):
        return (st.args[0] in g.demons) == st.value

    def sober(self, st, demon, evil, n, m, claims, latent=None):  # (value: they swapped - it was the Demon)
        return float((st.args[0] == demon) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        return (ws.is_demon[st.args[0]] == st.value).astype(float)

    def describe(self, st):
        return f"charmed {P(st.args[0])}: " + ("they swapped" if st.value else "nothing happened")


class Mathematician(Info):
    """Each night, learns how many players' abilities worked abnormally (since dawn) because of
    another character's ability."""
    name = "Mathematician"
    timing = "nightly"
    first_night, other_nights = 49, 52
    base = 0.3

    def night(self, g, p):
        n = g.malfunctions_since_dawn(p)
        o = g.info_outcome(p, self.name, (None, n), [(None, n)], [(None, v) for v in range(0, 4)])
        g.deliver(p, g.statement(self.name, p, None, o[1]))

    def fake(self, g, e):
        g.hold(e, g.statement(self.name, e, None, g.rng.choice([0, 0, 1, 1, 2])))

    def is_true(self, g, st):
        return st.value == g.malfunctions_since_dawn(st.speaker)

    def grim_sober(self, G, st, latent=None):
        """P(the count | the Grimoire): about Poisson around what its sources make likely - a
        living No Dashii about 1, a living Vortox most living Townsfolk with information, a
        Poisoner or Pukka, a dead Sweetheart, a Vigormortis, a Philosopher, a Pit-Hag a little.
        A high count points at a Vortox; a steady 1 or 2 at a No Dashii."""
        night = st.window
        alive = G.alive_at(night)
        lam = np.full(G.K, 0.1)
        info_T = np.array([REGISTRY[c].kind == "T" and REGISTRY[c].info for c in G.names])
        for c in G.names:
            ch = REGISTRY[c]
            here = G.is_(c)
            living = (here & alive[None, :]).any(axis=1)
            if ch.falsifies_info:  # every living Townsfolk with information
                lam = lam + living * 0.8 * (info_T[G.char] & alive[None, :]).sum(axis=1)
            elif ch.drunk_on_death:  # (once dead)
                lam = lam + (here & ~alive[None, :]).any(axis=1) * ch.malfunctions
            else:
                lam = lam + living * ch.malfunctions
        k = st.value
        return np.exp(-lam) * lam ** k / math.factorial(k)

    def grim_lie(self, G, st):
        """Under a Vortox: any count but the true one - as the true count is only a chance here
        (grim_sober), any number up to the players', by how likely it isn't the true one."""
        return (1 - self.grim_sober(G, st)) / max(G.n, 1)

    def describe(self, st):
        return f"{st.value} abilities malfunctioned"


class Flowergirl(Info):
    """Each night (not the first), learns whether a Demon voted today."""
    binary = True
    name = "Flowergirl"
    clears = ("D", "vote")
    timing, accuses = "nightly", True
    other_nights = 44.1
    base = 0.4

    def night(self, g, p):
        voters = tuple(sorted(g.voted(g.day)))
        natural = (voters, g.day in g.state.get("demon_voted", ()))  # (a Demon as they voted: before tonight's changes)
        o = g.info_outcome(p, self.name, natural, [natural], [(voters, True), (voters, False)])
        g.deliver(p, g.statement(self.name, p, voters, o[1]))

    def fake(self, g, e):
        voters = tuple(sorted(g.voted(g.day)))
        fd, _ = g.evil_story_of(e)
        g.hold(e, g.statement(self.name, e, voters, fd in voters))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float((demon in st.args) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        hit = ws.is_demon[list(st.args)].any(axis=0) if st.args else np.zeros(ws.size, dtype=bool)
        return (hit == st.value).astype(float)

    def judged_at(self, st):
        return st.window - 1  # (who was the Demon as they voted: the day before)

    def describe(self, st):
        return f"a Demon {'voted' if st.value else 'did not vote'} today"


class TownCrier(Info):
    """Each night (not the first), learns whether a Minion nominated today."""
    binary = True
    name = "Town Crier"
    clears = ("M", "nominate")
    timing, accuses = "nightly", True
    other_nights = 44.2
    base = 0.4

    def night(self, g, p):
        noms = tuple(sorted(g.state.get("nominators", {}).get(g.day, ())))
        natural = (noms, g.day in g.state.get("minion_nominated", ()))  # (a Minion as they nominated)
        o = g.info_outcome(p, self.name, natural, [natural], [(noms, True), (noms, False)])
        g.deliver(p, g.statement(self.name, p, noms, o[1]))

    def fake(self, g, e):
        noms = tuple(sorted(g.state.get("nominators", {}).get(g.day, ())))
        fd, fe = g.evil_story_of(e)
        g.hold(e, g.statement(self.name, e, noms, any(x in fe - {fd} for x in noms)))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(any(x in evil and x != demon for x in st.args) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        a = list(st.args)
        hit = (ws.is_evil[a] & ~ws.is_demon[a]).any(axis=0) if a else np.zeros(ws.size, dtype=bool)
        return (hit == st.value).astype(float)

    def judged_at(self, st):
        return st.window - 1  # (who was a Minion as they nominated: the day before)

    def describe(self, st):
        return f"a Minion {'nominated' if st.value else 'did not nominate'} today"


class Oracle(Info):
    """Each night (not the first), learns how many dead players are evil."""
    name = "Oracle"
    timing, accuses = "nightly", True
    other_nights = 44.3
    base = 0.4

    def night(self, g, p):
        dead = tuple(x for x in range(g.n) if x not in g.alive)
        natural = (dead, sum(x in g.evil for x in dead))
        o = g.info_outcome(p, self.name, natural, [natural], [(dead, v) for v in range(0, min(g.cfg.minions + 1, len(dead)) + 1)])
        g.deliver(p, g.statement(self.name, p, dead, o[1]))

    def fake(self, g, e):
        dead = tuple(x for x in range(g.n) if x not in g.alive)
        _, fe = g.evil_story_of(e)
        g.hold(e, g.statement(self.name, e, dead, sum(x in fe for x in dead)))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(sum(x in evil for x in st.args) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        a = list(st.args)
        count = ws.is_evil[a].sum(axis=0) if a else np.zeros(ws.size, dtype=int)
        return (count == st.value).astype(float)

    def describe(self, st):
        return f"{st.value} dead player(s) are evil"


class Seamstress(Info):
    """Once per game, at night, chooses 2 players (not themself): learns whether they're the same
    alignment. (When two players' alignment would settle a lot.)"""
    picks_players = True
    binary = True
    name = "Seamstress"
    timing, accuses, confirms_good = "once", True, True
    first_night, other_nights = 29, 44.4

    def wakes(self, g, p):
        return p in g.alive and (self.name, p) not in g.used

    def night(self, g, p):
        if g.night_no == 1 and g.rng.random() < 0.5:
            return
        nb = g.know(p) or g.room
        p_evil = nb.beliefs()[1]
        cands = [x for x in range(g.n) if x != p]  # (the dead too)
        if len(cands) < 2:
            return
        a = g._argmax(cands, lambda x: p_evil[x])  # the top suspect, beside someone they trust
        b = g._argmax([x for x in cands if x != a], lambda x: -p_evil[x])
        g.used.add((self.name, p))
        if not (g.chosen(p, a) and g.chosen(p, b)):
            return
        pair = tuple(sorted((a, b)))
        natural = (pair, (a in g.evil) == (b in g.evil))
        o = g.info_outcome(p, self.name, natural, [natural], [(pair, True), (pair, False)])
        g.deliver(p, g.statement(self.name, p, pair, o[1]))

    def fake(self, g, e):
        if (self.name, e) in g.used or g.night_no < 2:
            return
        g.used.add((self.name, e))
        _, fe = g.evil_story_of(e)
        cands = [x for x in g.alive if x != e]
        if len(cands) >= 2:
            a, b = g.rng.sample(cands, 2)
            g.hold(e, g.statement(self.name, e, tuple(sorted((a, b))), (a in fe) == (b in fe)))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        a, b = st.args
        return float(((a in evil) == (b in evil)) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        a, b = st.args
        return ((ws.is_evil[a] == ws.is_evil[b]) == st.value).astype(float)

    def describe(self, st):
        return f"{P(st.args[0])} and {P(st.args[1])} are {'the same' if st.value else 'different'} alignment"


class Artist(Character):
    """Once per game, during the day, privately asks the Storyteller any yes/no question: a
    binary search for the Demon ("is the Demon one of these?" - the likelier half of the
    suspects), or, with a Vortox possible, a check for it ("is 1 + 1 = 2?": a "no" means a
    Vortox)."""
    name = "Artist"
    by_day = True
    kind = "T"
    timing = "once"
    info, accuses, binary = True, True, True

    def day_start(self, g):
        for p in sorted(g.alive):  # evil "Artists": a question whose answer fits their story
            if g.plays_evil(p) and g.bluff_of.get(p) == self.name and (self.name, p) not in g.used \
                    and g.day >= 2 and g.record.claims.get(p) == self.name:
                g.used.add((self.name, p))
                fd, _ = g.evil_story_of(p)
                others = [x for x in g.alive if x != p and x not in g.teammates(p)]
                half = tuple(sorted(set(g.rng.sample(others, max(1, len(others) // 2))) | {fd} - {p}))
                g.announce(g.statement(self.name, p, half, fd in half))
        for p in sorted(g.alive):
            if g.thinks[p] != self.name or (self.name, p) in g.used or g.plays_evil(p) or g.day < 2:
                continue
            g.used.add((self.name, p))
            if any(c.falsifies_info for c in g.script if c.kind == "D") and g.rng.random() < 0.35:
                natural = (("truism",), True)
            else:
                p_demon = g.view(p).beliefs()[0]
                cands = sorted((x for x in g.alive if x != p), key=lambda x: -p_demon[x])
                half = tuple(sorted(cands[:max(1, (len(cands) + 1) // 2)]))
                natural = (half, any(x in g.demons for x in half))
            options = [(natural[0], True), (natural[0], False)]
            o = g.info_outcome(p, self.name, natural, [natural], options)
            st = g.statement(self.name, p, o[0], o[1])
            g.deliver(p, st)
            g.announce(st)
            g.pending[p] = [x for x in g.pending[p] if x.id != st.id]
        return None

    def is_true(self, g, st):
        if st.args == ("truism",):
            return st.value
        if st.args[0] == "in play":
            return (st.args[1] in g.char) == st.value
        return any(x in g.demons for x in st.args) == st.value

    def sober_vector(self, ws, st, claims, latent=None):
        if st.args == ("truism",) or st.args[0] == "in play":
            return np.full(ws.size, 0.5)  # (says nothing about alignments - only about characters)
        return (ws.is_demon[list(st.args)].any(axis=0) == st.value).astype(float)

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        if st.args == ("truism",) or st.args[0] == "in play":
            return 0.5
        return float((demon in st.args) == st.value)

    def grim_sober(self, G, st, latent=None):
        if st.args == ("truism",):  # a working ability says "yes" - a "no" is false (a Vortox), or a lie
            return np.full(G.K, float(st.value))
        if st.args and st.args[0] == "in play":  # "is there a Scarlet Woman in play?"
            return (G.has(st.args[1]) == st.value).astype(float)
        hit = np.isin(G.demon, list(st.args))  # "is one of them the Demon?"
        return (hit if st.value else ~hit).astype(float)

    def describe(self, st):
        if st.args == ("truism",):
            return f"asked if 1 + 1 = 2: {'yes' if st.value else 'NO'}"
        if st.args[0] == "in play":
            return f"{'yes' if st.value else 'no'}: is the {st.args[1]} in play?"
        return f"the Demon {'IS' if st.value else 'is not'} among {', '.join(P(x) for x in st.args)}"


class Juggler(Info):
    """On their first day, publicly guesses up to 5 players' characters; that night, learns how
    many were right. (The five claims they trust most; or one suspect as five evil characters -
    one right means evil; or, with a Vortox possible, themself as the Juggler - a 0 means one.)"""
    name = "Juggler"
    timing, confirms_good = "once", True
    other_nights = 44.5
    base = 0.3

    def day_start(self, g):
        """Their first day as the Juggler - day 1, or the day after one became it (a Pit-Hag's)."""
        for p in sorted(g.alive):
            if g.thinks[p] != self.name and g.bluff_of.get(p) != self.name or ("juggled", p) in g.state:
                continue
            nb = g.room if g.plays_evil(p) else g.know(p)
            p_evil = nb.beliefs()[1]
            claimed = [x for x in g.alive if x != p and g.record.claims.get(x)]
            evil_chars = g.script_chars("M") + g.script_chars("D")
            others = [x for x in g.alive if x != p]
            top = g._argmax(others, lambda x: p_evil[x]) if others else None
            vortox = any(c.falsifies_info for c in g.script if c.kind == "D")
            if vortox and g.rng.random() < 0.25:  # themself as the Juggler: a 0 means a Vortox
                guesses = ((p, self.name),)
            elif top is not None and p_evil[top] > 0.5 and g.rng.random() < 0.4:
                # one suspect as five evil characters: exactly one right means they're evil
                guesses = tuple((top, c) for c in g.rng.sample(evil_chars, min(5, len(evil_chars))))
            else:  # the five claims they trust most
                picks = sorted(claimed, key=lambda x: p_evil[x])[:5]
                guesses = tuple((x, g.record.claims[x]) for x in picks)
            g.state[("juggled", p)] = guesses
            g.state[("juggled_right", p)] = sum(g.char[x] == c for x, c in guesses)  # (right as guessed)
            g.state[("juggled_day", p)] = g.day
        return None

    def wakes(self, g, p):  # (the night after their guesses)
        return p in g.alive and g.state.get(("juggled_day", p)) == g.night_no - 1

    def night(self, g, p):
        guesses = g.state[("juggled", p)]
        natural = (guesses, g.state.get(("juggled_right", p), sum(g.char[x] == c for x, c in guesses)))
        o = g.info_outcome(p, self.name, natural, [natural], [(guesses, v) for v in range(len(guesses) + 1)])
        g.deliver(p, g.statement(self.name, p, guesses, o[1]))

    def fake(self, g, e):
        guesses = g.state.get(("juggled", e))
        if guesses and g.state.get(("juggled_day", e)) == g.night_no - 1:  # as if the claims were true (its own, a teammate's bluff too)
            right = sum(1 for x, c in guesses if x == e or (g.bluff_of.get(x) or g.record.claims.get(x)) == c)
            g.hold(e, g.statement(self.name, e, guesses, min(right, 1 if len({x for x, _ in guesses}) == 1 else 5)))

    def is_true(self, g, st):
        """Judged as on the day of the guesses (a character changed since - a Pit-Hag's - doesn't count)."""
        if g.state.get(("juggled", st.speaker)) == st.args and ("juggled_right", st.speaker) in g.state:
            return g.state[("juggled_right", st.speaker)] == st.value
        return sum(g.char[x] == c for x, c in st.args) == st.value

    def is_binary(self, st):
        return len(st.args) == 1  # (one guess: right or wrong)

    def grim_sober(self, G, st, latent=None):
        n = sum(G.is_(c)[:, x].astype(int) for x, c in st.args) if st.args else np.zeros(G.K, dtype=int)
        return (n == st.value).astype(float)

    def judged_at(self, st):
        return st.window - 1  # (right as guessed: the first day)

    def describe(self, st):
        return f"{st.value} of {len(st.args)} guesses right"


class Sage(Info):
    """If the Demon kills them, they learn that it's one of two players."""
    name = "Sage"
    timing, accuses = "on_death", True
    wakes_on_night_death = True
    other_nights = 40.1

    def wakes(self, g, p):  # (the Drunk who believes it's the Sage wakes too - and learns whatever)
        return p in g.died_tonight and p in g.state.get("demon_killed", ())

    def night(self, g, p):
        demon = g.demon
        other = g.rng.choice([x for x in g.alive if x != demon] or [demon])
        pair = tuple(sorted((demon, other)))
        others = [x for x in g.alive if x != demon]  # (a false pair - a Vortox's - never has the Demon in it)
        free = [(tuple(sorted(g.rng.sample(others, 2))), True) for _ in range(3)] if len(others) >= 2 else []
        recluses = [x for x in g.alive if x not in g.demons and "D" in g.might_register(x)]  # (jinx: a Recluse)
        sober = [(pair, True)] + [(tuple(sorted((r, g.rng.choice([x for x in g.alive if x != r] or [r])))), True)
                                  for r in recluses]
        o = g.info_outcome(p, self.name, (pair, True), sober, free + [(pair, True)])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def grim_sober(self, G, st, latent=None):
        a = list(st.args)
        hit = (G.demon[:, None] == np.array(a)[None, :]).any(axis=1)
        return np.where(hit, 1.0, np.where(G.may_register("D")[:, a].any(axis=1), 0.5, 0.0))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(demon in st.args)

    def sober_vector(self, ws, st, claims, latent=None):
        return ws.is_demon[list(st.args)].any(axis=0).astype(float)

    def describe(self, st):
        return f"the Demon is {P(st.args[0])} or {P(st.args[1])}"


# ---------------------------------------------------------------- the Savant
def _claim_holds(claim, demon, evil, chars, n):
    """Does one of a Savant's statements hold, given who's the Demon, who's evil, and what each
    player is (`chars`: the truth - or, for an evil player's made-up pair, their story)?"""
    kind = claim[0]
    if kind == "pairs":
        return _evil_pairs(evil, n) == claim[1]
    if kind == "steps":
        return _steps(demon, set(evil) - {demon}, n) == claim[1]
    if kind == "among":
        return sum(x in evil for x in claim[1]) == claim[2]
    if kind == "demon_in":
        return demon in claim[1]
    if kind == "outsiders":
        return sum(REGISTRY[c].kind == "O" for c in chars if c) == claim[1]
    if kind == "is":
        return chars[claim[1]] == claim[2]
    raise ValueError(kind)


def _claim_vector(ws, claim):
    """Per alignment world, for a statement about alignment alone (else None)."""
    kind = claim[0]
    if kind == "pairs":
        return ws.evil_pairs == claim[1]
    if kind == "steps":
        return ws.steps() == claim[1] if ws.mmax else np.zeros(ws.size, dtype=bool)
    if kind == "among":
        return ws.is_evil[list(claim[1])].sum(axis=0) == claim[2]
    if kind == "demon_in":
        return ws.is_demon[list(claim[1])].any(axis=0)
    return None


def _claim_grim(G, claim):
    """K: in each hypothetical Grimoire."""
    kind = claim[0]
    if kind == "pairs":
        nxt = np.roll(np.arange(G.n), -1)
        return (G.evil & G.evil[:, nxt]).sum(axis=1) == claim[1]
    if kind == "steps":
        d = (np.arange(G.n)[None, :] - G.demon[:, None]) % G.n
        dist = np.where(G.evil & (d > 0), np.minimum(d, G.n - d), G.n)
        return dist.min(axis=1) == claim[1]
    if kind == "among":
        return G.evil[:, list(claim[1])].sum(axis=1) == claim[2]
    if kind == "demon_in":
        return np.isin(G.demon, list(claim[1]))
    if kind == "outsiders":
        return (G.kind == "O").sum(axis=1) == claim[1]
    if kind == "is":
        return G.is_(claim[2])[:, claim[1]]
    raise ValueError(kind)


def _describe_claim(c):
    kind = c[0]
    if kind == "pairs":
        return f"{c[1]} evil pair(s)"
    if kind == "steps":
        return f"the Demon is {c[1]} step(s) from a Minion"
    if kind == "among":
        return f"{c[2]} evil among {', '.join(P(x) for x in c[1])}"
    if kind == "demon_in":
        return f"the Demon is one of {', '.join(P(x) for x in c[1])}"
    if kind == "outsiders":
        return f"{c[1]} Outsider(s) in play"
    return f"{P(c[1])} is the {c[2]}"


class Savant(Info):
    """Each day, may visit the Storyteller to learn two things in private: one true, one false.
    The Storyteller models them on Townsfolk abilities (a Chef's count, "k evil among these",
    a Clockmaker's steps, the Outsider count, "X is the Y") and lets them grow stronger the
    longer the Savant lives - "one of these three is the Demon" from day 3, "X or Y is the
    Demon" from day 4 (useless at a final three that has both of them and the Savant), never
    naming the Demon outright. The false one, helping evil, frames good players. Drunk or
    poisoned: any two (both true, both false); under a Vortox, both false. Reading it: exactly
    one of the two holds."""
    name = "Savant"
    by_day = True
    timing, accuses, confirms_good = "nightly", True, True  # (information every day)
    base = 0.3

    def day_start(self, g):
        for p in sorted(g.alive):
            if g.plays_evil(p):
                if g.bluff_of.get(p) == self.name and g.record.claims.get(p) == self.name:
                    self.fake_day(g, p)
                continue
            if g.thinks[p] != self.name:
                continue
            st = g.statement(self.name, p, self.pair(g, p), True)
            g.deliver(p, st)
            g.announce(st)  # (a Savant shares at once)
            g.pending[p] = [x for x in g.pending[p] if x.id != st.id]
        return None

    def options(self, g, p):
        """Candidate statements for today, both true and false ones, by how strong they may be yet."""
        rng, n = g.rng, g.n
        others = [x for x in range(n) if x != p]
        level = g.day
        out = [("pairs", k) for k in range(0, g.cfg.minions + 1)]
        out += [("steps", k) for k in range(1, n // 2 + 1)]
        out += [("outsiders", k) for k in range(0, 4)]
        # "k evil among these": the smaller the group the vaguer the count ("one of these 3 is evil")
        for size in ([4, 5] + ([3] if level >= 2 else []) + ([2] if level >= 3 else [])):
            for _ in range(3):
                group = tuple(sorted(rng.sample(others, min(size, len(others)))))
                out += [("among", group, k) for k in (range(0, 3) if size >= 4 else range(0, 2))]
        if level >= 2:
            for x in rng.sample(others, min(3, len(others))):
                claimed = g.record.claims.get(x)
                out += [("is", x, c) for c in dict.fromkeys([g.char[x], claimed or rng.choice(g.script_chars("T")),
                                                            rng.choice(g.script_chars("T") + g.script_chars("O"))])]
        if level >= 3:
            for size in [3] + ([2] if level >= 4 else []):
                for _ in range(3):
                    out.append(("demon_in", tuple(sorted(rng.sample([x for x in g.alive if x != p] or others,
                                                                   min(size, len(g.alive) - 1 or 1))))))
        return out

    def pair(self, g, p):
        holds = lambda c: _claim_holds(c, g.demon, g.evil, g.char, g.n)  # noqa: E731
        opts = self.options(g, p)
        true = [c for c in opts if holds(c)]
        false = [c for c in opts if not holds(c)]
        if g.falsified(p) and len(false) >= 2:  # a Vortox: both false (drunk or poisoned too)
            pair = g.rng.sample(false, 2)
        elif g.broken(p):  # anything: both true, both false
            pair = g.rng.sample(opts, 2)
        else:
            t = g.rng.choice(true)
            false = [c for c in false if c[:2] != t[:2]] or false  # (not the same statement, reworded)
            framing = [c for c in false if c[0] in ("demon_in", "among") and not any(
                x in g.evil for x in c[1])]
            f = g.rng.choice(framing) if framing and g.st.lean_evil() else g.rng.choice(false)
            pair = [t, f]
            g.rng.shuffle(pair)
        return tuple(pair)

    def fake_day(self, g, e):
        """An evil "Savant": two statements, one true to its story (its scapegoats as the evil
        team, the claims as the characters), one false to it."""
        fd, fe = g.evil_story_of(e)
        chars = [g.bluff_of.get(x) or g.record.claims.get(x) for x in range(g.n)]
        opts = [c for c in self.options(g, e) if c[0] != "is" or chars[c[1]]]
        holds = lambda c: _claim_holds(c, fd, fe, chars, g.n)  # noqa: E731
        true, false = [c for c in opts if holds(c)], [c for c in opts if not holds(c)]
        if true and false:
            pair = [g.rng.choice(true), g.rng.choice(false)]
            g.rng.shuffle(pair)
            g.announce(g.statement(self.name, e, tuple(pair), True))

    def is_true(self, g, st):
        a, b = (_claim_holds(c, g.demon, g.evil, g.char, g.n) for c in st.args)
        return a != b

    def sober_vector(self, ws, st, claims, latent=None):
        a, b = (_claim_vector(ws, c) for c in st.args)
        if a is None or b is None:
            return None  # (about characters: read through the Grimoires)
        return (a != b).astype(float)

    def grim_sober(self, G, st, latent=None):
        a, b = (_claim_grim(G, c) for c in st.args)
        return (a != b).astype(float)

    def grim_lie(self, G, st):
        """Under a Vortox: both false."""
        a, b = (_claim_grim(G, c) for c in st.args)
        return (~a & ~b).astype(float)

    def describe(self, st):
        return f"one is true: {_describe_claim(st.args[0])} / {_describe_claim(st.args[1])}"


# ================================================================ other scripts' info
class Knight(Info):
    """First night: learns 2 players who aren't the Demon."""
    name = "Knight"
    timing, confirms_good = "first_night", True
    first_night = 26
    base = 0.6

    def night(self, g, p):
        others = [x for x in range(g.n) if x != p]
        clear = [x for x in others if x not in g.demons and not ("D" in g.might_register(x) and g.st.lean_evil())]
        if len(clear) < 2:
            return
        natural = (tuple(sorted(g.rng.sample(clear, 2))), True)
        free = [natural, (tuple(sorted(g.rng.sample(others, 2))), True)]
        o = g.info_outcome(p, self.name, natural, [natural], free)
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        if g.night_no == 1:
            fd, _ = g.evil_story_of(e)
            others = [x for x in range(g.n) if x not in (e, fd)]
            g.hold(e, g.statement(self.name, e, tuple(sorted(g.rng.sample(others, 2))), True))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(demon not in st.args)

    def sober_vector(self, ws, st, claims, latent=None):
        return (~ws.is_demon[list(st.args)].any(axis=0)).astype(float)

    def grim_sober(self, G, st, latent=None):
        a = list(st.args)
        hit = (G.demon[:, None] == np.array(a)[None, :]).any(axis=1)
        recluse = G.may_register("D")[:, a].any(axis=1)  # (might register as the Demon)
        return np.where(hit, 0.0, np.where(recluse, 0.5, 1.0))

    def describe(self, st):
        return f"neither {P(st.args[0])} nor {P(st.args[1])} is the Demon"


class Noble(Info):
    """First night: learns 3 players, exactly 1 of whom is evil."""
    name = "Noble"
    timing, accuses = "first_night", True
    first_night = 26.5
    base = 0.4

    def night(self, g, p):
        evil = [x for x in range(g.n) if x != p and x in g.evil]
        good = [x for x in range(g.n) if x != p and x not in g.evil]
        if not evil or len(good) < 2:
            return
        natural = (tuple(sorted([g.rng.choice(evil)] + g.rng.sample(good, 2))), True)
        others = [x for x in range(g.n) if x != p]
        o = g.info_outcome(p, self.name, natural, [natural], [natural, (tuple(sorted(g.rng.sample(others, 3))), True)])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        if g.night_no == 1:
            _, fe = g.evil_story_of(e)
            goats = [x for x in fe if x != e] or [x for x in range(g.n) if x != e]
            rest = [x for x in range(g.n) if x != e and x not in fe]
            if len(rest) >= 2:
                g.hold(e, g.statement(self.name, e, tuple(sorted([g.rng.choice(goats)] + g.rng.sample(rest, 2))), True))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(sum(x in evil for x in st.args) == 1)

    def sober_vector(self, ws, st, claims, latent=None):
        return (ws.is_evil[list(st.args)].sum(axis=0) == 1).astype(float)

    def grim_sober(self, G, st, latent=None):
        a = list(st.args)
        lo = (G.evil & ~G.seems_good())[:, a].sum(axis=1)
        hi = (G.evil | G.seems_evil())[:, a].sum(axis=1)
        return ((lo <= 1) & (hi >= 1)).astype(float)

    def describe(self, st):
        return f"exactly one of {', '.join(P(x) for x in st.args)} is evil"


class Steward(Info):
    """First night: learns 1 good player."""
    name = "Steward"
    timing, confirms_good = "first_night", True
    first_night = 26.2
    base = 0.7

    def night(self, g, p):
        good = [x for x in range(g.n) if x != p and x not in g.evil]
        if not good:
            return
        natural = ((g.rng.choice(good),), True)
        others = [x for x in range(g.n) if x != p]
        o = g.info_outcome(p, self.name, natural, [natural], [natural, ((g.rng.choice(others),), True)])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        if g.night_no == 1:
            others = [x for x in range(g.n) if x != e]
            g.hold(e, g.statement(self.name, e, (g.rng.choice(others),), True))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(st.args[0] not in evil)

    def sober_vector(self, ws, st, claims, latent=None):
        return (~ws.is_evil[st.args[0]]).astype(float)

    def grim_sober(self, G, st, latent=None):
        x = st.args[0]
        spy = G.seems_good()[:, x]       # (might register as good)
        recluse = G.seems_evil()[:, x]   # (might register as evil)
        return np.where(G.evil[:, x], np.where(spy, 0.5, 0.0), np.where(recluse, 0.5, 1.0))

    def describe(self, st):
        return f"{P(st.args[0])} is good"


class Balloonist(Info):
    """Each night, learns a player of a different character type than last night's. [+0 or +1
    Outsider] A result names last night's player too: (last, tonight) - or (tonight,) on the
    first night."""
    name = "Balloonist"
    timing = "nightly"
    first_night, other_nights = 30, 45
    base = 0.75

    outsider_shifts = (0, 1)

    def night(self, g, p):
        last = g.state.get((self.name, p))
        others = [x for x in range(g.n) if x != p]
        fresh = [x for x in others if last is None or g.kind_of(x) != g.kind_of(last)] or others
        t = g.rng.choice(fresh)
        args = (t,) if last is None else (last, t)
        g.state[(self.name, p)] = t
        o = g.info_outcome(p, self.name, (args, True), [(args, True)],
                           [(args, True), ((g.rng.choice(others),) if last is None else (last, g.rng.choice(others)), True)])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        last = g.state.get((self.name, e))
        t = g.rng.choice([x for x in range(g.n) if x != e])
        g.state[(self.name, e)] = t
        g.hold(e, g.statement(self.name, e, (t,) if last is None else (last, t), True))

    def is_true(self, g, st):
        return len(st.args) < 2 or g.kind_of(st.args[0]) != g.kind_of(st.args[1])

    def grim_sober(self, G, st, latent=None):
        if len(st.args) < 2:
            return np.ones(G.K)
        a, b = st.args
        return (G.kind[:, a] != G.kind[:, b]).astype(float)

    def describe(self, st):
        return (f"{P(st.args[-1])}" if len(st.args) < 2 else
                f"{P(st.args[0])} and {P(st.args[1])} are different character types")


class Acrobat(Info):
    """Each night*, chooses a player: if they are or become drunk or poisoned tonight, the Acrobat
    dies. (It was an Outsider once; an older puzzle text: "if they are drunk or poisoned". The
    Drunk registers as drunk to it.) A result: (target,) and whether it lived."""
    name = "Acrobat"
    timing = "nightly"
    other_nights = 31
    binary = vortox_proof = True  # (living or dying isn't information the Storyteller gives)
    broken_value = True  # (drunk or poisoned itself, it lives)
    liar_says = True  # (a liar always lives)

    def night(self, g, p):
        others = [x for x in g.alive if x != p]
        if not others or g.night_no < 2:
            return
        t = g.rng.choice(others)
        dies = g.broken(t) and not g.broken(p)
        g.deliver(p, g.statement(self.name, p, (t,), not dies))
        if dies:
            g.kill(p, "ability")

    def is_true(self, g, st):
        return st.value != g.broken(st.args[0])

    def grim_sober(self, G, st, latent=None):
        drunk = (G.drunk == st.args[0]).astype(float)  # (poisonings: the logic's, not this check's)
        return 1 - drunk if st.value else drunk

    def grim_night_deaths(self, G, k, holder, night, ctx):
        if night < 2:
            return set(), set(), 0, 0
        st = self.own_report(ctx, holder, night)
        return self.self_kill(ctx, holder, st, st is not None and G.drunk[k] == st.args[0])

    def describe(self, st):
        return f"chose {P(st.args[0])} and {'lived' if st.value else 'died'}"


# ================================================================ Midnight Oasis (experimental)
class Amnesiac(Info):
    """Doesn't know its ability; each day it privately guesses. (Simplified: each day alive, a
    10% chance it guesses right - and so learns exactly one Minion and one good player.)"""
    name = "Amnesiac"
    by_day = True
    timing = "once"
    accuses = confirms_good = True

    def day_start(self, g):
        for p in sorted(g.alive):
            if (g.thinks[p] != self.name and g.bluff_of.get(p) != self.name) or (self.name, p) in g.used:
                continue
            if g.rng.random() >= 0.1:
                continue
            g.used.add((self.name, p))
            if g.plays_evil(p):  # (a bluffer: a scapegoat as the Minion, a teammate as good)
                others = [x for x in g.alive if x != p and x not in g.teammates(p)]
                mates = [x for x in g.teammates(p) if x != p]
                if others:
                    g.hold(p, g.statement(self.name, p, (g.rng.choice(others), g.rng.choice(mates or others)), True))
                continue
            minions = [x for x in range(g.n) if g.kind_of(x) == "M"]
            good = [x for x in range(g.n) if x != p and x not in g.evil]
            if not minions or not good:
                continue
            natural = ((g.rng.choice(minions), g.rng.choice(good)), True)
            anyone = [x for x in range(g.n) if x != p]
            free = [((a, b), True) for a in anyone for b in anyone if a != b]
            o = g.info_outcome(p, self.name, natural, [natural], g.rng.sample(free, min(6, len(free))))
            g.deliver(p, g.statement(self.name, p, o[0], True))
        return None

    def is_true(self, g, st):
        m, x = st.args
        return g.kind_of(m) == "M" and x not in g.evil

    def grim_sober(self, G, st, latent=None):
        m, x = st.args
        return ((G.kind[:, m] == "M") & ~G.evil[:, x]).astype(float)

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        a, b = st.args
        return float(a in evil and a != demon and b not in evil)

    def sober_vector(self, ws, st, claims, latent=None):
        a, b = st.args
        return (ws.is_evil[a] & ~ws.is_demon[a] & ~ws.is_evil[b]).astype(float)

    def describe(self, st):
        return f"guessed their ability: {P(st.args[0])} is a Minion, {P(st.args[1])} is good"


class Fisherman(Info):
    """Once per game, by day, asks the Storyteller for advice. (Simplified: learns that one of
    two players is the Demon - on day 2 or 3.)"""
    name = "Fisherman"
    by_day = True
    timing = "once"
    accuses = True

    def day_start(self, g):
        for p in sorted(g.alive):
            if (g.thinks[p] != self.name and g.bluff_of.get(p) != self.name) or (self.name, p) in g.used:
                continue
            if g.day < 2 or (g.day == 2 and g.rng.random() < 0.5):
                continue
            g.used.add((self.name, p))
            others = [x for x in g.alive if x != p]
            if len(others) < 2:
                continue
            if g.plays_evil(p):
                good = [x for x in others if x not in g.teammates(p)]
                g.hold(p, g.statement(self.name, p, tuple(sorted(g.rng.sample(good if len(good) >= 2 else others, 2))), True))
                continue
            demon = g.demon
            other = g.rng.choice([x for x in others if x != demon] or others)
            natural = (tuple(sorted((demon, other))), True)
            notd = [x for x in others if x != demon]
            free = [(tuple(sorted(g.rng.sample(notd, 2))), True) for _ in range(3)] if len(notd) >= 2 else []
            o = g.info_outcome(p, self.name, natural, [natural], free + [natural])
            g.deliver(p, g.statement(self.name, p, o[0], True))
        return None

    def is_true(self, g, st):
        return g.demon in st.args

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(demon in st.args)

    def sober_vector(self, ws, st, claims, latent=None):
        return ws.is_demon[list(st.args)].any(axis=0).astype(float)

    def describe(self, st):
        return f"the Fisherman's advice: one of {P(st.args[0])}, {P(st.args[1])} is the Demon"


# ================================================================ more Townsfolk
class Shugenja(Info):
    """First night: learns whether its closest evil player is clockwise (+1: the next seat up) or
    anti-clockwise (-1) - if equidistant, either. A result: (direction,)."""
    name = "Shugenja"
    timing, accuses, binary = "first_night", True, True
    first_night = 26.7

    @staticmethod
    def ways(p, evil, n):
        """The directions the closest of `evil` lies from seat p: {1}, {-1}, or both if equidistant."""
        cw = min(((x - p) % n for x in evil if x != p), default=None)
        if cw is None:
            return {1, -1}
        ccw = min((p - x) % n for x in evil if x != p)
        return {1} if cw < ccw else {-1} if ccw < cw else {1, -1}

    def night(self, g, p):
        good_looking = {x for x in g.evil if g.might_register(x) & {"T", "O"}}  # (a Spy)
        evil_looking = {x for x in range(g.n) if x not in g.evil and g.might_register(x) & {"M", "D"}}  # (a Recluse)
        true = self.ways(p, g.evil, g.n)
        sober = true | self.ways(p, g.evil - good_looking, g.n) | self.ways(p, g.evil | evil_looking, g.n)
        natural = ((g.rng.choice(sorted(true)),), True)
        o = g.info_outcome(p, self.name, natural, [((d,), True) for d in sorted(sober)], [((1,), True), ((-1,), True)])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        if g.night_no == 1:
            _, fe = g.evil_story_of(e)
            ways = self.ways(e, {x for x in fe if x != e}, g.n) if len(fe - {e}) else {1, -1}
            g.hold(e, g.statement(self.name, e, (g.rng.choice(sorted(ways)),), True))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(st.args[0] in self.ways(st.speaker, evil, n))

    def _fits(self, evil, p, d, n):
        """For each row of `evil` (rows x n): does direction d fit its closest evil player?"""
        seats = np.arange(n)
        cw = np.where(evil & (seats != p), (seats - p) % n, n).min(axis=-1)
        ccw = np.where(evil & (seats != p), (p - seats) % n, n).min(axis=-1)
        return (cw == ccw) | ((cw < ccw) if d == 1 else (ccw < cw))

    def sober_vector(self, ws, st, claims, latent=None):
        return self._fits(ws.is_evil.T, st.speaker, st.args[0], ws.n).astype(float)

    def grim_sober(self, G, st, latent=None):
        p, d = st.speaker, st.args[0]
        true = self._fits(G.evil, p, d, G.n)
        either = self._fits(G.evil & ~G.seems_good(), p, d, G.n) | self._fits(G.evil | G.seems_evil(), p, d, G.n)
        return np.where(true, 1.0, np.where(either, 0.5, 0.0))

    def describe(self, st):
        return f"the closest evil player is {'clockwise' if st.args[0] == 1 else 'anti-clockwise'}"


class King(Info):
    """Each night, if the dead equal or outnumber the living, learns 1 alive character. The Demon
    knows who the King is. A result: (character,)."""
    name = "King"
    timing, accuses = "nightly", True
    other_nights = 44.6
    base = 0.3

    def setup(self, g):
        for x in g.holders(self.name):
            g.evil_known[x] = self.name  # (the Demon's told - and tells its team)

    def kill_value(self, g, p=None):
        v = super().kill_value(g, p)
        if any(c.name == "Choirboy" for c in g.script):
            v -= 3.0  # (a Choirboy may be in play: killing the King shows it the Demon)
        return v

    @staticmethod
    def due(n, n_alive):
        return n - n_alive >= n_alive

    def wake_chance(self, night):
        return 0.0 if night <= 1 else 0.4  # (only once the dead outnumber the living)

    def wakes(self, g, p):
        leviathan = any(c in g.char for c in ("Leviathan", "Riot")) and len(g.alive) < g.n  # (jinxes: anyone dead)
        return g.active(p) and (self.due(g.n, len(g.alive)) or leviathan)

    def night(self, g, p):
        alive = sorted(g.alive)
        sober = [((c,), True) for x in alive for c, _ in g.shown_as(x)]
        natural = ((g.char[g.rng.choice(alive)],), True)
        free = sober + [((c.name,), True) for c in g.script if c.kind in "TOMD"]
        o = g.info_outcome(p, self.name, natural, sober, free)
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        if g.night_no >= 2 and self.due(g.n, len(g.alive)):
            said = [g.record.claims[x] for x in g.alive if x != e and g.record.claims.get(x)]
            if said:
                g.hold(e, g.statement(self.name, e, (g.rng.choice(said),), True))

    def is_true(self, g, st):
        return any(g.char[x] == st.args[0] for x in g.alive)

    def could_wake(self, rec, st):
        if rec is None or getattr(rec, "death_window", None) is None:
            return True
        dw = np.asarray(rec.death_window)
        if any(f.kind == "Leviathan" for f in getattr(rec, "_facts", {}).values()):  # (jinx: anyone dead)
            return bool((dw <= st.window + 0.5).any())
        return self.due(len(dw), int((dw > st.window + 0.5).sum()))

    def grim_sober(self, G, st, latent=None):
        c = st.args[0]
        if c not in G.code:
            return np.zeros(G.K)
        alive = G.alive_at(st.window + 0.5)
        hit = (G.is_(c) & alive[None, :]).any(axis=1)
        kind = REGISTRY[c].kind
        kinds = sum(1 for x in G.names if (REGISTRY[x].kind in "MD") == (kind in "MD"))
        other = G.may_register(kind)  # (registering as the other side)
        might = (other & alive[None, :]).any(axis=1)
        return np.where(hit, 1.0, np.where(might, 1.0 / max(kinds, 1), 0.0))

    def describe(self, st):
        return f"a living player is the {st.args[0]}"


class Choirboy(Info):
    """If the Demon kills the King, learns which player is the Demon. [+the King] A result:
    (the Demon's seat,)."""
    name = "Choirboy"
    accuses = True
    other_nights = 44.7
    base = 0.2
    brings = "King"

    def wake_chance(self, night):
        return 0.0 if night <= 1 else 0.1  # (only the night the Demon kills the King)

    @staticmethod
    def king_killed(g):
        return any(g.char[x] == "King" and x in g.state.get("demon_killed", ()) for x in g.died_tonight)

    def wakes(self, g, p):
        return g.active(p) and self.king_killed(g)

    def night(self, g, p):
        demons = sorted(g.demons)
        sober = [((x,), True) for x in range(g.n) if x in g.demons or "D" in g.might_register(x)]
        natural = ((demons[0],), True) if demons else sober[0]
        o = g.info_outcome(p, self.name, natural, sober, [((x,), True) for x in range(g.n) if x != p])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        if any(g.record.claims.get(x) == "King" for x in g.died_tonight):
            fd, _ = g.evil_story_of(e)
            g.hold(e, g.statement(self.name, e, (fd,), True))

    def is_true(self, g, st):
        return st.args[0] in g.demons

    def could_wake(self, rec, st):
        if rec is None or getattr(rec, "death_window", None) is None:
            return True
        return any(x in rec.night_killed and rec.death_window[x] == st.window + 0.5 for x in range(len(rec.death_window)))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(demon == st.args[0])

    def sober_vector(self, ws, st, claims, latent=None):
        return ws.is_demon[st.args[0]].astype(float)

    def grim_sober(self, G, st, latent=None):
        x = st.args[0]
        out = np.where(G.demon == x, 1.0, np.where(G.may_register("D")[:, x], 0.5, 0.0))
        rec = getattr(G, "rec", None)
        if rec is not None and G.death_window is not None:  # (the King died that night)
            killed = np.array([y in rec.night_killed and G.death_window[y] == st.window + 0.5 for y in range(G.n)])
            out = out * (G.is_("King") & killed[None, :]).any(axis=1)
        return out

    def describe(self, st):
        return f"{P(st.args[0])} is the Demon (the King was killed)"


class Pixie(Info):
    """Starts knowing 1 in-play Townsfolk. If it was "mad" that it was that character - claiming
    it, through the real one's dispute - it gains their ability when they die. (The Storyteller
    shows a valuable one; the Pixie mostly claims it - and says what it is only once it's on the
    block, or to save that Townsfolk in an endgame, giving up the madness.) A result: (character,)."""
    name = "Pixie"
    timing = "first_night"
    first_night = 26.8
    misclaims = 0.8
    base = 0.6
    keeps_cover = True

    def night(self, g, p):
        real = sorted({g.char[x] for x in range(g.n) if x != p and g.kind_of(x) == "T" and g.char[x] != self.name})
        spy = [c for c in g.script_chars("T") if c != self.name] if any("T" in g.might_register(x) and g.kind_of(x) != "T"
                                                                       for x in range(g.n)) else []
        if not real:
            return None
        natural = ((max(real, key=lambda c: (REGISTRY[c].kill_value(g), g.rng.random())),), True)
        sober = [((c,), True) for c in real] + [((c,), True) for c in spy if c not in real]
        o = g.info_outcome(p, self.name, natural, sober, [((c,), True) for c in g.script_chars("T") if c != self.name])
        g.state[(self.name, p)] = o[0][0]
        g.deliver(p, g.statement(self.name, p, o[0], True))
        return None

    def cover_claim(self, g, p):
        return g.state.get((self.name, p))  # (mad that it's the one it was shown)

    def on_nominated(self, g, nominator, nominee):
        """Endgame: its Townsfolk nominated with 5 or fewer alive - it drops the act, so the town
        doesn't execute the real one over the double claim."""
        if len(g.alive) > 5:
            return False
        for p in sorted(g.alive & set(g.bait)):
            shown = g.state.get((self.name, p))
            if g.char[p] == self.name and shown is not None and g.char[nominee] == shown and not g.plays_evil(p):
                g.reveal(p, "to save its Townsfolk")
        return False

    def after_death(self, g, holder, p, cause):
        shown = g.state.get((self.name, holder))
        if g.char[holder] != self.name or holder not in g.alive or holder in g.gained or shown is None \
                or g.char[p] != shown or g.record.claims.get(holder) != shown or g.broken(holder):
            return
        g.gained[holder] = g.thinks[holder] = shown
        g.log(f"  The Pixie {g.name(holder)} was mad it's the {shown}: it has their ability now.")

    def fake(self, g, e):
        if g.night_no == 1:
            mates = [g.bluff_of[x] for x in g.teammates(e) if x != e and g.bluff_of.get(x) in g.script_chars("T")]
            c = g.rng.choice(mates or [c for c in g.script_chars("T") if c != self.name])
            g.hold(e, g.statement(self.name, e, (c,), True))

    def is_true(self, g, st):
        return st.args[0] in g.setup_char

    def grim_sober(self, G, st, latent=None):
        c = st.args[0]
        if c not in G.code or REGISTRY[c].kind != "T":
            return np.zeros(G.K)
        townsfolk = sum(1 for x in G.names if REGISTRY[x].kind == "T")
        return np.where(G.has(c), 1.0, G.has("Spy") / max(townsfolk, 1))  # (a Spy registering as one)

    def judged_at(self, st):
        return 1

    def describe(self, st):
        return f"the {st.args[0]} is in play"


class General(Info):
    """Each night, learns which alignment the Storyteller believes is winning: good, evil or
    neither (here: good wins from here over 60% of the time, by the Storyteller's whole view;
    under 40%, evil). A result: ("good" | "evil" | "neither",) - a reading of the game, not of
    who's who: it fits every world."""
    name = "General"
    timing = "nightly"
    first_night, other_nights = 45.5, 52.5
    vortox_proof = True  # (an opinion: nothing to falsify)

    def night(self, g, p):
        from ..outlook import win_chance
        w = win_chance(g, "truth")
        natural = (("good" if w > 0.6 else "evil" if w < 0.4 else "neither",), True)
        o = g.info_outcome(p, self.name, natural, [natural], [((v,), True) for v in ("good", "evil", "neither")])
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def fake(self, g, e):
        g.hold(e, g.statement(self.name, e, (g.rng.choice(("good", "neither")),), True))

    def is_true(self, g, st):
        return True

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return 1.0

    def sober_vector(self, ws, st, claims, latent=None):
        return np.ones(ws.is_demon.shape[1])

    def grim_sober(self, G, st, latent=None):
        return np.ones(G.K)

    def describe(self, st):
        return f"the Storyteller thinks {st.args[0]} is winning"


class HighPriestess(Info):
    """Each night, learns which player the Storyteller believes it should talk to most (here:
    while good is behind, now and then an evil player - else a good player whose information the
    town hasn't heard, or anyone good); it talks with them privately the next day. A result:
    (player,) - a pointer, not a reading: it fits every world."""
    name = "High Priestess"
    timing = "nightly"
    first_night, other_nights = 45.6, 52.6
    vortox_proof = True

    def night(self, g, p):
        from ..outlook import win_chance
        others = [x for x in range(g.n) if x != p]
        evil = [x for x in others if x in g.evil and x in g.alive]
        quiet = [x for x in others if x not in g.evil and x in g.alive and (x in g.hidden or g.pending[x])]
        good = [x for x in others if x not in g.evil and x in g.alive] or others
        if evil and win_chance(g, "truth") < 0.5 and g.rng.random() < 0.5:
            t = g.rng.choice(evil)
        else:
            t = g.rng.choice(quiet or good)
        o = g.info_outcome(p, self.name, ((t,), True), [((t,), True)], [((x,), True) for x in others])
        g.state[(self.name, p)] = o[0][0]
        g.deliver(p, g.statement(self.name, p, o[0], True))

    def day_start(self, g):
        for p in sorted(g.alive):
            t = g.state.pop((self.name, p), None)
            if t is not None and t in g.alive and g.thinks[p] == self.name:
                g.converse(p, t)
        return None

    def fake(self, g, e):
        others = [x for x in g.alive if x != e]
        if others:
            g.hold(e, g.statement(self.name, e, (g.rng.choice(others),), True))

    def is_true(self, g, st):
        return True

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return 1.0

    def sober_vector(self, ws, st, claims, latent=None):
        return np.ones(ws.is_demon.shape[1])

    def grim_sober(self, G, st, latent=None):
        return np.ones(G.K)

    def describe(self, st):
        return f"should talk to {P(st.args[0])}"


class VillageIdiot(Info):
    """Each night, chooses a player: learns their alignment. [+0 to +2 Village Idiots, 1 of the
    extras drunk - here the Storyteller always adds none.] A result: (player,), value: evil?"""
    name = "Village Idiot"
    timing, accuses, binary = "nightly", True, True
    first_night, other_nights = 33.5, 41.5

    def night(self, g, p):
        nb = g.know(p) or g.room
        p_demon, p_evil = nb.beliefs()
        cands = [x for x in g.alive if x != p]
        if not cands:
            return None
        t = g._argmax(cands, lambda x: p_evil[x] * (1 - p_evil[x]) + 0.05 * g.rng.random())  # (the least sure)
        natural = ((t,), t in g.evil)
        kinds = g.might_register(t)  # (a Spy, a Recluse: either)
        sober = [((t,), v) for v in {t in g.evil, bool(kinds & {"M", "D"}), not kinds & {"T", "O"}}]
        o = g.info_outcome(p, self.name, natural, sober, [((t,), True), ((t,), False)])
        g.deliver(p, g.statement(self.name, p, o[0], o[1]))
        return None

    def fake(self, g, e):
        _, fe = g.evil_story_of(e)
        cands = [x for x in g.alive if x != e]
        if cands:
            t = g.rng.choice(cands)
            g.hold(e, g.statement(self.name, e, (t,), t in fe and t not in g.teammates(e)))

    def is_true(self, g, st):
        return (st.args[0] in g.evil) == st.value

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float((st.args[0] in evil) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        e = ws.is_evil[st.args[0]]
        return (e if st.value else ~e).astype(float)

    def grim_sober(self, G, st, latent=None):
        x = st.args[0]
        evil = G.evil[:, x]
        other = G.seems_good()[:, x] | G.seems_evil()[:, x]  # (might register as the other side)
        hit = evil if st.value else ~evil
        return np.where(hit, 1.0, np.where(other, 0.5, 0.0))

    def describe(self, st):
        return f"{P(st.args[0])} is {'evil' if st.value else 'good'}"


class BountyHunter(Info):
    """Starts knowing 1 evil player; if the player it knows dies, it learns another evil player
    that night. [1 Townsfolk is evil: it knows only that - the team doesn't know it either - and
    claims what it is.] A result: (player,)."""
    name = "Bounty Hunter"
    timing, accuses = "first_night", True
    first_night, other_nights = 26.9, 44.9
    base = 0.3

    def setup(self, g):
        if self.name not in g.char:
            return
        townsfolk = [x for x in range(g.n) if g.kind_of(x) == "T" and x not in g.evil and g.char[x] != self.name]
        if townsfolk:
            turn_evil(g, g.rng.choice(townsfolk))

    def wake_chance(self, night):
        return 1.0 if night <= 1 else 0.2  # (again only after the one it knows dies)

    def wakes(self, g, p):  # (its first night as it - a Philosopher's too - and after the one it knows dies)
        known = g.state.get((self.name, p))
        return g.active(p) and ((self.name, p) not in g.state or (known is not None and known not in g.alive))

    def night(self, g, p):
        seen = g.state.setdefault((self.name, "seen", p), set())
        evil = [x for x in g.alive if x in g.evil and x != p and x not in seen]
        if not evil:
            g.state[(self.name, p)] = None if g.night_no == 1 else g.state.get((self.name, p))
            return None
        t = g.rng.choice(evil)
        sober = [((x,), True) for x in evil] + [((x,), True) for x in g.alive
                                                 if x not in g.evil and x != p and g.might_register(x) & {"M", "D"}]
        o = g.info_outcome(p, self.name, ((t,), True), sober, [((x,), True) for x in g.alive if x != p])
        g.state[(self.name, p)] = o[0][0]
        seen.add(o[0][0])
        g.deliver(p, g.statement(self.name, p, o[0], True))
        return None

    def fake(self, g, e):
        known = g.state.get((self.name, e))
        if g.night_no == 1 or (known is not None and known not in g.alive):
            _, fe = g.evil_story_of(e)
            goats = [x for x in fe if x != e and x in g.alive and x not in g.teammates(e)]
            if goats:
                t = g.rng.choice(goats)
                g.state[(self.name, e)] = t
                g.hold(e, g.statement(self.name, e, (t,), True))

    def grim_night(self, run, holder, night):
        """The setup's evil Townsfolk: one of the Townsfolk (the one it named, likeliest) turned evil
        before anything happened - nobody's told."""
        if night != 1 or holder in run.evil or run.char[holder] != self.name or ("evil townsfolk",) in run.done:
            return []
        good = [x for x in range(len(run.char)) if x not in run.evil and x != holder and REGISTRY[run.char[x]].kind == "T"]
        if not good:
            return []
        said = run.seen.result(holder, self.name, 1)
        named = said.args[0] if said is not None and said.args[0] in good else None

        def turn(r, x):
            r.become(night, x, r.char[x], evil=True)
            r.done.add(("evil townsfolk",))
        return [((0.5 if x == named else 0.5 / len(good)) if named is not None else 1 / len(good),
                 lambda r, x=x: turn(r, x)) for x in good]

    def is_true(self, g, st):
        return st.args[0] in g.evil

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(st.args[0] in evil)

    def sober_vector(self, ws, st, claims, latent=None):
        return ws.is_evil[st.args[0]].astype(float)

    def grim_sober(self, G, st, latent=None):
        x = st.args[0]
        return np.where(G.evil[:, x], np.where(G.seems_good()[:, x], 0.5, 1.0), np.where(G.seems_evil()[:, x], 0.5, 0.0))

    def describe(self, st):
        return f"{P(st.args[0])} is evil"


def turn_evil(g, x):
    """x, good, is evil now (a Bounty Hunter's Townsfolk; a Philosopher that took its ability - a
    jinx): it knows only that; the team doesn't know it."""
    g.realign(x, "evil")
    g.log(f"  {g.name(x)} is evil (a Bounty Hunter's Townsfolk).")


# ================================================================ Fall of Rome
def _either_evil(G, seats, value, window=None):
    """K: P(a working ability says `value` to "is either of `seats` evil?") - registration allowed
    (a Spy, a Glykon may seem good; a Recluse, a Bad Omen evil; a Glykon's nominee that night, the
    other side): either answer, half the time."""
    from ..grimoire import flipped
    seats = list(seats)
    flip = flipped(G, window) if window is not None else np.zeros((G.K, G.n), dtype=bool)
    can_yes = (G.evil | G.seems_evil() | flip)[:, seats].any(axis=1)
    can_no = ~(G.evil & ~G.seems_good() & ~flip)[:, seats].any(axis=1)
    mine, other = (can_yes, can_no) if value else (can_no, can_yes)
    return np.where(mine, np.where(other, 0.5, 1.0), 0.0)


def _evil_count(G, seats, value, window=None):
    """K: P(a working ability counts `value` evil among `seats`), registration allowed (and a
    Glykon's nominee that night, either side)."""
    from ..grimoire import flipped
    seats = list(seats)
    if not seats:
        return np.full(G.K, float(value == 0))
    flip = flipped(G, window) if window is not None else np.zeros((G.K, G.n), dtype=bool)
    lo = (G.evil & ~G.seems_good() & ~flip)[:, seats].sum(axis=1)
    hi = (G.evil | G.seems_evil() | flip)[:, seats].sum(axis=1)
    return np.where((value >= lo) & (value <= hi), 1.0 / (hi - lo + 1), 0.0)


class Mortician(Info):
    """Each night*, if a player died by execution today, learns whether either of their living
    neighbours is evil. A result: (executee, a, b), value: either evil?"""
    name = "Mortician"
    timing, accuses, binary = "nightly", True, True
    other_nights = 44.5

    def night(self, g, p):
        x = g.executed_today
        if x is None or g.night_no < 2:
            return None
        nb = tuple(g.alive_neighbours(x))
        if len(nb) < 2:
            return None
        natural = ((x,) + nb, any(y in g.evil for y in nb))
        sober = sorted({((x,) + nb, any(y in e for y in nb)) for e, _ in g.registrations(nb)})
        o = g.info_outcome(p, self.name, natural, sober, [((x,) + nb, True), ((x,) + nb, False)])
        g.deliver(p, g.statement(self.name, p, o[0], o[1]))
        return None

    def fake(self, g, e):
        x = g.executed_today
        if x is None or g.night_no < 2:
            return
        nb = tuple(g.alive_neighbours(x))
        if len(nb) < 2:
            return
        _, fe = g.evil_story_of(e)
        story = any(y in fe and y not in g.teammates(e) for y in nb)
        true = any(y in g.teammates(e) for y in nb) if g.knows_team else None
        g.hold(e, g.statement(self.name, e, (x,) + nb, self.fake_value(g, story, true, (False, True))))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(any(y in evil for y in st.args[1:]) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        E = ws.is_evil
        return ((E[st.args[1]] | E[st.args[2]]) == st.value).astype(float)

    def grim_sober(self, G, st, latent=None):
        return _either_evil(G, st.args[1:], st.value, st.window)

    def describe(self, st):
        return f"{P(st.args[0])} executed: {'an evil' if st.value else 'no evil'} neighbour among {P(st.args[1])}, {P(st.args[2])}"


class Sculptor(Info):
    """Starts knowing a player (the Storyteller's pick); each night*, learns the alignment of their
    most recent nomination. A result: (sculpture, nominee) - nominee None on the first night (just
    who it is) - value: evil?"""
    name = "Sculptor"
    timing, accuses, binary = "nightly", True, True
    first_night, other_nights = 41.2, 45.2

    @staticmethod
    def last_nominee(g, s):
        return next((t for d, n, t in reversed(g.state.get("nomination_log", ())) if n == s), None)

    def night(self, g, p):
        if g.night_no == 1 or ("sculpture", p) not in g.state:
            s = g.state.setdefault(("sculpture", p), g.rng.choice([y for y in range(g.n) if y != p]))
            g.deliver(p, g.statement(self.name, p, (s, None), True))
            return None
        s = g.state[("sculpture", p)]
        t = self.last_nominee(g, s)
        if t is None:
            return None
        natural = ((s, t), t in g.evil)
        sober = sorted({((s, t), t in e) for e, _ in g.registrations((t,))})
        o = g.info_outcome(p, self.name, natural, sober, [((s, t), True), ((s, t), False)])
        g.deliver(p, g.statement(self.name, p, o[0], o[1]))
        return None

    def fake(self, g, e):
        if g.night_no == 1:
            g.state[("sculpture", e)] = s = g.rng.choice([y for y in range(g.n) if y != e])
            g.hold(e, g.statement(self.name, e, (s, None), True))
            return
        s = g.state.get(("sculpture", e))
        t = self.last_nominee(g, s) if s is not None else None
        if t is None:
            return
        _, fe = g.evil_story_of(e)
        true = t in g.teammates(e) if g.knows_team else None
        g.hold(e, g.statement(self.name, e, (s, t), self.fake_value(g, t in fe and t not in g.teammates(e), true, (False, True))))

    def is_true(self, g, st):
        return st.args[1] is None or (st.args[1] in g.evil) == st.value

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return 1.0 if st.args[1] is None else float((st.args[1] in evil) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        if st.args[1] is None:
            return np.ones(ws.size)
        e = ws.is_evil[st.args[1]]
        return (e if st.value else ~e).astype(float)

    def grim_sober(self, G, st, latent=None):
        return np.ones(G.K) if st.args[1] is None else _either_evil(G, (st.args[1],), st.value, st.window)

    def describe(self, st):
        s, t = st.args
        return f"sculpture {P(s)}" if t is None else f"{P(s)} nominated {P(t)}: {'evil' if st.value else 'good'}"


class Trumpeter(Info):
    """Each night*, learns how many evil players publicly claimed to be Spartacus today. A result:
    (the claimants), value: how many evil."""
    name = "Trumpeter"
    timing, accuses = "nightly", True
    other_nights = 44.2
    counts_spartacus = True

    def night(self, g, p):
        if g.night_no < 2:
            return None
        c = tuple(sorted(g.state.get("spartacus", {}).get(g.day, ())))
        natural = (c, sum(x in g.evil for x in c))
        sober = sorted({(c, sum(x in e for x in c)) for e, _ in g.registrations(c)})
        o = g.info_outcome(p, self.name, natural, sober, [(c, v) for v in range(len(c) + 1)])
        g.deliver(p, g.statement(self.name, p, c, o[1]))
        return None

    def fake(self, g, e):
        if g.night_no < 2:
            return
        c = tuple(sorted(g.state.get("spartacus", {}).get(g.day, ())))
        _, fe = g.evil_story_of(e)
        story = sum(x in fe and x not in g.teammates(e) for x in c)
        true = sum(x in g.teammates(e) for x in c) if g.knows_team else None
        g.hold(e, g.statement(self.name, e, c, self.fake_value(g, story, true, tuple(range(len(c) + 1)))))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(sum(x in evil for x in st.args) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        if not st.args:
            return np.full(ws.size, float(st.value == 0))
        return (ws.is_evil[list(st.args)].sum(axis=0) == st.value).astype(float)

    def grim_sober(self, G, st, latent=None):
        return _evil_count(G, st.args, st.value, st.window)

    def describe(self, st):
        return f"{st.value} evil among today's Spartacus claimants"


class VestalVirgin(Info):
    """Starts knowing 1 good and 1 evil character, 1 of which is in play; when that one's player
    dies, that night, learns another such pair. A result: (good, evil), value True."""
    name = "Vestal Virgin"
    timing, confirms_good = "first_night", True
    first_night, other_nights = 41.4, 45.4

    def night(self, g, p):
        held = g.state.get(("vestal", p))
        if g.night_no > 1 and not (held is not None and held not in g.alive and ("vestal seen", p, held) not in g.used):
            return None
        if held is not None:
            g.used.add(("vestal seen", p, held))
        goods = [c.name for c in g.script if c.kind in "TO" and c.seated]
        evils = [c.name for c in g.script if c.kind in "MD" and c.seated]
        living = [x for x in g.alive if x != p]
        pairs = [((g.char[x], e), x) for x in living if g.char[x] in goods for e in evils if e not in g.char] + \
                [((gd, g.char[x]), x) for x in living if g.char[x] in evils for gd in goods if gd not in g.char]
        if not pairs:
            return None
        o, x = g.rng.choice(pairs)
        opts = sorted({(pr, True) for pr, _ in pairs})
        out = g.info_outcome(p, self.name, (o, True), opts, opts + [((gd, e), True) for gd in goods[:4] for e in evils])
        shown = [y for y in living if g.char[y] in out[0]]  # (whoever holds the in-play one of the pair shown)
        g.state[("vestal", p)] = shown[0] if shown else x
        g.deliver(p, g.statement(self.name, p, out[0], True))
        return None

    def fake(self, g, e):
        if g.night_no != 1:
            return
        mates = [g.bluff_of.get(x) for x in g.teammates(e) if g.bluff_of.get(x)]
        goods = mates or [c.name for c in g.script if c.kind == "T"]
        evils = [c.name for c in g.script if c.kind in "MD" and c.seated and c.name not in g.char]
        if evils:
            g.hold(e, g.statement(self.name, e, (g.rng.choice(goods), g.rng.choice(evils)), True))

    def is_true(self, g, st):
        a, b = st.args
        return (a in g.char) != (b in g.char)

    def grim_sober(self, G, st, latent=None):
        a, b = st.args
        return (G.has(a) != G.has(b)).astype(float)

    def describe(self, st):
        return f"one of {st.args[0]}, {st.args[1]} is in play"


class Merchant(Info):
    """Once per game, at night*, may learn the characters of the players that have nominated them
    (shown shuffled). It asks once two or more have. A result: (nominators, characters)."""
    name = "Merchant"
    timing = "once"
    other_nights = 45.6

    @staticmethod
    def nominators(g, p):
        return tuple(sorted({n for d, n, t in g.state.get("nomination_log", ()) if t == p and n != p}))

    def night(self, g, p):
        if (self.name, p) in g.used or g.night_no < 2:
            return None
        noms = self.nominators(g, p)
        if len(noms) < 2:
            return None
        g.used.add((self.name, p))
        shown = tuple(sorted(g.character(x).shown_as(g, x)[0][0] for x in noms))
        fake = tuple(sorted(g.rng.choice(g.good_chars()) for _ in noms))
        o = g.info_outcome(p, self.name, ((noms, shown), True), [((noms, shown), True)], [((noms, shown), True), ((noms, fake), True)])
        g.deliver(p, g.statement(self.name, p, o[0], True))
        return None

    def fake(self, g, e):
        if (self.name, e) in g.used:
            return
        noms = self.nominators(g, e)
        if len(noms) < 2:
            return
        g.used.add((self.name, e))
        _, fe = g.evil_story_of(e)
        chars = tuple(sorted((g.rng.choice(g.script_chars("M")) if x in fe and x not in g.teammates(e)
                              else (g.bluff_of.get(x) if x in g.teammates(e) else g.record.claims.get(x))) or
                             g.rng.choice(g.good_chars()) for x in noms))
        g.hold(e, g.statement(self.name, e, (noms, chars), True))

    def is_true(self, g, st):
        noms, chars = st.args
        return tuple(sorted(g.char[x] for x in noms)) == tuple(chars)

    def grim_sober(self, G, st, latent=None):
        noms, chars = st.args
        codes = [G.code.get(c, -1) for c in chars]
        exact = (np.sort(G.char[:, list(noms)], axis=1) == np.sort(np.array(codes))[None, :]).all(axis=1)
        odd = (G.seems_good() | G.seems_evil())[:, list(noms)].any(axis=1)  # (a Spy may be shown as anything good)
        return np.where(exact, 1.0, np.where(odd, 0.2, 0.0))

    def describe(self, st):
        return f"nominators {', '.join(P(x) for x in st.args[0])} are {', '.join(st.args[1])}"


class Actor(Info):
    """Once per game, by day, publicly guesses 3 players' character types (not themself, one guess
    per type); that night, learns how many were right. A result: ((player, type) x3), value."""
    name = "Actor"
    timing = "once"
    other_nights = 45.8

    def guesses(self, g, p):
        """Its most confident read of each type: the top Demon suspect, a likely Minion, the most
        trusted Townsfolk claimant (registration aside)."""
        nb = g.know(p) or g.room
        p_demon, p_evil = nb.beliefs()
        others = [x for x in g.alive if x != p]
        if len(others) < 3:
            return None
        d = max(others, key=lambda x: p_demon[x])
        m = max((x for x in others if x != d), key=lambda x: p_evil[x] - p_demon[x])
        t = min((x for x in others if x not in (d, m)), key=lambda x: p_evil[x])
        return ((d, "D"), (m, "M"), (t, "T"))

    def day_start(self, g):
        for p in sorted(g.alive):
            if g.acts_as(p).name != self.name or (self.name, p) in g.used or g.day < 2:
                continue
            gs = self.guesses(g, p)
            if gs is not None:
                g.used.add((self.name, p))
                g.state[("actor", p)] = (g.day, gs)
                g.log(f"  {g.name(p)} (Actor) guesses: " + ", ".join(f"{g.name(x)} {k}" for x, k in gs))
        return None

    def night(self, g, p):
        day_gs = g.state.get(("actor", p))
        if day_gs is None or day_gs[0] != g.day:
            return None
        gs = day_gs[1]
        natural = (gs, sum(g.kind_of(x) == k for x, k in gs))
        lo = sum(g.kind_of(x) == k for x, k in gs)
        hi = sum(k in g.might_register(x) for x, k in gs)
        o = g.info_outcome(p, self.name, natural, [(gs, v) for v in range(lo, hi + 1)], [(gs, v) for v in range(4)])
        g.deliver(p, g.statement(self.name, p, gs, o[1]))
        return None

    def fake(self, g, e):
        day_gs = g.state.get(("actor", e))
        if day_gs is None or day_gs[0] != g.day:
            return
        gs = day_gs[1]
        _, fe = g.evil_story_of(e)
        story = sum((k in "MD") == (x in fe) for x, k in gs)
        g.hold(e, g.statement(self.name, e, gs, min(story, 3)))

    def is_true(self, g, st):
        return sum(g.kind_of(x) == k for x, k in st.args) == st.value

    def grim_sober(self, G, st, latent=None):
        lo = sum((G.kind[:, x] == k).astype(int) for x, k in st.args)
        hi = sum(((G.kind[:, x] == k) | G.may_register(k)[:, x]).astype(int) for x, k in st.args)
        return np.where((st.value >= lo) & (st.value <= hi), 1.0 / (hi - lo + 1), 0.0)

    def describe(self, st):
        return f"{st.value} right of " + ", ".join(f"{P(x)} {k}" for x, k in st.args)


class StandardBearer(Info):
    """When nominated, may make a unique public statement about the nominator; that night, learns
    if it was true. (It always says "my nominator is evil".) A result: (nominator,), value: evil?"""
    name = "Standard Bearer"
    timing, accuses, binary = "nightly", True, True
    other_nights = 45.9

    def on_nominated(self, g, nominator, nominee):
        if g.acts_as(nominee).name == self.name and nominator != nominee:
            g.state.setdefault(("standard", nominee), []).append((g.day, nominator))
        return False

    def night(self, g, p):
        for d, x in g.state.get(("standard", p), ()):
            if d != g.day:
                continue
            natural = ((x,), x in g.evil)
            sober = sorted({((x,), x in e) for e, _ in g.registrations((x,))})
            o = g.info_outcome(p, self.name, natural, sober, [((x,), True), ((x,), False)])
            g.deliver(p, g.statement(self.name, p, o[0], o[1]))
        return None

    def fake(self, g, e):
        _, fe = g.evil_story_of(e)
        for d, x in g.state.get(("standard", e), ()):
            if d == g.day:
                true = x in g.teammates(e) if g.knows_team else None
                g.hold(e, g.statement(self.name, e, (x,), self.fake_value(g, x in fe and x not in g.teammates(e), true, (False, True))))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float((st.args[0] in evil) == st.value)

    def sober_vector(self, ws, st, claims, latent=None):
        e = ws.is_evil[st.args[0]]
        return (e if st.value else ~e).astype(float)

    def grim_sober(self, G, st, latent=None):
        return _either_evil(G, st.args, st.value, st.window)

    def describe(self, st):
        return f"my nominator {P(st.args[0])} is {'evil' if st.value else 'good'}"


class Physician(Info):
    """Each night, chooses two players (not themself): they are sober, healthy and get true
    information tonight. The 1st time the Demon kills one, learns the Demon's type. (It picks the
    two most valuable information claimants it trusts.) A result: (Demon type,)."""
    name = "Physician"
    picks_players = True
    timing = "nightly"
    first_night, other_nights = 30.5, 30.5

    def night(self, g, p):
        nb = g.know(p) or g.room
        p_evil = nb.beliefs()[1]
        cands = [x for x in g.alive if x != p]
        picks = sorted(cands, key=lambda x: -(g.claimed(x).poison_value(g) if g.claimed(x) else 1.0) * (1 - p_evil[x]))[:2]
        picks = [x for x in picks if g.chosen(p, x)]
        g.state[("physician", p)] = (g.night_no, tuple(picks))
        if not g.broken(p):
            g.state.setdefault("made_sober", {}).setdefault(g.night_no, set()).update(picks)
        return None

    def day_start(self, g):
        """Each Physician claimant says whom it chose last night (an evil one, any two): they were
        sober and healthy - if the claim is true (grimoire.made_sober)."""
        for x, c in sorted(g.record.claims.items()):
            if c != self.name or g.night_no < 1:
                continue
            pk = g.state.get(("physician", x))
            picks = pk[1] if pk is not None and pk[0] == g.night_no and g.char[x] == self.name else None
            if picks is None and g.plays_evil(x):
                others = [y for y in g.alive if y != x]
                picks = tuple(g.rng.sample(others, min(2, len(others))))
            if picks:
                g.record.sober_hints.append((g.night_no, x, tuple(picks), self.name))
        return None

    def after_death(self, g, holder, p, cause):
        pk = g.state.get(("physician", holder))
        if cause != "demon" or g.char[holder] != self.name or pk is None or pk[0] != g.night_no or p not in pk[1] \
                or (self.name, holder) in g.used or g.broken(holder):
            return
        g.used.add((self.name, holder))
        dt = g.character(g.demon).name if g.demon >= 0 else None
        if dt is not None:
            g.deliver(holder, g.statement(self.name, holder, (dt,), True))

    def fake(self, g, e):
        if g.night_no >= 3 and (self.name, e) not in g.used and g.rng.random() < 0.15:
            g.used.add((self.name, e))
            others = [c for c in g.script_chars("D") if c != g.character(g.demon).name] if g.demon >= 0 else []
            if others:
                g.hold(e, g.statement(self.name, e, (g.rng.choice(others),), True))

    def is_true(self, g, st):
        return g.demon >= 0 and g.character(g.demon).name == st.args[0]

    def grim_sober(self, G, st, latent=None):
        return G.has(st.args[0]).astype(float)

    def describe(self, st):
        return f"the Demon is a {st.args[0]}"


class Legionary(Info):
    """Each night, learns how many living evil players sit clockwise between themself and the next
    living Legionary (all the way round, with none). [+0 to +2 Legionaries.] A result: (), value:
    the count (who's counted depends on where the others sit - each Grimoire's)."""
    name = "Legionary"
    timing, accuses = "nightly", True
    first_night, other_nights = 41.6, 46.1

    copies = (0, 1, 2)  # (extra copies the Storyteller may add, in place of other Townsfolk)

    def setup(self, g):
        if self.name not in g.char:
            return
        spots = [x for x in range(g.n) if g.kind_of(x) == "T" and g.char[x] != self.name and x not in g.evil
                 and x not in g.drunk]
        for x in g.rng.sample(spots, min(g.rng.choice(self.copies), len(spots))):
            g.char[x] = g.thinks[x] = g.setup_char[x] = self.name

    @staticmethod
    def span(n, p, alive, is_leg):
        out, y = [], (p + 1) % n
        while y != p:
            if alive(y) and is_leg(y):
                break
            if alive(y):
                out.append(y)
            y = (y + 1) % n
        return out

    def night(self, g, p):
        seats = self.span(g.n, p, lambda y: y in g.alive, lambda y: g.char[y] == self.name)
        natural = ((), sum(x in g.evil for x in seats))
        sober = sorted({((), sum(x in e for x in seats)) for e, _ in g.registrations(seats)})
        o = g.info_outcome(p, self.name, natural, sober, [((), v) for v in range(len(seats) + 1)])
        g.deliver(p, g.statement(self.name, p, (), o[1]))
        return None

    def fake(self, g, e):
        seats = self.span(g.n, e, lambda y: y in g.alive, lambda y: g.record.claims.get(y) == self.name)
        _, fe = g.evil_story_of(e)
        story = sum(x in fe and x not in g.teammates(e) for x in seats)
        g.hold(e, g.statement(self.name, e, (), min(story, len(seats))))

    def is_true(self, g, st):
        seats = self.span(g.n, st.speaker, lambda y: y in g.alive, lambda y: g.char[y] == self.name)
        return sum(x in g.evil for x in seats) == st.value

    def grim_sober(self, G, st, latent=None):
        alive = G.alive_at(st.window).copy()  # (living when it wakes - late: tonight's victims already dead)
        rec = getattr(G, "rec", None)
        for x in (rec.night_killed if rec is not None else ()):
            if G.death_window[x] == st.window + 0.5:
                alive[x] = False
        leg = G.is_(self.name)
        out = np.zeros(G.K)
        from ..grimoire import flipped
        flip = flipped(G, st.window)  # (a Glykon's nominee: either side tonight)
        lo_all = (G.evil & ~G.seems_good() & ~flip)
        hi_all = (G.evil | G.seems_evil() | flip)
        for k in range(G.K):
            seats = self.span(G.n, st.speaker, lambda y: alive[y], lambda y: leg[k, y])
            lo, hi = lo_all[k, seats].sum(), hi_all[k, seats].sum()
            out[k] = 1.0 / (hi - lo + 1) if lo <= st.value <= hi else 0.0
        return out

    def describe(self, st):
        return f"{st.value} evil before the next Legionary"
