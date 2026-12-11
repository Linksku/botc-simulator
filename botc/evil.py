"""How evil players decide: whom to frame, nominate and vote for, when to save a teammate,
when the team's votes carry it (a checkmate). Evil knows its team (with 7+ players) and reads
the room through the public observer."""
import math

from .characters import UNKNOWN
from .config import SETUPS
from .voting import DOOMED


class EvilPlay:
    def evil_view(self, x):
        """The character evil believes x is: the truth if the Spy shares the Grimoire, what x told
        one of the team privately, else what x claims."""
        if self.evil_knows_roles:
            return self.character(x)
        if x in self.evil_known:  # they told one of us privately
            return self.registry[self.evil_known[x]]
        return self.claimed(x) or UNKNOWN

    def in_play_odds(self, p, c):
        """How likely player p thinks character c is in play, from what p knows - for any ability
        that chooses a character (a Pit-Hag's, wanting one not in play). Surely if p's team holds it
        or another player claims it; not at all if p knows it isn't (evil: the Demon's bluffs; a Demon
        but its own); else the players nobody accounts for (unclaimed, not p's team) spread over the
        unclaimed characters of c's type - as many Outsiders among them as the Outsider count leaves
        unclaimed (evil: claims.outsiders_expected; anyone else: the setup's), the rest Townsfolk."""
        evil = self.plays_evil(p) and self.knows_team
        team = self.teammates(p) if evil else {p}
        held = {self.char[x] for x in team} if evil else {self.thinks[p]}
        if c.name in held:
            return 1.0
        if evil and (c.name in self.bluffs or (c.kind == "D" and c.name not in held)):
            return 0.0
        others = {x: d for x, d in self.record.claims.items() if x not in team}
        if c.name in others.values():
            return 1.0
        quiet = [x for x in range(self.n) if x not in team and x not in others]
        o_claims = sum(1 for d in others.values() if self.registry[d].kind == "O")
        expected = self.outsiders_expected() if evil else SETUPS[self.n][1]
        hidden_o = min(max(expected - o_claims, 0.0), len(quiet))
        hidden = {"O": hidden_o, "T": len(quiet) - hidden_o}.get(c.kind, 0.0)
        same = [d for d in self.script if d.kind == c.kind and d.seated and d.name not in others.values()
                and d.name not in held]
        return min(hidden / max(len(same), 1), 1.0)

    def tell_fooled(self, name):
        """Day 1 or 2: a Minion now and then privately tells a trusted-looking good player they're
        `name` - a character evil without knowing it (a Hannibal, a Marionette) - to make them doubt
        themselves. Half the time they keep it to themselves (their own chance of being evil, 0.3);
        else they say who told them - and only evil knows: the teller is exposed (statements:
        "Told Evil"), unless the town thinks they made it up."""
        if self.day > 2 or not self.knows_team:
            return
        p_evil = self.room.beliefs()[1]
        real = [x for x in sorted(self.alive & self.fooled) if self.char[x] == name]
        for m in sorted(self.alive & self.minions):
            if not self.plays_evil(m) or ("told fooled", m) in self.used or self.rng.random() >= 0.5:
                continue
            if real and self.rng.random() < 0.5:  # (the truth, to a real one: it plays for evil now - but turned
                # good, it would out its teller)
                x = real.pop(0)
                self.used.add(("told fooled", m))
                self.fooled.discard(x)
                self.bluff_of[x] = self.record.claims.get(x) or self.thinks[x]  # (keeps saying what it believed)
                self.thinks[x] = name
                self.state.setdefault("told_by", {})[x] = m
                self.log(f"  {self.name(m)} (evil) tells {self.name(x)} the truth: they're the {name}.")
                continue
            good = [x for x in self.alive if x not in self.evil and self.know(x) is not None]
            if not good:
                return
            self.used.add(("told fooled", m))
            t = min(good, key=lambda x: (p_evil[x], self.rng.random()))
            self.log(f"  {self.name(m)} (evil) tells {self.name(t)} they're the {name}.")
            if self.rng.random() < 0.5:
                self.announce(self.statement("Told Evil", t, (m, name), True))
            else:
                nb = self.know(t)
                nb.evil_facts[t] = max(nb.evil_facts[t], math.log(0.3))
                nb.version += 1

    def evil_kind(self, p, x):
        """The character type evil player p believes x is: a teammate's own, else evil's view
        (evil_view: the Grimoire if a Spy shares it, what x told, what x claims) - None if unknown."""
        if x in self.teammates(p) and self.knows_team:
            return self.kind_of(x)
        return self.evil_view(x).kind

    def defends(self, e):
        """Does evil player e use this fake result to defend the Demon (rather than frame)?"""
        return (self.knows_team and e != self.demon and self.demon in self.alive
                and self.rng.random() < self.cfg.evil_defend)

    def room_after(self, sts):
        """The public picture (P(Demon), P(evil)) as it would be after these public statements -
        how evil weighs what a choice will show the town."""
        nb = self.room.copy_for(None)
        for st in sts:
            nb.hear_statement(st)
        return nb.beliefs()

    def evil_kill_choice(self, p, exclude=()):
        """A good player evil player p would most like dead (an ability's kill: a Godfather's, an
        Assassin's): what they're worth to good, as evil sees them, times the room's trust."""
        good = [x for x in self.alive if x not in self.teammates(p) and x not in exclude]
        if not good:
            return None
        _, p_evil = self.room.beliefs()
        if self.rng.random() >= self.cfg.evil_logic:
            return self.rough_pick(good, lambda t: 1 - p_evil[t])
        return self._argmax(good, lambda t: self.evil_view(t).kill_value(self, t) * (1 - p_evil[t]))

    def evil_carries(self, needed, p=None):
        """Evil's living players alone can carry an execution and outnumber good - so voting as
        a bloc (which shows who they are) costs nothing any more. At parity they don't: good's
        living and ghost votes could still overturn it. (As p sees the team.)"""
        team = self.teammates(p) if p is not None else self.evil
        evil_alive = len(self.alive & team)
        return (self.knows_team or p in self.deluded) and evil_alive >= needed and evil_alive > len(self.alive) - evil_alive

    def checkmate(self, v):
        """Would a day without an execution win it for v's team: tonight's kills (its Demon's, an
        unspent Assassin's shot) leave no good player alive, or two players?"""
        team = self.teammates(v)
        demon = self.demon_of(v)
        if demon is None or demon not in self.living_demons():
            return False
        held = next((c for c in self.script if not c.seated and c.held_by(self, demon)), None)  # (a babysitter)
        kills = (held or self.character(demon)).most_kills(False, False)
        kills += sum(1 for x in self.alive & team if self.character(x).kills_once  # (an Assassin's, unspent)
                     and (self.char[x], x) not in self.used)
        alive, good = len(self.alive), len(self.alive - team)
        return good - kills <= 0 or alive - kills <= 2

    def save_worth(self, v, t):
        """How much evil player v wants teammate t kept alive, enough to expose themselves voting
        them off the block: the Demon, unless a Minion would take over (would_catch_demon) -
        then much less; a Minion, less - and the Demon would sooner lose one than its cover."""
        if t == self.demon_of(v):
            heir = any(self.character(m).would_catch_demon(self, m, len(self.alive))
                       for m in self.alive & self.minions & set(self.teammates(v)))
            if self.character(t).seems_to_die and (self.character(t).name, t) not in self.used:
                return 0.1  # (a Zombuul's first death is free)
            return 0.3 if heir else 1.0
        return 0.15 if v == self.demon_of(v) else 0.4

    def evil_fake_reads(self, w, push=None):
        """Made-up reads shaped like real ones: one good player (`push`, or evil's mislynch target)
        reads as evil, the rest as good."""
        m = self.meta
        k = max(self.day, 1)
        sd = math.sqrt(m.dem_var + m.pop_obs_var / k)
        team = self.teammates(w)
        good = [p for p in self.alive if p not in team]
        if push is None or push in team:
            push = self.evil_push_target(good) if good else None
        out = {}
        for t in range(self.n):
            if t != w:
                mu0, mu1 = m.demeanor_means(t in self.record.new_players)
                out[t] = ((mu1 + abs(self.rng.gauss(0, sd))) if t == push else mu0 + self.rng.gauss(0, sd), k)
        return out

    def evil_push_target(self, good, decisive=False):
        """The good player evil wants executed. Usually the room's top demon suspect among them
        (never a new player if avoidable - they visibly look good). But an execution that wins
        outright (a true Saint: execution_cost) beats anything - when the team's votes decide it
        (`decisive`), or when evil knows what the town doesn't (the Spy's Grimoire). And when the
        votes decide it, evil also takes players the Demon can't reliably kill at night (low
        kill_factor: a Soldier, a Mayor), so the last good player is one it can."""
        pool = [t for t in good if t not in self.record.new_players] or good
        p_demon = self.room.beliefs()[0]
        if self.rng.random() >= self.cfg.evil_logic:
            return self.rough_pick(pool, lambda t: p_demon[t])

        twins = self.state.get("twins")
        good_twin = twins[1] if twins and twins[0] in self.evil and self.active(twins[0]) else None
        godfather = self.knows_team and any(self.ability(m).outsider_death_kills and m in self.alive
                                            for m in self.minions)  # (a team that knows itself)

        def value(t):
            c = self.evil_view(t)
            v = p_demon[t]
            if c.execution_cost and (decisive or self.claimed(t) is not c):
                v += 10 * c.execution_cost
            if t == good_twin:
                v += 10  # executing the good twin wins outright
            if godfather and c.kind == "O":
                v += 0.3  # an Outsider executed: the Godfather kills tonight
            if decisive:
                v += 2 * (1 - min(c.kill_factor, 1.0))
            return v
        return self._argmax(good if decisive else pool, value)

    def minion_shield_nominator(self):
        """An evil player who rushes a nomination first thing today, before the town has had time
        to think, or None: a minion nominating the Demon (once it fails, the Demon can't be
        nominated again today) - or, in the endgame, the Demon nominating its minion, playing
        the obvious minion shielding its "Demon". Only when it costs evil nothing: at the final
        three, or when the minion is essentially outed already (the good votes alone would
        execute it) - otherwise the shield just tells the town where to look. Sets
        shield_target."""
        if not self.knows_team or len(self.alive) < 3:
            return None  # (at the final three too: a failed nomination of the Demon protects it all day)
        # each living Minion and the Demon it believes in (a charmed-away Demon's Minions don't know)
        pairs = [(m, self.demon_of(m)) for m in sorted(self.alive & self.minions) if self.plays_evil(m)]
        pairs = [(m, d) for m, d in pairs if d is not None and d in self.alive and d != m]
        if not pairs or self.rng.random() >= self.cfg.minion_shield:
            return None
        m, demon = self.rng.choice(pairs)
        self.day_left = 1.0  # the shield goes first thing, when the bar is highest
        threshold = math.ceil(len(self.alive) / 2)
        if len(self.alive) > 3 and self.forecast(demon, m, 0, [], self.teammates(m), appeal=None) < threshold:
            return None  # the minion still passes for good: shielding would out it (and point at the demon)
        if self.forecast(m, demon, 0, [], self.teammates(m), appeal=None) >= threshold - 1:
            return None  # the town might well take it: a shield would get the demon killed
        if len(self.alive) <= 4 and self.rng.random() < 0.5 and m in self.teammates(demon):
            self.shield_target = m  # the Demon plays the obvious minion
            return demon
        self.shield_target = demon
        return m

    def evil_nomination(self, p, cands, block):
        cands = [c for c in cands if not self.avoid_nominating(p, c, None)]  # e.g. a Virgin
        if not cands:
            return None
        t = self.muddy_town_crier(p, cands)
        if t is not None:
            return t
        return self._evil_nomination(p, cands, block)

    def _evil_nomination(self, p, cands, block):
        """Evil nominates to get a good player executed - especially to knock a teammate off the
        block - but nobody at the final three (no execution there wins for evil), unless a Mayor
        claims to be alive: then any good execution wins instead."""
        if p not in self.alive:
            return None
        team = self.teammates(p)
        good = [t for t in cands if t not in team]
        if good and (block is None or block not in team) and self.evil_carries(math.ceil(len(self.alive) / 2), p):
            # the team's own votes carry any execution: wait until no good player can still
            # nominate (to put an evil player up and overturn it), then take the execution that
            # helps most - often a checkmate
            if block is not None or (self.day_left > 0 and any(
                    x not in team and x not in self.nominators for x in self.alive)):
                return None
            return self.evil_push_target(good, decisive=True)
        if self.day_left == 1 and p in self.early:
            return self.evil_push_target(good) if good else None  # nominate early like anyone
        if not good:
            return None
        if block is not None and block not in team:
            return None
        if self.state.get("mastermind_day") == self.day:  # the Mastermind's day: a good execution wins
            return self.evil_push_target(good, decisive=True) if block is None or block in team else None
        if len(self.alive) <= 3 and block is None:
            mayor = [t for t in good if self.claimed(t) and self.claimed(t).wins_without_execution]
            return mayor[0] if mayor else None
        t = self.evil_push_target(good)
        if block in team:
            # knock a teammate off the block - if they're worth it, and it can work (tie or beat it)
            if self.rng.random() >= self.save_worth(p, block):
                return None
            allies = sum(1 for x in self.teammates(p) if x != p and x in self.alive and x != block)
            expected = 1 + allies + self.mood(t) * sum(1 for x in self.alive if x not in self.teammates(p))
            return t if expected >= self.top_votes else None
        # like anyone, wait until the nomination would pass
        return t if self.worth_nominating(p, t, self.score(self.room.beliefs())) else None

    def clearers(self, kind, act):
        """Is a character claimed (alive) whose "no" would clear everyone who did `act` today of
        being `kind` (a Town Crier: Minions nominating; a Flowergirl: a Demon voting)?"""
        return any(self.registry[c].clears == (kind, act) for x, c in self.record.claims.items() if x in self.alive)

    def muddy_town_crier(self, p, cands):
        """A Town Crier is claimed and only non-Minions have nominated today: its "no Minion
        nominated" would clear them all - so late in the day a Minion nominates too (a good
        player, hopeless or not)."""
        if p not in self.minions or self.day_left > 0.25 or self.rng.random() >= 0.5:
            return None
        if not self.clearers("M", "nominate"):
            return None
        noms = self.state.get("nominators", {}).get(self.day, set())
        if not noms or any(x in self.minions for x in noms):
            return None
        good = [t for t in cands if t not in self.teammates(p) and t in self.alive]
        return self.evil_push_target(good) if good else None

    def evil_vote(self, v, nominator, nominee, tally, cast, state):
        cfg, rng = self.cfg, self.rng
        block, needed = state[0], state[2]
        team = self.teammates(v)
        if v in self.demons and v != nominee and nominee not in team and v in self.alive \
                and self.clearers("D", "vote") \
                and v not in self.voted(self.day) and rng.random() < 0.5 \
                and self.forecast(v, nominee, tally + 1, cast, team) < needed - 1:
            return True  # a Flowergirl claimed: vote where it's harmless, so a "no" can't clear the voters
        if v == nominee:  # pretend not to mind dying, as the character I claim would - when it's safe
            me = self.presents_as(v)
            if v not in self.alive or me is None:
                return False
            safe = self.forecast(v, nominee, tally + 1, cast, team) < needed - 1
            return self.rng.random() < self.cfg.self_vote * me.willing_to_die(self) * (1.0 if safe else 0.1)
        if v not in self.alive and not (nominee not in team and self.evil_carries(needed, v)) \
                and not self.spend_ghost_vote(v, nominee, needed):
            return False  # the dead hold their vote, like anyone
        if nominee in team and nominee != self.demon_of(v) and self.character(nominee).wants_execution \
                and nominee in self.alive and len(self.alive) > 4:
            return True  # (its execution helps: a Boomdandy)
        if nominee in team and nominee != v and self.checkmate(v):
            return False  # (no execution wins it: never a hand on a teammate)
        if nominee in team:  # a teammate I know about (only possible with 7+ players)
            p_demon, p_evil = self.room.beliefs()
            exposed = self.state.get("exposed", {})
            if (v in exposed or nominee in exposed) and v != nominator:
                # a found Minion and the rest no longer stand together: their hands
                # would point the town from the one it knows to the other - vote as the room does
                return self.wants_vote(v, self.score((p_demon, p_evil)), p_demon, nominee, tally, state, bandwagon=False)
            # where the town's mood says the nomination will fail anyway (with a vote to spare),
            # sneak in the hand a good player reading the room would raise: it looks good
            if self.forecast(v, nominee, tally + 1, cast, team) < needed - 1:
                return v == nominator or (cfg.evil_vote_style == "mimic" and self.wants_vote(
                    v, self.score((p_demon, p_evil)), p_demon, nominee, tally, state, bandwagon=False))
            if nominee == self.demon_of(v) or v == nominator:
                return False
            return cfg.evil_vote_style == "mimic" and p_evil[nominee] >= DOOMED
        demon = self.demon_of(v)
        if nominee == demon and demon in self.demons and self.character(demon).seems_to_die \
                and (self.character(demon).name, demon) not in self.used:
            return True  # a Zombuul's first death only seems one: executing it clears it
        if v == nominator:
            return True
        if nominee not in self.alive:
            return False  # executing the dead only spends the day (and saves good from a Vortox)
        if demon in self.living_demons() and self.ability(demon).loses_without_execution \
                and not self.poisoned_by(demon, self.evil) and self.forecast(v, nominee, tally + 1, cast, team) >= needed - 1:
            return False  # a Vortox: a day without an execution wins - no hand where it could decide one
        p_demon, p_evil = self.room.beliefs()
        s = self.score((p_demon, p_evil))
        if rng.random() >= cfg.evil_logic:  # not thinking it through: vote like anyone in the room
            return self.wants_vote(v, s, p_demon, nominee, tally, state)
        if cfg.evil_vote_style == "pack":
            return True
        if self.evil_carries(needed, v):
            return True  # the team's own votes carry it: every good execution brings the win closer
        if block in team and (block == demon or self.checkmate(v) or rng.random() < self.save_worth(v, block)):
            # knock a teammate off the block, if they're worth the exposure - and only a hand
            # that can do it (with the rest of the team and the town's mood, this nomination
            # ties or beats the block)
            done = {c[0] for c in cast} | {v}
            mates = sum(1 for x in self.voters() if x in team and x not in done and x != nominee)
            if self.forecast(v, nominee, tally + 1 + mates, cast, team) >= max(state[3], state[1]):
                return True
        if len(self.alive) <= 4:
            return True
        # mimic: vote as a good player reading the room would (but not swept along by a wagon)
        return self.wants_vote(v, s, p_demon, nominee, tally, state, bandwagon=False)
