"""Outsiders: good characters whose abilities hurt good (and so, through the Storyteller,
help evil)."""
import numpy as np

from ..util import nearest
from .base import REGISTRY, Character, P, knows_heretic


class Outsider(Character):
    kind = "O"


class Butler(Outsider):
    """Picks a master each night; may only vote when their master votes too."""
    name = "Butler"
    timing, harmful = "nightly", True
    first_night, other_nights = 36, 50

    def night(self, g, p):
        _, p_evil = g.view(p).beliefs()
        g.state[(self.name, p)] = g._argmax([x for x in g.alive if x != p], lambda x: -p_evil[x])

    def filter_votes(self, g, cast):
        out = list(cast)
        for k, (v, x, yes) in enumerate(cast):
            # (as they believe: they can't know they're poisoned, so they keep to it)
            if yes and v in g.alive and g.thinks[v] == self.name:
                master = g.state.get((self.name, v))
                if not any(w == master and y for w, _, y in cast):
                    out[k] = (v, x, False)
        return out


class Drunk(Outsider):
    """Believes they're a Townsfolk not in play. Their ability never works. The Storyteller
    picks both who is the Drunk and what they think they are: to save evil from a sober seat
    that would give it away (an Empath next to the Demon), else usually a powerful character -
    any other only less often, so no character is ever provably sober."""
    name = "Drunk"
    harmful, disguised = True, True
    bluffable = False

    def setup(self, g):
        if self.name not in g.char:
            return
        here = g.char.index(self.name)
        unused = [c for c in g.script_chars("T") if c not in g.char]
        # any good player can be the Drunk, believing an unused Townsfolk or their own
        # character (which then isn't really in play)
        options = [(p, c) for p in range(g.n) if p not in g.evil and p != here
                   for c in unused + ([g.char[p]] if g.kind_of(p) == "T" else [])] + [(here, c) for c in unused]
        # a sober one there would point straight at evil (an Empath next to the Demon): the
        # Storyteller uses the Drunk to fix that, leaning evil; otherwise any powerful character
        danger = [o for o in options if o[1] == g.char[o[0]]  # a real one, already sitting there
                  and g.registry[o[1]].drunk_value(g, o[0]) > g.registry[o[1]].poison_value(g)]
        if danger and g.st.lean_evil():
            p, c = max(danger, key=lambda o: (g.registry[o[1]].drunk_value(g, o[0]), g.rng.random()))
        else:  # usually a powerful character, but never certainly not a boring one (else a Chef is provably sober)
            weights = [1.0 if g.registry[c].kill_value(g) >= 2 or g.registry[c].timing == "on_death" else 0.2
                       for _, c in options]
            p, c = g.rng.choices(options, weights=weights)[0]
        if p != here:  # the Drunk's seat gets p's character - or, if p keeps believing it, a fresh one
            g.char[here] = g.char[p] if c != g.char[p] else g.rng.choice([x for x in unused if x != c])
            g.char[p] = self.name
            g.thinks[here] = g.char[here]
        g.drunk.add(p)
        g.thinks[p] = c


class Recluse(Outsider):
    """Might register as evil - as a Minion or the Demon - even if dead."""
    name = "Recluse"
    also_registers = "MD"
    harmful = True

    def shown_as(self, g, p):
        return [(self.name, False), (g.rng.choice(g.script_chars("M")), True),
                (g.rng.choice(g.script_chars("D")), True)]


class Saint(Outsider):
    """If executed, good loses."""
    name = "Saint"
    execution_cost = 1.0
    bluff_appeal = 2.0  # (evil's: nobody wants to execute one)

    def on_death(self, g, p, cause):
        if cause == "execution" and not g.broken(p):
            g.end("evil", "saint")


# ================================================================ Bad Moon Rising
class Tinker(Outsider):
    """Might die at any time - the Storyteller's call, used to help evil: when a death tonight
    would cover for something (a Po holding back, nobody dying), or rarely otherwise."""
    name = "Tinker"
    harmful = True

    def grim_night_deaths(self, G, k, holder, night, ctx):
        return set(), {holder}, 0, 0  # (it might die at any time)

    def storyteller_night(self, g, holder):
        if holder not in g.alive or g.char[holder] != self.name or g.broken(holder) or g.night_no < 2 \
                or not g.st.lean_evil() or len(g.alive) <= 3:  # (never a death that would end the game)
            return
        # cover: a quiet night would tell the town something (a Po charging); a Gossip's false statement
        # would look true with a death tonight
        gossip = g.state.get("gossip_said") == g.day and g.state.get("gossip") != g.day
        cover = not g.died_tonight or gossip
        if g.rng.random() < (0.5 if cover else g.cfg.tinker_death):
            g.kill(holder, "ability")


