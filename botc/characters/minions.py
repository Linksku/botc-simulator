"""Minions: evil characters who help the Demon."""
import math

import numpy as np

from ..grimoire import at_night
from .base import REGISTRY, Character, P


class Minion(Character):
    kind = "M"

    def on_death(self, g, p, cause):
        """Dead, before any Hannibal is known: now and then it says it was the first Hannibal to die,
        good now - a Demon type that isn't (or a false lead to the living one), and itself cleared."""
        if "Hannibal" in [c.name for c in g.script] and "hannibal_first" not in g.state \
                and "hannibal_claimed" not in g.state and g.plays_evil(p) and g.rng.random() < 0.3:
            g.state["hannibal_claimed"] = p
            g.hold(p, g.statement("Hannibal", p, (p,), True))

    def setup(self, g):
        if self.knows_characters and self.name in g.char and g.knows_team and "Poppy Grower" not in g.char:
            g.evil_knows_roles = True  # (jinxes: with a Poppy Grower, not yet)


class Poisoner(Minion):
    """Each night, poisons a player: their ability doesn't work tonight and tomorrow."""
    name = "Poisoner"
    picks_players = True
    poisons_nightly = True
    malfunctions = 0.5
    timing = "nightly"
    first_night, other_nights = 10, 10

    def night(self, g, p):
        t = self.pick(g, p)
        if not g.chosen(p, t):  # (a Goon: the Poisoner is drunk tonight - nobody poisoned)
            return
        g.poison(t, p)
        g.log(f"  Poisoner poisons {g.name(t)}.")
        g.stats["poisonings"] += 1

    def pick(self, g, p):
        """The most threatening player the room trusts - but not the one the Demon is about to
        kill anyway (the team plans the night together)."""
        rng = g.rng
        cands = [x for x in g.alive if x not in g.teammates(p)] or list(g.alive)
        _, p_evil = g.room.beliefs()
        if rng.random() >= g.cfg.evil_logic:
            return g.rough_pick(cands, lambda x: 1 - p_evil[x])
        if g.knows_team and len(cands) > 1:
            doomed = g._argmax(cands, lambda x: g.evil_view(x).kill_value(g, x) * (1 - p_evil[x]))
            cands = [x for x in cands if x != doomed]
        # (what good loses: an information character's results turned false, worst - drunk_cost)
        return g._argmax(cands, lambda x: g.evil_view(x).drunk_cost(g) * (1 - p_evil[x]) + rng.random() * 0.1)


    def grim_night(self, run, holder, night):
        """Now and then it poisons its own Demon - a Vortox's night of true information (poisoned, a
        Demon kills nobody either)."""
        d = run.demon
        if holder not in run.evil or holder not in run.seen.alive_night(night) or d not in run.seen.alive_night(night):
            return []
        return [(run.seen.cfg.poison_own_demon, lambda r: r.demon_poisoned.add(night))]


class Spy(Minion):
    """Sees the Grimoire (evil knows every character); might register as good."""
    name = "Spy"
    also_registers = "TO"
    sees_grimoire = knows_characters = True

    def shown_as(self, g, p):
        return [(self.name, True), (g.rng.choice(g.script_chars("T") + g.script_chars("O")), False)]


class ScarletWoman(Minion):
    """If 5 or more players are alive when the Demon dies, becomes the Demon. (It often claims the
    Saint - safe from the Slayer, whose favourite target a Saint claim is, and from execution - where
    one more Outsider claim fits the count.)"""
    name = "Scarlet Woman"
    heir_first = True

    def preferred_bluff(self, g, p, pool, taken=()):
        if "Saint" not in g.script_chars("O"):
            return None  # (the Demon's Saint too: a double claim - whichever dies first, the other's believed)
        safe = "Saint" in pool  # (one of the Demon's bluffs - else a risk: the real one may be in play)
        if g.rng.random() < (0.5 if safe else 0.25) * g.outsider_bluff_odds():
            return "Saint"
        return None

    def would_catch_demon(self, g, p, n_before):
        return not g.broken(p) and n_before >= 5

    def catches_demon(self, g, p, n_before):
        if not self.would_catch_demon(g, p, n_before):
            return False
        g.stats["scarlet_woman"] += 1
        return True

    def grim_successors(self, run, holder, demon, night, by_night):
        # (5 alive as the Demon died, it too: as that night began, or that day's dawn)
        alive = run.seen.alive_night(night) if by_night else run.seen.alive_after(night - 1)
        if holder == demon or holder not in run.evil or holder not in alive or len(alive) < 5:
            return []
        was = run.char[demon]
        if REGISTRY[was].kind != "D":  # (jinx: Lil' Monsta's babysitter died - it babysits now)
            return [(100.0, lambda r: setattr(r, "demon", holder))]
        return [(100.0, lambda r: r.make_demon(night, holder, was))]  # (the rule: no choice)


class Baron(Minion):
    """Two extra Outsiders in play (in place of Townsfolk)."""
    name = "Baron"
    setup_only = True

    outsider_shifts = (2,)


# ================================================================ Bad Moon Rising
class Godfather(Minion):
    """Knows which Outsiders are in play. If an Outsider died today, chooses a player tonight:
    they die. [-1 or +1 Outsider: the Storyteller's choice]"""
    name = "Godfather"
    picks_players = True
    outsider_death_kills = True
    first_night, other_nights = 11, 39

    outsider_shifts = (1, -1)

    def wakes(self, g, p):
        if g.night_no == 1:
            return g.active(p)
        return g.active(p) and g.state.get("outsider_died", {}).get(g.day)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """After an Outsider died by day, it kills one tonight."""
        H = at_night(G, night - 1)
        if night >= 2 and any(H.kind[k, x] == "O" for x in ctx.day_died.get(night - 1, ())):
            return set(), set(), 1, 0
        return set(), set(), 0, 0

    def extra_deaths(self, g, holder):
        return int(bool(g.night_no > 1 and self.wakes(g, holder) and not g.poisoned_by(holder, g.evil)))

    def wake_chance(self, night):
        return 1.0 if night <= 1 else 0.3  # (after the first night, only when an Outsider died that day)

    def grim_wake_chance(self, G, x, night):
        if night <= 1 or getattr(G, "rec", None) is None:
            return np.full(G.K, self.wake_chance(night))
        out = np.zeros(G.K, dtype=bool)
        for y in self.day_deaths(G, night - 1):  # (an Outsider there, in each Grimoire)
            out |= G.kind[:, y] == "O"
        return out.astype(float)

    def grim_extra_deaths(self, G, night, pairs):
        """An Outsider died yesterday (by day): a living Godfather kills tonight."""
        if G.death_window is None or G.rec is None:
            return None
        day = [x for x in range(G.n) if G.death_window[x] == night - 0.5 and x not in G.rec.night_killed]
        if not day:
            return None
        H = at_night(G, night - 1)
        outsider = (H.kind[:, day] == "O").any(axis=1)
        alive = np.isinf(G.death_window) | (G.death_window > night)
        return (outsider & (H.is_(self.name) & alive[None, :]).any(axis=1)).astype(float)

    def night(self, g, p):
        if g.night_no == 1:  # learns which Outsiders are in play (not who) - so they're no safe bluffs
            real = sorted({g.char[x] for x in range(g.n) if g.kind_of(x) == "O"})
            g.state["outsiders_known"] = real if not g.broken(p) else g.rng.sample(
                g.script_chars("O"), min(len(real), len(g.script_chars("O"))))
            return None
        if g.broken(p):
            return None
        demon_victims = sorted(g.died_tonight & g.state.get("night_killed", set()))
        if demon_victims and g.rng.random() < 0.1:  # (rough: no word at night - it went for the Demon's target too)
            g.log(f"  The Godfather goes for {g.name(demon_victims[0])} too: already dead.")
            return g.over()
        t = g.evil_kill_choice(p)
        if t is not None and g.chosen(p, t):
            g.log(f"  The Godfather kills {g.name(t)}.")
            g.kill(t, "ability", source=p)
        return g.over()

    def grim_kill_bonus(self, G, executed):
        """An Outsider executed today, with a living Godfather: one more kill tonight."""
        if not isinstance(executed, (int, np.integer)) or isinstance(executed, bool):
            return None
        alive = ~np.isfinite(G.death_window) if G.death_window is not None else np.ones(G.n, dtype=bool)
        return ((G.kind[:, executed] == "O") & (G.is_(self.name) & alive[None, :]).any(axis=1)).astype(int)

    def after_death(self, g, holder, p, cause):
        if g.phase == "day" and g.kind_of(p) == "O":
            g.state.setdefault("outsider_died", {})[g.day] = True


