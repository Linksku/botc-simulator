"""Demons: each night (not the first), they kill - or something like it.

DemonBase holds what every Demon shares: waking (not if an Exorcist found it tonight), who it
goes for (kill_value, the room's trust, now and then sparing the top target to frame them,
sometimes the Lunatic's pick so the Lunatic keeps believing), and the Lunatic's nights: a good
player who believes they're this Demon wakes and "kills", and nothing happens - the real Demon
learns their choices.
"""
import itertools
from collections import Counter
import math

import numpy as np

from ..grimoire import at_night
from ..outlook import win_chance, world_wins
from ..util import named, nearest

from .base import DEMON_SLOT, REGISTRY, UNKNOWN, Character, P, knows_heretic


class DemonBase(Character):
    picks_players = True
    kind = "D"
    other_nights = DEMON_SLOT
    victims = 1  # how many players it attacks a night

    def wakes(self, g, p):
        if g.state.get("exorcised") == (g.night_no, p):
            return False  # the Exorcist chose it: it doesn't wake tonight
        if g.state.get("no_demon_kill") == g.night_no and p in g.demons:
            g.malfunctioned(p)  # (its kill didn't happen)
            return False  # a Pit-Hag made a Demon: tonight's deaths were the Storyteller's
        if g.night_no in g.state.get("no_kill_nights", ()) and p in g.demons:
            return False  # no kill tonight: a Princess's executee, a Lycanthrope's kill
        return (p in g.alive or p in g.undead) and (p in g.demons or p in g.deluded)

    def night(self, g, p):
        if p in g.demons and g.broken(p):  # drunk or poisoned (a Sailor, a Courtier, a Minstrel...): no kill
            g.log(f"  The {self.name} {g.name(p)} is drunk or poisoned: nothing happens.")
            g.malfunctioned(p)
            return None
        if p in g.deluded:  # the Lunatic: chooses as this Demon would, and nothing happens
            picks = self.lunatic_picks(g, p)
            g.state.setdefault("lunatic_picks", {})[(g.night_no, p)] = picks
            g.log(f"  {g.name(p)} (the Lunatic) 'attacks' {', '.join(g.name(t) for t in picks) or 'nobody'}.")
            return None
        return self.act(g, p)

    def most_kills(self, quiet_last_night, death_today):
        """The most players it can kill tonight (what the town fears): its kill - a Shabaloth's
        two; none for a Demon that doesn't (a Leviathan). `quiet_last_night`: nobody died last
        night (a Po that chose nobody); `death_today`: someone died today (a Zombuul's rest)."""
        return self.victims if self.other_nights is not None else 0

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """Its kill (a Shabaloth: two) - from the second night; none for a Demon that doesn't (a
        Leviathan). (A Demon dead in the night used its kill on itself: logic.deaths_ok.)"""
        if night < 2 or self.other_nights is None:
            return set(), set(), 0, 0
        return set(), set(), self.victims, 0

    def lunatic_picks(self, g, p):
        """What a Lunatic believing it's this Demon chooses (each Demon its own rhythm)."""
        return self.picks(g, p, self.victims)

    def picks(self, g, p, k):
        """k victims: its first target (maybe a dead player, sinking the kill), then others."""
        out = []
        for _ in range(k):
            t = self.first_target(g, p) if not out else self.choose_victim(g, p, exclude=out)
            if t is not None:
                out.append(t)
        return out

    def attack_all(self, g, p, picks):
        """Attack each pick in turn - choosing the Goon makes the Demon drunk from then on: the
        attacks before it resolve, the rest don't (the almanac: a Shabaloth's first victim dies)."""
        for t in [t for t in picks if t in g.alive or t in g.undead]:
            if not g.chosen(p, t):
                g.log(f"  The {self.name} chose the Goon: drunk now, its other attacks fail.")
                return
            g.demon_attack(t, source=p)

    def first_target(self, g, p):
        """Tonight's (first) choice: a victim - or a dead player, sinking the kill (sink_target); itself,
        if it thinks a Heretic's in play (good's win is evil's); its Vizier, before the final three."""
        if p in g.demons and g.plays_evil(p) and knows_heretic(g, p):
            return p
        must = g.state.get("demon_must")  # (jinx: a Magician guessed the Wraith)
        if must is not None and must[0] == g.night_no and must[1] in g.alive:
            return must[1]
        vizier = [x for x in g.alive & g.teammates(p) if g.char[x] == "Vizier"]
        if vizier and p in g.demons and len(g.alive) <= 5:
            return vizier[0]
        t = self.sink_target(g, p)
        if t is None and p in g.demons and g.plays_evil(p) and g.rng.random() < g.cfg.evil_logic:
            t = next((x for x in (c.frame_kill(g, p) for c in g.script) if x is not None), None)
            if t is not None:
                g.log(f"  (the Demon kills {g.name(t)} to frame their nominator)")
        # (not one its team's already killing tonight - a Haruspex's, an Assassin's: they plan the night together)
        team = tuple(g.state.get("team_kills", {}).get(g.night_no, ())) if g.knows_team else ()
        return t if t is not None else self.choose_victim(g, p, team)

    def sink_target(self, g, p):
        """A dead player to "attack" (nobody dies), or None. When someone else's ability will add
        a death tonight (a Gossip who named the Demon), the count the town sees in the morning can
        point at the Demon; sinking its own kill keeps the count to its usual rhythm. It sinks if
        the town, as the Demon reads it (the public picture after each count), would suspect it
        clearly less."""
        if p not in g.demons or not g.plays_evil(p) or p in g.deluded:
            return None
        extra = sum(g.ability(x).extra_deaths(g, x) for x in g.teammates(p))  # (its team's: a Godfather's)
        pairs = tuple(g.state.get("gossip_pairs", {}).get(g.night_no - 1, ()))
        extra += sum(1 for s, t in pairs if p in named(t) and s not in g.teammates(p))  # (a "Gossip" named it - real or not)
        dead = [x for x in range(g.n) if x not in g.alive and x not in g.undead]
        if dead and self.backs_bluff(g, p):
            g.log(f"  The {self.name} sinks its kill (a teammate's protector bluff explains a quiet night).")
            return g.rng.choice(dead)
        if not extra or not dead:
            return None
        b = g.behaviour["sink"]
        b[1] += 1
        if g.rng.random() >= g.cfg.evil_logic:
            return None
        k = len(g.died_tonight) + self.victims + extra
        day_death = bool(g.state.get("day_deaths", {}).get(g.day))
        seen = [g.room_after([g.statement("Night Deaths", None, pairs, (j, day_death))])[0][p] for j in (k, k - 1)]
        if seen[0] - seen[1] < 0.05:
            return None
        b[0] += 1
        g.log(f"  The {self.name} sinks its kill (the count would point at it).")
        return g.rng.choice(dead)

    def backs_bluff(self, g, p):
        """Once a game, now and then: a teammate claims a character that could explain a night
        nobody died (a Soldier, a Monk) - a quiet night backs the bluff."""
        if ("backed bluff", p) in g.used or g.night_no < 2:
            return False
        bluffers = [x for x in g.alive & g.teammates(p) if x != p
                    and (c := g.record.claims.get(x)) and g.registry[c].stops_night_death]
        if not bluffers or g.rng.random() >= 0.25 * g.cfg.evil_logic:  # (rough)
            return False
        g.used.add(("backed bluff", p))
        return True

    def act(self, g, p):
        """The real Demon's night: by default, attack one player."""
        t = self.first_target(g, p)
        if t is not None:
            g.log(f"  The {self.name} attacks {g.name(t)}.")
            g.state.setdefault("attacked", {}).setdefault(g.night_no, set()).add(t)
            g.demon_attack(t, source=p)
        return g.over()

    def choose_victim(self, g, p, exclude=()):
        """The good player it gains most by killing (kill_value: what the Demon thinks they
        are, how much the room trusts them, how hard they've gone after it) - but now and then
        it spares that one to frame them later (surviving looks evil); and, with a Lunatic
        about, sometimes the Lunatic's pick (so the Lunatic keeps believing)."""
        rng, cfg = g.rng, g.cfg
        if not g.plays_evil(p):  # a good Demon (a Pit-Hag's doing): goes for the evil Demon - and, before
            cands = [x for x in g.alive if x != p and x not in exclude]  # the final 3, kills itself (good
            if len(g.alive) <= 4 or not cands:                           # can't win while it lives)
                return p
            return g.top_suspect(p, cands)
        team = g.teammates(p)
        twins = g.state.get("twins")  # (the good twin alive keeps good from winning: leave them)
        spare = {twins[1]} if twins and twins[0] in g.evil and g.knows_team and p in g.demons else set()
        good = [x for x in g.alive if x not in team and x not in exclude and x not in spare] or \
            [x for x in g.alive if x not in team and x not in exclude]
        safe = [x for x in good if any(c.kind == "F" and c.protects(g, None, x, "demon") for c in g.script)]
        good = [x for x in good if x not in safe] or good  # (evil know who a Storm Catcher keeps safe)
        if not good:
            return None
        if p in g.demons:  # copy a Lunatic's kill while it's a useful decoy (else its targets look spared)
            lunatic = {(t, q) for (n, q), ts in g.state.get("lunatic_picks", {}).items() if n == g.night_no
                       for t in ts if t in good}
            decoy = [t for t, q in lunatic if g.room.beliefs()[0][q] >= 0.15]
            if decoy and rng.random() < cfg.follow_lunatic:
                return decoy[0]
        if cfg.demon_kill == "random":
            return rng.choice(good)
        _, p_evil = g.room.beliefs()
        # who already lived through its attack: protected then (a Monk's, an Innkeeper's, a Soldier) and
        # likely again - each failure makes them a worse target (even to an unthinking Demon)
        failed = Counter(g.state.get("failed_kills", {}).values())
        if rng.random() >= cfg.evil_logic:
            return g.rough_pick(good, lambda t: (1 - p_evil[t]) * 0.2 ** failed[t])

        # (a Lunatic knows only what's public: the claims - not evil's whispers or a Spy's Grimoire)
        view = (lambda x: g.claimed(x) or UNKNOWN) if p in g.deluded else g.evil_view
        covered = {t for t in good for q in g.alive if q != t and q not in team  # e.g. a Tea Lady's good
                   and not view(q).hidden_choice and view(q).protects(g, q, t, "demon")}  # neighbours
        hunted = g.against_demon if p not in g.deluded else {}  # (who went after the real Demon: evil's to know)

        def value(t):
            c = view(t)
            v = c.kill_value(g, t) * (1 - p_evil[t]) + hunted.get(t, 0) * 0.1 * c.kill_factor
            return v * (0.1 if t in covered else 1.0) * 0.2 ** failed[t]
        ranked = sorted(good, key=lambda t: (-value(t), rng.random()))
        if len(ranked) > 2 and rng.random() < cfg.imp_frame:
            return ranked[1]  # spare the top target, to frame them
        return ranked[0]

    def willing_to_die(self, g):
        """(Only good players vote as themselves: a good Demon, made by a Pit-Hag) - not while it
        can still hunt the evil Demon; it kills itself before the final 3 instead."""
        return 1.0 if len(g.alive) <= 4 else 0.0

    def onto_me(self, g, p, level=0.4):
        """The town is onto p: its top Demon suspect, and clearly so."""
        p_demon = g.room.beliefs()[0]
        return p_demon[p] >= level and p_demon[p] >= max(p_demon[x] for x in g.alive)


