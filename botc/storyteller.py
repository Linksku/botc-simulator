"""The Storyteller: makes every discretionary call, keeping the game close.

Evil and Outsider abilities exist to help evil, so whenever one hands the Storyteller a
choice - what a drunk or poisoned player learns, how the Spy or Recluse registers, an
Investigator's decoy, who inherits the Imp - the Storyteller uses it for evil. But the aim is
a close game: the worse good is doing, the more often the Storyteller just gives the truth.

  good_chance()  the Storyteller's read of the game: P(good wins) from the truth (outlook.py)
  help()         the stance, from -1 to 1: st_evil_lean when the game is even, more when good is
                 ahead, less when good is behind (st_balance) - below 0 when good is far enough
                 behind that the Storyteller starts helping them instead (e.g. a drunk Empath at
                 the final 4 with two Minion neighbours gets the true 2)
  choose()       among candidate outcomes, with probability |help()| the one that most lowers
                 (or, helping good, raises) the room's suspicion of the real Demon; otherwise
                 the natural (true) outcome
"""
# Storyteller judgement (what choose() approximates by minimising the room's suspicion of the
# real Demon, scaled by help()):
# - Evil and Outsider abilities exist to help evil. Whenever one gives the Storyteller a
#   choice, use it for evil: what a poisoned player learns, the Drunk's info, Spy and Recluse
#   registration. Mislead good - but not where a savvy table can explain it away into a clue.
#   Chef with a Recluse next to the Imp and the Minion elsewhere: give the true 0. A
#   Recluse-made 1 would point good at the Recluse's neighbours, i.e. at the Imp.
# - Frame good players with it. Empath next to a Spy and a Townsfolk, shown 0. The Townsfolk
#   dies and the new neighbour is also a Townsfolk: now give 1. The Spy registers evil and
#   the change frames the new neighbour.
# - Drunk/poisoned info should be false, but consistent with what the table believes. A drunk
#   Ravenkeeper who picks the Imp sees the Imp's bluff character. If the Imp claims a
#   Townsfolk and the Storyteller thinks the Demon is unlikely to be executed, "Drunk" is the
#   stronger lie: it explains away the Imp's claim and info.
# - But balance overrides: the aim is a close game. When good is losing badly, make
#   poisoning and the Drunk less damaging (and more damaging when good is well ahead).
#   Example: final 4 = 3 evil + a drunk Empath whose neighbours are both Minions. A 0 would
#   help evil most (good might not execute at all), but good is already losing, so give the
#   true 2 instead.
from .outlook import win_chance


class Storyteller:
    def __init__(self, game):
        self.g = game

    def good_chance(self):
        """P(good wins), as the Storyteller (who sees everything) judges it."""
        return win_chance(self.g, "truth")

    def help(self):
        cfg = self.g.cfg
        return min(max(cfg.st_evil_lean + cfg.st_balance * (self.good_chance() - 0.5), -1.0), 1.0)

    def demon_suspicion_after(self, st):
        """How exposed the evil team would be if `st` were said publicly: the room's P(real Demon),
        plus its suspicion of the evil players (on average) - a decoy that shows the Demon as "maybe
        the Baron" hides it as the Demon but marks it evil, so it frames no one; a good decoy does -
        less how hard it frames a good player (the room's top Demon suspect among the living good:
        the next execution, wasted)."""
        g = self.g
        p_demon, p_evil = g.room.beliefs_with(g.record.statement_ll(st))
        evil = sorted(g.evil)
        framed = max((p_demon[x] for x in g.alive if x not in g.evil), default=0.0)
        return p_demon[g.demon] + sum(p_evil[x] for x in evil) / max(len(evil), 1) - framed

    def choose(self, candidates, natural, as_statement, avoid=None):
        """Pick an outcome. `as_statement(outcome)` is the public statement it would produce.
        `avoid`: the true outcome, for a drunk or poisoned player - whose result is always the
        Storyteller's call: the most harmful to good (false, unless the truth harms good clearly
        more) while its stance leans evil, the most helpful once good is far enough behind (help()
        below 0: the expected win rate balances it). Other calls (a Spy's registration...) are made
        for evil as often as the stance says, else left as they naturally fall."""
        if len(candidates) <= 1:
            return natural
        h = self.help()
        if avoid is None and self.g.rng.random() >= abs(h):
            return natural
        sign = 1 if h > 0 else -1
        self.g.stats["st_interventions" if h > 0 else "st_good_calls"] += 1
        bias = 0.05 if avoid is not None and h > 0 else 0.0
        return min(candidates, key=lambda c: (sign * self.demon_suspicion_after(as_statement(c)) + bias * (c == avoid),
                                              self.g.rng.random()))

    def kill_choice(self, cands):
        """A night death the Storyteller decides (a Hannibal's, Lil' Monsta's): whom - always
        someone, for the side it's helping (helping evil: the most valuable trusted player; helping
        good: the least) - or nobody, only where that's better for evil: an evil player's bluff a
        quiet night would back (claiming a character the Demon can't kill - a Soldier - under
        suspicion), or its outlook says so."""
        g = self.g
        if not cands:
            return None
        h = self.help()
        p_evil = g.room.beliefs()[1]
        ranked = sorted(cands, key=lambda x: (-g.evil_view(x).kill_value(g, x) * (1 - p_evil[x]), g.rng.random()))
        pick = ranked[0] if h > 0 else ranked[-1]
        if h > 0:
            backed = [x for x in g.alive if x in g.evil and g.claimed(x) is not None
                      and g.claimed(x).demon_kill_chance == 0 and p_evil[x] >= 0.35]
            if backed or win_chance(g, "truth") < win_chance(g, "truth", removed=(pick,)) - 0.01:
                return None
        return pick

    def lean_evil(self):
        """A yes/no discretionary call (e.g. does the Recluse die to the Slayer?): never for
        evil once the Storyteller is helping good."""
        return self.g.rng.random() < self.help()
