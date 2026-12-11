"""Characters with no abilities, for the bare game structure (script "none"): a Demon that
kills each night, everyone else plain. Nobody claims a character."""
import math

import numpy as np

from ..grimoire import at_night
from .base import REGISTRY, Character


class Plain(Character):
    claimable = False
    bluffable = False


class Townsfolk(Plain):
    name, kind = "Townsfolk", "T"


class Outsider(Plain):
    name, kind = "Outsider", "O"


class Minion(Plain):
    name, kind = "Minion", "M"


class Demon(Plain):
    """Kills each night (not the first), choosing as cfg.demon_kill says."""
    name, kind = "Demon", "D"
    other_nights = 30

    def wakes(self, g, p):
        return p in g.alive and p in g.demons

    def most_kills(self, quiet_last_night, death_today):
        return 1

    def night(self, g, p):
        g.demon_attack(self.pick(g, p))
        return g.over()  # (a winner or None - not whether the attack killed)

    def pick(self, g, p):
        rng, cfg = g.rng, g.cfg
        good = [x for x in g.alive if x not in g.teammates(p)]
        if cfg.demon_kill == "random":
            return rng.choice(good)
        _, p_evil = g.room.beliefs()
        if rng.random() >= cfg.evil_logic:
            return g.rough_pick(good, lambda t: 1 - p_evil[t])
        if cfg.demon_kill == "trusted":
            return g._argmax(good, lambda t: 1 - p_evil[t])

        def danger(t):  # onto the demon, and trusted enough to be listened to
            reads = g.last_reads.get(t, {})
            said = reads.get(p, (0.0, 0))[0] > 0
            return g.against_demon[t] + said + (1 - p_evil[t])

        return g._argmax(good, danger)


# Blanks: no ability, but otherwise ordinary characters - claimed and bluffed like any other - to
# measure what a script's abilities add (a script with some of its seats blanked). As many of each
# type as a script could hold.
for _kind, _label, _n in (("T", "Townsfolk", 15), ("O", "Outsider", 6), ("M", "Minion", 6)):
    for _i in range(1, _n + 1):
        type(f"Blank{_label}{_i}", (Character,), {"name": f"Blank {_label} {_i}", "kind": _kind, "__doc__": "No ability."})


class BlankDemon(Demon):
    """Kills once each night (not the first) - nothing else."""
    name = "Blank Demon"


class Fabled(Character):
    """A Storyteller's character on the script - in play, but nobody's (kind "F")."""
    kind = "F"
    claimable = bluffable = False


class Sentinel(Fabled):
    """There might be 1 extra or 1 fewer Outsider in play."""
    name = "Sentinel"

    outsider_shifts = (0, 1, -1)


class StormCatcher(Fabled):
    """Names a good character: if in play, they can only die by execution, but evil players learn
    which player it is. [All players know this.] (The Storyteller names one of the script's
    Townsfolk at random; not in play, evil learn that - a free bluff. The Demon doesn't waste its
    kill on them; a claimant killed at night wasn't it - logic.deaths_ok.)"""
    name = "Storm Catcher"

    def setup(self, g):
        if self not in g.script:
            return
        named = g.rng.choice([c for c in g.script_chars("T") if REGISTRY[c].claimable])
        g.state["storm"] = g.record.storm = named
        g.log(f"Storm Catcher: the {named} can only die by execution.")
        for x in range(g.n):
            if g.char[x] == named:
                g.evil_known[x] = named  # (evil learn which player it is)

    def free_bluffs(self, g):
        named = g.state.get("storm")
        return [named] if named is not None and named not in g.char else []

    def protects(self, g, holder, p, cause):
        return cause != "execution" and g.state.get("storm") == g.char[p] and p not in g.evil

    def grim_deaths_ok(self, G, ctx):
        named = getattr(getattr(G, "rec", None), "storm", None)
        ok = np.ones(G.K, dtype=bool)
        if named not in G.code:
            return ok
        for t, xs in ctx.died.items():  # (a night's deaths: never theirs - a day's may be an execution)
            H = at_night(G, t)
            for x in xs:
                ok &= ~((H.char[:, x] == G.code[named]) & ~H.evil[:, x] & (G.drunk != x))
        return ok


class SpiritOfIvory(Fabled):
    """There can't be more than 1 extra evil player. (Only a Mezepheles makes one here - once.)"""
    name = "Spirit of Ivory"


class Djinn(Fabled):
    """Use the Djinn's special rule (the jinxes between characters on the script - botc/data/
    jinxes.json: a Pit-Hag making a Damsel, the Storyteller chooses who)."""
    name = "Djinn"


class IAmSpartacus(Fabled):
    """Each day, up to half the living players (rounded up) may publicly claim to be Spartacus.
    (Who does is each one's own call - Character.spartacus_odds: the real Spartacus every day, to
    keep registering as a Townsfolk; others now and then, to hide it among many; evil too, to
    blend in. Claims are public: g.record.spartacus[day].)"""
    name = "I Am Spartacus!"

    def day_start(self, g):
        if self not in g.script:
            return None
        cap = math.ceil(len(g.alive) / 2)
        wants = []
        for x in sorted(g.alive):
            c = g.character(x) if g.plays_evil(x) else g.acts_as(x)  # (evil knows what it is; good, what it believes)
            odds = c.spartacus_odds(g, x)
            if g.rng.random() < odds:
                wants.append((-odds, g.rng.random(), x))
        claim = {x for _, _, x in sorted(wants)[:cap]}  # (the keenest first, up to the limit)
        g.state.setdefault("spartacus", {})[g.day] = claim
        g.record.spartacus[g.day] = frozenset(claim)
        if claim:
            g.log(f"  I am Spartacus!: {', '.join(g.name(x) for x in sorted(claim))}")
        return None