class Imp(DemonBase):
    """Each night (not the first), chooses a player: they die. If it chooses itself, it dies
    and a Minion becomes the Imp (the starpass)."""
    name = "Imp"

    def act(self, g, p):
        t = self.pick(g, p)
        if t is None:
            return g.over()
        g.log(f"  The Imp attacks {g.name(t)}.")
        if t != p:
            g.demon_attack(t, source=p)
            return g.over()
        if g.kill(p, "demon", source=p, reason="imp suicide") and g.winner is None:
            g.stats["starpasses"] += 1
        return g.over()

    def pick(self, g, p):
        """Usually choose_victim; sometimes itself (the starpass): when the town is clearly onto it
        (its top suspect, starpass_threat or more) and handing the Demonhood on hurts good more than
        tonight's kill and an evil player kept alive (pass_pays: evil's own outlook - a suspected
        Demon still votes). At 4 alive too, if that pays."""
        p_demon, p_evil = g.room.beliefs()
        minions = [x for x in g.alive & g.minions if p_evil[x] < 0.6] if g.knows_team else []
        if minions and self.onto_me(g, p, level=g.cfg.starpass_threat) and len(g.alive) >= 4 \
                and g.rng.random() < g.cfg.evil_logic and self.pass_pays(g, p, minions):
            return p
        return self.first_target(g, p)

    def pass_pays(self, g, p, minions):
        """Would passing the Demonhood lower good's chances more than tonight's kill would?
        (outlook: the evil team sees the truth.) The heir is the Storyteller's pick - assume the
        least suspected minion."""
        p_evil = g.room.beliefs()[1]
        heir = min(minions, key=lambda m: p_evil[m])
        world = g.truth_world(heir, g.evil, as_char=self.name)
        if world is None:
            return False
        passed = float(world_wins(g, removed=(p,))[world])
        return passed < win_chance(g, "truth", kills=1) - 0.02

    def grim_successors(self, run, holder, demon, night, by_night):
        """Dead in the night by its own choice: a Minion has it now - or, with no Minion alive, maybe
        a Recluse registering as one (who stays good: a good Imp)."""
        if holder != demon or not by_night:
            return []
        alive = run.seen.alive_night(night)
        if len(alive) >= 5 and any(REGISTRY[run.char[x]].heir_first and x in run.evil for x in alive):
            return []  # (a Scarlet Woman takes it, by her own rule - unless poisoned: not modelled)
        alive = run.seen.alive_after(night)
        out = [(1.0, lambda r, x=x: r.make_demon(night, x, self.name)) for x in alive
               if x in run.evil and REGISTRY[run.char[x]].kind == "M"]
        rate = run.seen.cfg.st_recluse_starpass
        if not out and rate:  # (the Storyteller's call - after the Imp's odd choice)
            out = [(rate, lambda r, x=x: r.make_demon(night, x, self.name, evil=False)) for x in alive
                   if x not in run.evil and "M" in {REGISTRY[run.char[x]].kind} | set(REGISTRY[run.char[x]].also_registers)]
        return out

    def starpass_heir(self, g, minions):
        """The Storyteller's choice among the living Minions: the least suspected if helping evil,
        else the most. With none, maybe a Recluse registering as one - who stays good (a good Imp:
        rarely any use, but legal)."""
        evil = g.st.lean_evil()
        cands = list(minions)
        if not cands and evil and g.rng.random() < g.cfg.st_recluse_starpass:
            cands = [x for x in sorted(g.alive - g.evil) if "M" in g.might_register(x)]
        p_demon = g.room.beliefs()[0]
        sign = -1 if evil else 1
        return max(cands, key=lambda x: sign * p_demon[x]) if cands else None


# ================================================================ Bad Moon Rising
class Zombuul(DemonBase):
    """Each night (not the first), if nobody died today, chooses a player: they die. The first
    time it dies, it lives on but registers as dead."""
    name = "Zombuul"
    seems_to_die = True
    other_nights = 30.1

    def grim_night_deaths(self, G, k, holder, night, ctx):
        if night < 2 or ctx.day_died.get(night - 1):
            return set(), set(), 0, 0  # (somebody died today: it doesn't kill)
        return set(), set(), 1, 0

    def most_kills(self, quiet_last_night, death_today):
        return 0 if death_today else 1  # (somebody died today: it doesn't kill)

    def wake_chance(self, night):
        return 0.0 if night <= 1 else 0.6  # (only after a day nobody died)

    def grim_wake_chance(self, G, x, night):
        if night <= 1 or getattr(G, "rec", None) is None:
            return np.full(G.K, self.wake_chance(night))
        return np.full(G.K, 0.0 if self.day_deaths(G, night - 1) else 1.0)

    def lunatic_picks(self, g, p):
        if g.state.get("day_deaths", {}).get(g.day):
            return []  # (a quiet night after a day with a death)
        return super().lunatic_picks(g, p)

    def death_odds(self, k, day_death, quiet_before=False):
        if day_death:  # it doesn't kill after a day with a death
            return {0: 0.82, 1: 0.13, 2: 0.04}.get(k, 0.01)
        return super().death_odds(k, day_death, quiet_before)

    def wakes(self, g, p):
        if g.state.get("day_deaths", {}).get(g.day):
            return False  # somebody died today: it doesn't wake (nor a Lunatic believing it's one)
        return super().wakes(g, p)

    def choose_victim(self, g, p, exclude=()):
        # itself, while its first death is unspent and the town's onto it: it seems to die
        if p in g.demons and (self.name, p) not in g.used and p in g.alive and self.onto_me(g, p, 0.35) \
                and g.rng.random() < g.cfg.evil_logic:
            return p
        return super().choose_victim(g, p, exclude)

    def grim_successors(self, run, holder, demon, night, by_night):
        """Its first death only seems one."""
        if holder != demon or (self.name, "faked") in run.done:
            return []

        def fake(r):
            r.done.add((self.name, "faked"))
            r.goes_on()
        return [(1.0, fake)]

    def fakes_death(self, g, p):
        if (self.name, p) in g.used or g.broken(p):  # (drunk or poisoned, it just dies)
            return False
        g.used.add((self.name, p))
        return True


