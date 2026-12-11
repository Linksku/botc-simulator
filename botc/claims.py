"""Claims: what each player says they are, and what that tells everyone.

  make_claims    day 1, round the circle: good players say what they believe they are - unless
                 hiding a valuable character, or baiting the Demon with one they aren't; evil
                 their bluff (or nothing yet)
  reveal_claims  hidden and baiting players come out: by 4 alive, once dead, once there's a
                 confirmed-good player to tell, or now and then
  update_claims  the evidence in the claims: duplicates, the Outsider count
and how players use claims: who's worth killing, who the town executes early, who's tested."""
import math

import numpy as np

from .characters import REGISTRY
from .config import SETUPS

TOLL_WEIGHT = 1.5  # how much each good life an execution would also cost (net of evil ones) puts the town off it


class Claims:
    def make_claims(self):
        """Day 1, round the circle: everyone says what they are - or doesn't yet. Evil players
        play their bluff exactly as a real one would (opening_claim), so a bluffed Ravenkeeper
        baits too. Hidden and baiting players come out later (reveal_claims)."""
        rec = self.record
        if not any(c.claimable for c in self.script):
            return
        start = self.rng.randrange(self.n)
        for p in [(start + i) % self.n for i in range(self.n)]:
            if self.plays_evil(p):
                self.counter_claim(p)
                self.refresh_bluff(p)
            me = self.presents_as(p)
            if me is None or not me.claimable:
                continue
            c = self.opening_claim(p, me)
            if c is None:
                self.hidden.add(p)
                if self.rng.random() < self.cfg.partial_claim and not (not self.plays_evil(p) and self.preyed_on(me)):
                    rec.kinds[p] = me.kind
                    if p in self.evil:
                        self.behaviour["evil_kind"][0] += me.kind == "T"
                        self.behaviour["evil_kind"][1] += 1
                continue
            rec.claims[p] = c
            if c != me.name:
                self.bait[p] = c
                if self.know(p) is not None:
                    self.know(p).bluffing = True
        self.swap_claims()
        self.log("  Claims: " + ", ".join(f"P{p + 1}={c}" for p, c in sorted(rec.claims.items()))
                 + (f"; not saying: {', '.join(f'P{p + 1}' + (f' ({rec.kinds[p]})' if p in rec.kinds else '') for p in sorted(self.hidden))}"
                    if self.hidden else ""))
        self.back_down()

    def swap_claims(self):
        """Day 1: good pairs who know each other's characters (Character.swap_partner) now and then
        claim each other's - the Demon goes for the wrong one; they own up later (reveal_claims)."""
        rec, done = self.record, set()
        for p in range(self.n):
            if p in done or p not in self.alive or self.plays_evil(p):
                continue
            q = self.acts_as(p).swap_partner(self, p)
            if q is None or q in done or q not in self.alive or self.plays_evil(q) \
                    or self.rng.random() >= self.cfg.role_swap:
                continue
            for a, b in ((p, q), (q, p)):
                rec.claims[a] = self.thinks[b]
                self.hidden.discard(a)
                self.bait[a] = self.thinks[b]
                if self.know(a) is not None:
                    self.know(a).bluffing = True
            done |= {p, q}
            self.state.setdefault("swapped", {}).update({p: q, q: p})
            self.log(f"  ({self.name(p)} and {self.name(q)} swap claims)")

    def back_down(self):
        """A good player bluffing a character (a shield, a lure) that someone else claims too owns
        up at once - its lie would only get a good player executed. Not a misclaimer that must keep
        its cover (a Goon, a Lunatic); evil keeps its bluff."""
        claimed = self.record.claims
        for p, c in sorted(self.bait.items()):
            if self.plays_evil(p) or self.acts_as(p).misclaims:
                continue
            if any(x != p and cc == c for x, cc in claimed.items()):
                if self.acts_as(p).wants_night_death and p in self.alive:
                    # a lure (a Ravenkeeper) says it was bluffing and goes quiet: owning up
                    # to what it is would only tell the Demon to leave it be
                    del claimed[p]
                    self.bait.pop(p, None)
                    self.hidden.add(p)
                    self.log(f"  {self.name(p)} withdraws their {c} claim: they were bluffing.")
                else:
                    self.reveal(p, "backing down: someone else claims it")
        self.update_claims()

    def counter_claim(self, p):
        """Now and then (minion_random_claim) a Minion about to claim counter-claims, on purpose,
        a valuable character someone outside its team has just claimed - one word against
        another, to get them executed (or killed: the Demon knows which is real). Not the
        Demon: a clash puts its claimant on the block."""
        if p == self.demon_of(p) or p in self.deluded or p in self.state.setdefault("countering", set()) \
                or self.rng.random() >= self.cfg.minion_random_claim:
            return
        team = self.teammates(p)
        _, p_evil = self.room.beliefs()
        targets = [(x, c) for x, c in self.record.claims.items() if x not in team and x in self.alive
                   and REGISTRY[c].kind == "T" and REGISTRY[c].bluffable and REGISTRY[c].kill_value(self) >= 2
                   and not self.facts_confirm(x)]
        if targets:
            x, c = max(targets, key=lambda xc: (REGISTRY[xc[1]].kill_value(self) * (1 - p_evil[xc[0]]), self.rng.random()))
            self.bluff_of[p] = c
            self.state["countering"].add(p)
            self.log(f"  {self.name(p)} (evil) counter-claims {c}, against {self.name(x)}.")

    def refresh_bluff(self, p):
        """An evil player whose bluff someone outside its team already claims picks another one
        they know is safe (or one nobody has claimed yet) - a clash it didn't choose only puts
        it on the block. Unless it's countering that claim on purpose (counter_claim)."""
        bluff = self.bluff_of.get(p)
        claimed = set(self.record.claims.values())
        holders = [x for x, c in self.record.claims.items() if c == bluff and x != p and x not in self.teammates(p)]
        if bluff is None or not holders or p in self.state.get("countering", ()):
            return
        team = {self.bluff_of.get(x) for x in self.evil if x != p}
        free = [c for c in self.known_safe_claims(p) if c not in claimed and c not in team]
        free = free or [c for c in self.good_chars(bluffable=True)
                        if c not in claimed and c not in team and REGISTRY[c].kind == "T"]
        if free:
            self.bluff_of[p] = self.rng.choice(free)

    def presents_as(self, p):
        """The character p plays: what they believe they are, or (evil) their bluff - or, mad
        about being something (a Cerenovus's, a Mutant), that."""
        mad = self.state.get("mad", {}).get(p)
        if mad is not None and mad[1] == self.day:
            return REGISTRY[mad[0]]
        name = self.bluff_of.get(p) if self.plays_evil(p) else (self.char[p] if p in self.gained else self.thinks[p])
        if not self.plays_evil(p) and p in self.state.get("mutant_claim", {}):
            name = self.state["mutant_claim"][p]
        return REGISTRY[name] if name else None

    def go_mad(self):
        """Players mad about being a character today (a Cerenovus's) say so: if they hadn't
        claimed yet, it's just their claim (nobody can tell); if they had - a trusted claim
        suddenly changed - everyone hears it, but it reads as madness: the claim the town reasons
        with stays. The day after, a player whose mad claim stuck says what they really are."""
        for p, (char, day, by) in sorted(self.state.get("mad", {}).items()):
            if p not in self.alive or self.plays_evil(p):
                continue
            if day == self.day:
                if p in self.record.claims and self.record.claims[p] != char:
                    self.log(f"  {self.name(p)} now says they're the {char} - mad, the town reckons.")
                elif p not in self.record.claims:
                    self.hidden.discard(p)
                    self.record.claims[p] = char
                    self.record.kinds.pop(p, None)
                    self.state.setdefault("mad_claimed", set()).add(p)
                    self.log(f"  {self.name(p)} claims the {char} (mad).")
            elif day == self.day - 1:  # mad yesterday, not today: they out the Cerenovus
                if p in self.state.get("mad_claimed", set()):
                    self.state["mad_claimed"].discard(p)
                    real = self.presents_as(p)
                    if real is not None and real.claimable:
                        self.record.claims[p] = real.name
                        self.log(f"  {self.name(p)} says they were mad yesterday: they're the {real.name}.")
                self.announce(self.statement("Mad", p, (by,), True))

    def opening_claim(self, p, me):
        """What p says on day 1, playing character `me` (None: nothing yet):
          decoy  one with little to lose may claim what evil hunts, to waste its shot (a Damsel)
          bait  one that gains from the Demon's attack may claim the most valuable character
                nobody has claimed yet, to draw the Demon (good_bait)
          shield  a valuable one the Demon would want dead may claim a protective character nobody
                has claimed (one hard to kill, or one keeping others alive), so the kills go
                elsewhere (good_shield_bluff)
          ping  a good player whose own information found evil says so at once - the point
                of the information
          hide  most characters keep quiet - there's no need to share them (good_hide, less by
                share_need), and less on a script where someone sees the Grimoire (hiding does
                little against a Spy)"""
        rng, cfg = self.rng, self.cfg
        if me.misclaims and not me.deluded_as and not self.plays_evil(p) and p not in self.state.get("mutant_claim", {}):
            if rng.random() >= me.misclaims:
                return me.name  # (now and then it says so - a Damsel among the decoys)
            cover = me.cover_claim(self, p)
            if cover is not None:
                return cover
            # a good Snake Charmer or Goon hides behind another good role, like a Minion would
            taken = set(self.record.claims.values())
            quiet = [c for c in self.good_chars(bluffable=True) if c not in taken and c != me.name
                     and REGISTRY[c].kind == "T" and REGISTRY[c].kill_value(self) < 2]
            if quiet:
                return rng.choice(quiet)
        if not self.plays_evil(p) and me.kill_value(self) < 2.6:  # little to lose: a decoy (a "Damsel")
            taken = set(self.record.claims.values())
            for c in self.script:
                if c.decoy_claim and c.name not in taken and c.name != me.name and rng.random() < c.decoy_claim:
                    return c.name
        if me.wants_night_death and rng.random() < cfg.good_bait:
            taken = set(self.record.claims.values())
            lures = [c for c in self.good_chars(bluffable=True) if c not in taken and c != me.name]
            if lures:
                return max(lures, key=lambda c: (REGISTRY[c].kill_value(self), rng.random()))
        if not self.plays_evil(p) and self.found_evil(p):
            return me.name
        # (on day 1 most good players say nothing public yet - even information characters mostly wait:
        # their need to share only halves the reticence)
        hide = cfg.good_hide * (1 - 0.5 * me.share_need()) * (0.85 if self.grimoire_on_script() else 1.0)
        if self.preyed_on(me):
            hide = max(hide, 0.9)  # a Demon on the script hunts their type: keep it quiet
        if rng.random() < hide:
            return None
        if not self.plays_evil(p) and not me.wants_night_death and me.kill_value(self) >= 2 \
                and rng.random() < cfg.good_shield_bluff:
            # one who'd say something may say a character the Demon avoids killing instead - a
            # Ravenkeeper's information on dying, a Soldier it can't kill - so the kills go elsewhere
            # (a Fortune Teller claiming Ravenkeeper)
            taken = set(self.record.claims.values())
            shields = [c for c in self.good_chars(bluffable=True) if c not in taken and c != me.name
                       and REGISTRY[c].kind == "T" and REGISTRY[c].kill_value(self) < 1.0]
            if shields:
                return rng.choice(shields)
        return me.name

    def preyed_on(self, me):
        """Is a good player of this character in danger by saying so - a Demon on the script that
        gains from killing their type (a Fang Gu and Outsiders), so the town executes them?"""
        return me.kind in {c.preys_on for c in self.script if c.kind == "D"}

    def found_evil(self, p):
        """Has p's own information pointed at evil (someone they now think likely evil)?"""
        p_evil = self.know(p).beliefs()[1]
        prior = (self.cfg.minions + 1) / self.n
        return max(v for x, v in enumerate(p_evil) if x != p) >= 2 * prior

    def grimoire_on_script(self):
        return any(c.sees_grimoire for c in self.script)

    def announce_changes(self):
        """Players whose character changed overnight (a Pit-Hag, a Barber, a Snake Charmer) and
        play for good say so at once: what they are now - unless it's better kept quiet (a Snake
        Charmer, a Philosopher, an Outsider), and naming whatever changed them. Evil keeps its story."""
        changed = self.state.pop("changed", {})
        for p, (was, now, by) in sorted(changed.items()):
            if self.plays_evil(p) or was == now or not self.registry[now].claimable:
                continue
            new = self.registry[now]
            if by and (new.kind == "O" or new.secret):
                continue  # made something better kept quiet (a Snake Charmer, a Philosopher, an Outsider)
            if by:  # "there's a Pit-Hag": a fact about the setup, as good as their word
                self.announce(self.statement("Changed", p, (by,), True))
            if self.registry[now].kind in "MD":  # made an evil character but still good: says so - and claims it
                self.announce(self.statement("Made a Demon", p, (now,), True))
                self.log(f"  {self.name(p)} says they're good, but now the {now}.")
                self.hidden.discard(p)
                self.bait.pop(p, None)
                self.record.changes.append((self.night_no, p, was, now))
                self.record.claims[p] = now
                self.record.kinds.pop(p, None)
                self.update_claims()
                continue
            self.hidden.discard(p)
            self.bait.pop(p, None)
            if p in self.record.claims and self.record.claims[p] == was:  # (the timeline of who was what)
                self.record.changes.append((self.night_no, p, was, now))
            self.record.claims[p] = now
            self.record.kinds.pop(p, None)
            if self.know(p) is not None:
                self.know(p).bluffing = False
            self.log(f"  {self.name(p)} says they were the {was} and are now the {now}.")
        if changed:
            self.update_claims()

    def reveal_claims(self):
        """Hidden and baiting players say what they really are, with what they've learned:
          - everyone by the time 4 are alive, and anyone once dead (a baiting Ravenkeeper
            with their result);
          - a hidden player whose character someone else has claimed (to counter it);
          - otherwise now and then (reveal_rate) - more often once the town fears a Spy (a
            hidden, valuable player was killed at night: the Demon seemed to know).
        (A confirmed-good player hears from everyone privately: whispers.py.)"""
        rng = self.rng
        claimed = self.record.claims
        for p in sorted(self.hidden | set(self.bait)):
            me = self.presents_as(p)
            countered = p in self.hidden and me is not None and any(
                c == me.name for x, c in claimed.items() if x != p)
            pinged = not self.plays_evil(p) and self.found_evil(p)  # their information points at someone
            preyed = me is not None and not self.plays_evil(p) and self.preyed_on(me)
            if preyed:  # only under pressure (nominated: reveal()), or at the final three
                if len(self.alive) <= 3 or countered:
                    self.reveal(p, "the final three" if len(self.alive) <= 3 else "countering a claim")
                continue
            if me is not None and me.wants_night_death and not self.plays_evil(p) and p in self.alive:
                # gains from the Demon's attack (a Ravenkeeper): known, the Demon leaves it be -
                # only under pressure (nominated: reveal()), or at the final three
                if len(self.alive) <= 3:
                    self.reveal(p, "the final three")
                continue
            if me is not None and me.reveals_late:  # (a Goon: only near the end, or dead - and only while good)
                if not self.plays_evil(p) and (len(self.alive) <= 5 or p not in self.alive):
                    self.reveal(p, "near the end" if p in self.alive else None)
                continue
            if (len(self.alive) <= 4 or p not in self.alive or countered or pinged
                    or rng.random() < self.cfg.reveal_rate + self.state.get("spy_fear", 0.0)):
                self.reveal(p, "countering a claim" if countered else None)
        self.back_down()

    def reveal(self, p, why=None):
        """p publicly says what they are (their bluff, if evil)."""
        if self.plays_evil(p):
            self.refresh_bluff(p)
        me = self.presents_as(p)
        if me is not None and me.kind in "MD" and not self.plays_evil(p) and self.record.claims.get(p) == me.name:
            return  # (a good player made an evil character has said so already - its claim is that character)
        self.hidden.discard(p)
        was = self.bait.pop(p, None)
        if self.know(p) is not None:
            self.know(p).bluffing = False
        if me is None:
            return
        if p not in self.alive and p in self.record.night_killed and was is None and me.kill_value(self) >= 2:
            self.state["spy_fear"] = min(self.state.get("spy_fear", 0.0) + 0.3, 1.0)  # how did the Demon know?
        self.record.claims[p] = me.name
        self.record.kinds.pop(p, None)
        self.log(f"  {self.name(p)} reveals: {me.name}" + (f" (not the {was})" if was else "")
                 + (f" - {why}" if why else ""))
        self.update_claims()
        for st in self.pending[p]:  # and what they've learned, with it
            self.announce(st)
        self.pending[p] = []
        partner = self.state.get("swapped", {}).pop(p, None)  # (a swap: the other owns up too)
        if partner is not None:
            self.state["swapped"].pop(partner, None)
            if partner in self.bait:
                self.reveal(partner, "the swap")

    def facts_confirm(self, x):
        """Do the hard public facts alone all but prove x good?"""
        rec = self.record
        if not rec.facts_ll.any():
            return False
        return self.ws.marginals(rec.facts_ll + rec.claims_ll + (0 if self.ws.flat else self.ws.log_prior))[1][x] < self.cfg.hub_trust

    def confirmed_good(self):
        """A living player the hard public facts alone (a Virgin's execution, a Slayer's shot -
        not reads or votes) all but prove good: everyone tells them everything."""
        rec = self.record
        if not rec.facts_ll.any():
            return None
        p_evil = self.ws.marginals(rec.facts_ll + rec.claims_ll + (0 if self.ws.flat else self.ws.log_prior))[1]
        best = min(self.alive, key=lambda x: p_evil[x])
        return best if p_evil[best] < self.cfg.hub_trust and best in rec.claims else None

    def update_claims(self):
        """The public evidence in the claims as they stand, by the setup's own counting
        (PublicRecord.claims_fit): two players claiming one character means one lies or is the
        Drunk; more Outsider claims than Outsiders means a Baron-like Minion or a liar..."""
        rec = self.record
        rec.set_claims_ll(rec.claims_fit(rec.dealt_claims(), rec.kinds))

    def outsider_bluff_odds(self):
        """How believable one more Outsider claim is to the town (the Outsider count), as evil
        judges it: evil knows how many Outsiders are really in play (its setup: a Baron, a
        Godfather, a Fang Gu), so how many real ones will be claiming."""
        base = SETUPS[self.n][1]
        extra, p_extra = self.outsider_extra()
        real = self.outsiders_expected()
        claims = real + 1  # the real Outsiders, and this bluff
        if claims <= base:
            return 1.0
        if claims <= base + extra and real <= base:
            return max(p_extra, 0.02)  # needs the town to believe in an Outsider-adder that isn't there
        return 0.02

    def outsiders_expected(self):
        """How many Outsiders evil expects to be claiming: the setup's, plus its own team's changes
        (a Baron's two) - less the chance one is the Drunk, who claims a Townsfolk (evil doesn't
        know who's what)."""
        base = SETUPS[self.n][1]
        start = {"T": 9, "O": base, "M": 0, "D": 0}
        real = base
        for x in (self.evil if self.knows_team else ()):
            shifts = {o["O"] - base for o in self.registry[self.setup_char[x]].count_options(start)}
            if len(shifts) == 1:
                real += shifts.pop()
        outsiders = [c for c in self.script if c.kind == "O"]
        return real - real * sum(c.disguised for c in outsiders) / max(len(outsiders), 1)

    def outsider_extra(self):
        """How many more Outsiders the script's evil characters can add (a Baron, a Godfather, a
        Fang Gu), and how likely the town thinks one is in play: its share of the room's
        Grimoires (so a Minion already named in a result, or the claims, tell); before any, the
        chance a random set of evil characters has one."""
        from .grimoire import share
        empty = {"T": 9, "O": 0, "M": 0, "D": 0}
        gain = {c.name: max(o["O"] for o in c.count_options(empty)) for c in self.script if c.kind in "MD"}
        adders = [c for c, k in gain.items() if k > 0]
        if not adders:
            return 0, 0.0
        extra = max(gain[c] for c in adders)
        p = share(self.room, lambda G: np.isin(G.char, [G.code[c] for c in adders if c in G.code]).any(axis=1))
        if p is None:
            minions = [c for c in self.script if c.kind == "M"]
            m_adders = [c for c in minions if c.name in adders]
            slots, pool = self.cfg.minions, len(minions)
            p = 1 - math.comb(pool - len(m_adders), slots) / math.comb(pool, slots) if pool >= slots else 1.0
            demons = [c for c in self.script if c.kind == "D"]
            p = 1 - (1 - p) * (1 - sum(c.name in adders for c in demons) / max(len(demons), 1))
        return extra, p

    def claimed(self, x):
        c = self.record.claims.get(x)
        return REGISTRY[c] if c else None

    def claim_kill_value(self, x):
        """kill_value of what x claims (a player who hasn't said: the average good character)."""
        c = self.claimed(x)
        if c is not None:
            return c.kill_value(self, x)
        vals = [REGISTRY[c].kill_value(self) for c in self.good_chars()]
        return sum(vals) / len(vals) if vals else 1.0

    def claim_adjust(self, s, p_evil):
        """A good player's wish to execute each claimant, by what they claim: early on the town
        executes characters worth little alive (or that corrupt information, like a Recluse)
        before ones worth a lot; and nobody executes a believed Saint while executing is
        optional - only at the final three."""
        k = self.cfg.claim_weight * self.time_left()
        for x, name in self.record.claims.items():
            c = REGISTRY[name]
            if k:
                s[x] *= math.exp(k * c.execution_priority(self))
            if c.execution_cost and len(self.alive) > 4:  # executing a true one loses the game (until the final 3/4)
                s[x] *= max(0.0, 1 - c.execution_cost * self.cfg.execution_caution * (1 - p_evil[x]))
        p_demon = self.room.beliefs()[0]
        for c in self.script:  # an execution that kills others too: by the good lives it costs
            for x in range(self.n):
                toll = c.execution_toll(self, x) if s[x] else []
                if toll:
                    if c.toll_one:  # (one of them dies - the good one the Storyteller picks)
                        lost = max(1 - p_evil[y] for y in toll)
                    else:
                        lost = sum(1 - p_evil[y] for y in toll) - (0.0 if c.toll_good_only else sum(p_evil[y] for y in toll))
                    s[x] *= math.exp(-TOLL_WEIGHT * max(lost, 0.0) * (1 - p_demon[x]))  # (the Demon's: the game ends)
        prey = {c.preys_on: c.name for c in self.script if c.kind == "D" and c.preys_on}
        if prey:  # the likelier that Demon, the keener to execute claimants of its prey (before it jumps)
            from .grimoire import share
            for kind, name in prey.items():
                p_in = share(self.room, lambda G, name=name: G.has(name))
                for x, c in self.record.claims.items():
                    if REGISTRY[c].kind == kind and p_in:
                        s[x] *= 1 + 2 * p_in
        twins = self.state.get("twins_public")
        if twins and all(x in self.alive for x in twins):  # executing the good twin loses: only the sure one
            for x in twins:
                s[x] *= max(0.0, 1 - self.cfg.execution_caution * (1 - p_evil[x]))
        return s

    def execution_blocked(self, p_evil):
        """At the final three, a trusted claim says not to execute (a Mayor)."""
        return len(self.alive) == 3 and any(self.claimed(x).blocks_execution(self, x, p_evil)
                                            for x in self.record.claims)

    def avoid_nominating(self, p, x, p_evil):
        c = self.claimed(x)
        return c is not None and c.avoid_nominating(self, p, x, p_evil)

    def protection_claimed(self):
        return any(self.claimed(x) and self.claimed(x).stops_night_death for x in self.alive)

    def execution_test(self):
        """A claim the town would test by executing a willing player, early on (days 1-2) with no
        strong suspect yet (execution_test): a Fool's or a Sailor's, by executing them; a Tea Lady's,
        by executing a neighbour (Character.test_volunteers). Surviving, they're trusted
        (SurvivedExecution's reading); dying, the claim was false. (volunteer, volunteer) or None."""
        if self.day > 2 or self.rng.random() >= self.cfg.execution_test or self.demon_day_risk() >= 0.05:
            return None  # (not on a day an execution might lose it: a Mastermind's)
        p_demon, p_evil = self.room.beliefs()
        if max(p_demon[x] for x in self.alive) >= 0.35:
            return None
        vols = sorted({v for x, name in self.record.claims.items() if x in self.alive and p_evil[x] < 0.5
                       for v in REGISTRY[name].test_volunteers(self, x) if v in self.alive})
        if not vols:
            return None
        v = self.rng.choice(vols)
        self.state["exec_test"] = (self.day, v, self.record.claims.get(v))
        return v, v

    def ability_test(self):
        """A test of a claimed ability the town would sooner run than not: e.g. the Virgin - a
        Townsfolk worth little alive (their information already given) nominates them first
        thing, dying to confirm both (virgin_test). (tester, claimant) or None."""
        if self.rng.random() >= self.cfg.virgin_test:
            return None
        p_evil = self.room.beliefs()[1]
        for x, name in self.record.claims.items():
            if x in self.alive and REGISTRY[name].invites_test(self, x) and p_evil[x] < 0.5:
                # a Townsfolk whose ability is already spent (night-1 information) loses nothing - as
                # the town knows them: by their claim (an evil one goes along, and nothing happens)
                cands = [p for p in self.alive if p != x and p_evil[p] < 0.5 and p in self.record.claims
                         and REGISTRY[self.record.claims[p]].kind == "T"
                         and REGISTRY[self.record.claims[p]].timing == "first_night"]
                if cands:
                    return min(cands, key=lambda p: (self.claim_kill_value(p), self.rng.random())), x
        return None