class Moonchild(Outsider):
    """When they learn they died, they publicly choose an alive player. Tonight, if it was a good
    player, they die. (A Moonchild picks whom they think most likely evil.)"""
    name = "Moonchild"
    timing = "on_death"

    acts_dead = True
    binary = True
    OTHER_DEATH = 0.15  # (an evil pick can die that night all the same - the Demon's kill)
    broken_value = True  # (drunk or poisoned that night, its choice lives)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        # (its pick kills - if good - the night after it died, by day or by night)
        just_died = holder in ctx.died.get(night - 1, ()) or holder in ctx.day_died.get(night - 1, ())
        return set(), set(), int(just_died), 0

    def on_death(self, g, p, cause):
        # chooses when they learn it: at once by day, next morning by night - drunk or not (what
        # counts is whether it's sober the night the choice resolves)
        g.state["moonchild"] = p

    def day_start(self, g):
        p = g.state.get("moonchild")
        if p is not None and g.state.get("moonchild_pick") is None:
            self.choose(g, p)

    def after_execution(self, g, holder, p):
        if holder == p and g.state.get("moonchild") == p and g.state.get("moonchild_pick") is None:
            self.choose(g, p)

    def choose(self, g, p):
        cands = sorted(g.alive)
        if not cands:
            return
        p_evil = (g.room if g.plays_evil(p) else g.know(p)).beliefs()[1]
        if g.plays_evil(p):  # an evil "Moonchild": a good player, to kill them
            t = g._argmax([x for x in cands if x not in g.teammates(p)] or cands, lambda x: -p_evil[x])
        else:
            t = g._argmax(cands, lambda x: p_evil[x])
        g.state["moonchild_pick"] = (t, g.day, t not in g.evil)  # (good when chosen: dies even if turned since)
        g.log(f"  {g.name(p)} (Moonchild) chooses {g.name(t)}.")

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        if st.args[0] in evil:
            return 1.0 if st.value else self.OTHER_DEATH
        return 0.0 if st.value else 1.0

    def sober_vector(self, ws, st, claims, latent=None):
        e = ws.is_evil[st.args[0]]
        return np.where(e, 1.0 if st.value else self.OTHER_DEATH, 0.0 if st.value else 1.0)

    def is_true(self, g, st):
        return (st.args[0] in g.evil) == st.value

    def describe(self, st):
        return f"Moonchild chose {P(st.args[0])}: they {'lived' if st.value else 'died'}"

    def storyteller_night(self, g, holder):
        pick = g.state.get("moonchild_pick")
        if pick and pick[1] == g.day and g.state.get("moonchild") == holder:
            g.state["moonchild"] = None
            if pick[2] and not g.broken(holder):  # (sober and healthy tonight)
                g.kill(pick[0], "ability")
            # public tomorrow: whether the choice lived (a working Moonchild's choice who lives is evil)
            g.deliver(holder, g.statement(self.name, holder, (pick[0],), pick[0] in g.alive))
            g.state["moonchild_pick"] = None  # (brought back and killed again, it chooses again)


class Goon(Outsider):
    """Each night, the first player to choose them with their ability is drunk until dusk, and
    the Goon takes that player's alignment."""
    name = "Goon"
    harmful = True
    misclaims = True  # (claims another good role, like a Minion would)
    keeps_cover = True  # (playing like evil to draw evil's choices - and, turned, evil: it never says)
    reveals_late = True  # (still good near the end, or dead: "I'm the Goon")

    def cover_claim(self, g, p):
        """A character evil wants to choose at night - the most valuable information one nobody has
        claimed - so evil's abilities find it (a poisoner's, a Demon's); not one that invites execution."""
        taken = set(g.record.claims.values())
        lures = [c for c in g.good_chars(bluffable=True) if c not in taken and REGISTRY[c].kind == "T"
                 and REGISTRY[c].info and not REGISTRY[c].tested_by_execution]
        return max(lures, key=lambda c: (REGISTRY[c].poison_value(g), g.rng.random())) if lures else None
    may_turn_evil = True

    def grim_night(self, run, holder, night):
        """Chosen first tonight by another player's ability: it takes their alignment, and they're
        drunk until dusk - a Demon that chose it kills nobody tonight. So how likely it turned
        isn't fixed: each player waking tonight whose ability picks players (in night order; the
        first decides) picks it about one time in (alive - 1), and when the night was quieter
        than its Demon makes likely, the Demon having chosen it explains that (history.Run.pick
        looks there first). It's told; the town isn't."""
        alive = run.seen.alive_night(night)
        if holder not in alive or len(alive) < 3:
            return []
        p = 1 / (len(alive) - 1)

        def order(x):
            c = REGISTRY[run.char[x]]
            return (c.first_night if night == 1 else c.other_nights) if c.picks_players else None
        choosers = sorted((order(x), x) for x in alive if x != holder and order(x) is not None)
        options, before = [], 1.0  # (before: nobody earlier tonight chose it)
        for _, x in choosers:
            chance, before = before * p, before * (1 - p)
            evil, demon = x in run.evil, x == run.demon
            if demon or evil != (holder in run.evil):  # (a same-side chooser changes nothing anyone sees)
                options.append((chance, lambda r, e=evil, d=demon: self._chosen_by(r, holder, night, e, d), demon))
        return options

    def _chosen_by(self, run, holder, night, evil, demon):
        if evil != (holder in run.evil):
            run.become(night, holder, self.name, evil=evil)
        if demon:  # (drunk: no kill tonight)
            run.quiet.add(night)

    def on_chosen(self, g, goon, chooser):
        if g.state.get(("goon", goon)) == g.night_no or g.broken(goon) or chooser == goon or not g.active(goon):
            return True  # (a dead Goon has no ability)
        g.state[("goon", goon)] = g.night_no
        g.add_effect(chooser, "drunk", goon, until=("dusk", g.night_no))
        side = "evil" if chooser in g.evil else "good"
        if (goon in g.evil) != (side == "evil") and not (side == "good" and g.state.get(("evil goon", goon))):
            # (jinx: an evil player a Pit-Hag made the Goon can't turn good by it)
            g.realign(goon, side, knows_demon=g.demon)  # (it learns only its own alignment - nobody learns of it)
            g.log(f"  The Goon {g.name(goon)} turns {side}.")
        return False