class Pukka(DemonBase):
    """Each night, chooses a player: they're poisoned. The player it poisoned before dies, then
    is healthy again."""
    name = "Pukka"
    first_night, other_nights = 14, 30.2
    delayed_kill = poisons_nightly = True
    malfunctions = 0.5

    def act(self, g, p):
        prev = g.state.get("pukka_poisoned")
        t = self.choose_victim(g, p, exclude=[prev] if prev is not None else [])
        if t is not None and not g.chosen(p, t):  # (the Goon: the Pukka is drunk tonight - no poison, no death)
            return g.over()
        g.state["pukka_poisoned"] = t
        if t is not None:
            g.add_effect(t, "poisoned", p, until=None)
            g.log(f"  The Pukka poisons {g.name(t)}.")
        self.strike(g, p, prev, keep=t)
        return g.over()

    def strike(self, g, p, prev, keep=None):
        """The player it poisoned before dies (still poisoned), then is healthy."""
        if prev is not None and prev in g.alive:
            g.kill(prev, "demon", source=p)
        g.effects = [e for e in g.effects if not (e["source"] == p and e["char"] == self.name and e["target"] != keep)]

    def storyteller_night(self, g, holder):
        """Chosen by the Exorcist, it doesn't wake - but its earlier victim still dies tonight."""
        if g.state.get("exorcised") == (g.night_no, holder) and holder in g.demons and not g.broken(holder):
            prev = g.state.pop("pukka_poisoned", None)
            self.strike(g, holder, prev)


class Shabaloth(DemonBase):
    """Each night (not the first), chooses 2 players: they die. A dead player it chose last
    night might be regurgitated (the Storyteller's call). Dead players can be chosen: with a
    Minion dead and evil behind, one choice may be that Minion - for a Storyteller helping evil
    to bring back. (Choosing someone already dead shows: a player brought back who died before
    last night was chosen dead - most likely the Shabaloth's Minion.)"""
    name = "Shabaloth"
    victims = 2
    revives = True
    other_nights = 30.3

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.05, 1: 0.27, 2: 0.6}.get(k, 0.08)

    def act(self, g, p):
        """Atomic: any regurgitation (last night's choice - before it wakes: the almanac) and
        tonight's kills happen together, then the game's checked (with 4 alive, two killed and one
        brought back doesn't end it)."""
        g.state["shabaloth_acted"] = g.night_no
        g.deferring = True
        self.regurgitate(g, p)
        picks = self.lunatic_picks(g, p)  # (the same choice: two victims)
        last = g.state.get("shabaloth_last", [])
        lost = [m for m in sorted(g.minions - g.alive) if m in g.evil and m not in last]
        if lost and len(picks) == 2 and p in g.demons and g.knows_team and "regurgitated" not in g.state \
                and g.st.good_chance() > 0.6 and g.rng.random() < 0.5 * g.cfg.evil_logic:
            picks[1] = g.rng.choice(lost)  # (a dead Minion: nothing happens tonight)
        g.state["shabaloth_last"] = picks
        for t in picks:
            g.log(f"  The Shabaloth attacks {g.name(t)}.")
        self.attack_all(g, p, picks)
        g.deferring = False
        return g.over()

    @staticmethod
    def checkmate_with(g, m):
        """Would bringing Minion m back hand evil a forced win? If evil's votes match all good can
        raise (the living and their unspent ghost votes) and reach the threshold, evil ties every
        nomination every day - no execution ever lands - while the Demon kills: yes. A Devil's Advocate
        saves the Demon only once: yes only if tonight's two kills then end it (two left, or no good
        player). E.g. 5 alive, 2 evil with a Devil's Advocate: saved, two die, 3 left, executable the
        next day - no; 6 alive, 3 evil, two good ghosts: good's 5 votes beat evil's 3 - no."""
        alive, evil = len(g.alive) + 1, len(g.alive & g.evil) + 1
        good_votes = (alive - evil) + sum(1 for x in g.ghost if x not in g.evil and x not in g.alive)
        if evil >= good_votes and 2 * evil >= alive:
            return True  # (evil ties whatever good puts up, every day - ghost votes only get spent - while it kills)
        if not any(g.char[x] == "Devil's Advocate" for x in (g.alive & g.evil) | {m}):
            return False  # (good can land an execution)
        left = alive - 2  # (the one day the Devil's Advocate saves the Demon; the Shabaloth's two tonight)
        return left <= 2 or left - evil <= 0

    def regurgitate(self, g, p):
        """Convention: one regurgitation a game, not late - a Minion only when evil is losing badly
        (and it can't give evil half the votes); otherwise, good losing or the game close, a good player
        (so whoever comes back is most likely good: the town reads it so)."""
        dead = [x for x in g.state.get("shabaloth_last", []) if x not in g.alive]
        evil, good = [x for x in dead if x in g.evil], [x for x in dead if x not in g.evil]
        back = None
        if "regurgitated" not in g.state and len(g.alive) > 5:
            chance = g.st.good_chance()
            # (a Minion back only when evil is losing badly - and never into a checkmate: evil holding half
            # the votes - a tie clears the block; no execution leaving no good player tonight; a Devil's
            # Advocate to save the Demon from the town's last executions)
            if evil and chance > 0.75:
                safe = [m for m in evil if not self.checkmate_with(g, m)]
                back = g.rng.choice(safe) if safe else None
            elif good and chance <= 0.75 and g.rng.random() < 0.5:  # (otherwise - good losing, or a close game -
                back = g.rng.choice(good)                             # a good one)
        if back is not None:
            g.state["regurgitated"] = True
            before = g.record.death_window[back] < g.night_no - 1  # dead before it was chosen
            g.revive(back)
            if before:  # chosen while already dead: the Demon wanted them back
                g.record.lean(("chosen dead", back), back, math.log(10))

    def storyteller_night(self, g, holder):
        """A night it didn't act (exorcised - its ability still works, unwoken - or drunk): it
        chose nobody; unwoken but sober, last night's choice may still come back."""
        if g.char[holder] != self.name or g.night_no < 2 or g.state.get("shabaloth_acted") == g.night_no:
            return
        if holder in g.demons and g.active(holder) and not g.broken(holder):
            self.regurgitate(g, holder)
        g.state["shabaloth_last"] = []


class Po(DemonBase):
    """Each night (not the first), may choose a player: they die. If its last choice was nobody,
    it chooses 3 players tonight. (It holds back whenever it can - three kills every other night
    beat one a night - and always when that sets up a checkmate.)"""
    name = "Po"
    other_nights = 30.4

    def most_kills(self, quiet_last_night, death_today):
        return 3 if quiet_last_night else 1  # (charged: it chose nobody last night)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        if night < 2:
            return set(), set(), 0, 0
        return set(), set(), (3 if night >= 3 and self.chose_nobody(G, k, holder, night - 1, ctx) else 1), 0

    def chose_nobody(self, G, k, holder, t, ctx):
        """Could the Po (`holder`) have chosen nobody on night t - every death then the other
        characters' doing, by their own rules?"""
        before = at_night(G, t - 1)
        rest, more = set(ctx.died.get(t, ())), 0
        for x in range(G.n):
            c = REGISTRY[G.names[before.char[k, x]]]
            dead = G.death_window is not None and G.death_window[x] <= t
            if x == holder or c.kind == "D" or G.drunk[k] == x or dead:
                continue
            f, m, extra, _ = c.grim_night_deaths(G, k, x, t, ctx)
            rest, more = rest - f - m, more + extra
        return len(rest) <= more

    def death_odds(self, k, day_death, quiet_before=False):
        if quiet_before:  # it held back last night (or was stopped): three tonight - a quiet night again is rare
            return {0: 0.04, 1: 0.12, 2: 0.2}.get(k, 0.64)
        return {0: 0.35, 1: 0.3, 2: 0.1}.get(k, 0.25)  # charging, then three

    def lunatic_picks(self, g, p):
        charged = g.state.get(("po_charged", p), False)  # (a Lunatic charges like a Po too)
        if not charged and len(g.alive) >= 4 and g.rng.random() < g.cfg.po_charge:
            g.state[("po_charged", p)] = True
            return []
        g.state[("po_charged", p)] = False
        out = []
        for _ in range(3 if charged else 1):
            t = self.choose_victim(g, p, exclude=out)
            if t is not None:
                out.append(t)
        return out

    def night(self, g, p):
        """Drunk or poisoned, its choice still counts (nobody dies): choosing nobody charges it,
        and a charged Po's three choices use up the charge."""
        if p in g.demons and g.broken(p) and p not in g.deluded:
            g.log(f"  The {self.name} {g.name(p)} is drunk or poisoned: nothing happens.")
            g.malfunctioned(p)
            return self.act(g, p, kills=False)
        return super().night(g, p)

    def act(self, g, p, kills=True):
        charged = g.state.get("po_charged", False)
        # charge whenever it can (1.5 kills a night) - and always when the day's execution plus three
        # kills would leave two (a checkmate)
        checkmate = len(g.alive) - 1 - 3 <= 2
        if not charged and len(g.alive) >= 4 and (checkmate or g.rng.random() < g.cfg.po_charge):
            g.state["po_charged"] = True
            g.log("  The Po chooses nobody.")
            return g.over()
        g.state["po_charged"] = False
        picks = self.picks(g, p, 3 if charged else 1)
        for t in picks:
            g.log(f"  The Po attacks {g.name(t)}.")
        if kills:
            self.attack_all(g, p, picks)
        return g.over()


