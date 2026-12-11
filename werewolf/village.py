"""How the good players play. Mixed into Game.

Decisions use only the player's own notebook (their beliefs, and the claims they
remember), their own role's private state, and what's happening in public right now.
With probability `logic` a player uses full deduction, otherwise their gut (cues, hard
facts and grudges only).
"""
from .roles import VILLAGER, SEER

KNOWS_WOLF = 0.9            # the seer counts as "knowing a wolf" above this belief
COORDINATION_WINDOW = 0.05  # suspects within this of the top one count as equally suspicious


class VillagePlay:
    def decide_beliefs(self, p):
        """Full deduction with probability `logic`, otherwise gut."""
        k = self.know(p)
        return k.beliefs() if self.rng.random() < self.players[p].logic else k.gut()

    def remembered_claims(self, p, role=None):
        """(claim, results as p remembers them) for every active claim p knows of."""
        return [(c, res) for c, res in self.know(p).claims.values()
                if c.active and (role is None or c.role == role)]

    # ------------------------------------------------------------------ votes
    def village_vote(self, v, tally, others):
        cfg, rng = self.cfg, self.rng
        if tally and rng.random() < cfg.herding:
            cands = [t for t in tally if t != v]
            return self._argmax(cands, lambda x: tally[x], resolution=1) if cands else rng.choice(others)
        b = self.decide_beliefs(v)
        top = max(b[x] for x in others)
        if rng.random() < cfg.coordination:
            # among suspects about as likely as the top one, pile onto the biggest wagon
            near = [x for x in others if b[x] >= top - COORDINATION_WINDOW]
            return self._argmax(near, lambda x: tally[x], resolution=1)
        return self._argmax(others, lambda x: b[x])

    def hunter_target(self, h, others):
        b = self.decide_beliefs(h)
        return self._argmax(others, lambda x: b[x])

    # ------------------------------------------------------------------ night
    def seer_check(self):
        s, style = self.seer, self.cfg.seer_check
        unchecked = [t for t in self.alive if t != s and t not in self.seer_checks]
        if not unchecked:
            return
        near = [t for t in self.neighbours(s) if t in unchecked]
        if style == "neighbour" and near:
            t = self.rng.choice(near)
        elif style == "random":
            t = self.rng.choice(unchecked)
        else:
            b = self.decide_beliefs(s)
            t = self._argmax(unchecked, lambda x: b[x])
        is_wolf = t in self.wolves
        self.seer_checks[t] = is_wolf
        self.know(s).add_fact(t, is_wolf)
        self.log(f"  Seer checks {self.name(t)}: {'WOLF' if is_wolf else 'good'}.")

    def doctor_choice(self):
        d, cfg, rng = self.doctor, self.cfg, self.rng
        options = [t for t in self.alive if not (cfg.doctor_no_repeat and t == self.last_protected)]
        if not options:
            return d
        if cfg.doctor_strategy == "self" and d in options:
            return d
        if cfg.doctor_strategy == "random" or rng.random() >= self.players[d].logic:
            return rng.choice(options)
        b = self.know(d).beliefs()
        # protect the seer claimant most believed to be real (including whispers to the doctor)
        seers = [c.claimant for c, _ in self.remembered_claims(d, SEER)
                 if c.claimant in options and b[c.claimant] < 0.5]
        if seers:
            return min(seers, key=lambda c: b[c])
        if self.record.claim_of(d) and d in options:
            return d  # an outed doctor is the next target
        return self._argmax(options, lambda t: -b[t])

    # ----------------------------------------------------------------- claims
    def seer_turn(self):
        """The seer publishes new results, claims, or whispers, depending on strategy."""
        cfg, rng, s = self.cfg, self.rng, self.seer
        mine = self.record.claim_of(s, SEER)
        if mine:
            unpublished = {t: r for t, r in self.seer_checks.items() if t not in mine.results}
            if unpublished and rng.random() < cfg.seer_share_rate:
                self.publish(s, unpublished)
        elif cfg.seer_strategy != "never" and self.seer_should_claim(s):
            self.publish(s, self.seer_checks)
        elif self.seer_checks and rng.random() < cfg.seer_whisper:
            self.seer_whisper(s)

    def seer_should_claim(self, s):
        b = self.know(s).beliefs()
        knows_wolf = any(b[t] > KNOWS_WOLF for t in self.alive if t != s)
        # someone else's seer claim accuses me or contradicts my checks, as far as I remember it
        contested = any(c.claimant != s and (res.get(s) or any(
            self.seer_checks.get(t, r) != r for t, r in res.items()))
            for c, res in self.remembered_claims(s, SEER))
        strat = self.cfg.seer_strategy
        return (strat == "day1" or contested
                or (strat == "on_wolf" and knows_wolf)
                or (strat in ("on_wolf", "threatened") and self.threatened(s)))

    def whisper_recipients(self, p, cleared, accused=()):
        """Who a private seer claim goes to, by the table's habit (seer_whisper_to): both
        neighbours, or one player the 'seer' cleared (else a neighbour). Never someone the
        'seer' has called a wolf."""
        near = [t for t in self.neighbours(p) if t not in accused]
        if self.cfg.seer_whisper_to == "neighbours":
            return near
        pool = [t for t in cleared if t in self.alive] or near
        return [self.rng.choice(pool)] if pool else []

    def seer_whisper(self, s):
        cleared = [t for t, r in self.seer_checks.items() if not r]
        accused = [t for t, r in self.seer_checks.items() if r]
        recipients = self.whisper_recipients(s, cleared, accused)
        for t in recipients:
            self.stats["seer_whispers"] += 1
            if t in self.wolves:
                self.wolves_know_seer = True
                self.stats["seer_outed_to_wolf"] = True
                self.log(f"  Seer whispers to {self.name(t)} - a wolf!")
                continue
            c = next((c for c in self.record.claims if c.active and c.claimant == s and c.audience == t), None)
            if c is None:
                c = self.new_claim(s, SEER, audience=t, results=self.seer_checks, circle=recipients)
            else:
                for x, r in self.seer_checks.items():
                    if x not in c.results:
                        self.add_result(c, x, r)
            self.log(f"  Seer whispers to {self.name(t)}: {c.results_str()}.")

    def bait_claim(self):
        """Day 1: a plain villager may claim seer to draw the night kill."""
        if self.day == 1 and not self.record.public_claims(SEER) and self.rng.random() < self.cfg.villager_bait_claim:
            plain = [p for p in self.alive if self.roles[p] == VILLAGER]
            if plain:
                self.bait = self.rng.choice(plain)
                self.new_claim(self.bait, SEER)
                self.stats["bait_claimed"] = True
                self.log(f"  {self.name(self.bait)} BAIT-claims seer.")

    def liar_claims(self):
        """Good non-seers fake-claiming seer: claim on day 1, then report a made-up result daily."""
        rng = self.rng
        if self.day == 1 and self.cfg.villager_fake_seer > 0:
            for p in sorted(self.alive_good()):
                if p != self.seer and p != self.bait and rng.random() < self.cfg.villager_fake_seer:
                    self.liars.append(p)
        for p in self.liars:
            if p not in self.alive:
                continue
            c = self.record.claim_of(p, SEER)
            options = [t for t in self.alive if t != p and (c is None or t not in c.results)]
            if not options:
                continue
            t = rng.choice(options)
            said = rng.random() < self.cfg.wolves / (self.n - 1)
            if c is None:
                self.new_claim(p, SEER, results={t: said})
                self.log(f"  {self.name(p)} fake-claims SEER: P{t + 1}={'WOLF' if said else 'good'}.")
            else:
                self.add_result(c, t, said)
                self.log(f"  Liar {self.name(p)} reports P{t + 1} is {'a WOLF' if said else 'good'}.")