class Lunatic(Outsider):
    """Believes they're the Demon - they're shown "Minions" (each a real evil player, maybe the
    Demon, half the time: to convince them) and bluffs (some really not in play, some that are), and each night they
    "kill". The real Demon knows who they are and what they chose: it copies their kills while
    the Lunatic is a useful decoy, else lets their targets live (it frames them). A Lunatic works
    it out once a failed kill has no innocent explanation (a Fool, a protector...)."""
    name = "Lunatic"
    harmful = True
    bluffable = False
    deluded_as = "D"
    misclaims = True
    first_night, other_nights = 13.9, 29.9  # (before any Demon: the Demon learns its choices tonight)

    def wakes(self, g, p):
        """As the Demon it believes it is would: the first night only as one that acts then (a
        Pukka), and by that Demon's own rule (a Zombuul: only after a day nobody died)."""
        if not (p in g.alive and p in g.deluded):
            return False
        believed = g.registry[g.thinks[p]]
        if g.night_no == 1 and believed.first_night is None:
            return False
        return believed.wakes(g, p)

    def night(self, g, p):
        return g.registry[g.thinks[p]].night(g, p)  # its Demon's night, as it believes

    def storyteller_night(self, g, holder):
        """Jinx: a Mathematician counts the Lunatic attacking someone the real Demon didn't."""
        picks = g.state.get("lunatic_picks", {}).get((g.night_no, holder))
        if picks and "Mathematician" in g.char and set(picks) != g.state.get("attacked", {}).get(g.night_no, set()):
            g.malfunctioned(holder)

    def setup(self, g):
        if self.name not in g.char:
            return
        p = g.char.index(self.name)
        demons = g.script_chars("D", held=True)
        real = g.char[g.demon] if g.char[g.demon] in demons else g.rng.choice(demons)  # (no Demon yet: a Summoner's)
        g.thinks[p] = real if g.rng.random() < 0.5 or len(demons) == 1 else g.rng.choice([d for d in demons if d != real])
        g.deluded.add(p)
        # each "Minion" shown is, independently, a real evil player (the Demon too) half the time -
        # so sometimes all of them are, sometimes none - else anyone
        evil, others = sorted(g.evil), [x for x in range(g.n) if x != p and x not in g.evil]
        shown = []
        for _ in range(g.cfg.minions):
            pool = [x for x in (evil if g.rng.random() < 0.5 else others) if x not in shown] or \
                [x for x in evil + others if x not in shown]
            if pool:
                shown.append(g.rng.choice(pool))
        g.set_team_view(p, [p] + shown, p)
        # bluffs: some really not in play, some that are
        unused = [c for c in g.good_chars(bluffable=True) if c not in g.char]
        used = [c for c in g.good_chars(bluffable=True) if c in g.char and c != self.name]
        k = g.rng.choice([1, 2, 3]) if used else 3
        g.state.setdefault("lunatic_bluffs", {})[p] = (g.rng.sample(unused, min(k, len(unused)))
                                                       + g.rng.sample(used, min(3 - k, len(used))))

    def day_start(self, g):
        for p in sorted(g.deluded):
            if g.char[p] != self.name or g.night_no < 2:
                continue
            # (a Pukka's victim dies a night later: judge last night's pick by tonight's deaths)
            night = g.night_no - 1 if g.registry[g.thinks[p]].delayed_kill else g.night_no
            picks = g.state.get("lunatic_picks", {}).get((night, p), [])
            if not picks or any(t in g.died_tonight for t in picks):
                continue
            # a failed kill only gives it away if nothing explains it: a Fool or a Soldier claim, a
            # protector claimed, an Innkeeper's or Tea Lady's guest... make it plausible
            explained = g.protection_claimed() or any(
                g.claimed(t) is not None and (g.claimed(t).kill_factor < 0.5 or g.claimed(t).demon_kill_chance < 1)
                for t in picks)
            if g.rng.random() < g.cfg.lunatic_insight * (0.25 if explained else 1.0):
                g.deluded.discard(p)
                g.set_team_view(p, None, None)
                g.thinks[p] = self.name
                if g.know(p) is not None:
                    g.know(p).my_char = self.name
                g.log(f"  {g.name(p)} realises they're the Lunatic.")
                g.reveal(p, "realised they're the Lunatic")


# ================================================================ Sects & Violets
class Sweetheart(Outsider):
    """When they die, one player is drunk from now on (the Storyteller's pick: the good player
    whose ability matters most)."""
    name = "Sweetheart"
    drunk_on_death = True
    malfunctions = 0.5  # (once dead)

    def on_death(self, g, p, cause):
        good = [x for x in g.alive if x not in g.evil]
        if g.broken(p):
            g.malfunctioned(p)
            return
        if not good:
            return
        t = g._argmax(good, lambda x: g.character(x).poison_value(g) + g.rng.random() * 0.1)
        g.add_effect(t, "drunk", None, until=None, tied=False)
        g.log(f"  The Sweetheart's death: {g.name(t)} is drunk from now on.")