# ================================================================ Sects & Violets
class FangGu(DemonBase):
    """Each night (not the first), chooses a player: they die. The first Outsider it kills
    becomes an evil Fang Gu, and it dies instead. [+1 Outsider] It jumps on purpose once the
    town is onto it."""
    name = "Fang Gu"
    other_nights = 30.5
    preys_on = "O"

    outsider_shifts = (1,)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """Before its jump, its kill can't be an Outsider (attacking one, it jumps and dies
        instead - unless it couldn't die: a Monk's pick): a night whose only deaths are sober
        Outsiders needed another killer."""
        f, m, more, need = super().grim_night_deaths(G, k, holder, night, ctx)
        died = ctx.died.get(night, set())
        jumped = G.hist is not None and int(G.hist.demon[k, 0]) != holder
        if more and died and holder not in died and not jumped and not self.shielded(G, k, holder, night):
            H = at_night(G, night - 1)
            if all(H.kind[k, x] == "O" and G.drunk[k] != x for x in died):
                more = 0
        return f, m, more, need

    @staticmethod
    def shielded(G, k, holder, night=None):
        """Might something in Grimoire k have kept the Fang Gu (`holder`) from dying?"""
        for c in G.names:
            p = REGISTRY[c].grim_protects(G, holder, "demon", night)
            if p is not None and np.asarray(p)[k] > 0:
                return True
        return False

    def choose_victim(self, g, p, exclude=()):
        setup = g.state.pop("fang_gu_target", None)  # an Outsider made for it (a Pit-Hag tonight, a Barber swap)
        if setup is not None and setup in g.alive and setup not in exclude and p in g.demons:
            return setup
        if p in g.demons and (self.name, "jumped") not in g.used and g.rng.random() < g.cfg.evil_logic:
            # jump: into an Outsider - once the town's onto it, or early into one the town trusts
            outs = [x for x in g.alive if x not in g.teammates(p) and x not in exclude
                    and g.evil_view(x).kind == "O"]
            p_demon, p_evil = g.room.beliefs()
            trusted = [x for x in outs if p_evil[x] < 0.2]
            if outs and (self.onto_me(g, p) or (trusted and g.rng.random() < 0.3)):
                return g._argmax(trusted or outs, lambda x: -p_demon[x])
        return super().choose_victim(g, p, exclude)

    def grim_successors(self, run, holder, demon, night, by_night):
        """Dead in the night: it chose an Outsider (who's alive, evil and the Fang Gu now) - its
        one jump."""
        if holder != demon or not by_night or (self.name, "jumped") in run.done:
            return []

        def jump(r, x, made=None):
            if made is not None:  # (a Pit-Hag made them that Outsider tonight - nobody's told)
                r.become(night, x, made)
            r.make_demon(night, x, self.name)
            r.done.add((self.name, "jumped"))
        alive = run.seen.alive_after(night)
        good = [x for x in alive if x not in run.evil]
        out = [(1.0, lambda r, x=x: jump(r, x)) for x in good if "O" in {REGISTRY[run.char[x]].kind} | set(REGISTRY[run.char[x]].also_registers)]
        hag = any(REGISTRY[run.char[y]].changes_characters for y in run.seen.alive_night(night) if y in run.evil)
        free = [c for c in run.names if REGISTRY[c].kind == "O" and c not in set(run.char)]
        others = [x for x in good if REGISTRY[run.char[x]].kind != "O"]
        if hag and free and others:  # (rough: half as likely as an Outsider already there)
            out += [(0.5 / len(others) / len(free), lambda r, x=x, c=c: jump(r, x, c)) for x in others for c in free]
        return out

    def act(self, g, p):
        t = self.first_target(g, p)
        if t is None:
            return g.over()
        g.log(f"  The Fang Gu attacks {g.name(t)}.")
        # (it jumps only if it can die: protected - a Monk's pick - the Outsider just dies)
        if (self.name, "jumped") not in g.used and t not in g.evil and g.registers(t, "O", evil_wants=True) \
                and not g.death_prevented(t, "demon", p) and not g.death_prevented(p, "demon", p):
            g.used.add((self.name, "jumped"))
            # nobody tells the Minions who the new Fang Gu is - nor it who they are
            for m in g.evil - {p}:
                g.set_team_view(m, g.teammates(m), g.demon_of(m))
            g.change(t, self.name, alignment="evil")
            g.set_team_view(t, [t], t)
            g.log(f"  The Fang Gu jumps to {g.name(t)}.")
            g.kill(p, "demon", source=p, unstoppable=True)
            return g.over()
        g.demon_attack(t, source=p)
        return g.over()


class Vigormortis(DemonBase):
    """Each night (not the first), chooses a player: they die. Minions it kills keep their
    ability and poison a Townsfolk neighbour. [-1 Outsider] It kills its own Minion when the
    town is about to execute them anyway."""
    name = "Vigormortis"
    other_nights = 30.6
    keeps_killed_minions = True
    malfunctions = 0.3

    outsider_shifts = (-1,)

    def choose_victim(self, g, p, exclude=()):
        if p in g.demons and g.knows_team:
            # its own Minion: in about 40% of games - far likelier once the Minion's outed, or sits
            # next to a valuable Townsfolk (it keeps its ability and poisons them)
            _, p_evil = g.room.beliefs()

            def worth(m):
                nb = [x for x in g.alive_neighbours(m) if g.evil_kind(p, x) == "T"]  # (as it sees them)
                return 0.08 + 0.5 * (p_evil[m] > 0.6) + 0.15 * any(g.claim_kill_value(x) >= 2 for x in nb)
            # not in the endgame (it needs its votes), never a Minion whose life matters (an Evil Twin)
            mins = [m for m in sorted(g.alive & g.minions) if m not in exclude and len(g.alive) > 5
                    and type(g.character(m)).blocks_good_win is DemonBase.blocks_good_win]
            if mins:
                m = max(mins, key=worth)
                if g.rng.random() < worth(m) * g.cfg.evil_logic:
                    return m
        return super().choose_victim(g, p, exclude)

    def act(self, g, p):
        t = self.first_target(g, p)
        if t is None:
            return g.over()
        g.log(f"  The Vigormortis attacks {g.name(t)}.")
        minion = t in g.minions
        if g.demon_attack(t, source=p) and minion:
            g.kept.add(t)  # keeps its ability, dead - and poisons a Townsfolk neighbour (the nearest
            nbs = list(NoDashii.poisons(None, g, t))  # each way; the Storyteller picks the one that matters more)
            if nbs:
                g.add_effect(max(nbs, key=lambda x: g.character(x).poison_value(g)), "poisoned", p, until=None)
        return g.over()


class NoDashii(DemonBase):
    """Each night (not the first), chooses a player: they die. Its two Townsfolk neighbours (the
    nearest each way, dead or alive - dead players are still neighbours) are poisoned."""
    name = "No Dashii"
    other_nights = 30.7
    malfunctions = 1.0

    def choose_victim(self, g, p, exclude=()):
        # not its own poisoned neighbours: they're no use to good already (and a dead one keeps the
        # poison, so killing a neighbour wastes the aura)
        if p in g.demons:  # (as it sees them: claimed Townsfolk - it can't see the Grimoire)
            mine = {q for step in (-1, 1)
                    for q in [nearest(p, step, g.n, lambda q: g.evil_kind(p, q) == "T")] if q is not None}
            t = super().choose_victim(g, p, tuple(exclude) + tuple(mine))
            if t is not None:
                return t
        return super().choose_victim(g, p, exclude)

    def grim_poisons(self, G, window):
        here = G.is_(self.name)
        if not here.any():
            return None
        alive = G.alive_at(window)
        rows = np.arange(G.K)
        holder = here.argmax(axis=1)
        has = here.any(axis=1) & alive[holder]
        towns = G.kind == "T"
        out = np.zeros((G.K, G.n), dtype=bool)
        for step in (1, -1):  # the nearest Townsfolk each way (dead ones too)
            found = ~has
            for k in range(1, G.n):
                seat = (holder + step * k) % G.n
                hit = towns[rows, seat] & ~found
                out[rows[hit], seat[hit]] = True
                found = found | hit
        return out

    def poisons(self, g, holder):
        near = [nearest(holder, step, g.n, lambda q: g.kind_of(q) == "T") for step in (-1, 1)]
        return {q for q in near if q is not None}


