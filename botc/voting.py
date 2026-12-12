"""Nominations and votes: the day's procedure, and how anyone weighs a vote.

  _nominations  the day's clock (DAY_ROUNDS): the voting bar falls from patient to desperate;
                openers (a minion's shield, a test of a Virgin), then whoever's ready
  _vote         round the circle from left of the nominee, with a running tally
  wants_vote    a noisy read of the nominee against the bar, the town's mood and bandwagon,
                holding back once it's through, breaking ties, saving ghost votes
  mood/forecast the town's kill sentiment on a nomination, as anyone can read it"""
import math

from .outlook import execution_pays, kill_odds
from .worlds import BIG

PROVE_DOUBT = 0.1  # a good player this suspected proves their claim by an act only it may make (rule_proof)
DOOMED = 0.5      # evil only votes out a teammate once the room is this sure they're evil
DAY_ROUNDS = 4    # the day's clock: the voting bar falls a step each round, from patient to desperate


class _Day:
    """One day's nominations so far."""

    def __init__(self, g):
        self.threshold = math.ceil(len(g.alive) / 2)
        self.nominated, self.nominators = set(), set()
        self.block, self.top = None, 0
        self.noms, self.votes, self.explained = [], [], []
        self.executed_at = {}       # nominee -> its nomination's index (put on the block then)
        self.executed_now = None    # executed by an ability on nomination: the day's nominations end
        self.late = set()           # nominated at the last moment with nobody on the block
        self.last_open, self.waiting = False, set()
        self.shield = self.test = self.prove = self.shielded = None