class Barber(Outsider):
    """If they died today or tonight, the Demon may choose 2 players (not another Demon) to
    swap characters. (Swapping good players would confirm them to each other: the Demon swaps
    itself with a Minion when the town's onto it, or two Minions, or nobody. A Fang Gu that kills
    the Barber jumps into it instead - the Barber doesn't die: the Fang Gu's own rule.)"""
    name = "Barber"
    other_nights = 30.95  # (the swap: right after the Demons, before the information wakes)

    def on_death(self, g, p, cause):
        if g.broken(p):
            g.malfunctioned(p)
        else:
            g.state["barber"] = g.night_no if g.phase == "night" else g.day

    def grim_night(self, run, holder, night):
        """Died yesterday or tonight: the Demon may have swapped itself with a Minion, or two
        Minions - nobody's told."""
        seen = run.seen
        died = holder in seen.died_day(night - 1) or holder in seen.died_night(night)
        d = run.demon
        alive = seen.alive_after(night)
        if not died or d not in alive or d not in run.evil:
            return []
        minions = [m for m in alive if m in run.evil and m != d and REGISTRY[run.char[m]].kind == "M"]
        out = [(0.3 / len(minions), lambda r, m=m: r.swap(night, d, m)) for m in minions]
        pairs = [(a, b) for a in minions for b in minions if a < b]
        out += [(0.15 / len(pairs), lambda r, a=a, b=b: r.swap(night, a, b)) for a, b in pairs]
        return out

    def wake_chance(self, night):
        return 0.0  # (the Demon wakes for it - the Barber doesn't)

    def wakes(self, g, p):  # (dead: the Storyteller wakes the Demon for it)
        when = g.state.get("barber")
        return when is not None and when in (g.day, g.night_no) and g.char[p] == self.name

    def night(self, g, holder):
        g.state["barber"] = None
        demon = g.demon
        if demon not in g.alive or g.rng.random() >= g.cfg.evil_logic:
            return
        # swapping good players confirms them to each other: evil swaps its own, or nobody. The
        # Demon moves to its least suspected Minion when the town's onto it; two Minions swap
        # (fresh characters: once-per-game abilities reset) when one's ability is outed or spent
        minions = sorted(g.alive & g.minions)
        p_demon, p_evil = g.room.beliefs()
        if minions and p_demon[demon] >= 0.3:
            m = min(minions, key=lambda x: p_demon[x])
            cd, cm = g.char[demon], g.char[m]
            g.log(f"  The Demon (Barber) swaps itself, {g.name(demon)}, with {g.name(m)}.")
            g.change(demon, cm, quiet=True)
            g.change(m, cd, quiet=True)
        elif len(minions) >= 2 and g.rng.random() < 0.4:
            a = max(minions, key=lambda x: p_evil[x])
            b = min((x for x in minions if x != a), key=lambda x: p_evil[x])
            ca, cb = g.char[a], g.char[b]
            g.log(f"  The Demon (Barber) swaps its Minions {g.name(a)} and {g.name(b)}.")
            g.change(a, cb, quiet=True)
            g.change(b, ca, quiet=True)



class Klutz(Outsider):
    """When they learn they died, they publicly choose an alive player: if evil, their team loses.
    (A Klutz picks whom they trust most.)"""
    name = "Klutz"
    timing = "on_death"

    def on_death(self, g, p, cause):
        if g.phase == "day":
            self.choose(g, p)
        else:
            g.state["klutz"] = p
    # (the Drunk believing it's the Klutz chooses too: see day_start)

    def day_start(self, g):
        p = g.state.pop("klutz", None)
        if p is not None:
            self.choose(g, p)

    def choose(self, g, p):
        cands = sorted(g.alive)
        if not cands:
            return
        if g.plays_evil(p):  # an evil "Klutz" (or one turned evil) chooses too: someone not on its team
            p_evil = g.room.beliefs()[1]
            t = g._argmax([x for x in cands if x not in g.teammates(p)] or cands, lambda x: -p_evil[x])
        else:
            p_evil = g.view(p).beliefs()[1]
            t = g._argmax(cands, lambda x: -p_evil[x])
        g.log(f"  {g.name(p)} (Klutz) chooses {g.name(t)}" + (" - evil!" if t in g.evil else "."))
        real = g.char[p] == self.name
        if real and t in g.evil and g.broken(p):
            g.malfunctioned(p)
        if real and t in g.evil and not g.broken(p):  # (a drunk Klutz chooses all the same: it just doesn't count)
            g.end("good" if p in g.evil else "evil", "klutz")  # (its own team loses)
        else:  # the game goes on: they chose a good player (if they're a working Klutz)
            g.announce(g.statement(self.name, p, (t,), True))

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(st.args[0] not in evil)

    def sober_vector(self, ws, st, claims, latent=None):
        return (~ws.is_evil[st.args[0]]).astype(float)

    def is_true(self, g, st):
        return st.args[0] not in g.evil

    def describe(self, st):
        return f"Klutz chose {P(st.args[0])}: the game goes on"


class Mutant(Outsider):
    """If they're "mad" about being an Outsider, they might be executed. So they keep up a quiet
    Townsfolk's claim (one with no information to fake) - which looks just like a Minion
    doubling a claim - and never say "Outsider"."""
    name = "Mutant"
    bluffable = False
    misclaims = True

    def setup(self, g):
        for p in g.holders(self.name):
            quiet = [c.name for c in g.script if c.kind == "T" and c.claimable and not c.info
                     and c.timing in (None, "once")]
            g.state.setdefault("mutant_claim", {})[p] = g.rng.choice(quiet or g.script_chars("T"))