class Vortox(DemonBase):
    """Each night (not the first), chooses a player: they die. Townsfolk abilities give false
    information. Each day, if nobody is executed, evil wins."""
    name = "Vortox"
    other_nights = 30.8
    falsifies_info = loses_without_execution = True

    def dusk(self, g, executed):
        if any(g.char[d] == self.name and not g.broken(d) for d in g.living_demons()) \
                and g.state.get("executed") is None:
            g.stats["win_reason"] = "vortox"
            return "evil"
        return None


# ================================================================ other scripts' Demons
GOOD_PICKS = ("Farmer", "Ravenkeeper", "Sage", "Banshee")


def living_as(g, name):
    """The living, working Demons of this character."""
    return [d for d in sorted(g.living_demons()) if g.char[d] == name and g.works(d, name)]


def protected_pick(g, t):
    """(Jinxes: a Leviathan's, a Riot's execution) Is t the Soldier, or last night's pick of a Monk, an
    Innkeeper or an Exorcist?"""
    night, monk = g.night_no, g.state.get("monk")
    return (g.char[t] == "Soldier" or (monk is not None and monk[0] == night and monk[2] == t)
            or any(t in g.state.get(("Innkeeper", x, night), ()) for x in range(g.n))
            or any(g.state.get(("exorcist", x)) == t and g.state.get(("exorcist_night", x)) == night for x in range(g.n)))


def good_pick(g, holder, name):
    """(Jinxes: a Leviathan, a Riot - with a Farmer, Ravenkeeper, Sage or Banshee on the script) Each
    night*, it chooses an alive good player, a new one each night: a Farmer, Ravenkeeper or Sage uses its
    ability without dying; a Banshee dies and gains its ability. (It avoids what it thinks they are.)"""
    if not any(c.name in GOOD_PICKS for c in g.script):
        return
    done = g.state.setdefault((name, "chose", holder), set())
    good = [x for x in g.alive if x not in g.teammates(holder) and x not in done]
    if not good:
        return
    t = min(good, key=lambda x: (g.evil_view(x).name in GOOD_PICKS, g.claim_kill_value(x), g.rng.random()))
    done.add(t)
    if g.char[t] not in GOOD_PICKS or g.broken(t):
        return
    g.log(f"  The {name} chose the {g.char[t]} {g.name(t)}.")
    if g.char[t] == "Farmer":
        g.registry["Farmer"].on_death(g, t, "demon")
    elif g.char[t] == "Banshee":
        if g.kill(t, "ability"):
            g.state.setdefault("banshees", set()).add(t)
            g.state["banshee_news"] = (t, g.night_no)
    else:
        g.registry[g.char[t]].night(g, t)


class Leviathan(DemonBase):
    """Doesn't kill. Everyone knows it's in play (a public event on day 1: kind "Leviathan"). If
    more than 1 good player is executed, evil wins; after day 5, evil wins. Jinxes: if it nominates
    and executes the Soldier, or the player a Monk, an Innkeeper or an Exorcist chose last night,
    good wins; with a Farmer, a Ravenkeeper, a Sage or a Banshee on the script, each night* it chooses
    an alive good player (a new one each night) - one of the first three uses its ability without
    dying, a Banshee dies and gains its ability; the
    Grandmother's grandchild executed, evil wins; with a Mayor alive on day 5 and no execution,
    good wins; with anyone dead, a King learns an alive character each night."""
    name = "Leviathan"
    first_night = other_nights = None
    fact = True

    def day_start(self, g):
        if g.day == 1 and self.name in g.char:
            g.announce(g.statement(self.name, None, (), True))
        return None

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        return G.has(self.name).astype(float)

    def sober_vector(self, ws, st, claims, latent=None):
        return np.ones(ws.is_demon.shape[1])

    def describe(self, st):
        return "the Leviathan is in play"

    def living(self, g):
        return living_as(g, self.name)

    def on_nominated(self, g, nominator, nominee):
        if nominator in self.living(g):
            g.state[(self.name, "nominated")] = (g.day, nominee)
        return False

    def dusk(self, g, executed):
        if not self.living(g):
            return None
        nom = g.state.pop((self.name, "nominated"), None)
        if nom is not None and nom[0] == g.day and executed == nom[1] and protected_pick(g, executed):
            g.log(f"  The {self.name} executed {g.name(executed)}: good wins.")
            return "good"
        if self.name == "Leviathan" and g.day == 5 and executed is None and any(
                g.char[x] == "Mayor" and g.works(x, "Mayor") for x in g.alive):
            return "good"
        return None

    def after_death(self, g, holder, p, cause):
        if cause == "execution" and holder in self.living(g) and any(
                g.char[x] == "Grandmother" and g.state.get(("grandchild", x)) == p for x in range(g.n)):
            g.end("evil", self.name.lower())

    def storyteller_night(self, g, holder):
        if g.night_no >= 2 and holder in self.living(g):
            good_pick(g, holder, self.name)

    def wakes(self, g, p):
        return False

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.95}.get(k, 0.02)

    def decides(self, g, holder):
        good_executed = sum(1 for t in g.stats["executions"] if t == "G")
        if holder in g.demons and holder in g.alive and (good_executed > 1 or g.day > 5):
            return "evil"
        return None

    def execution_caution(self, g):
        """Two good executions lose: the town waits to be sure (all the more after one), until day 5,
        its last."""
        if g.day >= 5:
            return None
        rec, p_evil = g.record, g.room.beliefs()[1]
        executed = [x for x in range(g.n) if rec.death_window[x] < 99 and x not in rec.night_killed]
        return 0.8 if any(p_evil[x] < 0.5 for x in executed) else 0.6  # (one the town believes was good)


# ================================================================ Midnight Oasis (experimental)
class AlHadikhia(DemonBase):
    """Each night (not the first), may choose 3 players - everyone learns who: each silently
    chooses to live or die, but if all live, all die. A dead player who chooses to live comes
    back. (Nobody confers: each chosen player decides alone, by how useful they believe they are -
    so all three may live, and die. Evil plays on it: itself and a Minion among the three, the
    Minion dying; or a dead Minion that chooses to live.)"""
    name = "Al-Hadikhia"
    other_nights = 30.82
    revives = True
    fact = True
    fact_q = 0.0

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.1, 1: 0.65, 2: 0.15, 3: 0.1}.get(k, 0.01)

    def act(self, g, p):
        picks, trick = self.choose(g, p)
        if len(picks) < 3:
            return g.over()
        g.state["ah_chosen"] = (g.night_no, tuple(picks))
        g.log(f"  The Al-Hadikhia chooses {', '.join(g.name(x) for x in picks)}.")
        live = {x: self.chooses_to_live(g, p, x, trick, picks) for x in picks}
        g.deferring = True
        everyone = all(live.values())
        for x in picks:
            if everyone or not live[x]:
                if x in g.alive:
                    g.kill(x, "demon", source=p)
            elif x not in g.alive and x not in g.undead:
                g.revive(x)
                if g.kind_of(x) == "D":  # (jinx: a Demon back - a Scarlet Woman that took over is again)
                    g.demons.add(x)
                    for d in sorted(g.living_demons() - {x}):
                        if any(c[1] == d and c[2] == "Scarlet Woman" for c in g.state.get("all_changes", ())):
                            g.change(d, "Scarlet Woman")
        g.deferring = False
        return g.over()

    def chooses_to_live(self, g, p, x, trick, picks):
        """A chosen player's silent call: the Al-Hadikhia lives; in its trick, its Minion dies; a
        dead Minion comes back (or takes everyone with it). A good one that thinks the Demon is
        among the three lives (if all do, all die); else a dead one mostly comes back (its ability's
        worth having), and a living one dies the readier, the less it believes it's worth."""
        if x == p:
            return True
        if x in g.evil:
            return not trick or x not in g.alive
        p_demon = g.view(x).beliefs()[0]
        if any(p_demon[y] >= 0.4 for y in picks if y != x):
            return True
        if x not in g.alive:
            return g.rng.random() < 0.7
        return g.rng.random() >= min(max(0.5 - 0.15 * g.acts_as(x).kill_value(g, x), 0.1), 0.8)

    def choose(self, g, p):
        team = g.teammates(p)
        p_demon, p_evil = g.room.beliefs()
        good = sorted((x for x in g.alive if x not in team), key=lambda x: -g.claim_kill_value(x) * (1 - p_evil[x]))
        if len(good) < 1:
            return [], False
        minions = [m for m in sorted(g.alive & team) if m != p]
        dead_minions = [m for m in sorted(team) if m not in g.alive and m != p]
        if dead_minions and len(good) >= 2 and g.rng.random() < 0.3 * g.cfg.evil_logic:
            return [dead_minions[0]] + good[:2], False
        if minions and p_demon[p] >= 0.25 and g.rng.random() < 0.5 * g.cfg.evil_logic:
            m = min(minions, key=lambda x: g.claim_kill_value(x))
            return sorted([p, m, good[0]]), True
        return good[:3], False

    def day_start(self, g):
        chosen = g.state.pop("ah_chosen", None)
        if chosen is not None and chosen[0] == g.night_no:  # (everyone learned who, in the night)
            g.announce(g.statement(self.name, None, chosen[1], True))
        return None

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """Tonight's deaths: only those it chose (in public) - none, if it chose nobody."""
        chosen = next((set(st.args) for st in ctx.said if st.kind == self.name and st.window == night), set())
        return set(), chosen, 0, 0

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        demon_is = G.is_(self.name)[np.arange(G.K), G.demon] & (G.demon >= 0)  # (only an Al-Hadikhia chooses three in public)
        among = np.isin(G.demon, list(st.args))  # (itself among them now and then: the Minion trick)
        return demon_is * np.where(among, 0.3, 1.0)

    def sober_vector(self, ws, st, claims, latent=None):
        return np.where(ws.is_demon[list(st.args)].any(axis=0), 0.3, 1.0)

    def describe(self, st):
        return f"the Al-Hadikhia chose {', '.join(P(x) for x in st.args)}"