class DevilsAdvocate(Minion):
    """Each night, chooses a living player (not the same as last night): if executed tomorrow,
    they don't die. It covers whoever the town is likeliest to execute among its team - and a
    good player only to a purpose: backing a Tea Lady bluff (its neighbours), or late, when a
    day lost costs good more than the player saved."""
    name = "Devil's Advocate"
    picks_players = True
    saves_executed = True
    first_night, other_nights = 12, 12
    new_pick_nightly = True

    def night(self, g, p):
        last = g.state.get(("advocate", p))
        cands = [x for x in g.alive if x != last]
        if not cands:
            return
        p_evil = g.room.beliefs()[1]  # (who the town would execute)
        team, demon = g.teammates(p), g.demon_of(p)
        story = g.bluff_of.get(p) == "Tea Lady"

        late = len(g.alive) <= 5  # (few executions left: a wasted day is worth a good player)

        def worth(x):  # the chance they're executed, times what saving them is worth to evil
            if x in team and g.evil_view(x).tested_by_execution and len(g.alive) > 5:
                return 1.0  # (a teammate bluffing a Fool, a Sailor: "surviving" it is believed)
            if x in team:
                return p_evil[x] * (1.3 if x == demon else 1.0)
            if story and x in ((p - 1) % g.n, (p + 1) % g.n):
                return p_evil[x] * 0.8  # (its "Tea Lady" kept them alive)
            return p_evil[x] * 0.6 if late else 0.0
        t = g._argmax(cands, worth)
        if g.chosen(p, t):
            g.state[("advocate", p)] = t
            g.state[("advocate_night", p)] = g.night_no

    def protects(self, g, holder, p, cause):
        return (cause == "execution" and g.state.get(("advocate", holder)) == p
                and g.state.get(("advocate_night", holder)) == g.night_no)

    def grim_protects(self, G, x, cause, night=None):
        if cause != "execution":
            return None
        # (measured: an executed player was its pick - evil 8 of 44, good 3 of 76 - in 120 Bad
        # Moon Rising games, 6 and 10 players; an evil one claiming a character that survives
        # execution - a Fool - most often: that bluff is made for it)
        claim = G.claims.get(x)
        planned = claim in REGISTRY and REGISTRY[claim].tested_by_execution
        return G.has(self.name) * np.where(G.evil[:, x], 0.6 if planned else 0.18, 0.04)


class Assassin(Minion):
    """Once per game, at night (not the first), chooses a player: they die, even if for some
    reason they couldn't. It saves it for someone the Demon can't kill (whom it just failed to,
    a Fool, a Sailor, a protector's charge) - or, late, the best target."""
    name = "Assassin"
    picks_players = True
    timing = "once"
    kills_through = 0.2  # (once a game: about one night in five)
    kills_once = True
    other_nights = 38

    def grim_night_deaths(self, G, k, holder, night, ctx):
        return set(), set(), (1 if night >= 2 else 0), 0  # (once a game: a shot nobody sees)

    def wakes(self, g, p):
        return g.active(p) and (self.name, p) not in g.used

    def night(self, g, p):
        # the shot is for someone the Demon can't kill: whom it just failed to kill, a Fool or
        # Sailor (or any unkillable claim), someone a protector covers - or, late, the best target
        failed = g.state.get("failed_kill")
        team = g.teammates(p)
        good = [x for x in g.alive if x not in team]
        if not good:
            return None
        unkillable = [x for x in good if g.evil_view(x).kill_factor < 0.5 or g.evil_view(x).demon_kill_chance < 1
                      or any(not g.evil_view(q).hidden_choice and g.evil_view(q).protects(g, q, x, "demon")
                             for q in g.alive if q != x and q not in team)]
        failed = g.state.get("failed_kills", {}).get(g.night_no - 1)  # (last night's: the Demon told it)
        failed = (g.night_no - 1, failed) if failed is not None else None
        if failed and failed[1] in good:
            target = failed[1]
        elif unkillable:
            target = g._argmax(unkillable, lambda x: g.evil_view(x).kill_value(g, x) + g.rng.random() * 0.1)
        elif len(g.alive) <= g.n // 2 + 1:
            target = g.evil_kill_choice(p)
        else:
            return None
        g.used.add((self.name, p))
        works = not g.broken(p)
        g.chosen(p, target)  # (a Goon still turns evil - but "even if they couldn't" ignores its drunkenness)
        if works:
            g.log(f"  The Assassin kills {g.name(target)}.")
            g.kill(target, "ability", source=p, unstoppable=True)
        return g.over()


class Mastermind(Minion):
    """If the Demon dies by execution (ending the game), play for one more day. If a player is
    then executed, their team loses. (Nobody executed that day: good wins.) Jinxes: kept by a
    Vigormortis, it keeps its ability if the Vigormortis dies; an executed Al-Hadikhia instead
    chooses 3 good players that night - if all 3 choose to live, evil wins, else good (each
    good one, knowing it, mostly chooses to die: the game ends either way)."""
    name = "Mastermind"
    extra_day = True

    def after_death(self, g, holder, p, cause):
        if (cause == "execution" and p in g.demons and g.active(holder) and not g.broken(holder)
                and len(g.living_demons() - {p}) == 0 and g.state.get("mastermind_day") is None):
            if g.char[p] == "Al-Hadikhia":
                g.state["mastermind_day"] = g.state["mastermind_ah"] = g.day + 1
                g.log("  The Mastermind: the Al-Hadikhia chooses three tonight.")
            else:
                g.state["mastermind_day"] = g.day + 1
                g.log("  The Mastermind: one more day.")

    def storyteller_night(self, g, holder):
        if g.state.get("mastermind_ah") != g.night_no or g.char[holder] != self.name or g.winner is not None:
            return
        g.state.pop("mastermind_ah")
        p_evil = g.room.beliefs()[1]
        good = sorted((x for x in g.alive if x not in g.evil), key=lambda x: (-g.claim_kill_value(x) * (1 - p_evil[x]), x))[:3]
        all_live = len(good) == 3 and all(g.rng.random() < 0.1 for _ in good)
        g.log(f"  The Al-Hadikhia chooses {', '.join(g.name(x) for x in good)}: " + ("all live" if all_live else "one chooses to die"))
        g.end("evil" if all_live else "good", "mastermind")

    def blocks_good_win(self, g, holder):
        # (dead itself - no Demon, no Mastermind - evil has lost)
        return g.state.get("mastermind_day") is not None and g.char[holder] == self.name and g.active(holder)

    def grim_successors(self, run, holder, demon, night, by_night):
        """Executed, the Demon stays dead - and the game goes on one more day."""
        if by_night or holder == demon or holder not in run.evil or holder not in run.seen.alive_after(night - 1) \
                or night < run.seen.day:  # (executed today or yesterday: the game would be over since)
            return []
        return [(1.0, lambda r: r.goes_on())]

    def after_execution(self, g, holder, p):
        if g.char[holder] == self.name and g.state.get("mastermind_day") == g.day and g.state.get("mastermind_ah") is None \
                and (g.active(holder) or holder == p):
            g.end("good" if p in g.evil else "evil", "mastermind")

    def dusk(self, g, executed):
        if g.state.get("mastermind_day") == g.day and g.state.get("executed") is None and g.state.get("mastermind_ah") is None:
            g.stats["win_reason"] = "mastermind"
            return "good"
        return None