# ================================================================ Midnight Oasis (experimental)
class Damsel(Outsider):
    """All Minions know a Damsel is in play. If a Minion publicly guesses it (each Minion once),
    good loses. (It mostly hides behind a Townsfolk claim - now and then it says so, as good
    players with little to lose often do to waste a guess. A Minion guesses when good looks like
    winning, or now and then - the likeliest Damsel to evil: someone quiet, or claiming an
    Outsider. A wrong guess outs the guesser as a Minion.)"""
    name = "Damsel"
    misclaims = 0.9   # (else it says so - which good players often bluff too: decoy_claim)
    decoy_claim = 0.15
    fact = True
    fact_q = 0.0

    def day_start(self, g):
        if self.name not in g.char or g.day < 2:
            return None
        hunch = 0.06 if g.day >= 3 else 0.0  # (rough: a wrong guess outs the Minion - mostly they wait)
        damsel = g.char.index(self.name)
        from ..outlook import win_chance
        for m in sorted(g.alive):
            if g.kind_of(m) != "M" or not g.plays_evil(m) or ("Damsel guess", m) in g.used:
                continue
            if not (win_chance(g, "truth") > 0.6 or g.rng.random() < hunch):
                continue
            team = g.teammates(m)
            cands = [x for x in g.alive if x not in team and x != m]
            if not cands:
                continue

            def likely(x):
                c = g.claimed(x)
                if c is not None and c.name == self.name:
                    return 1.0  # (as often a decoy as the Damsel)
                return 3.0 if c is not None and c.kind == "O" else 2.0 if c is None else 0.5 if c.info else 1.0
            t = g.rng.choices(cands, weights=[likely(x) for x in cands])[0]
            g.used.add(("Damsel guess", m))
            seer = any(c in g.setup_char or c in g.char for c in ("Spy", "Widow"))
            right = t == damsel and g.works(damsel, self.name) and not seer  # (jinxes: a Spy, a Widow - the Damsel's poisoned)
            g.log(f"  The Minion {g.name(m)} guesses {g.name(t)} is the Damsel: {'right!' if right else 'wrong'}")
            if right:
                return g.end("evil", "damsel")
            g.announce(g.statement(self.name, None, (m, t), False))
        return None

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        m, t = st.args  # (a public guess: only a Minion makes one - and it missed)
        return ((G.kind[:, m] == "M") & ~(G.is_(self.name)[:, t] & (G.drunk != t) & ~G.has("Spy") & ~G.has("Widow"))).astype(float)

    def sober_vector(self, ws, st, claims, latent=None):
        m, _ = st.args
        return (ws.is_evil[m] & ~ws.is_demon[m]).astype(float)

    def describe(self, st):
        return f"{P(st.args[0])} guessed {P(st.args[1])} is the Damsel: wrong"


class Golem(Outsider):
    """May only nominate once per game. When it does, if the nominee isn't the Demon, they die.
    (It holds its nomination for a strong read on the Demon, or the endgame.)"""
    name = "Golem"
    fact = True
    broken_value = False  # (drunk or poisoned, nobody dies)

    def may_nominate(self, g, p):
        if (self.name, p) in g.used:
            return False
        p_demon = g.view(p).beliefs()[0]
        return len(g.alive) <= 5 or max(p_demon[x] for x in g.alive if x != p) >= 0.4

    def on_nominated(self, g, nominator, nominee):
        if g.char[nominator] != self.name or (self.name, nominator) in g.used:
            return False
        g.used.add((self.name, nominator))
        dies = g.works(nominator, self.name) and not g.registers(nominee, "D", evil_wants=True) and nominee in g.alive
        if dies:
            g.log(f"  The Golem {g.name(nominator)} nominates {g.name(nominee)}: not the Demon - they die.")
            g.kill(nominee, "ability", source=nominator)
        g.announce(g.statement(self.name, None, (nominator, nominee), dies))
        return False

    def is_true(self, g, st):
        return True

    def is_fact(self, st):
        return True  # (everyone saw it: the nomination, and whether the nominee died)

    def grim_sober(self, G, st, latent=None):
        golem, nominee = st.args
        real = G.is_(self.name)[:, golem] & (G.drunk != golem)
        kills = real & (G.demon != nominee)
        return kills.astype(float) if st.value else (~kills).astype(float)

    def describe(self, st):
        return f"the Golem {P(st.args[0])} nominated {P(st.args[1])}: " + ("they died" if st.value else "nothing happened")


# ================================================================ more Outsiders
class Zealot(Outsider):
    """While 5 or more players live, must vote for every nomination (believing it - a drunk one too)."""
    name = "Zealot"
    harmful = True

    def filter_votes(self, g, cast):
        if len(g.alive) < 5:
            return cast
        return [(v, x, yes or (v in g.alive and g.thinks[v] == self.name)) for v, x, yes in cast]


class Snitch(Outsider):
    """Each Minion gets 3 bluffs: good characters not in play (so their claims are safe too)."""
    name = "Snitch"
    harmful = True

    def setup(self, g):
        if self.name not in g.char:
            return
        out = [c for c in g.good_chars(bluffable=True) if c not in g.char and c not in g.thinks]
        g.state["minion_bluffs"] = {m: g.rng.sample(out, min(3, len(out))) for m in sorted(g.minions)}


class Politician(Outsider):
    """If it was the player most responsible for its team losing, it changes alignment and wins,
    even if dead. (A win of its own: the teams' results are the same either way - it plays as any
    good Outsider.)"""
    name = "Politician"