# ================================================================ more Demons
class Ojo(DemonBase):
    """Each night*, chooses a character: they die. If it's not in play, the Storyteller chooses who
    dies - here, the player it meant (who claimed it), else a good player at random. (It names
    what it believes its victim is.)"""
    name = "Ojo"
    other_nights = 30.9

    def act(self, g, p):
        t = self.first_target(g, p)
        if t is None:
            return g.over()
        shown = g.evil_view(t)
        named = shown.name if shown.name in {c.name for c in g.script} else g.rng.choice(g.script_chars("T"))
        holders = g.holders(named)
        if holders:
            victims = [x for x in holders if x in g.alive]
        elif t in g.alive:
            victims = [t]
        else:  # (the Storyteller's choice: someone good)
            good = [x for x in g.alive if x not in g.evil]
            victims = [g.rng.choice(good)] if good else []
        g.log(f"  The Ojo names the {named}" + (f": {', '.join(g.name(x) for x in victims)} attacked." if victims else "."))
        for x in victims:
            g.demon_attack(x, source=p)
        return g.over()


class Lleech(DemonBase):
    """Each night*, chooses a player: they die. It starts by choosing a host: poisoned - and the
    Lleech dies if and only if its host is dead (so it lives through executions; its host's death
    kills it). (Its host: a good player at random, the first night - before anyone's claimed; one
    made the Lleech later - a Scarlet Woman - picks its host its first night, and kills too.)"""
    name = "Lleech"
    first_night = 14.5
    poisons_once = True   # (its host, for as long as it lives)
    lives_through_execution = True
    poison_plausible = 0.7

    def night(self, g, p):
        if g.state.get(("lleech_spent", p)):
            return None  # (jinx: its host executed with a Mastermind alive - no ability)
        if p in g.demons and ("lleech_host", p) not in g.state:
            self.choose_host(g, p)
        return super().night(g, p) if g.night_no >= 2 else None

    def choose_host(self, g, p):
        good = [x for x in g.alive if x not in g.teammates(p)]
        if not good:
            return
        t = g.rng.choice(good)
        g.state[("lleech_host", p)] = t
        if g.chosen(p, t):
            g.add_effect(t, "poisoned", p, until=None, tied=True)
        g.log(f"  The Lleech {g.name(p)} takes {g.name(t)} as its host.")

    def choose_victim(self, g, p, exclude=()):
        host = g.state.get(("lleech_host", p))
        return super().choose_victim(g, p, exclude=tuple(exclude) + ((host,) if host is not None else ()))

    def survives(self, g, p, cause):
        host = g.state.get(("lleech_host", p))
        return host is not None and host in g.alive and g.works(p, self.name) and not g.state.get(("lleech_spent", p))

    def after_death(self, g, holder, p, cause):
        if g.char[holder] == self.name and g.state.get(("lleech_host", holder)) == p and holder in g.alive \
                and g.works(holder, self.name) and not g.state.get(("lleech_spent", holder)):
            if cause == "execution" and any(g.works(m, "Mastermind") for m in range(g.n)):
                g.state[("lleech_spent", holder)] = True  # (jinx: it lives, but loses its ability)
                g.effects = [e for e in g.effects if not (e["source"] == holder and e["char"] == self.name)]
                g.log(f"  The Lleech {g.name(holder)}'s host was executed with a Mastermind alive: it loses its ability.")
                return
            g.log(f"  The Lleech {g.name(holder)}'s host died: so does it.")
            g.kill(holder, "ability")

    def grim_protects(self, G, x, cause, night=None):
        return G.is_(self.name)[:, x] * 0.9  # (unless its host had died)


class Yaggababble(DemonBase):
    """Starts knowing a secret phrase; for each time it said it publicly today, a player might die.
    (Usually one dies a night, sometimes two - and now and then one during the day, the phrase said
    in a way that covers it - an evil player's Golem bluff.)"""
    name = "Yaggababble"
    other_nights = 30.92  # (most_kills: usually one - DemonBase's)

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.1, 1: 0.65, 2: 0.2}.get(k, 0.02)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        return set(), set(), (2 if night >= 2 else 0), 0

    def day_start(self, g):
        for d in sorted(g.living_demons()):
            if g.char[d] == self.name and g.plays_evil(d) and not g.broken(d) and g.day >= 2 and g.rng.random() < 0.1:
                t = self.choose_victim(g, d)
                if t is not None and t != d:
                    g.log(f"  {g.name(t)} dies (the Yaggababble's phrase, said today).")
                    g.kill(t, "ability", source=d)
                    g.state["yagga_day"] = g.day
        return g.over()

    def act(self, g, p):
        n = 0 if g.state.get("yagga_day") == g.day else (2 if g.rng.random() < 0.2 else 1)
        for t in self.picks(g, p, n):
            g.log(f"  The Yaggababble's phrase kills {g.name(t)}.")
            g.demon_attack(t, source=p)
        return g.over()


class Kazali(DemonBase):
    """Each night*, chooses a player: they die. [It chooses which players are which Minions - none are
    dealt (Setup.deal: Townsfolk instead); -? to +? Outsiders] (It picks them at random - spread out,
    away from itself and each other, when seating tells: an Empath, a Tea Lady, a Chef on the script.)"""
    name = "Kazali"
    other_nights = 30.93
    chooses_minions = True

    outsider_shifts = (0, 1, -1)

    def make_minions(self, g, chars, k, rng):
        """(Setup.deal) Its picks become Minions: script Minions, none twice."""
        n = len(chars)
        pool = [c for c in g.script_chars("M") if not REGISTRY[c].believes_good and not REGISTRY[c].world_shape]  # (jinxes: no Marionette, no Summoner)
        seating = any(c in g.script_chars("T") for c in ("Empath", "Tea Lady", "Chef", "Shugenja"))
        picks = []
        for _ in range(min(g.cfg.minions, len(pool))):
            cands = [x for x in range(n) if x != k and x not in picks]
            if seating:
                apart = [x for x in cands if all(abs(x - y) % n not in (1, n - 1) for y in picks + [k])]
                cands = apart or cands
            picks.append(rng.choice(cands))
        for x, c in zip(picks, rng.sample(pool, len(picks))):
            chars[x] = c
        return chars


class Riot(Leviathan):
    """On day 3, Minions become Riot, and nominees die but nominate an alive player immediately -
    until every Riot is dead (good wins) or 2 are alive (evil wins). It doesn't kill at night.
    (Everyone nominates by suspicion: the good their top suspect, Riot a player the town trusts.)
    Jinxes, as the Leviathan's: its pick each night* (a Farmer, Ravenkeeper, Sage uses its ability
    and lives; a Banshee dies, gaining it); executing the Soldier or a Monk's, Innkeeper's or
    Exorcist's pick, good wins; the grandchild executed, evil wins; a Mayor stops the riot - with
    one Riot left, good wins."""
    name = "Riot"
    fact = False

    def decides(self, g, holder):
        return None

    def execution_caution(self, g):
        return None

    def day_start(self, g):
        riot = [d for d in sorted(g.living_demons()) if g.char[d] == self.name]
        if g.day != 3 or not riot or g.state.get("riot_done"):
            return None
        g.state["riot_done"] = True
        for m in sorted(g.alive & g.minions - g.fooled):
            g.change(m, self.name, quiet=True)
        g.log("  Day 3: the Minions are Riot - every nominee dies, and nominates.")
        p_demon, p_evil = g.room.beliefs()
        good = [x for x in g.alive if not g.plays_evil(x)]
        nominator = max(good or sorted(g.alive), key=lambda x: (-p_evil[x], -x))
        while True:
            rioters = [x for x in g.alive if g.char[x] == self.name]
            if not rioters:
                return "good"
            if len(g.alive) <= 2:
                return "evil"
            if any(g.char[x] == "Mayor" and g.works(x, "Mayor") and not g.plays_evil(x) for x in g.alive) and len(rioters) == 1:
                g.log("  The Mayor stops the riot with one Riot left: good wins.")  # (jinx)
                return "good"
            cands = [x for x in g.alive if x != nominator]
            if g.plays_evil(nominator):
                t = min((x for x in cands if g.char[x] != self.name), key=lambda x: (p_evil[x], x), default=cands[0])
            else:
                beliefs = g.view(nominator).beliefs()[0]
                t = max(cands, key=lambda x: (beliefs[x], -x))
            g.log(f"  {g.name(nominator)} nominates {g.name(t)}: they die.")
            if g.char[nominator] == self.name and protected_pick(g, t):
                return "good"  # (jinxes: Riot executed the Soldier, a Monk's, Innkeeper's or Exorcist's pick)
            g.kill(t, "execution", unstoppable=True)
            nominator = t


