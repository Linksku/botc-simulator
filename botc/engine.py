"""The engine: one game of Blood on the Clocktower - its structure, and how players reason,
nominate and vote. Character abilities plug in through the shared mechanics (abilities.py)
and each character's own rules (characters/); a script is just a list of characters.

Setup follows the standard table (townsfolk / outsiders / minions / demon by player count).
Minions and the demon are evil and - with 7 or more players - learn each other on the first
night (with 5-6 players the Minion info and Demon info steps are skipped, so they don't).

  night 1   abilities that act on the first night (no demon kill)
  day       everyone - alive or dead - watches, talks, and may state reads. Living players
            nominate (each nominates at most once a day, each player can be nominated at most
            once a day). Votes go round the circle starting left of the nominee; living players
            vote freely, dead players have one ghost vote for the rest of the game. A nominee
            goes on the block with at least half the living players' votes AND more votes than
            whoever is on it; a tie with the block leaves nobody on it. At the end of the day
            whoever is on the block is executed (at most one execution a day).
  night 2+  abilities in night order; the demon kills one player
  roles     never revealed on death
  winning   good wins when the demon dies; evil wins when only two players are left alive
            (or when no good player is left alive, since nothing can stop them then)

The engine is the only code that sees the truth. Good players decide from their own
Notebook (knowledge.py); evil knows the evil team and reads the room through the public
observer.
"""
import math
from collections import Counter

import numpy as np

from .abilities import Abilities
from .characters import REGISTRY
from .claims import Claims
from .deaths import Deaths
from .evil import EvilPlay
from .good import GoodPlay
from .knowledge import Notebook, PublicRecord
from .meta import Meta, obs_var
from .outlook import features
from .setup import Setup
from .util import argmax
from .voting import Voting
from .whispers import Whispers
from .worlds import WorldSpace


class Player:
    __slots__ = ("new", "demeanor", "logic", "read_skill", "know")


def new_stats():
    return {
        "executions": [],          # type executed each time: D / M / G
        "no_execution_days": 0,
        "nominations": [],         # per day
        "ghost_votes_used": 0,
        "final_three": False,      # reached a day with 3 alive
        "minions_night_killed": 0,
        "shields": 0,              # a minion nominated the demon first thing
        "shields_saved": 0,        # ...and the demon wasn't executed that day
        "first_nominee_survived": [],   # per day with 2+ nominations: the first nominee wasn't executed
        "executed_position": [],   # when the executed nomination came, 0 = first of the day, 1 = last
        "good_nominations": [],    # (explained, executed, nominee evil) for each good player's nomination
        "first_nom_passed": [],    # per day: the day's first nomination got enough votes for the block
        "held_back": 0,            # votes withheld because the nominee already had enough
        "ties_broken": [],         # a vote that stood tied with the top count mid-way: did it get broken?
        "tied_days": 0,            # days that ended with the block cleared by a tie
        # abilities
        "win_reason": None,
        "st_interventions": 0,     # times the Storyteller picked an evil-helpful outcome
        "poisonings": 0,
        "night_saves": 0,          # Monk or Soldier stopped the kill
        "mayor_bounces": 0,
        "starpasses": 0,
        "scarlet_woman": 0,
        "second_demon": 0,          # a Recluse died registering as the Demon: the Scarlet Woman made a second
        "deaths": {},               # cause -> deaths (execution, demon, ability)
        "changes": 0,               # players who became another character
        "slayer_kills": 0,
        "virgin_executions": 0,
        "st_good_calls": 0,        # the Storyteller helping good (they were losing)
        "st_samples": [],          # the Storyteller's view of each day, for fitting its opinion
    }


def new_behaviour():
    """Raw counts of what each type of player did, for calibration."""
    return {
        "nominate": {a: {b: [0, 0] for b in "DMG"} for a in "DMG"},  # [nominations, opportunities]
        "yes": {a: {b: [0, 0] for b in "DMG"} for a in "DMG"},       # [yes votes, votes]
        "kills": [0, 0],                                             # [minions killed, kills]
        "sink": [0, 0],                                              # Demon's kills: [sunk, nights another death came]
        "logic": [0, 0, 0],                                          # mornings: [truth unexplained, another world unexplained, all]
        "kill_rank": {},                                             # victim's place in the kill order -> count
        "info": {},                                                  # ability -> [wrong, sober results]
        "info_odd": {},                                              # ...involving a Recluse-like player
        "fake": {},                                                  # ability -> [true, evil's inventions]
        "broken_false": {},                                          # ability -> [false, drunk/poisoned results]
        "evil_kind": [0, 0],                                         # evil partial claims: [Townsfolk, all]
        "broken": [0, 0, 0],                                         # results [while Drunk, while poisoned, all]
        "speakers": [0, 0],                                          # good players with results [the Drunk, all]
        "mood": [0.0, 0],                                            # [raw mood predicted, good hands that went up]
        "late": {"G": [0, 0], "E": [0, 0]},                          # last-moment nominations [made, chances]
        "idle": {"G": [0, 0], "E": [0, 0]},                          # never nominated on a no-execution day
        "self_vote": {g: {"G": [0, 0], "E": [0, 0]} for g in ("willing", "unwilling")},  # [voted for self, nominated]
        "against": {s: {"G": [0, 0], "E": [0, 0]} for s in ("day", "end")},  # [nominated someone trusted, nominations]
        "rush": {"G": [0, 0], "E": [0, 0]},                         # endgame nominations [first thing, all]
    }