# ================================================================ Sects & Violets
class EvilTwin(Minion):
    """You and an opposing player know each other. If the good player is executed, evil wins.
    Good can't win while you both live. (The Storyteller picks the twin: a good player whose
    word carries weight.)"""
    name = "Evil Twin"
    first_night = 8
    base = 0.3  # (its statement: "x and I are the twins" - one of us is the Evil Twin)

    def night(self, g, p):
        if g.night_no != 1 or g.state.get("twins"):
            return None
        good = [x for x in range(g.n) if x not in g.evil]
        twin = g._argmax(good, lambda x: g.character(x).kill_value(g, x) + g.rng.random())
        g.state["twins"] = (p, twin)
        g.evil_known.setdefault(twin, g.char[twin])
        g.log(f"  The Evil Twin {g.name(p)} and {g.name(twin)} learn each other.")
        if g.know(twin) is not None:
            g.know(twin).evil_facts[p] = 10.0  # the good twin knows the evil one
        return None

    def day_start(self, g):
        """Day 1: the twins say so, both of them. With no Evil Twin in play, now and then two evil
        players claim to be twins anyway (fake_twins) - the town can't execute either lightly."""
        if g.day != 1 or g.state.get("twins_public"):
            return None
        twins = g.state.get("twins")
        if not twins and self.name not in g.char and g.knows_team and g.rng.random() < g.cfg.fake_twins:
            pair = [x for x in sorted(g.alive & g.evil)]
            if len(pair) >= 2:
                twins = tuple(g.rng.sample(pair, 2))
        if twins:
            pair = tuple(sorted(twins))
            g.state["twins_public"] = pair
            for x in pair:
                g.announce(g.statement(self.name, x, pair, True))
        return None

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        a, b = st.args
        return float((a in evil) != (b in evil))

    def sober_vector(self, ws, st, claims, latent=None):
        a, b = st.args
        return (ws.is_evil[a] != ws.is_evil[b]).astype(float)

    def grim_sober(self, G, st, latent=None):
        a, b = st.args
        twin = G.is_(self.name)
        return ((twin[:, a] & ~G.evil[:, b]) | (twin[:, b] & ~G.evil[:, a])).astype(float)

    def is_true(self, g, st):
        return (st.args[0] in g.evil) != (st.args[1] in g.evil)

    def describe(self, st):
        return f"{P(st.args[0])} and {P(st.args[1])} are the twins: one is evil"

    def decides(self, g, holder):
        twins = g.state.get("twins")
        if twins and twins[0] == holder and g.char[holder] == self.name and set(g.alive | g.undead) == set(twins):
            return "evil"  # the twins as the final two
        return None

    def grim_successors(self, run, holder, demon, night, by_night):
        """The Demon died and the game went on: with the Evil Twin and its good twin both alive,
        good can't win - no Demon in play now, nobody killing at night (its twin: who it said)."""
        said = [st for sts in run.seen.blocks.values() for st in sts if st.kind == self.name and holder in st.args]
        twin = next((x for st in said for x in st.args if x != holder), None)
        if holder == demon or holder not in run.evil or twin is None or twin in run.evil \
                or np.isfinite(run.seen.dw[holder]) or np.isfinite(run.seen.dw[twin]):
            return []
        return [(1.0, lambda r: r.goes_on())]

    def type_hints(self, st):
        return {x: self.name for x in st.args}

    def goes_on_chance(self, g, p, in_play):
        # (two players said they're the twins, both alive: an Evil Twin almost surely - else
        # evil claiming it - and good can't win yet; neither twin is the Demon)
        pair = g.state.get("twins_public")
        if pair and p not in pair and all(x in g.alive for x in pair):
            return 1 - g.cfg.fake_twins
        return in_play

    def blocks_good_win(self, g, holder):
        twins = g.state.get("twins")
        return bool(twins) and twins[0] == holder and g.char[holder] == self.name and not g.broken(holder) and \
            g.active(holder) and twins[1] in g.alive and twins[1] not in g.evil  # (opposing alignments only)

    def after_execution(self, g, holder, p):
        """The good twin executed - alive or already dead, dying or not: evil wins."""
        twins = g.state.get("twins")
        if twins and twins[0] == holder and p == twins[1] and g.char[holder] == self.name and g.active(holder) \
                and not g.broken(holder) and p not in g.evil:
            g.end("evil", "evil twin")

    def after_change(self, g, holder, p):
        """The good twin turned evil: the Storyteller pairs the Evil Twin with a new good twin
        (the twins learn each other; the good one says so)."""
        twins = g.state.get("twins")
        if not twins or twins[0] != holder or p != twins[1] or p not in g.evil or g.char[holder] != self.name:
            return
        good = [x for x in g.alive if x not in g.evil]
        if not good:
            return
        twin = g._argmax(good, lambda x: g.character(x).kill_value(g, x) + g.rng.random())
        g.state["twins"] = (holder, twin)
        g.evil_known.setdefault(twin, g.char[twin])
        g.log(f"  The Evil Twin {g.name(holder)} has a new twin: {g.name(twin)}.")
        if g.know(twin) is not None:
            g.know(twin).evil_facts[holder] = 10.0
        g.state["twins_public"] = tuple(sorted((holder, twin)))
        g.announce(g.statement(self.name, twin, tuple(sorted((holder, twin))), True))


class Witch(Minion):
    """Each night, chooses a player: if they nominate tomorrow, they die. If just 3 players live,
    it loses this ability. It curses whoever is most likely to come after evil."""
    name = "Witch"
    picks_players = True
    first_night, other_nights = 9, 9

    def night(self, g, p):
        if len(g.alive) <= 3:
            return None
        cands = [x for x in g.alive if x not in g.teammates(p)]
        if not cands:
            return None
        t = g._argmax(cands, lambda x: g.against_demon[x] + g.evil_view(x).kill_value(g, x) * 0.2 + g.rng.random())
        if g.chosen(p, t) and not g.broken(p):
            g.state["cursed"] = (t, g.night_no, p)

    def on_nominated(self, g, nominator, nominee):
        cursed = g.state.get("cursed")
        if cursed and cursed[0] == nominator and cursed[1] == g.day and len(g.alive) > 3 \
                and g.works(cursed[2], self.name):
            g.state["cursed"] = None
            g.log(f"  {g.name(nominator)} was cursed by the Witch.")
            g.kill(nominator, "ability", source=cursed[2])
            g.announce(g.statement("Cursed", None, (nominator, self.name), True))
        return False