class LordOfTyphon(DemonBase):
    """Each night*, chooses a player: they die. [Evil characters are in a line. It's in the middle.
    +1 Minion. -? to +? Outsiders] (The Storyteller's Outsider count: the usual or one more. The
    line splits its Minions either side of it, every split alike - worlds.py's "line" family;
    a Lord of Typhon made later needs no line.)"""
    name = "Lord of Typhon"
    other_nights = 30.94
    world_shape = "line"
    extra_minions = 1

    def count_options(self, counts, brought=True):
        # its extra Minion takes a Townsfolk's place; the Outsiders as usual, or one more
        out = [{**counts, "T": counts["T"] - 1 - d, "O": counts["O"] + d} for d in (0, 1) if counts["T"] - 1 - d >= 0]
        return out or [counts]

    def seat_team(self, g, chars, holder, rng):
        """Its Minions in a line through its seat, at least one each side - the nearest seats
        first (a Marionette beside it: jinx-free, the Marionette sits by its Demon)."""
        n = len(chars)
        minions = [i for i, c in enumerate(chars) if REGISTRY[c].kind == "M"]
        k = len(minions)
        if k < 2 or k + 1 >= n:
            return chars
        left = rng.randint(1, k - 1)
        lefts = [(holder - i) % n for i in range(1, left + 1)]
        rights = [(holder + j) % n for j in range(1, k - left + 1)]
        seats = [x for pair in itertools.zip_longest(lefts, rights) for x in pair if x is not None]
        types = [chars[i] for i in minions]
        rng.shuffle(types)
        types.sort(key=lambda c: not REGISTRY[c].believes_good)
        out = list(chars)
        displaced = [chars[x] for x in seats if x not in minions]
        for x in minions:
            if x not in seats:
                out[x] = displaced.pop()
        for x, c in zip(seats, types):
            out[x] = c
        return out


class LilMonsta(DemonBase):
    """Each night, Minions choose who babysits Lil' Monsta & "is the Demon". Each night*, a player
    might die. [+1 Minion] No player holds it (seated: False): its babysitter registers as the
    Demon and, dying - executed too - loses the game for evil; it can't be drunk or poisoned. The
    Minions give it each dusk to the living evil player the town least suspects (the Storyteller
    picks while a Magician lives or a Poppy Grower works - jinxes) - never to a good player, while
    one of them lives (a babysitter turned good says so and is executed). The Storyteller makes its kills, keeping the game close (the best
    good target when good is ahead, else a weak one) - and, going into the final 3 with two Minions
    alive, the one not babysitting. (Its Minions wake together: they know each other; no bluffs.)"""
    name = "Lil' Monsta"
    other_nights = 30.95
    seated = False
    extra_minions = 1

    def in_play(self, g):
        return self.name in getattr(g, "unseated", ())

    def held_by(self, g, p):
        return self.in_play(g) and g.state.get("babysitter") == p

    def setup(self, g):
        if self.in_play(g):
            if "Poppy Grower" not in g.char:
                g.knows_team = True  # (they wake together every night)
            self.pass_to(g, g.rng.choice(sorted(g.evil)))

    def pass_to(self, g, p, lock=False):
        """p babysits it now: "is the Demon" (`lock`: for good - the Scarlet Woman's, jinx)."""
        old = g.state.get("babysitter")
        g.state["babysitter"] = p
        if lock:
            g.state["baby_locked"] = True
        if old is not None and old != p:
            g.state["baby_moved"] = True  # (grimoire.true_grims has no history of it)
            g.log(f"  {g.name(p)} babysits Lil' Monsta now.")
        g.demons = {p}
        g.last_demon = p
        g.minions = frozenset(g.evil - g.demons)

    def choose(self, g):
        evil = sorted((g.alive & g.evil) - g.fooled)
        if not evil:  # (nobody evil left alive but a babysitter turned good: it keeps it)
            return g.state["babysitter"]
        storyteller = any(x in g.alive and (g.char[x] == "Magician" or g.char[x] == "Poppy Grower" and not g.broken(x))
                          for x in range(g.n))
        if storyteller:
            return g.rng.choice(evil)
        p_evil = g.room.beliefs()[1]
        return min(evil, key=lambda x: (p_evil[x], g.rng.random()))

    def dusk(self, g, executed):
        if self.in_play(g) and g.winner is None and not g.state.get("baby_locked"):
            self.pass_to(g, self.choose(g))

    def day_start(self, g):
        b = g.state.get("babysitter")
        if self.in_play(g) and b in g.alive and b not in g.evil:  # (a babysitter turned good: they say so)
            g.log(f"  {g.name(b)} is good and babysitting Lil' Monsta: they say so, and are executed.")
            g.execute(b)
            return g.over()
        return None

    def night_actors(self, g):
        b = g.state.get("babysitter")
        return [b] if self.in_play(g) and b is not None else []

    def night(self, g, p):
        return self.act(g, p)  # (it can't be drunk or poisoned - whatever its babysitter is)

    def first_target(self, g, p):
        alive = sorted(g.alive)
        evil = [x for x in alive if x in g.evil and x != p]
        if len(alive) == 4 and len(evil) == 1:  # (into the final 3: one Minion left, or good can't tell)
            return evil[0]
        return g.st.kill_choice([x for x in alive if x not in g.evil])  # (the Storyteller's: nobody only if it helps evil)

    def grim_night(self, run, babysitter, night):
        """The Minions may have handed it on tonight: to another living evil player."""
        alive = run.seen.alive_night(night)
        others = [x for x in sorted(run.evil) if x != babysitter and x in alive]
        return [(0.5 / len(others), lambda r, x=x: setattr(r, "demon", x)) for x in others]

    def grim_successors(self, run, holder, demon, night, by_night):
        return []


# ================================================================ Fall of Rome
class Caesar(DemonBase):
    """Each night*, chooses a player: they die. The 1st time an evil player dies by execution,
    that night it chooses an additional player: they die."""
    name = "Caesar"
    other_nights = 30.85

    def after_execution(self, g, holder, p):
        if g.char[holder] == self.name and p in g.evil and p not in g.alive and "caesar_extra" not in g.state:
            g.state["caesar_extra"] = g.night_no + 1

    def act(self, g, p):
        extra = g.state.get("caesar_extra") == g.night_no
        done = []
        for i in range(2 if extra else 1):
            t = self.first_target(g, p) if not done else self.choose_victim(g, p, exclude=tuple(done))
            if t is None:
                break
            done.append(t)
            g.log(f"  The Caesar attacks {g.name(t)}.")
            g.demon_attack(t, source=p)
            if g.over():
                return g.over()
        if extra:
            g.state["caesar_extra"] = -1  # (spent)
        return g.over()

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.12, 1: 0.7, 2: 0.14}.get(k, 0.04)  # (one a night; two, once, after an evil execution)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """One a night - two, the night after an evil player's execution (once: lenient, any such night)."""
        if night < 2:
            return set(), set(), 0, 0
        H = at_night(G, night - 1)
        evil_executed = any(H.evil[k, x] for x in ctx.day_died.get(night - 1, ()))
        return set(), set(), 2 if evil_executed else 1, 0


class Crassus(DemonBase):
    """Each night*, chooses a player: they die. If the 1st Crassus publicly claimed to be Spartacus
    (today) and dies with 5 or more players alive, an evil player becomes the Crassus. (So it
    claims Spartacus each day while 5 or more are alive.)"""
    name = "Crassus"
    other_nights = 30.86

    def spartacus_odds(self, g, p):
        return 0.95 if len(g.alive) >= 5 and "crassus_passed" not in g.state else 0.3

    def act(self, g, p):
        t = self.first_target(g, p)
        if t is not None:
            g.log(f"  The Crassus attacks {g.name(t)}.")
            g.demon_attack(t, source=p)
        return g.over()

    def heir_on_death(self, g, p, n_before):
        if "crassus_passed" in g.state or n_before < 5 or p not in g.state.get("spartacus", {}).get(g.day, ()):
            return None
        g.state["crassus_passed"] = True
        heirs = [x for x in g.alive if x in g.evil and x != p]
        if not heirs:
            return None
        p_evil = g.room.beliefs()[1]
        return min(heirs, key=lambda x: p_evil[x])  # (the Storyteller's pick: the least suspected)