class Game(Setup, Abilities, Deaths, Claims, Whispers, Voting, GoodPlay, EvilPlay):
    """One game. The engine is the only code that sees the truth; each mixin is one concern
    (setup.py, abilities.py, claims.py, whispers.py, voting.py, good.py, evil.py), and characters/ holds
    each character's own rules."""

    def __init__(self, cfg, rng, log=False, rates=None):
        self.cfg, self.rng = cfg, rng
        n = self.n = cfg.players
        kinds = self.deal()  # characters, seated; seating order = index order
        # the Demons: one, unless a Scarlet Woman becomes a second (grimoire.py's worlds and the
        # players' reasoning still assume one - it should practically never happen). None at the
        # start with a Summoner (its Minions lead until it makes one) or Lil' Monsta (no player
        # holds it: its setup names the babysitter, who "is the Demon")
        self.demons = {i for i, k in enumerate(kinds) if k == "D"}
        self.minions = frozenset(i for i, k in enumerate(kinds) if k == "M")
        self.last_demon = min(self.demons or self.minions)  # (once there are none: who was)
        self.evil = self.minions | self.demons
        # evil, but believing they're good - and playing so (the Marionette)
        self.fooled = {i for i in self.evil if REGISTRY[self.char[i]].believes_good}  # (and Hannibals)
        # first-night Minion info / Demon info happen only with 7+ players
        self.knows_team = n >= 7
        self.alive = set(range(n))  # alive, as everyone sees it
        self.undead = set()         # alive, but registering as dead (a Zombuul that "died")
        self.ghost = set()          # dead players who still have their ghost vote
        self.winner = None
        self.phase = "night"
        self.deluded = set()        # good players who believe they're evil (the Lunatic), until they realise
        self.kept = set()           # dead, but keeping their ability (a Vigormortis's Minions)

        self.ws = WorldSpace.for_script(n, cfg.minions, self.script)
        self.meta = Meta(cfg, rates)
        self.record = PublicRecord(self.ws, self.meta)
        if any(c.believes_good for c in self.script):  # (a Marionette, a Hannibal: anyone believing they're good might be it)
            n_m, n_d = max(len(self.script_chars("M")), 1), max(len(self.script_chars("D", held=True)), 1)
            self.record.fooled_prior = min(sum(
                (min(cfg.minions / n_m, 1.0) if c.kind == "M" else 1.0 / n_d) * (1 + c.extra_copies)
                for c in self.script if c.believes_good) / max(n - cfg.minions, 1), 1.0)
        self.room = Notebook(self.record, None, rng, cfg.trust, 0, cfg.forget, cfg.attention)

        self.players = [self._make_player(i) for i in range(n)]

        self.against_demon = Counter()  # public: times each player nominated or voted yes on the demon
        self.last_reads = {}
        self.day = 0
        self.night_no = 0
        self.logs = [] if log else None
        self.stats = new_stats()
        self.behaviour = new_behaviour()
        self.setup_abilities()
        # the shared hypothetical Grimoires (grimoire.py)
        self.record.script, self.record.room = self.script, self.room
        self.record.rng = np.random.default_rng(rng.getrandbits(32))
        for p in range(n):
            if self.know(p) is not None:
                self.know(p).my_char = self.thinks[p]

    def _make_player(self, i):
        """Player i: new to the game or not, how they come across, and (if good) their notebook."""
        cfg, rng = self.cfg, self.rng
        p = Player()
        p.new = rng.random() < cfg.new_players
        evil = i in self.evil and i not in self.fooled  # (the Marionette doesn't know: it comes across as good)
        tell = cfg.evil_tell if evil else 0.0
        if p.new:  # new players can't hide what they are
            tell += cfg.new_tell if evil else -cfg.new_tell
            self.record.new_players.add(i)
        p.demeanor = tell + rng.gauss(0, cfg.demeanor_noise)
        p.logic = cfg.new_logic if p.new else cfg.logic
        p.read_skill = cfg.read_skill
        p.know = None if evil else Notebook(self.record, i, rng, cfg.trust, p.read_skill, cfg.forget, cfg.attention)
        return p

    def name(self, p):
        c = self.char[p] if self.thinks[p] == self.char[p] else f"{self.char[p]} as {self.thinks[p]}"
        return f"P{p + 1}({c}{', new' if self.players[p].new else ''})"

    def log(self, msg):
        if self.logs is not None:
            self.logs.append(msg)

    def know(self, p):
        return self.players[p].know

    @property
    def demon(self):
        """The Demon: a living one if any (with two, the lower seat), else the last."""
        living = self.demons & self.alive
        if living:
            return min(living)
        return min(self.demons) if self.demons else self.last_demon

    def truth_world(self, demon=None, others=None, as_char=None):
        """The alignment world (worlds.py: one Demon, the setup's Minions) closest to the truth:
        evil's other players, the living first, as the Minion slots - after a Recluse joins evil
        there are more of them than slots. Its shape is the Demon's (a Lord of Typhon's line: a
        slot more) - or none yet (a Summoner's). None if no world fits."""
        if demon is None:
            demon = self.demon if self.demons else -1
        others = sorted((self.evil if others is None else others) - {demon}, key=lambda x: (x not in self.alive, x))
        c = REGISTRY[as_char] if as_char is not None else self.character(demon) if demon >= 0 else None
        shape = "no demon" if c is None else c.world_shape or "usual"
        ws = self.ws
        for sh in (shape, "usual"):
            if sh in ws.shapes:
                k = int(ws.mcount[ws.family == ws.shapes.index(sh)][0])
                if ws.has(demon if sh != "no demon" else -1, others[:k]):
                    return ws.index_of(demon if sh != "no demon" else -1, others[:k])
        return None

    def teammates(self, p):
        """The evil players p believes are their team, including p. With fewer than 7 players
        the first-night Minion info and Demon info steps are skipped, so evil players know only
        themselves. Some believe a team that isn't so (team_view): a Lunatic, shown "Minions";
        Minions whose Demon was charmed away (they don't know), and the new Demon (who doesn't
        know them)."""
        view = self.state.get("team_view", {}).get(p)
        if view is not None:
            return view[0]
        if not self.knows_team and not (self.ability(p).sees_grimoire and self.sees_grimoire(p)):  # (a Spy sees it all, however many play)
            return frozenset([p])
        return frozenset(self.evil - self.state.get("unannounced", set())) | {p}  # (not a Goon turned evil)

    def set_team_view(self, p, team, demon):
        """p now believes their team is `team`, its Demon `demon` (None: back to the truth)."""
        views = self.state.setdefault("team_view", {})
        if team is None:
            views.pop(p, None)
        else:
            views[p] = (frozenset(team), demon)

    def plays_evil(self, p):
        """Does p play for evil: evil (unless they believe they're good: the Marionette) - or good
        but believing they're evil (the Lunatic)?"""
        return (p in self.evil and p not in self.fooled) or p in self.deluded

    def demon_of(self, p):
        """Who p believes is the Demon (a Lunatic: themselves)."""
        view = self.state.get("team_view", {}).get(p)
        return view[1] if view is not None else self.demon

    def T(self, p):
        return "D" if p in self.demons else "M" if p in self.minions else "G"

    def rough_pick(self, xs, weight):
        """A choice not thought through (evil's lapse, 1 - evil_logic): not a random one - the
        obvious read, weighted (someone the room trusts, to kill; someone it suspects, to push)."""
        xs = list(xs)
        return self.rng.choices(xs, weights=[max(weight(x), 1e-6) for x in xs])[0]

    def _argmax(self, items, key, resolution=None):
        """Best by `key`; differences a person wouldn't notice (cfg.resolution) don't count."""
        res = self.cfg.resolution if resolution is None else resolution
        return argmax(self.rng, items, key, res)

    def listeners(self):
        """Notebooks that take in public talk: every good player, alive or dead, + the public observer."""
        return [p.know for p in self.players if p.know is not None] + [self.room]

    def night(self):
        self.night_no += 1
        self.record.night = self.night_no
        if self.night_no > 1 and self.room is not None:  # (public: who the Demon would gain most killing)
            self.record.kill_order[self.night_no] = self.kill_ranks()
        self.log(f"Night {self.night_no}")
        return self.night_abilities()

    def _die(self, p, cause):
        self.alive.discard(p)
        self.ghost.add(p)
        self.record.death_window[p] = self.night_no + 0.5  # acted that night and day, not after
        self.log(f"  P{p + 1} dies ({cause}).")

    def day_phase(self):
        self.phase = "day"
        self.state.pop("executed", None)
        self.expire("dawn", self.night_no)  # (effects that last until dawn: a Glykon's - the night just over)
        self.day += 1
        self.record.day = self.day
        if len(self.alive) == 3:
            self.stats["final_three"] = True
        self.log(f"Day {self.day}  (alive: {len(self.alive)}, evil alive: {len(self.alive & self.evil)})")
        self._observe()
        self._share_reads([p for p in range(self.n) if self.rng.random() < self.cfg.share_reads])
        if self.logs is not None:
            p_demon, _ = self.room.beliefs()
            top = sorted(self.alive, key=lambda t: -p_demon[t])[:3]
            self.log("  Room's demon suspects: " + ", ".join(f"P{t + 1} {p_demon[t]:.0%}" for t in top))
        self.stats["st_samples"].append(features(self))
        self.seeming_dead_demon()
        pairs = tuple(self.state.get("gossip_pairs", {}).get(self.day - 1, ()))
        if self.night_no >= 2 and (pairs or len({c.name for c in self.script if c.kind == "D"}) > 1):
            # last night's deaths, as everyone saw them (they point at the Demon's type - and at
            # whether yesterday's Gossip spoke the truth)
            day_death = bool(self.state.get("day_deaths", {}).get(self.day - 1))
            self.announce(self.statement("Night Deaths", None, pairs, (len(self.died_tonight), day_death)))
        if self.night_no >= 2 and self.died_tonight and any(c.kills_nominators for c in self.script):
            noms = self.state.get("nominators", {}).get(self.day - 1, set())
            victims = tuple((v, v in noms) for v in sorted(self.died_tonight))
            self.announce(self.statement("Night Victims", None, (), (len(noms), len(self.alive) + len(self.died_tonight), victims)))
        winner = self.day_abilities()
        self._measure_logic()
        if winner:
            return winner
        self.whisper()
        block = self._nominations()
        if block is None:
            self.stats["no_execution_days"] += 1
            self.log("  No execution.")
            return self.dusk(None)
        winner = self.execute(block)
        if winner:
            return winner
        return self.dusk(block)

    def _measure_logic(self):
        """Calibration: does the logic pass (logic.logic_ok) find the true Grimoire unexplainable
        from what's public - against a shuffled one? (Its worth: Meta.logic_penalty.)"""
        import random as _random
        from .grimoire import shuffled, true_grims
        from .logic import logic_ok
        said = {sp: sts for sp, sts in self.room.blocks.items() if sts}
        G = true_grims(self) if said and self.winner is None else None
        if G is None:
            return
        b = self.behaviour["logic"]
        b[0] += not logic_ok(G, said)[0]
        b[1] += not logic_ok(shuffled(G, _random.Random(self.day * 7919 + self.n)), said)[0]
        b[2] += 1

    def seeming_dead_demon(self):
        """Public deduction: two (or fewer) seem to be alive and the game goes on - so a Demon that
        only seems dead is still in it (a Zombuul): nobody alive is the Demon. Which of the dead it
        is, the town works out like anything else (and an execution of the wrong one rules them out)."""
        if len(self.alive) > 2 or not any(c.seems_to_die for c in self.script if c.kind == "D"):
            return
        for x in self.alive:
            self.record.died_not_demon(x)

    def _observe(self):
        """Everyone at the table - alive or dead - watches everyone else's demeanor."""
        gauss = self.rng.gauss
        for p, pl in enumerate(self.players):
            if pl.know is None:
                continue
            v = obs_var(pl.read_skill)
            if v is None:
                continue
            sd = math.sqrt(v)
            for t in range(self.n):
                if t != p:
                    pl.know.observe(t, self.players[t].demeanor + gauss(0, sd))

    def _share_reads(self, sharers, push=None):
        if not sharers:
            return
        listeners = self.listeners()
        snapshot = {id(k): k.beliefs()[1] for k in listeners}
        for p in sharers:
            reads = self.evil_fake_reads(p, push) if p in self.evil and p not in self.fooled else self.know(p).my_reads()
            reads = {t: r for t, r in reads.items() if t != p}
            if not reads:
                continue
            self.last_reads[p] = reads
            for k in listeners:
                if k.me != p:
                    k.hear_share(p, reads, 1 - snapshot[id(k)][p])

    def play(self, max_days=30):
        self.log("Seats: " + ", ".join(f"{self.name(p)} looks {self.players[p].demeanor:+.1f}"
                                       for p in range(self.n)))
        self.night()
        while self.winner is None and self.day < max_days:
            self.day_phase() or self.night()
        winner = self.winner or "draw"
        if self.stats["win_reason"] is None:
            self.stats["win_reason"] = "draw"
        self.log(f"Winner: {winner} after {self.day} days ({self.stats['win_reason']}).")
        self.stats.update(winner=winner, days=self.day, behaviour=self.behaviour)
        return self.stats