class Puzzlemaster(Outsider):
    """1 player is drunk, even if it dies (the Storyteller's pick: a good player whose ability could
    show it's drunk - information, or something everyone sees fail: a Golem, a Virgin). If it
    guesses (once) who, it learns the Demon - guessing wrong, it's shown a different player, not
    the Demon; never told which. (It guesses on day 2 or 3: one of the information claims.) A
    result: (guess, shown) - shown is the Demon only if the guess was right (as likely as not)."""
    name = "Puzzlemaster"
    drunks_one = True
    info = True
    by_day = True

    def setup(self, g):
        if self.name not in g.char:
            return
        good = [x for x in range(g.n) if x not in g.evil and g.char[x] != self.name and g.kind_of(x) in "TO"]
        telling = [x for x in good if (c := g.character(x)).info or c.fact or c.confirmable or c.tested_by_execution]
        if telling or good:
            x = g.rng.choice(telling or good)
            g.state["puzzle_drunk"] = x
            g.add_effect(x, "drunk", None, until=None, tied=False)

    def day_start(self, g):
        for p in sorted(g.alive):
            if g.thinks[p] != self.name or (self.name, p) in g.used or g.day < 2 or (g.day == 2 and g.rng.random() < 0.5):
                continue
            g.used.add((self.name, p))
            claims = [x for x in range(g.n) if x != p and (c := g.claimed(x)) is not None and c.info]
            guess = g.rng.choice(claims or [x for x in range(g.n) if x != p])
            right = guess == g.state.get("puzzle_drunk") and g.works(p, self.name)
            others = [x for x in g.alive if x != guess and x not in g.demons] or [guess]
            shown = g.demon if right else g.rng.choice(others)
            g.log(f"  The Puzzlemaster {g.name(p)} guesses {g.name(guess)} is its drunk: {'right' if right else 'wrong'}.")
            g.deliver(p, g.statement(self.name, p, (guess, shown), True))
        return None

    def is_true(self, g, st):
        return True

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return 1.0 if demon == st.args[1] else 0.6

    def sober_vector(self, ws, st, claims, latent=None):
        return np.where(ws.is_demon[st.args[1]], 1.0, 0.6)

    def grim_sober(self, G, st, latent=None):
        return np.where(G.demon == st.args[1], 1.0, 0.6)

    def describe(self, st):
        return f"guessed {P(st.args[0])} is the drunk: shown {P(st.args[1])}"


class Heretic(Outsider):
    """Whoever wins, loses, and whoever loses, wins - even if it's dead (Deaths.end). (It - and
    anyone shown it in play, and evil seeing every character - plays for it: good players get good
    ones executed, a Demon kills itself; at the final three it outs itself, so the town can execute
    a good player.)"""
    name = "Heretic"
    exclusive_with = ("Baron", "Godfather", "Lleech", "Pit-Hag", "Spy", "Widow")

    def flips_result(self, g, holder):
        return g.char[holder] == self.name and not g.broken(holder)

    def forces_nomination(self, g, p, cands):
        """A good player who knows it's in play nominates whom they trust most."""
        if g.plays_evil(p) or not knows_heretic(g, p):
            return None
        p_evil = g.view(p).beliefs()[1]
        return min(cands, key=lambda x: (p_evil[x], x))

    def day_start(self, g):
        if len(g.alive) <= 3 and not g.state.get("heretic_public") and any(
                g.char[x] == self.name and x in g.alive for x in range(g.n)):
            g.state["heretic_public"] = True
            g.log("  The Heretic says so: whoever wins, loses.")
        return None


class Ogre(Outsider):
    """On its first night, chooses a player (not itself): it becomes their alignment - not knowing
    which - even if drunk or poisoned. (Blind on night 1: the player to its right, to follow their
    vote like a Butler, or anyone.) Turned evil, it plays on as good. Jinxes: a Spy registers evil
    to it; a Recluse may - and then it learns it's evil; an evil one a Pit-Hag made stays evil."""
    name = "Ogre"
    first_night = other_nights = 36.5

    def wakes(self, g, p):  # (its first night as the Ogre - a Pit-Hag's made one too)
        return g.char[p] == self.name and (self.name, p) not in g.state and p in g.alive

    def night(self, g, p):
        others = [x for x in range(g.n) if x != p]
        t = (p + 1) % g.n if g.rng.random() < 0.5 else g.rng.choice(others)
        g.state[(self.name, p)] = t
        recluse = g.char[t] == "Recluse" and g.st.lean_evil()  # (jinx: registering evil to it - it learns so)
        evil = t in g.evil or recluse  # (jinx: a Spy registers as evil to it - it is)
        if evil and p not in g.evil:
            g.realign(p, "evil", fooled=not recluse)  # (it doesn't know - but a Recluse's way, it does)
            g.log(f"  The Ogre {g.name(p)} chose {g.name(t)}: evil now.")
        elif not evil and p in g.evil and not g.state.get(("evil ogre", p)):
            g.realign(p, "good")  # (a good pick: good)
        return None

    def filter_votes(self, g, cast):
        out = list(cast)
        for k, (v, x, yes) in enumerate(cast):
            master = g.state.get((self.name, v))
            if yes and g.char[v] == self.name and master is not None and not any(w == master and y for w, _, y in cast):
                out[k] = (v, x, False)  # (it follows its pick's vote)
        return out

    def grim_night(self, run, holder, night):
        """Night 1: it took its pick's alignment - evil about as often as the evil are among the others."""
        if night != 1 or holder in run.evil or ("ogre", holder) in run.done:
            return []
        frac = len(run.evil) / max(len(run.char) - 1, 1)

        def turn(r):
            r.become(night, holder, r.char[holder], evil=True)
            r.done.add(("ogre", holder))
        return [(frac, turn)]