class Voting:
    def _nominations(self):
        """The day's nominations, round by round of the day's clock (DAY_ROUNDS): one nomination at a
        time, everyone reconsidering after each, until nobody nominates - or an ability executes
        someone at once (a Virgin's nominator, a Vizier's nominee). The executed player, or None."""
        if self.state.get("last_executed", (None,))[0] == self.day:
            return None  # (already executed today - at dawn: a good babysitter of Lil' Monsta)
        d = _Day(self)
        self.nominators = d.nominators
        self.top_votes, self.block_now = 0, None
        self._count_nomination_chances()
        d.shield = self.minion_shield_nominator()
        d.test = self.ability_test() if d.shield is None else None  # e.g. a Townsfolk tests the Virgin
        if d.test is None and d.shield is None:
            d.test = self.execution_test()  # (a willing player executed: a Tea Lady's neighbour, a Fool)
        d.prove = self.rule_proof()  # (a doubted claimant of a character allowed two nominations makes both)
        # who nominates first thing today, to hear reactions (sampled once a day, both teams)
        k = min(self.cfg.early_nominations / len(self.alive), 1.0)
        self.early = {p for p in self.alive if self.rng.random() < k}
        for rnd in range(DAY_ROUNDS + 1):
            self.day_left = 1 - rnd / DAY_ROUNDS
            if rnd == DAY_ROUNDS:
                d.last_open = d.block is None  # the day's last moments, nobody on the block
                d.waiting = {p for p in self.alive if p not in d.nominators}
            while True:
                made = self._next_nomination(d)
                if made == "over":  # (a curse decided it)
                    return None
                if made is None or d.executed_now is not None:
                    break
            if d.executed_now is not None:
                break
        if d.executed_now is None:  # players still bound to nominate (Cleopatra's script): their least harmful
            # choice - the least valuable first (the town agrees who risks it), the rest then released
            for p in sorted(self.alive, key=lambda x: (self.claim_kill_value(x), x)):
                if p in d.nominators or not any(c.obliges_nomination(self, p) for c in self.script):
                    continue
                cands = [t for t in range(self.n) if t != p and t not in d.nominated]
                if not cands:
                    break
                me = self.acts_as(p)
                free = me.may_nominate(self, p) and not me.execution_decides  # (a Centurion's would decide it)
                t = self.choose_nomination(p, d.nominated, d.block) if free else None
                if t is None:  # (no one they'd execute: a dead player - executing them changes nothing)
                    t = min(cands, key=lambda x: (x in self.alive, self.rng.random()))
                if self._nominate(d, p, t, True) == "over" or d.executed_now is not None:
                    break
        return self._end_of_day(d)

    def _next_nomination(self, d):
        """The next nomination now: True if one was made, None if nobody nominates, "over" if it
        decided the game. A shield's or a test's nominator goes first."""
        if self.state.get("no_nominations") == self.day:
            return None  # (a day without nominations: a character's death can cause one)
        order = [p for p in self.alive | set(self.state.get("banshees", ()))  # (a dead Banshee nominates)
                 if sum(a == p for a, _ in d.noms) < self.nomination_rules(p)[0] and self.acts_as(p).may_nominate(self, p)
                 and p not in self.state.get("silenced", ())]  # (barred from nominating by an ability)
        self.rng.shuffle(order)
        if d.shield is not None:
            order = [d.shield] + [p for p in order if p != d.shield]
        if d.prove in order:
            order = [d.prove] + [p for p in order if p != d.prove]
        if d.test is not None:
            order = [d.test[0]] + [p for p in order if p != d.test[0]]
        for p in order:
            late = self.day_left == 0 and d.block is None  # time's nearly up, nobody on the block
            t = self._nominee(d, p)
            if t is not None:
                return self._nominate(d, p, t, late)
        return None

    def rule_proof(self):
        """A good player who can prove their claim by a nomination only their character's rules allow
        (nomination_rules: a second nomination a character allows) and whom the town doubts: they make it today,
        first thing (as the Demon then knows them too). The player, or None."""
        p_evil = self.room.beliefs()[1]
        done = self.state.get("proven_by_act", set())
        for p in sorted(self.alive, key=lambda x: -p_evil[x]):
            if p_evil[p] < PROVE_DOUBT:
                break
            if p not in done and not self.plays_evil(p) and self.nomination_rules(p) != (1, False) \
                    and self.acts_as(p).may_nominate(self, p):
                return p
        return None

    def _rule_bound_act(self, p, made, again):
        """p's nomination is one only some characters' rules allow (the Storyteller allows it only to
        them: nomination_rules): public proof p is one of them - so good, if they all are (the
        Grimoires check the character: grimoire.acts_ll) - and p's claim, if only one character may."""
        allowed = [c for c in self.script if c.nominations >= made and (c.renominates or not again)]
        self.state.setdefault("proven_by_act", set()).add(p)
        if allowed and all(c.kind in "TO" for c in allowed):
            self.record.lean(("rule-bound act", p), p, -BIG)
        if len(allowed) == 1 and self.record.claims.get(p) != allowed[0].name:
            self.reveal(p, f"only the {allowed[0].name} may do that")

    def _nominee(self, d, p):
        """Whom p nominates now: a Minion's shield target, a tested claimant - or their own choice."""
        if p == d.shield:
            t, d.shield = self.shield_target, None
            d.shielded = t
            self.stats["shields"] += 1
            self.log(f"  (shield) {self.name(p)} rushes a nomination of {self.name(t)}")
            return t
        if d.test is not None and p == d.test[0]:
            t, d.test = d.test[1], None
            if t == p:
                self.log(f"  (test) {self.name(p)} nominates themselves, to be executed as a test")
            else:
                self.log(f"  (test) {self.name(p)} nominates the {self.record.claims[t]} claimant")
            return t
        t = self.choose_nomination(p, d.nominated, d.block)
        if t is None and p == d.prove:  # (proving: their likeliest evil player, even below the bar)
            p_evil = self.know(p).beliefs()[1]
            ok = self.nomination_rules(p)[1]
            cands = [x for x in self.alive if x != p and (ok or x not in d.nominated)]
            t = max(cands, key=lambda x: p_evil[x]) if cands else None
        return t

    def _nominate(self, d, p, t, late):
        """p nominates t: the nomination's effects (a Virgin's), the case made, the vote and what it
        shows; the block. True - or "over" if it decided the game."""
        bound = (sum(a == p for a, _ in d.noms) + 1, t in d.nominated)  # (a second today, or of a nominee again)
        d.nominators.add(p)
        d.nominated.add(t)
        if late:
            d.late.add(p)
        if t in self.hidden or (t in self.bait and not self.acts_as(t).keeps_cover):
            self.reveal(t, "nominated")  # facing execution, you say what you are
        d.noms.append((p, t))
        self.state.setdefault("nominators", {}).setdefault(self.day, set()).add(p)
        self.state.setdefault("nomination_log", []).append((self.day, p, t))  # (public: who nominated whom, when)
        self.record.nominations.append((self.day, p, t))
        if p in self.minions:  # (judged as they nominate - a Town Crier's)
            self.state.setdefault("minion_nominated", set()).add(self.day)
        self.behaviour["nominate"][self.T(p)][self.T(t)][0] += 1
        if bound != (1, False):
            self._rule_bound_act(p, *bound)
            if d.prove == p:
                d.prove = None
        if self.nominated(p, t):
            d.executed_now = p
            return True
        if self.winner is not None:
            return "over"
        if self.state.get("void_nomination") == (self.day, p, t):
            return True  # (the nomination ended unvoted: its nominator died of an ability)
        d.threshold = math.ceil(len(self.alive) / 2)  # (a cursed nominator died: fewer alive)
        said_why = self.rng.random() < self.cfg.explain_nomination
        if said_why:  # the nominator makes their case: their reads, and what they know
            self._share_reads([p], push=t)
            self.make_case(p)
        self.judge_nomination(p, t, first=len(d.noms) == 1)  # once the town's heard the case
        d.explained.append((p, t, said_why))
        yes, cast = self._vote(p, t, d.block, d.top, d.threshold)
        if any(c.executes_now(self, t, cast) for c in self.script):  # (a Vizier's)
            d.executed_now = t
            return True
        self._tally(d, p, t, yes, cast)
        return True

    def _tally(self, d, p, t, yes, cast):
        """A vote's count: what it shows (who voted, a Demon among them), the log, and the block."""
        self.state.setdefault("votes_for", {}).setdefault(self.day, []).extend((v, t) for v, _, y in cast if y)
        if self.state.get("secret_votes") != self.day:
            self.record.yes_votes.extend((self.day, v, t) for v, _, y in cast if y)
        if any(y and v in self.demons for v, _, y in cast):  # (judged as they vote - a Flowergirl's)
            self.state.setdefault("demon_voted", set()).add(self.day)
        # anyone votes for their own nomination, and a vote on yourself says nothing
        d.votes.extend(v for v in cast if v[0] not in (p, t))
        self.judge_self_vote(t, cast)
        threshold, top = d.threshold, d.top
        result = "on the block" if yes >= threshold and yes > top else (
            "tied - block cleared" if yes >= threshold and yes == top else "fails")
        self.log(f"  {self.name(p)} nominates {self.name(t)}: {yes} votes (need {max(threshold, top + 1)}) - {result}")
        if t in self.demons:  # public record of who has gone after the (real) demon
            self.against_demon[p] += 1
            self.against_demon.update(v for v, _, y in cast if y)
        if len(d.noms) == 1:
            self.stats["first_nom_passed"].append(yes >= threshold)
        if yes >= threshold:
            if yes > top:
                d.block, d.top = t, yes
                self.top_votes, self.block_now = yes, t
                d.executed_at[t] = len(d.noms) - 1
                late_only = self.acts_as(t).reveals_late and (self.plays_evil(t) or len(self.alive) > 5)
                if t in self.bait and not late_only:  # (a Goon early on, or turned: keeps its cover)
                    self.reveal(t, "on the block")  # (one that kept its cover through the nomination)
            elif yes == top:
                d.block = self.block_now = None

    def _end_of_day(self, d):
        """Who's executed (an ability's, the block, or - none - an insurance execution); the day's
        statistics; and what everyone heard. The executed player, or None."""
        block = d.executed_now if d.executed_now is not None else d.block  # (a Virgin's nominator; a Vizier's nominee)
        if block is None:
            block = self.insurance_execution(d.nominated, d.nominators, d.threshold, d.noms)
        noms, executed = d.noms, block
        self.stats["nominations"].append(len(noms))
        self.judge_timing(d.late, d.last_open, d.waiting, d.nominators, executed)
        if block is None and d.top >= d.threshold:
            self.stats["tied_days"] += 1
        if len(noms) >= 2:
            self.stats["first_nominee_survived"].append(noms[0][1] != executed)
        if executed is not None and len(noms) >= 2 and executed in d.executed_at:
            self.stats["executed_position"].append(d.executed_at[executed] / (len(noms) - 1))
        if d.shielded is not None and executed != d.shielded:  # (a shield's day only)
            self.stats["shields_saved"] += 1
        for p, t, why in d.explained:
            if p not in self.evil:
                self.stats["good_nominations"].append((why, t == executed, t in self.evil))
        for v, x, said in d.votes:
            b = self.behaviour["yes"][self.T(v)][self.T(x)]
            b[0] += said
            b[1] += 1
        for nb in self.listeners():
            nb.hear_day(noms, [] if self.state.get("secret_votes") == self.day else d.votes)
        return block

    def insurance_execution(self, nominated, nominators, threshold, noms):
        """A Demon on the script makes a day with no execution a loss (the Vortox): with nobody
        on the block at the end of the day, a good player nominates a dead player - the one
        they most suspect - and good votes them through, so that someone is executed and nobody
        dies. Evil votes against."""
        if not any(c.loses_without_execution for c in self.script) or len(self.alive) <= 3:
            return None
        twins = self.state.get("twins_public", ())  # (executing a good twin, dead or not, loses)
        dead = [x for x in range(self.n) if x not in self.alive and x not in nominated and x not in twins]
        movers = [p for p in sorted(self.alive) if p not in nominators and not self.plays_evil(p)]
        if not dead or not movers:
            return None
        threshold = max(threshold, self.top_votes + 1)  # (a tie cleared the block: it must beat it)
        p = self.rng.choice(movers)
        p_demon = self.know(p).beliefs()[0]
        t = self._argmax(dead, lambda x: p_demon[x])
        yes = [v for v in sorted(self.alive) if not self.plays_evil(v)
               and (v == p or self.rng.random() < self.cfg.vortox_insurance)]
        noms.append((p, t))
        if self.nominated(p, t):  # (a Witch's curse)
            return p
        self.log(f"  {self.name(p)} nominates the dead {self.name(t)} (so someone is executed): "
                 f"{len(yes)} votes (need {threshold})")
        return t if len(yes) >= threshold else None

    def choose_nomination(self, p, nominated, block):
        """Whom p nominates now (None: nobody yet). The dead can be nominated (and executed:
        nothing happens) - worth it when the Demon may only seem dead (a Zombuul), or when the
        game may have gone on past the Demon's execution (a Mastermind's day: executing that
        dead Demon again is executing an evil player)."""
        cands = [t for t in self.alive if t != p and (t not in nominated or self.nomination_rules(p)[1])]
        if not self.plays_evil(p) and any(c.seems_to_die or c.extra_day for c in self.script):
            # a dead player only if they may well be the Demon still (executing a dead Minion does nothing) -
            # by the Grimoires, which know whether the deaths allow it (a Zombuul's first death, a
            # Mastermind's day); not by the alignment-only reading
            pic = self.know(p).picture()
            p_demon = pic[0] if pic is not None else [0.0] * self.n
            last = self.state.get("last_executed")
            # (not only after a quiet night: a Demon that seemed to die keeps killing - the Grimoires
            # say when a dead player is the likeliest Demon; yesterday's executee on a Mastermind's day, too)
            # (a gamble that spends the day, so only on one more likely than not the Demon, and at most
            # twice a game, a Mastermind's day included: a dead player executed with the game going on
            # shows the town's reading of the dead was wrong - it doesn't go down the list of the dead.
            # No gamble when no living player can be the Demon)
            tries = self.state.get("dead_executed", 0) + self.state.get("mastermind_tried", 0)
            forced = max(p_demon[x] for x in self.alive) < 0.01
            cands += [t for t in range(self.n) if t not in self.alive and t not in nominated
                      and (forced and p_demon[t] >= 0.05
                           or tries < 2 and p_demon[t] >= max([0.5] + [p_demon[x] for x in self.alive])
                           or tries < 2 and last == (self.day - 1, t) and not self.state.get("mastermind_tried")
                           and p_demon[t] >= 0.05)]  # (scored: good.after_demon_execution)
        if not self.plays_evil(p) and self.survivor_unkillable():
            survived = {st.args[0] for st in self.record._facts.values() if st.kind == "Survived Execution"}
            cands = [t for t in cands if t not in survived]
        if not cands:
            return None
        for c in self.script:  # (a Harpy's madness, a known Heretic...)
            forced = c.forces_nomination(self, p, cands)
            if forced is not None:
                return forced
        insist = self.acts_as(p).insists_on_nominating(self, p, cands, block)
        if insist is not None:
            return insist
        mad = self.state.get("mad_pair")  # (made mad that the other is evil: they go after them)
        if mad and mad[0] == self.day and mad[1] == p and mad[2] in cands:
            return mad[2]
        partner = self.state.get("tempt_partner", {}).get(p)
        if partner in cands and self.wants_to_turn(p):
            return partner  # (the Temptress told them who the other is: its execution makes them evil)
        if self.acts_as(p).execution_decides and not self.plays_evil(p):
            return None  # (its nomination decides the game: only the one it's sure of - a Centurion)
        if not self.plays_evil(p) and any(c.kills_nominators for c in self.script):
            risk = self.acts_as(p).in_play_share(self, "kills_nominators")
            p_demon = self.decide_beliefs(p)[0]
            if risk >= 0.1 and max(p_demon[t] for t in cands) < 0.3:
                return None  # (a nominator may die tonight - Cleopatra's: only for a strong suspect)
        return (self.evil_nomination if self.plays_evil(p) else self.good_nomination)(p, cands, block)

    def survivor_unkillable(self):
        """Is one who lived through an execution surely a Lleech (so executing it again does nothing)?
        Only if nothing else on the script could explain it: something that saves the executed (a
        Devil's Advocate, a Fool), or that could have made the Lleech something else (a Pit-Hag)."""
        return any(c.lives_through_execution for c in self.script) and not any(
            (c.saves_executed or c.changes_characters) and not c.lives_through_execution for c in self.script)

    def make_case(self, p):
        """A nominator explains: if they've kept quiet, they say what they are; and they share
        what their ability has told them that the town hasn't heard yet."""
        if p in self.hidden or p in self.bait:
            self.reveal(p, "making their case")
            return
        for st in self.pending[p]:
            self.announce(st)
        self.pending[p] = []

    def pass_chance(self, t):
        """How likely a nomination of t is to pass now, by the town's mood: the votes it'd get
        against the votes it needs (more than the block's)."""
        voters = [x for x in self.voters() if x != t]
        m = self.mood(t)
        needed = max(math.ceil(len(self.alive) / 2), self.top_votes + 1)  # (a tie that cleared the block still sets the bar)
        mean, var = 1 + m * (len(voters) - 1), m * (1 - m) * (len(voters) - 1) + 0.25
        return 0.5 * (1 + math.erf((mean - needed + 0.5) / math.sqrt(2 * var)))

    def judge_nomination(self, p, t, first=False):
        """Nominating someone the town trusts goes against its sentiment - and the nominator
        knows it. Good players rarely risk it, least of all at the end, when a wrong execution
        loses the game; evil gains either way (or is playing at being an obvious minion).
        Weighed by the measured rates, for the endgame (4 or fewer alive) and before it."""
        p_evil = self.room.beliefs()[1]
        prior = (self.cfg.minions + 1) / self.n
        trusted = p_evil[t] < prior / 2
        stage = "end" if len(self.alive) <= 4 else "day"
        rates = self.meta.against_rates[stage]
        p_g, p_e = (rates["G"], rates["E"]) if trusted else (1 - rates["G"], 1 - rates["E"])
        self.record.lean(("nominated", self.day, p, t), p, math.log(p_e / p_g))
        side = "E" if self.plays_evil(p) else "G"
        b = self.behaviour["against"][stage][side]
        b[0] += trusted
        b[1] += 1
        if stage == "end":  # rushing it in - the day's first nomination - before the town has had time
            rushed = first and self.day_left == 1
            r = self.meta.rush_rates
            p_g, p_e = (r["G"], r["E"]) if rushed else (1 - r["G"], 1 - r["E"])
            self.record.lean(("rushed", self.day, p, t), p, math.log(p_e / p_g))
            b = self.behaviour["rush"][side]
            b[0] += rushed
            b[1] += 1

    def judge_self_vote(self, t, cast):
        """Voting to execute yourself says something: a good player whose character can be spared
        (a Recluse) often does; evil rarely does unless safe. Weighed by the measured rates, for
        claims that would be willing to die and claims that wouldn't."""
        if t not in self.alive:
            return
        yes = any(v == t and y for v, _, y in cast)
        c = self.claimed(t)
        group = "willing" if c is not None and c.willing_to_die(self) >= 0.5 else "unwilling"
        rates = self.meta.self_vote_rates[group]
        p_g, p_e = (rates["G"], rates["E"]) if yes else (1 - rates["G"], 1 - rates["E"])
        self.record.lean(("self vote", self.day, t), t, math.log(p_e / p_g))
        b = self.behaviour["self_vote"][group]["E" if t in self.evil else "G"]
        b[0] += yes
        b[1] += 1

    def judge_timing(self, late, last_open, waiting, nominators, executed):
        """Time limits the day, so holding back is a choice. Nominating at the last moment
        with nobody on the block reads as wanting an execution - so as good; and when a day
        ends with no execution, everyone who never nominated looks a little worse. How much
        each says comes from the measured rates (meta.late_rates, meta.idle_rates)."""
        b = self.behaviour
        for p in self.alive:
            side = "E" if self.plays_evil(p) else "G"
            if p in late or (executed is None and p not in nominators):
                key = "late" if p in late else "idle"
                rates = self.meta.late_rates if key == "late" else self.meta.idle_rates
                self.record.lean((key, self.day, p), p, math.log(rates["E"] / rates["G"]))
            if last_open and p in waiting:  # a last moment with nobody on the block: who used it
                b["late"][side][0] += p in late
                b["late"][side][1] += 1
            if executed is None:  # a day with no execution: who never nominated
                b["idle"][side][0] += p not in nominators
                b["idle"][side][1] += 1

    def _count_nomination_chances(self):
        b = self.behaviour["nominate"]
        for a in self.alive:
            for t in self.alive:
                if t != a:
                    b[self.T(a)][self.T(t)][1] += 1

    def _vote(self, nominator, nominee, block, top, threshold):
        """Votes go round the circle starting left of the nominee and ending with them, with a
        running tally everyone can see."""
        tally = 0
        cast = []
        predicted = self.mood(nominee)  # for calibration: what the town's mood promised
        self.appeal = self.rng.gauss(0, self.cfg.vote_noise)  # how convincing this nomination sounds
        state = (block, top, max(threshold, top + 1), threshold)
        tied_midway = False
        for i in range(1, self.n + 1):
            v = (nominee + i) % self.n
            banshee = v in self.state.get("banshees", ())
            if v not in self.alive and v not in self.ghost and not banshee:
                continue
            tied_midway |= tally == top >= threshold and v != nominee
            vote = self.evil_vote if self.plays_evil(v) else self.good_vote
            secret = self.state.get("secret_votes") == self.day  # (eyes closed: nobody sees the tally - an Organ Grinder)
            said = vote(v, nominator, nominee, 0 if secret else tally, [] if secret else cast, state)
            love = self.state.get("in_love")  # (made mad that they're paired: the second votes as the first)
            if love and love[0] == self.day and v in love[1:]:
                partner = love[2] if v == love[1] else love[1]
                said = next((s for x, _, s in cast if x == partner), said)
            if said:
                tally += 2 if banshee else 1
                if v not in self.alive and not banshee:
                    self.ghost.discard(v)  # the ghost vote is spent
                    self.stats["ghost_votes_used"] += 1
            cast.append((v, nominee, said))
        cast = self.counted_votes(cast)  # e.g. the Butler's vote only counts with their master's
        tally = sum(2 if c[0] in self.state.get("banshees", ()) else 1 for c in cast if c[2])  # (a Banshee: twice)
        voters = [c for c in cast if c[0] in self.alive and c[0] not in self.evil and c[0] not in (nominator, nominee)]
        if voters:  # calibration: the raw mood against the share of good voters who agreed
            b = self.behaviour["mood"]
            b[0] += predicted / self.meta.mood_scale * len(voters)
            b[1] += sum(1 for c in voters if c[2])
        if tied_midway:
            self.stats["ties_broken"].append(tally > top)
        return tally, cast

    def wants_vote(self, v, s, p_demon, nominee, tally, state, bandwagon=True):
        """Whether v raises a hand, given how much they want each player executed (s): a noisy
        read of the nominee against the day's bar, swayed by the town's mood on this nomination
        (its appeal, shared by everyone) and by the hands already up (bandwagon); then the room's
        dynamics - holding back once it's going through anyway, and breaking a tie with the
        block rather than have no execution."""
        cfg, rng = self.cfg, self.rng
        block, top, needed, threshold = state
        others = [x for x in self.alive if x != v]
        mean = max(sum(s[x] for x in others) / len(others), 1e-9)
        z = s[nominee] / mean + self.appeal + rng.gauss(0, cfg.vote_noise / 2)
        if bandwagon:  # good players follow a wagon that's building (and drop one that isn't)
            z += cfg.bandwagon * min(max(tally / needed - 0.5, -0.5), 0.5)
        keen = z >= self.vote_bar(s, others, nominee) / mean
        view = v if v not in self.evil else "public"
        if keen and self.day_off_is_free(view) and not execution_pays(self, view, nominee):
            keen = False
        if keen and v not in self.alive and not self.spend_ghost_vote(v, nominee, needed):
            keen = False  # save the ghost vote
        if keen and block is not None and s[nominee] <= s[block] + cfg.resolution:
            keen = False  # I'd rather execute whoever's on the block
        if keen and tally >= needed:
            keen = rng.random() >= cfg.vote_hesitancy  # it's going through anyway
            self.stats["held_back"] += not keen
        tied = tally == top >= threshold  # stopping here would tie (clearing, or keeping clear, the block)
        if (not keen and tied and v in self.alive and not self.day_off_is_free()
                and z >= 1 - cfg.desperation):
            keen = rng.random() < cfg.tie_break  # rather this execution than none
        return keen

    def vote_bar(self, s, others, nominee=None):
        """How suspicious a nominee must look to get a vote. Early in the day, clearly more than
        average (vote_patience). As nominations run out, people get desperate - on a day good
        needs an execution, the bar falls below average (desperation). Patience is waiting for
        someone worse, so it never asks more of a nominee than the worst suspect still to be
        nominated today: a nominee can't be nominated again, so holding back on your top
        suspect only spares them for the day."""
        mean = max(sum(s[x] for x in others) / len(others), 1e-9)
        cfg = self.cfg
        start = 1 + cfg.vote_patience
        end = start if self.day_off_is_free() else 1 - cfg.desperation
        left = getattr(self, "day_left", 0.0)
        bar = mean * (end + (start - end) * left)
        if nominee is not None:
            today = {t for day, _, t in self.state.get("nomination_log", ()) if day == self.day}
            rest = [s[x] for x in others if x != nominee and x not in today]
            bar = max(mean * end, min(bar, max(rest, default=mean * end)))
        return bar

    def day_off_is_free(self, view="public"):
        """Might skipping today's execution cost nothing - so only execute if it pays
        (execution_pays)? When an execution could let the Demon reach two alive tonight (a
        Shabaloth at 5, a charged Po at 6, anyone at 4) and no execution wouldn't. Otherwise, with
        one kill a night for sure, good gets a fixed number of shots before the final three, and an
        even number alive means one day off is due anyway: skipping now costs nothing (and later
        shots have fewer candidates). With a Demon that kills more or less, no day is free."""
        n = len(self.alive)
        after, skip = kill_odds(self, view, True), kill_odds(self, view, None)
        risk = sum(p for k, p in after.items() if n - 1 - k <= 2) - sum(p for k, p in skip.items() if n - k <= 2)
        if risk > 0.2:  # (rough)
            return True
        if set(after) != {1} or set(skip) != {1}:
            return False
        if self.protection_claimed():
            return False  # a Monk, Soldier or Mayor might stop a night death: no free days
        return self.cfg.parity_play and n > 3 and n % 2 == 0

    def spend_ghost_vote(self, v, nominee, needed):
        """The dead keep their one vote for the final three - unless the nominee is very likely
        the Demon, or it's good's last chance: they believe evil already outnumbers good among
        the living, so good can't carry an execution without the dead (e.g. 4 alive and 3 of
        them look evil)."""
        p_demon, p_evil = self.view(v).beliefs()
        if len(self.alive) <= 3:  # the final day: once the town has had time to settle, unless sure
            return self.day_left <= 0.5 or p_demon[nominee] >= self.cfg.ghost_confidence
        if p_demon[nominee] >= self.cfg.ghost_confidence:
            return True
        evil_alive = sum(p_evil[x] for x in self.alive)
        return evil_alive > len(self.alive) - evil_alive and p_evil[nominee] >= 0.5

    DISAGREEMENT = 1.2  # how far one voter's read of a nominee strays from the room's (units of average suspicion)

    def mood(self, nominee, appeal=None):
        """The town's kill sentiment on a nomination, as anyone can read it: the chance a typical
        good voter raises a hand, from the room's suspicion of the nominee - allowing for each
        voter's own read straying from the room's, their own noise, and (before the nomination
        is made, appeal None) not yet knowing how convincing it'll sound."""
        s = self.score(self.room.beliefs())
        others = [x for x in self.alive if x != nominee]
        mean = max(sum(s[x] for x in others) / len(others), 1e-9)
        noise = self.cfg.vote_noise
        spread = math.sqrt((noise / 2) ** 2 + self.DISAGREEMENT ** 2 + (noise ** 2 if appeal is None else 0.0))
        bar = self.vote_bar(s, others, nominee)
        block = getattr(self, "block_now", None)
        if block is not None and block != nominee:  # voters only replace the block with someone worse
            bar = max(bar, s[block])
        z = (s[nominee] + (appeal or 0.0) * mean - bar) / mean
        raw = 0.5 * (1 + math.erf(z / max(spread, 1e-6) / math.sqrt(2)))
        return min(raw * self.meta.mood_scale, 1.0)  # measured: how much of the raw mood turns into hands

    def forecast(self, v, nominee, tally, cast, team, appeal="now"):
        """Evil player v's guess at a nomination's final tally: the votes so far plus the mood
        times the voters still to come (teammates won't vote for a teammate; a ghost vote is
        spent less freely)."""
        m = self.mood(nominee, self.appeal if appeal == "now" else appeal)
        done = {c[0] for c in cast} | {v}
        rest = [x for x in self.voters() if x not in done and x != nominee and x not in team]
        return tally + sum(m if x in self.alive else m / 2 for x in rest)

    def worth_nominating(self, p, t, s):
        """Is now the time for p to nominate t? Strong enough a suspicion for today's bar (by
        p's own scores s) - and, unless it's the desperate end of the day, likely to pass: the
        nominator, any teammates who'll vote with them, and each other living voter's chance
        of agreeing (the town's mood) reach the votes needed."""
        others = [x for x in self.alive if x != p]
        if s[t] < self.vote_bar(s, others, t):
            return False
        if self.day_left == 0:
            return True
        team = self.teammates(p) if self.plays_evil(p) else {p}
        needed = max(math.ceil(len(self.alive) / 2), self.top_votes + 1)
        allies = sum(1 for x in team if x != p and x in self.alive and x != t)
        expected = 1 + allies + self.mood(t) * sum(1 for x in self.alive if x not in team and x != t)
        return expected >= needed - 0.5

    def voted(self, day):
        """Who raised a hand on that day, on any nomination."""
        return {v for v, _ in self.state.get("votes_for", {}).get(day, ())}

    def voters(self):
        return [x for x in range(self.n) if x in self.alive or x in self.ghost]

    def time_left(self):
        """How early in the game it is: 1 at the start, 0 at the final three."""
        return min(max((len(self.alive) - 3) / max(self.n - 3, 1), 0.0), 1.0)
