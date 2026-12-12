"""How good players decide: whom they want executed (score), whom to nominate, how to vote.
Every decision reads only the player's own notebook."""
from .characters.base import knows_heretic
from .outlook import demon_urgency, execution_pays


class GoodPlay:
    def score(self, beliefs):
        """How much a good player wants each player executed: the demon - and a minion nearly as
        much early on, but less and less as the shots run out (none at the final three)."""
        p_demon, p_evil = beliefs
        k = self.cfg.minion_value * self.time_left()
        u = demon_urgency(self)  # (a likely charged Po before a likely Pukka: the deadlier Demon first)
        if u is not None:
            p_demon = [d * (0.5 + 0.5 * min(ux, 3.0)) for d, ux in zip(p_demon, u)]
        s = [d + k * (e - d) for d, e in zip(p_demon, p_evil)]
        s = self.claim_adjust(s, p_evil)
        # yesterday's survivor of an execution, unless surely good: again - a Devil's Advocate can't
        # cover them twice running, a Fool's spent; dying, or not, tells the town
        # - once: surviving twice shows a protection that holds (a Tea Lady's, a Sailor's), and each
        # survival after the first makes them a worse execution
        top = max(s)
        survived = {}
        for st in self.record._facts.values():
            if st.kind == "Survived Execution" and st.args:
                survived.setdefault(st.args[0], []).append(st.window)
        for x, days in survived.items():
            if x not in self.alive:
                continue
            if len(days) == 1 and days[0] == self.day - 1 and p_evil[x] > 0.1:
                s[x] = max(s[x], 0.8 * top)
            elif len(days) > 1:
                s[x] *= 0.2 ** (len(days) - 1)
        last = self.state.get("last_executed")
        if last and last[0] == self.day - 1 and last[1] not in self.alive \
                and any(c.extra_day or c.seems_to_die for c in self.script):
            s = self.after_demon_execution(s, last[1])
        return s

    def wants_to_turn(self, p):
        """A good player a Temptress chose to turn, and teamed up with (told who the other chosen is):
        they work for the other's execution from the start."""
        return not self.plays_evil(p) and p in self.state.get("tempt_partner", {})

    def demon_day_risk(self):
        """How likely (the room's Grimoires) yesterday's executee - dead, the game going on - was the
        Demon after all: today a day the rules give (a Mastermind's, a Zombuul only seeming dead).
        0 when nobody was executed yesterday or nothing on the script allows it."""
        last = self.state.get("last_executed")
        gw = getattr(self.room, "grim_weights", None)
        if not last or last[0] != self.day - 1 or last[1] in self.alive or gw is None or gw[0].hist is None \
                or not any(c.extra_day or c.seems_to_die for c in self.script):
            return 0.0
        G, w = gw
        return float(w @ ((G.demon == last[1]) & G.hist.dead_ok))

    def after_demon_execution(self, s, d):
        """Yesterday's executee d is dead and the game went on: if they were the Demon, it's a day
        the rules give (a Mastermind's: executing any evil player wins, a good one loses; a Zombuul
        only seeming dead: executing it again kills it). Today's choice is by what each execution
        wins or loses outright, Grimoire by Grimoire (the room's), for anyone, dead or alive: wins
        where it's that day and they're evil (d, if they were the Demon), or they're the Demon;
        loses where it's that day and they're good - a dead good player executed then loses it too."""
        from .grimoire import codes_with, in_codes
        p_was = self.demon_day_risk()
        if p_was < 0.05:
            return s
        G, w = self.room.grim_weights
        was = (G.demon == d) & G.hist.dead_ok
        extra = was & in_codes(G, G.char, codes_with(G, lambda c: c.extra_day)).any(axis=1)  # (a Mastermind's day)
        out = list(s)
        for x in range(self.n):
            win = float(w @ ((extra & G.evil[:, x]) | (~extra & (G.demon == x))))
            lose = float(w @ (extra & ~G.evil[:, x]))
            out[x] = win - lose
        return out

    def decide_beliefs(self, p):
        """p's beliefs for a decision - or, when they don't think it through (1 - logic), the
        room's: what the public discussion says."""
        k = self.know(p) or self.room
        return k.beliefs() if self.rng.random() < self.players[p].logic else self.room.beliefs()

    def good_nomination(self, p, cands, block):
        """Whom good player p nominates now (None: nobody yet). Rules of sound play come first
        and hold whatever the strategy; then when to nominate."""
        beliefs = self.decide_beliefs(p)
        p_evil = beliefs[1]
        # -- always
        if self.execution_blocked(p_evil):
            return None  # no execution today wins it (a trusted Mayor)
        cands = [c for c in cands if not self.avoid_nominating(p, c, p_evil)]  # e.g. a Virgin
        if not cands:
            return None
        s = self.score(beliefs)
        if len(self.alive) <= 4:  # the endgame: who's likely the Demon, and who the town would execute
            t = self._argmax(cands, lambda x: s[x] * self.pass_chance(x))
        else:
            t = self._argmax(cands, lambda x: s[x])
        if block is not None and s[t] <= s[block] + self.cfg.resolution:
            return None  # I'd rather execute whoever's on the block
        if block is not None:
            room = self.score(self.room.beliefs())
            if room[t] <= room[block]:
                return None  # the town won't overturn the block for someone it suspects less
        # -- strategy
        if len(self.alive) <= 4 and self.day_left > 0.5 and beliefs[0][t] < self.SURE:
            return None  # the endgame: a wrong execution loses - give the town time to settle first
        if len(self.alive) <= 3:
            return t  # the final day: my top suspect
        if self.day_left == 1 and p in self.early:
            return t  # nominate the obvious suspect first thing, to hear reactions
        if self.day_off_is_free(p) and not execution_pays(self, p, t):
            return None
        # hold the nomination until it would pass (anyone, by the desperate end of the day)
        return t if self.worth_nominating(p, t, s) else None

    TIE_MARGIN = 0.3  # how much surer of a challenger than of a credible block before risking a tie
    SURE = 0.8        # sure enough of a Demon not to wait for the town to settle on the final day

    def final_vote(self, v, nominee, beliefs, s, state):
        """The final day: only ever my top suspect - and count evil's votes.
          nobody on the block  vote: they're my top suspect, and once nominated they can't be
                               nominated again - holding back would only spare them
          a block evil could have filled alone (no more votes than evil holds): it proves
                               nothing - back my own top suspect to beat it
          a block with more votes than evil holds: challenging it only lets evil tie it and
                               clear it - so only if I'm much surer (and now and then anyway)"""
        p_demon, p_evil = beliefs
        block, top = state[0], state[1]
        if s[nominee] < max(s[x] for x in self.alive if x != v) - self.cfg.resolution:
            return False
        if block is None:
            return True
        if top <= self.evil_votes_held(p_evil):
            return True
        return p_demon[nominee] >= p_demon[block] + self.TIE_MARGIN or self.rng.random() < 0.15

    def evil_votes_held(self, p_evil):
        """How many votes I expect evil to hold: its living players, and its dead with a vote left."""
        return sum(p_evil[x] for x in range(self.n) if x in self.alive or x in self.ghost)

    def good_vote(self, v, nominator, nominee, tally, cast, state):
        test = self.state.get("exec_test")
        if test is not None and test[:2] == (self.day, nominee) and v in self.alive \
                and self.record.claims.get(nominee) == test[2]:  # (a test - unless they've owned up to a bluff)
            return max(self.room.beliefs()[0][x] for x in self.alive) < 0.35
        if v == nominee:  # vote to execute myself? as readily as my character can be spared
            return v in self.alive and self.rng.random() < self.cfg.self_vote * self.acts_as(v).willing_to_die(self)
        if v == nominator:
            return v in self.alive or self.spend_ghost_vote(v, nominee, state[2])  # (cursed dead: a ghost vote)
        mad = self.state.get("mad_pair")
        if mad and mad[0] == self.day and mad[1] == v and mad[2] == nominee:
            return True  # (mad that they're evil: votes them through)
        if nominee == self.state.get("tempt_partner", {}).get(v) and self.wants_to_turn(v):
            return True  # (the other the Temptress chose: executed, they turn evil - and want to)
        claim = self.claimed(nominator)
        if claim is not None and claim.execution_decides:
            # the nominator's claim decides the game on this execution (a Centurion): believed, it's an
            # outright win if the nominee is evil, an outright loss if good - yes if that's a better bet
            # than the game as it stands
            p_evil = self.decide_beliefs(v)[1]
            if p_evil[nominator] < 0.5:
                from .outlook import win_chance
                return p_evil[nominee] > max(claim.floor, win_chance(self, v))
        cfg, rng = self.cfg, self.rng
        beliefs = self.decide_beliefs(v)
        s = self.score(beliefs)
        # -- always
        if knows_heretic(self, v):  # (whoever wins, loses: execute the good)
            return beliefs[1][nominee] < 0.5
        if self.execution_blocked(beliefs[1]):
            return False  # let the Mayor win with no execution
        bars = [b for d in self.living_demons() if (b := self.character(d).execution_caution(self)) is not None]
        if bars and beliefs[1][nominee] < max(bars):
            return False  # a wrong execution costs too much (a Leviathan's)
        if self.state.get("goblin_claim") == (self.day, nominee) and beliefs[0][nominee] < 0.5:
            return False  # a Goblin claim: only if it's surely the Demon bluffing it
        own = self.acts_as(v).own_vote(self, v, nominee, beliefs)  # (a character that decides its holder's vote)
        if own is not None:
            return own
        if len(self.alive) == 3:
            return self.final_vote(v, nominee, beliefs, s, state)
        # -- strategy
        if cast and rng.random() < cfg.herding:  # with the majority (a ghost only if they'd spend it)
            with_them = sum(1 for c in cast if c[2]) * 2 > len(cast)
            return with_them and (v in self.alive or self.spend_ghost_vote(v, nominee, state[2]))
        return self.wants_vote(v, s, beliefs[0], nominee, tally, state)