class PlagueDoctor(Outsider):
    """When it dies, the Storyteller gains a Minion ability (here an easy one: each night poisoning a
    random Townsfolk - or, once, killing one, never so the game ends)."""
    name = "Plague Doctor"
    harmful = True
    acts_from_grave = True
    poisons_nightly = kills_once = True  # (for the hard logic: what the Storyteller's ability might do)
    first_night, other_nights = 8.8, 8.8

    def on_death(self, g, p, cause):
        if g.char[p] == self.name and not g.broken(p):
            g.state[("plague", p)] = g.rng.choice(["Poisoner", "Assassin"])
            g.log(f"  The Plague Doctor {g.name(p)} died: the Storyteller has a {g.state[('plague', p)]}'s ability.")

    def wakes(self, g, p):  # (the Storyteller's turn - once it's dead)
        return p not in g.alive and ("plague", p) in g.state

    def night(self, g, p):
        kind = g.state[("plague", p)]
        townsfolk = [x for x in g.alive if g.kind_of(x) == "T" and x not in g.evil]
        if not townsfolk:
            return None
        t = g.rng.choice(townsfolk)
        if kind == "Poisoner":
            g.add_effect(t, "poisoned", None, until=("dusk", g.night_no), tied=False)
        elif ("plague kill", p) not in g.used and g.night_no >= 2 and len(g.alive) > 4 and g.rng.random() < 0.5:
            g.used.add(("plague kill", p))
            g.log(f"  The Storyteller's Assassin ability kills {g.name(t)}.")
            g.kill(t, "ability", unstoppable=True)
        return None

    def grim_night_deaths(self, G, k, holder, night, ctx):
        if G.death_window is not None and G.death_window[holder] > night:
            return set(), set(), 0, 0  # (alive: nothing yet)
        return set(), set(), 1, 0  # (its once-a-game kill: kills_once)


class Hatter(Outsider):
    """If it died today or tonight, the Minion and Demon players may choose new Minion and Demon
    characters (not in play). (Mostly they switch - but not to a Fearmonger, whose announcement
    would confirm the Hatter died; with a Vortox on the script, the Demon as often stays.)"""
    name = "Hatter"

    def on_death(self, g, p, cause):
        if g.char[p] == self.name and not g.broken(p):
            g.state["hatter_night"] = g.night_no if g.phase == "night" else g.night_no + 1

    def storyteller_night(self, g, holder):
        if g.state.get("hatter_night") != g.night_no or g.char[holder] != self.name:
            return
        g.state.pop("hatter_night")
        vortox = any(c.falsifies_info for c in g.script if c.kind == "D")
        for x in sorted(g.alive & g.evil - g.fooled):
            kind = g.kind_of(x)
            if kind not in "MD" or g.rng.random() >= 0.6 or (kind == "D" and vortox and g.rng.random() < 0.5):
                continue
            # (jinx: never Lil' Monsta - a Demon choosing it would also choose a Minion to become)
            free = [c for c in g.script_chars(kind, held=True) if c not in g.char and c != "Fearmonger"
                    and not REGISTRY[c].believes_good and not REGISTRY[c].chooses_minions
                    and not (c == "Leviathan" and g.day >= 5)]  # (jinx)
            if free:
                new = g.rng.choice(free)
                g.log(f"  The Hatter's dead: {g.name(x)} becomes the {new}.")
                g.change(x, new, quiet=True)

    def grim_night(self, run, holder, night):
        """The night it died (or after its day death): the Demon may have become another Demon."""
        died = [x for x in run.seen.died_night(night) + run.seen.died_day(night - 1) if x == holder]
        if not died or ("hatter",) in run.done:
            return []
        # (jinx: a Demon choosing Lil' Monsta would choose a Minion to become - it never chooses it)
        to = [c for c in run.names if REGISTRY[c].kind == "D" and REGISTRY[c].seated and c not in set(run.char)
              and not REGISTRY[c].chooses_minions]

        def retype(r, c):
            r.become(night, r.demon, c)
            r.done.add(("hatter",))
        return [(0.6 / len(to), lambda r, c=c: retype(r, c)) for c in to] if to else []


# ================================================================ Fall of Rome
class Spartacus(Outsider):
    """If an evil player guesses them (once - one guess for the evil team: a wrong one uses it up),
    their team loses. Might register as a Townsfolk - each day only if they publicly claimed to
    be Spartacus ("I Am Spartacus!"): then a Haruspex sees a Townsfolk. (It claims Spartacus every
    day while something may hunt it, and another good character, keeping its own quiet. Evil
    guesses only once it knows who it is.)"""
    name = "Spartacus"
    also_registers = "T"
    misclaims = keeps_cover = True  # (says it's another good character: evil hunts its name)
    harmful = True                  # (alive, evil may yet guess it)

    def spartacus_odds(self, g, p):
        """Always, while something may be hunting it (to register as a Townsfolk to it)."""
        if g.plays_evil(p):
            return super().spartacus_odds(g, p)
        return 1.0 if self.in_play_share(g, "hunts_spartacus") > 0.02 else 0.0

    def claimed_today(self, g, p):
        """Claimed Spartacus today - or no day has passed yet (before the first, the rule doesn't bite:
        it may register as a Townsfolk)."""
        return g.day == 0 or p in g.state.get("spartacus", {}).get(g.day, ())

    def registers_as(self, g, p):
        return {"O", "T"} if self.claimed_today(g, p) else {"O"}

    def shown_as(self, g, p):
        if self.claimed_today(g, p):
            return [(self.name, False), (g.rng.choice(g.script_chars("T")), False)]
        return [(self.name, False)]

    def day_start(self, g):
        """Evil players guess, each once - when they know who it is."""
        if self.name not in g.char:
            return None
        known = g.state.get("evil_knows_spartacus")
        if known is None and g.evil_knows_roles:
            known = next((x for x in range(g.n) if g.char[x] == self.name), None)
        if known is None:
            return None
        guesser = next((e for e in sorted(g.alive) if g.plays_evil(e)), None)
        if guesser is None or "spartacus guessed" in g.state:
            return None
        g.state["spartacus guessed"] = True
        g.log(f"  {g.name(guesser)} guesses {g.name(known)} is Spartacus.")
        if g.char[known] == self.name and g.active(known):
            g.stats["win_reason"] = "spartacus guessed"
            return "good" if known in g.evil else "evil"
        return None