class PitHag(Minion):
    """Each night (not the first), chooses a player and a character they become (if not in
    play). If a Demon is made, deaths tonight are arbitrary - the Storyteller's conventions: a
    Minion made the Demon, the old Demon and one more player die; the Demon made another
    Demon, nobody dies tonight. It never changes anyone's alignment (a good player made a Demon
    stays good - legal, but rarely worth it: usually just a worse Demon kill).
    What it does: weakens the most valuable good player (into an Outsider, by default); with the
    town onto the Demon, makes itself the Snake Charmer (to charm the Demon over to itself next
    night), or makes a Minion a fresh Demon, or - for a Fang Gu - turns a trusted player into an
    Outsider for it to jump into; and now and then changes the Demon's type, to or from a Vortox."""
    name = "Pit-Hag"
    picks_players = True
    other_nights = 11
    malfunctions = 0.2
    changes_characters = True

    def believed_free(self, g, p):
        """The characters it believes may not be in play (none is ever Lil' Monsta: nobody can be
        it) - in_play_odds below 1."""
        return [c for c in g.script if c.seated and g.in_play_odds(p, c) < 1]

    def make(self, g, t, name, **kw):
        """t becomes `name` - unless it's in play already (the guess was wrong: nothing happens)."""
        if name in g.char:
            g.log(f"  The Pit-Hag chose {name} - already in play: nothing happens.")
            return False
        g.change(t, name, **kw)
        return True

    def night(self, g, p):
        if g.broken(p):
            return None
        demon = g.demon_of(p)  # as it believes (a Snake Charmer may have swapped it away unseen)
        team = g.teammates(p)
        free = self.believed_free(g, p)  # (as it knows: a guess at the rest - make() finds out)
        onto = demon in g.alive and g.room.beliefs()[0][demon] >= 0.4
        new_demons = [c for c in free if c.kind == "D" and not (c.name == "Leviathan" and g.day >= 5)]  # (jinx)
        minions = [m for m in sorted(g.alive & team) if m not in (p, demon)] or ([p] if p in g.alive else [])
        takers = [c for c in free if c.takes_demonhood]
        if onto and takers and g.knows_team and p not in g.demons and g.rng.random() < 0.5 * g.cfg.evil_logic:
            if self.make(g, p, takers[0].name, quiet=True):  # it takes the Demonhood over tomorrow night (a Snake Charmer)
                g.log(f"  The Pit-Hag {g.name(p)} makes itself the {takers[0].name}.")
            return None
        prey = g.registry[g.char[demon]].preys_on if demon in g.alive else None
        if onto and prey and (g.char[demon], "jumped") not in g.used and g.knows_team \
                and g.rng.random() < g.cfg.evil_logic:
            outs = [c for c in free if c.kind == prey]
            trusted = [x for x in g.alive if x not in team]
            if outs and trusted:  # one of its prey (an Outsider), for it to kill tonight - and jump into
                t = g._argmax(trusted, lambda x: -g.room.beliefs()[1][x])
                if g.chosen(p, t) and self.make(g, t, g.rng.choice(outs).name, by=self.name):
                    g.state["fang_gu_target"] = t
                return None
        if onto and new_demons and minions and g.knows_team and g.rng.random() < g.cfg.evil_logic:
            p_demon = g.room.beliefs()[0]  # hide the Demon: a fresh one - the least suspected Minion
            t, c = min(minions, key=lambda m: p_demon[m]), g.rng.choice(new_demons)
            # (alignment never changes: a good player it believed a Minion is a good Demon)
            if g.chosen(p, t) and self.make(g, t, c.name, by=self.name):
                g.state["no_demon_kill"] = g.night_no
                # deaths tonight are the Storyteller's (who knows the truth): the old Demon - whoever
                # it really is now - and one more
                for d in sorted(g.living_demons() - {t}):
                    if d in g.evil:
                        g.kill(d, "ability", source=p, unstoppable=True)
                extra = g.evil_kill_choice(t)
                if extra is not None:
                    g.kill(extra, "ability", source=p)
            return g.over()
        if onto and new_demons and not minions and demon in g.alive and g.rng.random() < g.cfg.evil_logic:
            # a fresh Demon, same player: nobody dies tonight
            if g.chosen(p, demon) and self.make(g, demon, g.rng.choice(new_demons).name, by=self.name):
                g.state["no_demon_kill"] = g.night_no
            return None
        vortox = [c for c in g.script if c.kind == "D" and c.falsifies_info]
        if demon in g.alive and vortox and g.night_no >= 3 and "demon_retyped" not in g.state and g.knows_team \
                and g.rng.random() < 0.25:
            # changing the Demon's type, to or from a Vortox, can turn the town's information around
            if g.char[demon] == vortox[0].name:
                to = [c for c in free if c.kind == "D"]
            else:
                to = [c for c in vortox if c.name != g.char[demon]]
            if to and g.chosen(p, demon):
                g.state["demon_retyped"] = True
                if self.make(g, demon, g.rng.choice(to).name, quiet=True):
                    g.state["no_demon_kill"] = g.night_no  # (nobody dies tonight)
                return None
        good = [x for x in g.alive if x not in team]
        if not good:
            return None
        t = g._argmax(good, lambda x: g.evil_view(x).kill_value(g, x) * (1 - g.room.beliefs()[1][x]))
        if new_demons and g.rng.random() < g.cfg.pithag_good_demon:
            # make them a (good) Demon: deaths tonight are arbitrary - usually just them, and the real
            # Demon doesn't kill (a worse Demon kill, which tells the town the living Demon's not that one)
            if g.chosen(p, t) and self.make(g, t, g.rng.choice(new_demons).name, by=self.name):
                g.state["no_demon_kill"] = g.night_no
                self.arbitrary_deaths(g, t)
            return g.over()
        weak = [c for c in free if c.kind == "O" or (c.kind == "T" and c.kill_value(g) < 1.5)]
        if not weak:
            return None
        # the one likeliest not in play (a wasted night otherwise): an Outsider, other things equal
        c = min(weak, key=lambda c: (round(g.in_play_odds(p, c), 2), c.kind != "O", g.rng.random()))
        if c.name == "Damsel":  # (the jinx: a Pit-Hag making a Damsel, the Storyteller chooses who)
            t = g.rng.choice([x for x in g.alive if x not in g.evil] or [t])
        if g.chosen(p, t) and self.make(g, t, c.name, by=self.name):
            if c.name in ("Goon", "Ogre", "Cult Leader") and t in g.evil:
                g.state[(f"evil {c.name.lower()}", t)] = True  # (jinxes: it can't turn good by its own ability)
        return None

    def grim_successors(self, run, holder, demon, night, by_night):
        """The Demon died tonight: maybe the Pit-Hag made a Minion (or itself) a new one - and the
        Storyteller killed the old one (deaths tonight were arbitrary)."""
        if not by_night or night < 2 or holder == demon or holder not in run.evil \
                or holder not in run.seen.alive_after(night):
            return []
        in_play = set(run.char)
        new = [c for c in run.names if REGISTRY[c].kind == "D" and REGISTRY[c].seated and c not in in_play]
        alive = run.seen.alive_after(night)
        minions = [m for m in alive if m in run.evil and m not in (holder, demon)
                   and REGISTRY[run.char[m]].kind == "M"] or [holder]
        return [(0.3 / len(minions) / len(new), lambda r, m=m, c=c: r.make_demon(night, m, c, arbitrary=True))
                for m in minions for c in new]

    def grim_night(self, run, holder, night):
        """Its hidden moves (one a night): the Demon retyped (_retype), or itself made a Snake
        Charmer to take the Demonhood over (_charmer). (Good players it changes are told, and
        say so - unless made something better kept quiet: an Outsider, which matters when the
        Fang Gu jumps into one - FangGu.grim_successors.)"""
        alive = run.seen.alive_night(night)
        if night < 2 or holder not in run.evil or holder not in alive or run.demon not in alive:
            return []
        return self._retype(run, holder, night) + self._charmer(run, holder, night)

    def _charmer(self, run, holder, night):
        """Now and then, the town onto the Demon: it quietly made itself a Snake Charmer - which
        moves the Demon into itself the next night (SnakeCharmer.grim_night). (Only where the
        Demon's seat is executed later - what it would explain; elsewhere it's a branch that
        changes little, and costs a lot.)"""
        takers = [c for c in run.names if REGISTRY[c].takes_demonhood and c not in set(run.char)]
        d, seen = run.demon, run.seen
        executed_later = np.isfinite(seen.dw[d]) and d not in seen.night_killed and seen.dw[d] > night
        if holder == d or not takers or ("charmer",) in run.done or not executed_later:
            return []

        def become(r):
            r.acts.append((night, holder))
            r.become(night, holder, takers[0])
            r.done.add(("charmer",))
        return [(0.1, become)]  # (rough - and rare: 1 game in 40 with a Pit-Hag, 80 Sects & Violets games)

    def _retype(self, run, holder, night):
        """Now and then (from night 3) the Demon's type changed, to or from one that makes
        information false (a Vortox) - the Demon didn't kill that night."""
        d = run.demon
        if night < 3 or ("retyped",) in run.done:
            return []
        falsifiers = [c for c in run.names if REGISTRY[c].kind == "D" and REGISTRY[c].falsifies_info]
        if not falsifiers:
            return []
        in_play = set(run.char)
        if run.char[d] in falsifiers:
            to = [c for c in run.names if REGISTRY[c].kind == "D" and REGISTRY[c].seated and c not in in_play]
        else:
            to = [c for c in falsifiers if c not in in_play]

        def retype(r, c):
            r.acts.append((night, holder))
            r.become(night, d, c)
            r.quiet.add(night)
            r.done.add(("retyped",))
        return [(0.2 / len(to), lambda r, c=c: retype(r, c), True) for c in to]  # (True: a quiet night)

    def arbitrary_deaths(self, g, made):
        """A good player was made a Demon: the Storyteller's convention is to kill them - unless
        plenty are alive and they won't change much, then they may live (a good Demon hunts the
        evil one)."""
        plenty = len(g.alive) >= max(9, g.n * 2 // 3)
        if plenty and g.character(made).kill_value(g, made) < 2 and g.rng.random() < 0.5:
            g.log(f"  The Storyteller lets the good {g.char[made]} {g.name(made)} live.")
            return
        g.kill(made, "ability")


class Cerenovus(Minion):
    """Each night, chooses a player and a good character: they're "mad" they're that character
    tomorrow, or might be executed. It picks a good player who hasn't claimed yet (their mad
    claim looks like any claim) and, mostly, a character a trusted player claims - the double
    claim discredits them. (A player who'd already claimed suddenly saying something else reads
    as madness, and the town keeps their first claim.)"""
    name = "Cerenovus"
    picks_players = True
    first_night, other_nights = 9.5, 9.5

    def night(self, g, p):
        if g.broken(p):
            return None
        team = g.teammates(p)
        good = [x for x in g.alive if x not in team]
        if not good:
            return None
        p_evil = g.room.beliefs()[1]
        quiet = [x for x in good if x not in g.record.claims]
        t = g._argmax(quiet or good, lambda x: -p_evil[x] + g.rng.random() * 0.2)
        if "Goblin" in g.script_chars("M") and g.rng.random() < 0.2 and g.chosen(p, t):
            g.state.setdefault("mad_goblin", {})[t] = g.night_no  # (jinx: mad that they're the Goblin)
            g.log(f"  The Cerenovus makes {g.name(t)} mad about being the Goblin.")
            return None
        trusted = [(x, c) for x, c in g.record.claims.items() if x != t and x not in team and x in g.alive
                   and g.registry[c].kind == "T"]
        if trusted and g.rng.random() < 0.7:
            char = min(trusted, key=lambda xc: p_evil[xc[0]])[1]
        else:
            char = g.rng.choice([c for c in g.script_chars("T") if c != g.char[t]])
        if g.chosen(p, t):
            g.state.setdefault("mad", {})[t] = (char, g.night_no, self.name)
            g.log(f"  The Cerenovus makes {g.name(t)} mad about being the {char}.")
        return None


# ================================================================ other scripts' Minions
class Widow(Minion):
    """First night: sees the Grimoire and poisons a player - for as long as the Widow lives. One good
    player learns a Widow is in play (their result: kind "Widow") - unless it poisoned itself (then
    nobody does: it hides that it's in play, at the cost of a poison)."""
    name = "Widow"
    picks_players = True
    first_night = 10.5
    sees_grimoire = knows_characters = True
    poisons_once = pings = True   # (one player, all game - and a good player's told)
    malfunctions = 0.5
    vortox_proof = True   # (the ping is the Widow's doing, not the player's own information)

    def wakes(self, g, p):
        return g.night_no == 1 and g.active(p)

    def night(self, g, p):
        if g.broken(p):
            return None
        team = g.teammates(p)
        good = [x for x in g.alive if x not in team]
        if not good:
            return None
        t = g._argmax(good, lambda x: g.evil_view(x).poison_value(g) + g.rng.random() * 0.1)
        if g.rng.random() < g.cfg.widow_hides:
            t = p  # (itself: no ping)
        if g.chosen(p, t):
            g.add_effect(t, "poisoned", p, until=None, tied=t != p)
            g.log(f"  The Widow poisons {g.name(t)}.")
        if t == p:
            return None
        told = g.rng.choice([x for x in good if x != t] or good)
        st = g.statement(self.name, told, None, True)
        g.deliver(told, st)
        g.state["widow_ping"] = (told, st)
        return None

    def is_true(self, g, st):
        return self.name in g.char

    def grim_sober(self, G, st, latent=None):
        return G.has(self.name).astype(float)

    def day_start(self, g):
        """The good player it pinged says so at once (unless they play for evil)."""
        ping = g.state.pop("widow_ping", None)
        if ping is not None and ping[0] in g.alive and not g.plays_evil(ping[0]):
            g.pending[ping[0]] = [st for st in g.pending[ping[0]] if st.id != ping[1].id]
            g.announce(ping[1])
        return None

    def describe(self, st):
        return "a Widow is in play"


class Marionette(Minion):
    """Believes they're a good character, and plays it (their information is the Storyteller's, like
    the Drunk's); sits next to the Demon, who knows them."""
    name = "Marionette"
    believes_good = True
    bluffable = False

    def day_start(self, g):
        if self in g.script:
            g.tell_fooled(self.name)  # (a good player told they're it: doubt, or the teller exposed)
        return None

    def grim_setup_ok(self, seats, holder, demon):
        return demon in ((holder - 1) % seats, (holder + 1) % seats)

    def setup(self, g):
        """It's shown a Townsfolk not in play (the Storyteller's pick, like the Drunk's: a powerful one,
        usually), and plays it; the Demon knows it, the other Minions don't."""
        for m in sorted(g.fooled):
            if g.char[m] != self.name:
                continue
            unused = [c for c in g.script_chars("T") if c not in g.char and c not in g.thinks]
            if unused:
                weights = [1.0 if g.registry[c].kill_value(g) >= 2 else 0.3 for c in unused]
                g.thinks[m] = g.rng.choices(unused, weights=weights)[0]
            b = g.registry[g.thinks[m]].brings  # (jinx: a "Huntsman" Marionette - the Damsel was added)
            spots = [x for x in range(g.n) if g.kind_of(x) == "T" and x not in g.evil]
            if b in {c.name for c in g.script} and b not in g.char and spots:
                x = g.rng.choice(spots)
                g.char[x] = g.thinks[x] = g.setup_char[x] = b
            for x in g.minions - {m}:
                g.set_team_view(x, g.teammates(x) - {m}, g.demon_of(x))


class Goblin(Minion):
    """If it publicly claims to be the Goblin when nominated and is executed that day, its team
    wins. (It claims when the town looks set to execute it, or thinks it's the Demon - a bluff to
    the town. Anyone may claim it, so others do too: other evil players when they'd be on the
    block; a good one now and then, with a strong reason to live. The town votes for a claimant
    only when sure it's the Demon.)"""
    name = "Goblin"

    def on_nominated(self, g, nominator, nominee):
        if nominee in g.alive and g.state.get("mad_goblin", {}).get(nominee) == g.day:
            g.state["goblin_claim"] = (g.day, nominee)  # (mad about it: a Cerenovus's - jinx)
            g.log(f"  {g.name(nominee)} claims to be the Goblin (mad).")
            return False
        if nominee in g.alive and not g.plays_evil(nominee):
            self.good_claims(g, nominee)
            return False
        if nominee not in g.alive or g.state.get("goblin_claim") == (g.day, nominee):
            return False
        chance = g.pass_chance(nominee)
        p_demon = g.room.beliefs()[0][nominee]
        if g.char[nominee] == self.name:
            claims = chance >= 0.4 or p_demon >= 0.3
        else:  # (other evil: only when they'd be on the block - claiming it shows them evil)
            claims = chance >= 0.6 and g.rng.random() < 0.5
        if claims:
            g.state["goblin_claim"] = (g.day, nominee)
            g.log(f"  {g.name(nominee)} claims to be the Goblin.")
        return False

    def good_claims(self, g, nominee):
        """A good player with a strong reason to live (a valuable ability) now and then claims it too."""
        if g.plays_evil(nominee) or nominee not in g.alive or g.state.get("goblin_claim") == (g.day, nominee):
            return
        if g.acts_as(nominee).kill_value(g, nominee) >= 2.5 and g.pass_chance(nominee) >= 0.6 \
                and g.rng.random() < 0.3:
            g.state["goblin_claim"] = (g.day, nominee)
            g.log(f"  {g.name(nominee)} (good) claims to be the Goblin, to live.")

    def dusk(self, g, executed):
        claim = g.state.get("goblin_claim")
        if claim == (g.day, executed) and g.char[executed] == self.name and not g.broken(executed):
            g.log(f"  The Goblin {g.name(executed)} claimed and was executed: evil wins.")
            return "evil"
        return None


# ================================================================ Midnight Oasis (experimental)
class Mezepheles(Minion):
    """Knows a secret word; the first good player to say it turns evil that night (told, and plays
    evil from then on - knowing only itself and the Demon). (Simplified: someone says it on day
    1 or 2.)"""
    name = "Mezepheles"
    first_night, other_nights = 9, 12

    def setup(self, g):
        if self.name in g.char:
            g.state["mez_day"] = g.rng.choice((1, 2))

    def day_start(self, g):
        if g.state.get("mez_day") == g.day and self.name in g.char:
            good = [x for x in g.alive if x not in g.evil]
            if good:
                g.state["mez_said"] = (g.rng.choice(good), g.day)
        return None

    def wakes(self, g, p):
        said = g.state.get("mez_said")
        return g.active(p) and said is not None and said[1] == g.night_no - 1

    def night(self, g, p):
        x, _ = g.state.pop("mez_said")
        if x in g.evil or x not in g.alive:
            return None
        if g.broken(p):
            g.malfunctioned(p)
            return None
        g.realign(x, "evil", knows_demon=g.demon, team_knows=True)
        g.log(f"  {g.name(x)} said the Mezepheles's word: evil now.")
        return None

    def grim_night(self, run, holder, night):
        """A good player said the word on day 1 or 2: evil from that night on (nobody's told)."""
        if night not in (2, 3) or ("mez",) in run.done or holder not in run.evil \
                or holder not in run.seen.alive_night(night):
            return []
        good = [x for x in run.seen.alive_night(night) if x not in run.evil]
        if not good:
            return []

        def turn(r, x):
            r.acts.append((night, holder))
            r.become(night, x, r.char[x], evil=True)
            r.done.add(("mez",))
        return [(0.5 / len(good), lambda r, x=x: turn(r, x)) for x in good]


class Psychopath(Minion):
    """Each day, before nominations, may publicly choose a player: they die. If executed, it only
    dies if it loses roshambo (about half the time). (It kills a trusted, valuable player now
    and then - more when good looks like winning: it outs itself doing it.)"""
    name = "Psychopath"
    saves_executed = True
    fact = True

    def day_start(self, g):
        from ..outlook import win_chance
        for p in sorted(g.alive):
            if g.char[p] != self.name or not g.plays_evil(p) or not g.works(p, self.name) or g.day < 2:
                continue
            if not (win_chance(g, "truth") > 0.55 or g.rng.random() < 0.25):
                continue
            team = g.teammates(p)
            p_evil = g.room.beliefs()[1]
            cands = [x for x in g.alive if x not in team]
            if not cands:
                continue
            t = g._argmax(cands, lambda x: g.claim_kill_value(x) * (1 - p_evil[x]))
            g.log(f"  The Psychopath {g.name(p)} kills {g.name(t)} in public.")
            died = g.kill(t, "ability", source=p)
            g.announce(g.statement(self.name, None, (p, t), bool(died)))
            w = g.over()
            if w:
                return w
        return None

    def survives(self, g, p, cause):
        return cause == "execution" and g.works(p, self.name) and not g.babysits(p) \
            and g.rng.random() < 0.5  # (roshambo; jinx: babysitting Lil' Monsta, it dies)

    def grim_protects(self, G, x, cause, night=None):
        if cause != "execution":
            return None
        return G.is_(self.name)[:, x] * 0.5

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        killer, _ = st.args  # (only a Psychopath kills in public)
        return G.is_(self.name)[:, killer].astype(float)

    def sober_vector(self, ws, st, claims, latent=None):
        killer, _ = st.args
        return (ws.is_evil[killer] & ~ws.is_demon[killer]).astype(float)

    def describe(self, st):
        return f"{P(st.args[0])} (a Psychopath) killed {P(st.args[1])}" + ("" if st.value else ": they lived")


# ================================================================ more Minions
class Xaan(Minion):
    """On night X, all Townsfolk are poisoned until dusk. [X Outsiders: the Storyteller picks 1 to 3]"""
    name = "Xaan"
    malfunctions = 1.0

    def count_options(self, counts, brought=True):
        total = counts["T"] + counts["O"]
        return [{**counts, "T": total - x, "O": x} for x in (1, 2, 3) if total - x >= 1]

    def setup(self, g):
        if self.name in g.char:
            g.state["xaan_night"] = sum(1 for c in g.char if REGISTRY[c].kind == "O")

    def poisons(self, g, holder):
        if g.char[holder] != self.name or g.state.get("xaan_night") != g.night_no:
            return ()
        return [x for x in range(g.n) if g.kind_of(x) == "T"]

    def grim_poisons(self, G, window):
        xaan = G.is_(self.name)
        if not xaan.any():
            return None
        alive = G.alive_at(window)
        on = (xaan & alive[None, :]).any(axis=1) & ((G.kind == "O").sum(axis=1) == window)
        return on[:, None] & (G.kind == "T")


class Fearmonger(Minion):
    """Each night, chooses a player: if it nominates and executes them, their team loses. Everyone
    learns when it chooses a new player (a public event: kind "Fearmonger"). (It fears the good
    player the town suspects most, keeps them while they live, and nominates them once the town
    would execute them.)"""
    name = "Fearmonger"
    picks_players = True
    first_night, other_nights = 11.5, 11.5
    fact = True

    def night(self, g, p):
        old = g.state.get((self.name, p))
        if g.broken(p) or (old is not None and old in g.alive):
            return None
        good = [x for x in g.alive if x not in g.teammates(p)]
        if not good:
            return None
        p_evil = g.room.beliefs()[1]
        t = g._argmax(good, lambda x: p_evil[x] + 0.05 * g.rng.random())
        if not g.chosen(p, t):
            return None
        g.state[(self.name, p)] = t
        g.state["fear_new"] = g.night_no
        g.log(f"  The Fearmonger {g.name(p)} fears {g.name(t)}.")
        return None

    def day_start(self, g):
        if g.state.pop("fear_new", None) == g.night_no:
            g.announce(g.statement(self.name, None, (), True))
        return None

    def insists_on_nominating(self, g, p, cands, block):
        t = g.state.get((self.name, p))
        if t is None or t not in cands or not g.plays_evil(p) or block is not None:
            return None
        return t if g.pass_chance(t) >= 0.5 or g.day_left == 0 else None

    def on_nominated(self, g, nominator, nominee):
        if self.wields(g, nominator) and g.state.get((self.name, nominator)) == nominee:
            g.state["fear_nominated"] = (g.day, nominator, nominee)
        return False

    def dusk(self, g, executed):
        nom = g.state.pop("fear_nominated", None)
        if nom is None or nom[0] != g.day or executed != nom[2] or not self.wields(g, nom[1]) \
                or not g.active(nom[1]) or g.broken(nom[1]):
            return None
        g.log(f"  The Fearmonger {g.name(nom[1])} nominated and executed the player it feared: their team loses.")
        return "good" if executed in g.evil else "evil"

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        alive = G.alive_at(st.window)
        holders = G.is_(self.name) | G.is_("Alchemist")  # (an Alchemist with its ability too)
        return (holders & alive[None, :]).any(axis=1).astype(float)

    def sober_vector(self, ws, st, claims, latent=None):
        return np.ones(ws.is_demon.shape[1])

    def describe(self, st):
        return "the Fearmonger chose a new player"


class Boomdandy(Minion):
    """If it's executed (even if it survives), all but 3 players die - the Storyteller keeps the
    3 the town thinks likeliest the Demon, the real one among them - then everyone, dead too,
    points: the one most pointed at dies; a tie, nobody (and the night's kill wins it for evil).
    (Drunk or poisoned, nothing. Its team votes it through early; the good point at whom they
    think is the Demon, evil at the same good one.)"""
    name = "Boomdandy"
    wants_execution = True

    def after_execution(self, g, holder, p):
        if holder != p or g.char[p] != self.name or g.broken(p) or len(g.alive) <= 3:
            return
        g.log(f"  The Boomdandy {g.name(p)} explodes.")
        demon = next((d for d in sorted(g.demons) if d in g.alive), None)
        p_demon = g.room.beliefs()[0]
        rest = sorted((x for x in g.alive if x != demon), key=lambda x: (-p_demon[x], g.rng.random()))
        keep = ({demon} if demon is not None else set()) | set(rest[:3 - (demon is not None)])
        for x in sorted(g.alive - keep):
            g.kill(x, "ability", unstoppable=True)
        alive = sorted(g.alive)
        if len(alive) < 3 or g.winner is not None:
            return
        target = {}
        evil_pick = max([x for x in alive if x not in g.evil], key=lambda x: g.room.beliefs()[0][x], default=None)
        for v in range(g.n):
            if g.plays_evil(v) and evil_pick is not None:
                target[v] = evil_pick
            elif not g.plays_evil(v):
                p_demon = g.view(v).beliefs()[0]
                target[v] = max(alive, key=lambda x: (p_demon[x], -x) if x != v else (-1, 0))
        votes = {x: sum(1 for t in target.values() if t == x) for x in alive}
        top = max(votes.values())
        losers = [x for x in alive if votes[x] == top]
        g.log(f"  The count: {', '.join(f'{g.name(x)} {votes[x]}' for x in alive)}.")
        if len(losers) == 1:
            g.kill(losers[0], "ability", unstoppable=True)


class Wizard(Minion):
    """Once per game, makes a wish. (Simplified: the wish poisons one good player for as long as
    the Wizard lives - chosen the first night.)"""
    name = "Wizard"
    picks_players = True
    first_night = 10.6
    poisons_once = True

    def wakes(self, g, p):
        return g.night_no == 1 and g.active(p)

    def night(self, g, p):
        if g.broken(p):
            return None
        good = [x for x in g.alive if x not in g.teammates(p)]
        if good:
            t = g._argmax(good, lambda x: g.evil_view(x).poison_value(g) + g.rng.random() * 0.1)
            if g.chosen(p, t):
                g.add_effect(t, "poisoned", p, until=None)
                g.log(f"  The Wizard wishes {g.name(t)} poisoned.")
        return None


class Harpy(Minion):
    """Each night, chooses 2 players: tomorrow, the 1st is "mad" that the 2nd is evil, or one or
    both might die. (It picks a trusted good player to accuse a valued one; a mad player mostly
    complies - nominating the 2nd - and if it doesn't, the Storyteller kills it, or both, at dusk.)"""
    name = "Harpy"
    first_night, other_nights = 9.8, 9.8

    def night(self, g, p):
        if g.broken(p):
            return None
        team = g.teammates(p)
        p_evil = g.room.beliefs()[1]
        good = sorted((x for x in g.alive if x not in team), key=lambda x: (p_evil[x], g.rng.random()))
        if len(good) < 2:
            return None
        first = good[0]
        second = max(good[1:], key=lambda x: (g.claim_kill_value(x) * (1 - p_evil[x]), g.rng.random()))
        g.state["harpy"] = (g.night_no, first, second, g.rng.random() < 0.75)
        g.log(f"  The Harpy makes {g.name(first)} mad that {g.name(second)} is evil.")
        return None

    def forces_nomination(self, g, p, cands):
        """The mad player nominates the one it's mad about."""
        h = g.state.get("harpy")
        if h and h[0] == g.day and h[1] == p and h[3] and h[2] in cands and not g.plays_evil(p):
            g.state.setdefault("harpy_done", set()).add(g.day)
            return h[2]
        return None

    def dusk(self, g, executed):
        h = g.state.get("harpy")
        if not h or h[0] != g.day or g.day in g.state.get("harpy_done", ()) or h[1] not in g.alive:
            return None
        first, second = h[1], h[2]
        if g.rng.random() < 0.6:
            g.log(f"  {g.name(first)} broke the Harpy's madness: they die.")
            g.kill(first, "ability")
        if second in g.alive and g.rng.random() < 0.3:
            g.kill(second, "ability")
        return g.over()


class Boffin(Minion):
    """The Demon (even drunk or poisoned) has a not-in-play good character's ability, while the
    Boffin's works; both know which (here: a Virgin's or a Fool's, one on the script - the Demon
    claims it; with neither free, nothing)."""
    name = "Boffin"

    def setup(self, g):
        if self.name not in g.char or not g.demons:
            return
        on_script = {c.name for c in g.script}
        options = [c for c in ("Virgin", "Fool") if c not in g.char and c in on_script]
        if options:
            g.state["boffin"] = (min(g.demons), g.rng.choice(options))


class Wraith(Minion):
    """May open its eyes at night; wakes when other evil players do. (It sees who wakes for what:
    played like a Spy - evil knows every character, and the Demon kills the strongest first.)"""
    name = "Wraith"
    knows_characters = True


class Vizier(Minion):
    """Everyone knows it's the Vizier (from day 1). It can't die during the day. If a good player
    voted, it may execute the nominee at once - ending the day's nominations. (A good nominee:
    half the time; never a teammate. Its Demon kills it before the final three.)"""
    name = "Vizier"
    fact = True

    def day_start(self, g):
        if g.day == 1 and not any(c in g.char for c in ("Alsaahir", "Investigator")):  # (jinxes: not declared)
            for x in g.holders(self.name):
                g.record.claims[x] = self.name
                g.announce(g.statement(self.name, None, (x,), True))
        return None

    def survives(self, g, p, cause):  # (jinxes: without its ability - a Courtier's, a Preacher's - still;
        if cause == "execution" and g.babysits(p):  # babysitting Lil' Monsta, executed, it dies)
            return False
        return g.phase == "day" and (not g.broken(p) or any(c in g.char for c in ("Courtier", "Preacher")))

    def executes_now(self, g, nominee, cast):
        viziers = [v for v in g.alive if g.char[v] == self.name and g.works(v, self.name)]
        if not viziers or nominee not in g.alive or nominee in g.teammates(viziers[0]):
            return False
        if g.char[nominee] == "Magician":
            return False  # (jinx: immune to it)
        if any(g.state.get(("Fearmonger", f)) == nominee for f in range(g.n) if REGISTRY["Fearmonger"].wields(g, f)):
            return False  # (jinx: it knows the Fearmonger's pick, and can't execute them)
        good = [v for v, _, y in cast if y and v not in g.evil  # (jinxes: a Politician, a Zealot may register evil)
                and not (g.char[v] in ("Politician", "Zealot") and g.rng.random() < 0.5)]
        if not good:
            return False
        if g.rng.random() < 0.5:
            g.log(f"  The Vizier {g.name(viziers[0])} executes {g.name(nominee)} at once.")
            return True
        return False

    def avoid_nominating(self, g, p, x, p_evil):
        return not g.plays_evil(p)  # (it can't die by day)

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        return G.is_(self.name)[:, st.args[0]].astype(float)

    def sober_vector(self, ws, st, claims, latent=None):
        x = st.args[0]
        return (ws.is_evil[x] & ~ws.is_demon[x]).astype(float)

    def describe(self, st):
        return f"{P(st.args[0])} is the Vizier"


class OrganGrinder(Minion):
    """All players keep their eyes closed when voting and the tally is secret (voting.py: no running
    tally, no vote evidence). Each night, chooses whether it's drunk until dusk - here, after a good
    player's execution now and then, opening the votes so the town takes the executee for it."""
    name = "Organ Grinder"
    first_night, other_nights = 9.2, 9.2

    def night(self, g, p):
        last = g.state.get("last_executed")
        if last is not None and last[0] == g.day and last[1] not in g.evil and g.rng.random() < 0.6:
            g.add_effect(p, "drunk", p, until=("dusk", g.night_no), tied=False)
            g.log(f"  The Organ Grinder {g.name(p)} chooses to be drunk: votes are open tomorrow.")
        return None

    def day_start(self, g):
        grinders = [x for x in g.alive if g.char[x] == self.name and g.works(x, self.name)]
        if grinders:
            g.state["secret_votes"] = g.day
            g.state.setdefault("secret_days", set()).add(g.day)
        elif g.day - 1 in g.state.get("secret_days", ()) and self.name in g.char:
            last = g.state.get("last_executed")  # (open again after an execution: the town takes it for the Grinder)
            if last is not None and last[0] == g.day - 1:
                g.record.lean(("organ grinder", g.day), last[1], math.log(3.0))
        return None


class Summoner(Minion):
    """You get 3 bluffs. On the 3rd night, chooses a player: they become an evil Demon of its
    choice. [No Demon] (It summons the good player the town trusts most, as one of the script's
    Demons at random - a Pukka on the 2nd night instead, jinx; a Lord of Typhon beside a Minion,
    whose other neighbour becomes an evil Minion, jinx. The new Demon kills that night not knowing
    its Minions - they know it, from the Summoner, who tells it by day. Dead, drunk or poisoned that
    night: no Demon - good wins; unless a Courtier or Preacher is on the script (jinx: the
    Storyteller summons instead, choosing the player at random - as with a living Poppy Grower,
    jinx). A Demon already in play (a Pit-Hag's): it summons anyway, and that night's deaths are the
    Storyteller's - it kills the spare (jinxes: a Hatter's, a Pit-Hag's, a Kazali's second Demon).)"""
    name = "Summoner"
    world_shape = "no demon"
    other_nights = 29.5  # (before the Demons: the new one acts tonight)

    def count_options(self, counts, brought=True):
        return [{**counts, "T": counts["T"] + 1}]  # [No Demon]: a Townsfolk in its place

    def setup(self, g):
        super().setup(g)
        if self.name not in g.char:
            return
        g.last_demon = g.char.index(self.name)  # (evil's lead until there's a Demon)
        demons = g.script_chars("D", held=True)
        as_ = g.rng.choice(demons) if demons else None
        g.state["summon"] = {"as": as_, "night": 2 if as_ == "Pukka" else 3}

    def wakes(self, g, p):
        plan = g.state.get("summon")
        return plan is not None and g.night_no == plan["night"] and p in g.alive and "summoned" not in g.state

    def blocks_good_win(self, g, holder):
        plan = g.state.get("summon")
        return (plan is not None and g.char[holder] == self.name and holder in g.alive and "summoned" not in g.state
                and g.night_no <= plan["night"])

    def night(self, g, p):
        plan = g.state["summon"]
        g.state["summoned"] = None
        stand_in = any(c in g.script_chars("T") for c in ("Courtier", "Preacher"))
        if g.broken(p) and not stand_in:
            g.log(f"  The Summoner {g.name(p)} has no ability tonight: no Demon - good wins.")
            return "good"
        random_pick = g.broken(p) or any(g.char[x] == "Poppy Grower" and x in g.alive for x in range(g.n))
        as_ = plan["as"]
        good = [x for x in sorted(g.alive) if x not in g.evil]
        if as_ == "Lord of Typhon":  # (jinx: beside a living Minion; the other neighbour turns)
            good = [x for x in good if any((x + s) % g.n in g.minions & g.alive for s in (-1, 1))
                    and any((x + s) % g.n not in g.evil for s in (-1, 1))]
            if not good:
                as_ = g.rng.choice([d for d in g.script_chars("D", held=True) if d != as_] or [as_])
                good = [x for x in sorted(g.alive) if x not in g.evil]
        if not good:
            return None
        if random_pick:
            t = g.rng.choice(good)
        else:
            p_evil = g.room.beliefs()[1]
            t = min(good, key=lambda x: (p_evil[x], g.rng.random()))
        spare = sorted(g.living_demons())
        g.change(t, as_, alignment="evil", quiet=True)
        g.set_team_view(t, [t], t)  # (it isn't told who its Minions are)
        g.state["summoned"] = (g.night_no, t)
        g.log(f"  The Summoner {g.name(p)} makes {g.name(t)} the {as_}.")
        if spare:  # (a second living Demon: tonight's deaths are the Storyteller's - the spare dies)
            g.state["no_demon_kill"] = g.night_no
            for d in spare:
                g.kill(d, "ability", source=p, unstoppable=True)
        if as_ == "Lord of Typhon":
            sides = [(t + s) % g.n for s in (-1, 1)]
            other = next((x for x in sides if x not in g.evil), None)
            free = [c for c in g.script_chars("M") if c not in g.char and not REGISTRY[c].believes_good
                    and not REGISTRY[c].world_shape]
            if other is not None and other not in g.evil and free:
                g.change(other, g.rng.choice(free), alignment="evil", quiet=True)
                g.set_team_view(other, [other, t], t)
                g.state["typhon_turned"] = other
                g.log(f"  ...and {g.name(other)}, beside it, becomes an evil {g.char[other]}.")
        return None

    def day_start(self, g):
        done = g.state.get("summoned")
        if done and done[1] in g.alive and g.state.get("team_view", {}).get(done[1]) == (frozenset([done[1]]), done[1]):
            g.set_team_view(done[1], None, None)  # (by day the Summoner tells it who its team is)
        turned = g.state.get("typhon_turned")
        if turned is not None:  # (and a Lord of Typhon's turned neighbour, its team)
            g.set_team_view(turned, None, None)
            g.state.pop("typhon_turned")
        return None

    def grim_night(self, run, holder, night):
        """The summon night: a player became the Demon (one of the script's) - it must have, the game
        having gone on (a dead Summoner before it would have ended the game, without a Pit-Hag's
        Demon); a Lord of Typhon beside a Minion, its other neighbour an evil Minion now (jinx). With
        a Demon already in play the night's deaths were the Storyteller's."""
        if ("summoned",) in run.done or holder not in run.evil or not 2 <= night <= 3:
            return []
        alive = run.seen.alive_night(night)
        if holder not in alive:
            return [(1.0, lambda r: r.impossible())] if run.demon < 0 else []
        demons = [c for c in run.names if REGISTRY[c].kind == "D" and REGISTRY[c].seated]
        if night == 2:
            demons = [c for c in demons if c == "Pukka"]
        good = [x for x in alive if x not in run.evil]
        if not demons or not good:
            return []
        n = len(run.char)
        spare = run.demon >= 0
        in_play = set(run.char)
        turned = [c for c in run.names if REGISTRY[c].kind == "M" and REGISTRY[c].seated and c not in in_play
                  and not REGISTRY[c].believes_good and not REGISTRY[c].world_shape]

        def summon(r, x, c, m):
            r.make_demon(night, x, c, arbitrary=spare)
            r.done.add(("summoned",))
            if m is not None:  # (a Lord of Typhon's other neighbour)
                y = next((y for y in ((x - 1) % n, (x + 1) % n) if y not in r.evil), None)
                if y is not None:
                    r.become(night, y, m, evil=True)
        options = []
        for c in demons:
            if REGISTRY[c].world_shape == "line":  # (beside a living Minion; its other neighbour not evil yet)
                ways = [(x, m) for x in good
                        if sum((x + s) % n in run.evil and REGISTRY[run.char[(x + s) % n]].kind == "M"
                               and (x + s) % n in alive for s in (-1, 1)) >= 1
                        and any((x + s) % n not in run.evil for s in (-1, 1)) for m in turned]
            else:
                ways = [(x, None) for x in good]
            if REGISTRY[c].world_shape == "line" and not turned:  # (no Minion left to turn: the summon all the same)
                ways = [(x, None) for x in good if any((x + s) % n in run.evil for s in (-1, 1))]
            if ways:
                options.append((c, ways))
        total = 0.5 if night == 2 else 1.0
        return [(total / len(options) / len(ways), lambda r, x=x, c=c, m=m: summon(r, x, c, m))
                for c, ways in options for x, m in ways]


# ================================================================ Fall of Rome
class Temptress(Minion):
    """On its 1st night chooses two players (they learn they were chosen); the 1st time one of
    them dies by execution, the other becomes evil that night. (It picks the one it wants to turn,
    and teams up with them - tells them who the other is: they work for the other's execution, and
    keep quiet about being chosen.)"""
    name = "Temptress"
    picks_players = True
    first_night, other_nights = 12.5, 12.5

    def night(self, g, p):
        if g.night_no == 1 and not g.broken(p):
            good = [x for x in g.alive if x not in g.teammates(p)]
            pair = g.rng.sample(good, min(2, len(good)))
            pair = [x for x in pair if g.chosen(p, x)]
            if len(pair) == 2:
                g.state["tempted"] = tuple(pair)
                a, b = pair
                g.state.setdefault("tempt_partner", {})[a] = b  # (told who the other is - and keeps quiet)
                if not g.plays_evil(b):
                    g.deliver(b, g.statement(self.name, b, (b,), True))
            return None
        turn = g.state.pop("tempt_turn", None)
        if turn is not None and turn[0] == g.night_no and not g.broken(p) and turn[1] not in g.evil:
            g.realign(turn[1], "evil", knows_demon=g.demon)
            g.log(f"  The Temptress: {g.name(turn[1])} turns evil.")
        return None

    def after_execution(self, g, holder, p):
        pair = g.state.get("tempted")
        if g.char[holder] != self.name or not pair or p not in pair or p in g.alive or "tempt_done" in g.state:
            return
        g.state["tempt_done"] = True
        other = pair[1] if p == pair[0] else pair[0]
        g.state["tempt_turn"] = (g.night_no + 1, other)

    def grim_night(self, run, holder, night):
        """One who said publicly it was chosen (the other keeps quiet - the one it teamed up with):
        when someone else dies by execution, they may have been the other - then the speaker is evil
        tonight, in each history where the Temptress lives (once)."""
        seen = run.seen
        if ("tempted",) in run.done or holder not in seen.alive_night(night) or holder not in run.evil:
            return []
        said = [x for x, sts in seen.blocks.items() if any(st.kind == self.name for st in sts)]
        out = []
        for b in said:
            executed = [x for x in seen.died_day(night - 1) if x != b]
            if not executed or b in run.evil:
                continue
            chance = len(executed) / max(len(seen.alive_night(night - 1)) - 1, 1)

            def turn(r, b=b):
                r.become(night, b, r.char[b], evil=True)
                r.done.add(("tempted",))
            out.append((chance, turn))
        return out

    def is_true(self, g, st):
        return "Temptress" in g.char

    def grim_sober(self, G, st, latent=None):
        return G.has(self.name).astype(float)  # (told it was chosen: a Temptress is in play)

    def describe(self, st):
        return "I was chosen by the Temptress"


class Haruspex(Minion):
    """Each night, chooses a player: learns their character. The 1st player it chooses twice
    dies. [+ Spartacus.] (It hunts Spartacus among the Spartacus claimants - so evil can guess it -
    and spends its kill, choosing someone again, on the most valuable good player it has seen.)"""
    name = "Haruspex"
    picks_players = hunts_spartacus = True
    kills_once = True

    def grim_night_deaths(self, G, k, holder, night, ctx):
        return set(), set(), (1 if night >= 2 else 0), 0  # (its one kill - a player chosen twice: nobody sees which night)
    brings = "Spartacus"
    first_night, other_nights = 14.5, 30.6

    def night(self, g, p):
        if g.broken(p):
            return None
        seen = g.state.setdefault(("haruspex", p), [])
        others = [x for x in g.alive if x not in g.teammates(p)]
        if not others:
            return None
        again = [x for x in seen if x in g.alive and x not in g.teammates(p)]
        if again and (self.name, p) not in g.used and g.rng.random() < 0.5:
            t = max(again, key=lambda x: g.evil_view(x).kill_value(g, x))
        else:
            claims = g.state.get("spartacus", {})
            score = {x: sum(x in c for c in claims.values()) + g.rng.random() for x in others if x not in seen}
            if not score:
                return None
            t = max(score, key=score.get)
        if not g.chosen(p, t):
            return None
        if t in seen and (self.name, p) not in g.used:
            g.used.add((self.name, p))
            g.state.setdefault("team_kills", {}).setdefault(g.night_no, set()).add(t)
            g.log(f"  The Haruspex chooses {g.name(t)} again: they die.")
            g.kill(t, "ability", source=p)
            return g.over()
        seen.append(t)
        shown = g.character(t).shown_as(g, t)
        name = shown[-1][0]  # (registering otherwise when it can - a claiming Spartacus, as a Townsfolk: its protection)
        g.evil_known[t] = name
        if name == "Spartacus":
            g.state["evil_knows_spartacus"] = t
        return None


class Glykon(Minion):
    """Might register as good. Until dawn, the players it nominates register as the opposing
    alignment - and a Townsfolk among them is poisoned. (It nominates a valuable information
    claimant: poisoned for the night, and looking evil to it.)"""
    name = "Glykon"
    also_registers = "TO"
    flips_nominees = True

    def on_nominated(self, g, nominator, nominee):
        if g.char[nominator] != self.name or g.broken(nominator):
            return False
        g.state.setdefault("register_flip", {})[nominee] = g.day  # (today, and the night: until dawn)
        if g.kind_of(nominee) == "T":
            g.add_effect(nominee, "poisoned", nominator, until=("dawn", g.night_no + 1))  # (through the night)
        return False

    def grim_poisons(self, G, window):
        """The Townsfolk it nominated the day before (public), poisoned that night - in each Grimoire
        where the nominator is the real, working Glykon."""
        rec = getattr(G, "rec", None)
        if rec is None or self.name not in G.code:
            return None
        out = np.zeros((G.K, G.n), dtype=bool)
        for d, a, t in rec.nominations:
            if d == window - 1:
                out[:, t] |= (G.char[:, a] == G.code[self.name]) & (G.kind[:, t] == "T")
        return out

    def insists_on_nominating(self, g, p, cands, block):
        if g.char[p] != self.name or g.state.get(("glykon", p)) == g.day:
            return None
        p_evil = g.room.beliefs()[1]
        good = [x for x in cands if x in g.alive and x not in g.teammates(p)]
        if not good:
            return None
        g.state[("glykon", p)] = g.day
        return max(good, key=lambda x: g.evil_view(x).poison_value(g) * (1 - p_evil[x]))


class Augur(Minion):
    """If a Townsfolk nominates it, they become a Bad Omen at once (and don't know it). (It
    wants Townsfolk nominating it without being executed: it claims a character that invites a
    nomination - a Standard Bearer's - or an Outsider, for a Scholar.)"""
    name = "Augur"

    def preferred_bluff(self, g, p, pool, taken=()):
        names = {c.name for c in g.script}
        if "Standard Bearer" in names and "Standard Bearer" not in taken:
            return "Standard Bearer"
        if "Scholar" in names:
            outs = [c for c in pool if REGISTRY[c].kind == "O" and c not in taken]
            if outs:
                return g.rng.choice(outs)
        return None

    def on_nominated(self, g, nominator, nominee):
        if g.char[nominee] != self.name or g.broken(nominee) or g.kind_of(nominator) != "T":
            return False
        if "Bad Omen" in [c.name for c in g.script]:
            g.change(nominator, "Bad Omen", by=self.name)
            g.log(f"  The Augur: {g.name(nominator)} is a Bad Omen now.")
        return False
