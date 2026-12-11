"""How the wolves play. Mixed into Game.

Wolves know who the wolves are (not other players' roles) and read the room through the
public observer (`Game.room`), so they never see a villager's private notebook. Their
strategic choices are all config variables:

  what to claim     villager (do nothing), seer, or doctor/hunter
  when              day 1 (preempt), in answer to a seer claim (counter), or on the block
  how               publicly or by whisper to a neighbour; one designated wolf or all of them
  what info         fake-seer results: name a partner (true), clear a villager (true),
                    accuse a villager or clear a partner (lies)
  other             invent "X privately claimed seer to me" stories; deny own whispers
                    when repeated; who to kill; how to vote (pack, blend, split, bus)

`wolf_logic` is the chance each kill/vote decision is the strategic one rather than random.
"""
import math

from .claims import fmt_results

DOOMED = 0.5  # mimicking wolves join a wagon on a partner only once the room is this sure
from .roles import SEER, DOCTOR, POWER_ROLES


class WolfPlay:
    # ------------------------------------------------------------------ night
    def wolf_kill_target(self):
        rng, mode = self.rng, self.cfg.wolf_kill
        good = self.alive_good()
        # protect our fake seer's story: don't kill anyone it called a wolf (a night kill proves
        # they were good), nor - if roles are revealed - the real seer (the reveal exposes the fake)
        story = (any(w in self.alive for w in self.fake_checks) and rng.random() < self.cfg.wolf_spare_seer)
        if story:
            accused = {t for checks in self.fake_checks.values() for t, r in checks.items() if r}
            good = [t for t in good if t not in accused] or good
        if mode == "random" or rng.random() >= self.cfg.wolf_logic:
            return rng.choice(good)
        room = self.room_suspicion()
        if mode == "trusted":
            return self._argmax(good, lambda t: 1 - room[t])
        if mode == "outed_roles":
            # killing the real seer while our fake seer is running would reveal them and expose the fake
            spare = story and self.cfg.reveal_roles
            if self.wolves_know_seer and self.seer in self.alive and not spare:
                return self.seer
            # wolves know the truth, so a good seer claimant whose results are all right is
            # probably the real one (bait and lying villagers soak this otherwise)
            seers = [] if spare else [c for c in self.record.public_claims(SEER) if c.claimant in good]
            if seers:
                def credible(c):
                    wrong = sum((t in self.wolves) != r for t, r in c.results.items())
                    return (-wrong, len(c.results), -room[c.claimant], rng.random())
                return max(seers, key=credible).claimant
            doctors = [c.claimant for c in self.record.public_claims(DOCTOR) if c.claimant in good]
            if doctors:
                return min(doctors, key=lambda c: room[c])
        live_wolves = self.alive & self.wolves

        # the most dangerous: trusted players who have been voting or reading wolves
        def danger(t):
            reads = self.last_reads.get(t, {})
            top2 = sorted(reads, key=lambda x: -reads[x][0])[:2]
            return self.wolf_votes[t] + sum(x in live_wolves for x in top2) + (1 - room[t])

        return self._argmax(good, danger)

    # ------------------------------------------------------------------ votes
    def wolf_vote_plan(self):
        """(pack target, alternative target for splitting, partner to bus or None)."""
        rng, rec = self.rng, self.record
        good = self.alive_good()
        if rng.random() >= self.cfg.wolf_logic:
            return rng.choice(good), rng.choice(good), None
        room = self.room_suspicion()
        # push the mislynch onto a real claimant while a wolf is contesting their role
        contested = [c.claimant for c in rec.public_claims() if c.claimant in good and any(
            o.claimant in self.wolves and o.claimant in self.alive for o in rec.public_claims(c.role))]
        ranked = sorted(good, key=lambda x: (-room[x], rng.random()))
        target = self._argmax(contested, lambda x: room[x]) if contested else ranked[0]
        alt = next((x for x in ranked if x != target), None)
        top = self._argmax(list(self.alive), lambda x: room[x])
        return target, alt, (top if top in self.wolves else None)

    def wolf_vote(self, v, tally, plan):
        cfg, rng = self.cfg, self.rng
        target, alt, bus = plan
        leader = self._argmax(list(tally), lambda x: tally[x], resolution=1) if tally else None
        accusers = [a for a in self.accusers(v) if a not in self.wolves]
        if accusers:
            return accusers[0]  # like anyone accused, vote for your accuser
        if cfg.wolf_vote_style == "mimic":
            return self.wolf_mimic_vote(v, tally)
        if bus not in (None, v) and rng.random() < cfg.bus_rate:
            return bus
        if leader is not None and leader not in self.wolves and rng.random() < cfg.wolf_blend:
            return leader  # ride the village's own wagon
        if alt is not None and rng.random() < cfg.wolf_vote_split:
            return alt
        return target

    def wolf_mimic_vote(self, v, tally):
        """Vote the way a villager reasoning from public information would - the room's beliefs,
        with the same herding and coordination habits - except back our own fake seer against
        its rival, as a villager who believed the fake would."""
        cfg, rng = self.cfg, self.rng
        others = [t for t in self.alive if t != v]
        rivals = [c.claimant for c in self.record.public_claims(SEER) if c.claimant in self.alive
                  and c.claimant not in self.wolves and any(
                      f.claimant in self.wolves and f.claimant in self.alive for f in self.record.public_claims(SEER))]
        if rivals:
            return rivals[0]
        b = self.room_suspicion()
        if tally and rng.random() < cfg.herding:
            cands = [t for t in tally if t != v and (t not in self.wolves or b[t] >= DOOMED)]
            if cands:
                return self._argmax(cands, lambda x: tally[x], resolution=1)
        # vote out a partner only once the room is convinced (they're doomed anyway)
        others = [x for x in others if x not in self.wolves or b[x] >= DOOMED] or others
        top = max(b[x] for x in others)
        near = [x for x in others if b[x] >= top - 0.05]
        return self._argmax(near, lambda x: tally[x], resolution=1)

    def wolf_push_target(self, among=None):
        """The villager the wolves want lynched: the one the room already suspects most. Never a
        new player if avoidable - they visibly look like villagers, so the accusation would backfire."""
        good = among or self.alive_good()
        good = [t for t in good if t not in self.record.new_players] or good
        if self.rng.random() < self.cfg.wolf_logic:
            room = self.room_suspicion()
            return self._argmax(good, lambda x: room[x])
        return self.rng.choice(good)

    # ------------------------------------------------------------- fake reads
    def wolf_fake_reads(self, w):
        """A wolf's made-up reads, shaped like real ones: the mislynch target reads like a
        typical wolf, everyone else (partners included) like a typical villager."""
        rng, m = self.rng, self.meta
        k = max(self.day, 1)
        sd_good = math.sqrt(m.dem_var + m.pop_obs_var / k)
        sd_wolf = math.sqrt(m.dem_var + m.tell_var + m.pop_obs_var / k)
        push = self.wolf_push_target()
        out = {}
        for t in self.alive:
            if t != w:
                mu0, mu1 = m.demeanor_means(t in self.record.new_players)
                out[t] = ((mu1 + abs(rng.gauss(0, sd_wolf))) if t == push else mu0 + rng.gauss(0, sd_good), k)
        return out

    # ----------------------------------------------------------- fake claims
    def wolf_role_to_claim(self):
        """A power role in the setup that the village can't already account for, or None."""
        options = [r for r in POWER_ROLES if self.meta.role_counts[r] and not (
            self.cfg.reveal_roles and all(p not in self.alive for p in range(self.n) if self.roles[p] == r))]
        return self.rng.choice(options) if options else None

    def wolf_claims(self, good_seer_claims_before):
        """Each day: fake seers report, then wolves may claim seer (day 1 or as a counter),
        claim doctor/hunter on day 1, or whisper claims to neighbours."""
        cfg, rng, rec = self.cfg, self.rng, self.record
        live_wolves = sorted(self.alive & self.wolves)
        if not live_wolves:
            return
        team = cfg.wolf_team_claim == "all"
        fakes = [c for c in rec.public_claims(SEER) if c.claimant in live_wolves]
        for c in fakes:
            self.wolf_fake_result(c)

        if self.day == 1:
            for w in live_wolves:
                if not rec.claim_of(w) and rng.random() < cfg.wolf_role_preempt:
                    role = self.wolf_role_to_claim()
                    if role:
                        self.new_claim(w, role)
                        self.log(f"  {self.name(w)} claims {role.upper()} on day 1.")
                        self.role_counterclaims(role)
        # no new seer stories once the real seer is revealed, or (for a lone fake) once it has died
        if rec.known_seer() is not None or (not team and self.fake_seer is not None
                                            and self.fake_seer not in self.alive):
            return
        self.wolf_fakes_go_public()
        fakes = [c for c in rec.public_claims(SEER) if c.claimant in live_wolves]
        if fakes and not team:
            return  # one wolf is already the fake seer; more seer stories would expose the team
        free = [w for w in live_wolves if not rec.claim_of(w)]

        def movers(p):
            if team:
                return [w for w in free if rng.random() < p]
            return [rng.choice(free)] if free and rng.random() < p else []

        if self.day == 1 and self.opening:
            pre = movers(cfg.wolf_preempt_claim)
            for w in pre:
                t = self.wolf_bus_target(w, {})
                t = self.wolf_push_target() if t is None else t
                self.fake_checks.setdefault(w, {})[t] = True
                self.fake_check_day[w] = self.day
                self.new_claim(w, SEER, results={t: True})
                self.log(f"  {self.name(w)} fake-claims SEER early: P{t + 1}=WOLF.")
            if pre and not team:
                return
            free = [w for w in free if w not in pre]
        new_good = [c for c in rec.public_claims(SEER) if c.claimant not in self.wolves
                    and c.claimant not in good_seer_claims_before]
        if new_good:
            counter = movers(cfg.wolf_fake_claim)
            for w in counter:
                # a lone counter-claimer is chosen by wolf_counterclaim (the outed wolf, say)
                self.wolf_counterclaim(new_good[0], live_wolves, w if team else None)
            if counter and not team:
                return
            free = [w for w in free if w not in counter]

        if team:
            for w in free:
                if rng.random() < cfg.wolf_private_claim:
                    self.wolf_whisper_round(w)
        elif rng.random() < cfg.wolf_private_claim:
            w = self.fake_seer if self.fake_seer in self.alive else rng.choice(live_wolves)
            if not rec.claim_of(w):
                self.wolf_whisper_round(w)

    def wolf_fakes_go_public(self):
        """A wolf who has been privately claiming seer goes public exactly when the real seer
        would (seer_strategy): on day 1, once it 'knows' a wolf, when about to be lynched, or
        when another seer claim accuses it or contradicts its results."""
        strat, rec = self.cfg.seer_strategy, self.record
        for w, checks in list(self.fake_checks.items()):
            if w not in self.alive or rec.claim_of(w, SEER) or strat == "never":
                continue
            contested = any(c.claimant != w and (c.results.get(w) or any(
                checks.get(t, r) != r for t, r in c.results.items())) for c in rec.public_claims(SEER))
            if (strat == "day1" or contested or (strat == "on_wolf" and any(checks.values()))
                    or (strat in ("on_wolf", "threatened") and self.threatened(w))):
                c = self.new_claim(w, SEER, results=checks)
                self.log(f"  {self.name(w)} claims SEER publicly: {c.results_str()}.")

    def wolf_whisper_round(self, w):
        """Privately claim `wolf_whisper_role`, the way a real seer at this table would: to both
        neighbours, or to someone the fake seer 'cleared'. Never to a partner."""
        role = self.cfg.wolf_whisper_role
        checks = self.wolf_fake_check(w) if role == SEER else {}
        cleared = [t for t, r in checks.items() if not r and t not in self.wolves]
        accused = [t for t, r in checks.items() if r]
        recipients = [q for q in self.whisper_recipients(w, cleared, accused) if q not in self.wolves]
        for q in recipients:
            c = next((c for c in self.record.claims if c.active and c.claimant == w and c.audience == q), None)
            if c is None:
                c = self.new_claim(w, role, audience=q, results=checks, circle=recipients)
            else:
                for t, r in checks.items():
                    if t not in c.results:
                        self.add_result(c, t, r)
            self.stats["wolf_whispers"] += 1
            self.log(f"  {self.name(w)} privately claims {role.upper()} to {self.name(q)}: {c.results_str()}.")

    def wolf_fake_relays(self):
        """A wolf says a villager privately claimed seer to them, accusing someone. The
        villager will deny it, so it's one wolf's word against one villager's."""
        if self.cfg.wolf_fake_relay <= 0 or self.rng.random() >= self.cfg.wolf_fake_relay:
            return
        relayers = [w for w in self.alive & self.wolves if not self.record.claim_of(w)]
        good = self.alive_good()
        if not relayers or len(good) < 2:
            return
        r = self.rng.choice(relayers)
        named = self.wolf_push_target()
        accused = self.wolf_push_target([g for g in good if g != named])
        self.relay(r, named, SEER, {accused: True})

    def wolf_counterclaim(self, target, live_wolves, w=None):
        accused = [t for t, r in target.results.items() if r and t in live_wolves]
        if w is None:
            if self.fake_seer in self.alive:
                w = self.fake_seer  # already committed to being the seer in whispers
            elif accused and self.rng.random() < self.cfg.wolf_logic:
                w = accused[0]  # the outed wolf has nothing to lose
            else:
                w = self.rng.choice(live_wolves)
        results = dict(self.fake_checks.get(w, {}))
        results[target.claimant] = True
        results.update({t: False for t in accused if t != w})
        self.fake_checks[w] = dict(results)
        self.fake_check_day[w] = self.day
        c = self.new_claim(w, SEER, results=results, kind="seer_counter")
        if target.claimant == self.seer:
            self.stats["counterclaimed"] = True
        self.log(f"  {self.name(w)} COUNTER-claims seer: {fmt_results(c.results)}.")

    def wolf_bus_target(self, claimant, results):
        """With chance wolf_seer_bus, the fake seer names a partner - the one the room already
        suspects most, since they're likely doomed anyway."""
        partners = [t for t in self.alive & self.wolves if t != claimant and t not in results]
        if partners and self.rng.random() < self.cfg.wolf_seer_bus:
            room = self.room_suspicion()
            return self._argmax(partners, lambda x: room[x])
        return None

    def wolf_fake_check(self, w):
        """Wolf w's invented seer results, adding today's (once a day). Copies the table's seer
        habit: with seer_check='neighbour' it 'checks' a neighbour and clears them. Otherwise it
        names a partner (wolf_seer_bus), lies (wolf_fake_lie: accuse a villager or clear a
        partner), or tells the truth (clears a villager)."""
        cfg, rng = self.cfg, self.rng
        checks = self.fake_checks.setdefault(w, {})
        if self.fake_check_day.get(w) == self.day:
            return checks
        self.fake_check_day[w] = self.day
        # a rival seer claimant (one I know of) is the obvious "wolf" to have found
        rivals = [c.claimant for c in self.record.claims if c.role == SEER and c.active
                  and c.claimant not in self.wolves and c.claimant in self.alive and c.claimant not in checks
                  and (c.audience is None or c.audience in self.wolves)]
        if rivals:
            checks[rivals[0]] = True
            return checks
        near = [t for t in self.neighbours(w) if t not in checks]
        if cfg.seer_check == "neighbour" and near:
            checks[rng.choice(near)] = False
            return checks
        good = [t for t in self.alive_good() if t not in checks]
        partners = [t for t in self.alive & self.wolves if t != w and t not in checks]
        if not good and not partners:
            return checks
        bus = self.wolf_bus_target(w, checks)
        if bus is not None:
            checks[bus] = True
        elif rng.random() < cfg.wolf_fake_lie:
            if good and (not partners or rng.random() < cfg.wolf_lie_accuse):
                checks[self.wolf_push_target(good)] = True
            else:
                checks[rng.choice(partners)] = False
        elif good:
            checks[rng.choice(good)] = False
        else:
            checks[rng.choice(partners)] = False
        return checks

    def wolf_fake_result(self, c):
        """A public fake seer reports whatever it has invented but not yet said publicly."""
        for t, r in self.wolf_fake_check(c.claimant).items():
            if t not in c.results:
                self.add_result(c, t, r)
                self.log(f"  Fake seer {self.name(c.claimant)} reports P{t + 1} is {'a WOLF' if r else 'good'}.")