class BadOmen(Drunk):
    """Doesn't know it: believes it's a Townsfolk, but its information is false. Might register as
    evil, even if dead. [Set up as the Drunk: a Townsfolk's token in the bag.] (A Physician's
    pick gets true information.)"""
    name = "Bad Omen"
    false_info = True
    also_registers = "M"


class TheTwins(Outsider):
    """Starts knowing a player (Remus): if either of them is executed, every Townsfolk is drunk
    until dusk tomorrow. (It says who Remus is, so the town spares them both.)"""
    name = "The Twins"
    harmful = execution_harms = True
    first_night = 40.5

    def setup(self, g):
        for x in range(g.n):
            if g.char[x] == self.name:
                g.state[("remus", x)] = g.rng.choice([y for y in range(g.n) if y != x])

    def night(self, g, p):
        if g.night_no == 1 and ("remus", p) in g.state:
            g.deliver(p, g.statement(self.name, p, (g.state[("remus", p)],), True))

    def fake(self, g, e):
        if g.night_no == 1:
            g.hold(e, g.statement(self.name, e, (g.rng.choice([y for y in range(g.n) if y != e]),), True))

    def grim_poisons(self, G, window):
        """Every Townsfolk, the night after the day it or its Remus (as it said) was executed - in
        each Grimoire where it's the real, working Twins."""
        rec = getattr(G, "rec", None)
        if rec is None or G.death_window is None or self.name not in G.code:
            return None
        out = np.zeros((G.K, G.n), dtype=bool)
        for s, sts in rec.room.blocks.items():
            for st in sts:
                if st.kind != self.name:
                    continue
                pair = (s, st.args[0])
                executed = [x for x in pair if x not in rec.night_killed and G.death_window[x] == window - 0.5]
                if executed and (s in executed or G.death_window[s] > window - 0.5):  # (alive then - or the one executed)
                    real = (G.char[:, s] == G.code[self.name]) & (G.drunk != s)
                    out |= real[:, None] & (G.kind == "T")
        return out

    def after_execution(self, g, holder, p):
        remus = g.state.get(("remus", holder))
        if g.char[holder] != self.name or g.broken(holder) or p not in (holder, remus) \
                or (holder != p and not g.active(holder)):
            return  # (a dead Twins' Remus executed: nothing - its ability ended with it)
        g.log(f"  The Twins: every Townsfolk is drunk until dusk tomorrow.")
        for x in range(g.n):
            if g.kind_of(x) == "T":
                g.add_effect(x, "drunk", holder, until=("dusk", g.day + 1), tied=False)

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        return np.ones(G.K)  # (anyone can be Remus)

    def describe(self, st):
        return f"Remus is {P(st.args[0])}"


class Winemaker(Outsider):
    """Its Townsfolk neighbours (the nearest each way) are drunk - except every other night (and
    the day after), when the Winemaker is drunk itself. [The Storyteller's choice: odd or even
    nights - its neighbours drunk on night 1 if one of them learns something only then.] (Read by
    the town as maybe drunk any night: nobody knows which.) Only while alive."""
    name = "Winemaker"
    harmful = True

    def setup(self, g):
        here = [x for x in range(g.n) if g.char[x] == self.name]
        first = any(g.registry[g.char[q]].timing == "first_night"
                    for x in here for q in (nearest(x, s, g.n, lambda q: g.kind_of(q) == "T") for s in (-1, 1))
                    if q is not None)
        # drunk itself on odd nights - or even: its neighbours drunk on night 1 when that's their only one
        g.state["winemaker_odd"] = False if first else g.rng.random() < 0.5

    def poisons(self, g, holder):
        if (g.night_no % 2 == 1) == g.state.get("winemaker_odd", True):
            return set()
        near = [nearest(holder, step, g.n, lambda q: g.kind_of(q) == "T") for step in (-1, 1)]
        return {q for q in near if q is not None}

    def grim_poisons(self, G, window):
        """Its neighbours, on the nights it isn't drunk itself - which nights, each Grimoire's own
        guess (half of them odd, half even: the town doesn't know)."""
        from .demons import NoDashii
        out = NoDashii.grim_poisons(self, G, window)
        if out is None:
            return None
        odd = (np.arange(G.K) * 2654435761 >> 11) & 1 == 1  # (a fixed, well-mixed half)
        drunk_itself = odd == (window % 2 == 1)
        return out & ~drunk_itself[:, None]