class Cleopatra(DemonBase):
    """Each night, chooses two players: if they nominate tomorrow, they die that night. Each day,
    if a good player does not nominate, evil wins - no good player nominating, that is (one is
    enough; misregistration counts). (So on its script a good player makes sure one they trust as
    good - themself, if nobody else - has nominated by the day's end; it picks two the town
    trusts, likeliest to.)"""
    name = "Cleopatra"
    first_night, other_nights = 13.5, 30.87
    victims = 2
    kills_nominators = True

    def wakes(self, g, p):
        return (p in g.alive or p in g.undead) and p in g.demons

    def act(self, g, p):
        p_evil = g.room.beliefs()[1]
        good = [x for x in g.alive if x not in g.teammates(p)]
        picks = sorted(good, key=lambda x: -(g.evil_view(x).kill_value(g, x) * (1 - p_evil[x])) + 0.1 * g.rng.random())[:2]
        picks = [x for x in picks if g.chosen(p, x)]
        g.state["cleopatra"] = (g.night_no, tuple(picks), p)
        return None

    def night(self, g, p):
        if g.broken(p):
            g.malfunctioned(p)
            g.state.pop("cleopatra", None)
            return None
        # tonight's deaths: last night's picks who nominated today
        prev = g.state.get("cleopatra")
        if prev is not None and prev[0] == g.night_no - 1:
            noms = g.state.get("nominators", {}).get(g.day, set())
            for x in prev[1]:
                if x in noms and x in g.alive:
                    g.log(f"  Cleopatra: {g.name(x)} nominated - they die.")
                    g.demon_attack(x, source=p)
                    if g.over():
                        return g.over()
        return self.act(g, p)

    def obliges_nomination(self, g, p):
        """Nobody p trusts as good (p included) has nominated today: then p must."""
        if g.plays_evil(p):
            return False
        noms = g.state.get("nominators", {}).get(g.day, set())
        p_evil = (g.know(p) or g.room).beliefs()[1]
        return not any(x == p or p_evil[x] < 0.2 for x in noms)

    def dusk(self, g, executed):
        if self.name not in g.char or not any(x in g.demons and g.char[x] == self.name and not g.broken(x) for x in g.alive):
            return None
        noms = g.state.get("nominators", {}).get(g.day, set())
        # (a good nominator who might register evil needn't count - the Storyteller's call, for evil)
        if not any(x not in g.evil and not g.registers(x, "M", evil_wants=True) for x in noms):
            g.stats["win_reason"] = "cleopatra"
            return "evil"
        return None

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.1, 1: 0.25, 2: 0.55}.get(k, 0.1)


class Hannibal(DemonBase):
    """Believes it's a good character, but isn't (it plays as one, and gets arbitrary
    information). Minions learn 3 bluffs (and who the Hannibals are). Each night*, a player might
    die - the Storyteller's choice, one for each living evil Hannibal (nobody only where that
    helps evil: Storyteller.kill_choice). The 1st Hannibal to die becomes good. [+1 Hannibal: two,
    in Townsfolk's places.] The almanac's running - the deaths are the Storyteller's, to balance the
    game: a second only with good ahead, a Minion with good well behind ("killing evil players is
    also allowed"); not both alive on the final day - with both alive near the end, one of the
    night's deaths is a Hannibal (the more suspected: evil keeps the safer one); and on a script
    with Cleopatra, the deaths among the day's nominators, to look like hers."""
    name = "Hannibal"
    believes_good = many_demons = mimics_nominator_kills = True
    extra_minions = extra_copies = 1
    world_shape = "+1"  # (its worlds: a fourth evil seat - the other Hannibal)
    other_nights = None  # (it doesn't wake: the Storyteller kills)

    def setup(self, g):
        """What each believes it is - a token in the bag (the almanac): the Demon's own swapped for a good
        character the Storyteller adds, a Townsfolk or an Outsider (the Winemaker, in its example); the
        other a Townsfolk's (its example's Actor)."""
        seats = [x for x in range(g.n) if g.char[x] == self.name]
        unused = {k: [c for c in g.script_chars(k) if c not in g.char and c not in g.thinks and g.registry[c].bluffable]
                  for k in "TO"}
        for i, x in enumerate(seats):
            k = "O" if i == 0 and unused["O"] and g.rng.random() < 0.35 else "T"
            pool = unused[k] or unused["T"] or unused["O"]
            if pool:
                g.thinks[x] = pool.pop(g.rng.randrange(len(pool)))

    def day_start(self, g):
        if self in g.script:
            g.tell_fooled(self.name)  # (like a Marionette's: a good player told they're one)
        return None

    def count_options(self, counts, brought=True):
        """The second Hannibal takes a Townsfolk's place."""
        return [{**counts, "T": counts["T"] - 1}] if counts["T"] > 0 else [counts]

    def wakes(self, g, p):
        return False

    def storyteller_night(self, g, holder):
        if g.night_no < 2 or g.state.get("hannibal_night") == g.night_no:
            return
        g.state["hannibal_night"] = g.night_no
        hans = [x for x in g.alive if x in g.evil and g.char[x] == self.name]
        if not hans:
            return
        p_demon = g.room.beliefs()[0]
        kills = len(hans)
        if len(hans) >= 2 and len(g.alive) <= 6 and "hannibal_first" not in g.state:
            t = max(hans, key=lambda x: p_demon[x])  # (not both on the final day: the more suspected goes)
            g.log(f"  (Hannibal) {g.name(t)} dies.")
            g.kill(t, "demon", source=t, unstoppable=True)
            kills -= 1
        gc = g.st.good_chance()
        if kills >= 2 and gc < 0.5:
            kills = 1  # (the second Hannibal's kill is the Storyteller's to balance: when good is ahead - the almanac)
        minions = [x for x in g.alive & g.minions]
        if gc < 0.3 and minions and kills:  # (good well behind: a Minion - "killing evil players is also allowed")
            t = min(minions, key=lambda x: (p_demon[x], g.rng.random()))
            g.log(f"  (Hannibal) {g.name(t)} dies.")
            g.demon_attack(t, source=holder)
            kills -= 1
        for _ in range(kills):
            good = [x for x in g.alive if x not in g.evil]
            if "Cleopatra" in [c.name for c in g.script]:  # (looking like Cleopatra's: the day's nominators)
                noms = g.state.get("nominators", {}).get(g.day, set())
                good = [x for x in good if x in noms] or good
            t = g.st.kill_choice(good)
            if t is None:
                g.log("  (Hannibal) nobody dies.")
                continue
            g.log(f"  (Hannibal) {g.name(t)} is attacked.")
            g.demon_attack(t, source=holder)  # (as the Demon's: a Centurion is safe from it)
            if g.over():
                return

    def grim_successors(self, run, holder, demon, night, by_night):
        """A Hannibal that was the Demon died: the other, if alive and evil, is the Demon now - and the
        first to die turned good."""
        if holder == demon or run.char[demon] != self.name or run.char[holder] != self.name \
                or holder not in run.evil or holder not in run.seen.alive_after(night - (0 if by_night else 1)):
            return []

        def carry(r):
            if not any(e[1] == demon and not e[4] for e in r.events):  # (the first to die: good now)
                r.become(night, demon, self.name, evil=False)
            r.demon = holder
        return [(1.0, carry)]

    def on_death(self, g, p, cause):
        if "hannibal_first" not in g.state:
            g.state["hannibal_first"] = p
            if p in g.evil:
                g.realign(p, "good")
                g.log(f"  {g.name(p)} was a Hannibal: good now.")
            # told so - and says it: a Hannibal is in play, the other one alive, believing it's good - and
            # who told it, if a Minion had (only evil knows who the Hannibals are)
            g.fooled.discard(p)
            g.deliver(p, g.statement(self.name, p, (p,), True))
            teller = g.state.get("told_by", {}).get(p)
            if teller is not None:
                g.hold(p, g.statement("Told Evil", p, (teller, self.name), True))

    def is_true(self, g, st):
        return g.char[st.args[0]] == self.name

    def grim_sober(self, G, st, latent=None):
        """"I was a Hannibal" (the first to die, good now): true where that seat is one."""
        return G.is_(self.name)[:, st.args[0]].astype(float)

    def describe(self, st):
        return f"{P(st.args[0])} was a Hannibal (good now)"

    def death_odds(self, k, day_death, quiet_before=False):
        return {0: 0.1, 1: 0.45, 2: 0.42}.get(k, 0.03)  # (one per living Hannibal - two, mostly, early on)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """The Storyteller's: up to one per living evil Hannibal (a Hannibal itself among them, near the end)."""
        if night < 2:
            return set(), set(), 0, 0
        H = at_night(G, night)
        alive = G.death_window > night - 0.5 if G.death_window is not None else np.ones(G.n, dtype=bool)
        n = int(((H.char[k] == G.code[self.name]) & H.evil[k] & alive).sum())
        return set(), set(), n, 0
