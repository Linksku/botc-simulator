"""A single game of werewolf: setup, the night/day loop, and who hears what.

The engine is the only code that sees the truth. Players' decisions (village.py,
wolves.py) read their own Notebook plus public state, and everything they say goes
through the engine, which publishes it: public statements to every listener's notebook
(each listener may forget details), private ones to one notebook.

  night:  seer checks -> doctor protects -> wolves kill
  day:    observe demeanor -> share reads -> claims (seer, bait, liars, wolves) ->
          repeated whispers (confirmed or denied) -> role claims from whoever is on the
          block -> vote -> lynch

The engine also counts how each type of player actually behaved (`self.behaviour`),
which calibrate.py turns into the village's beliefs about the meta.
"""
import math
from collections import Counter

from .claims import Claim, Relay, fmt_results
from .knowledge import Notebook, PublicRecord
from .meta import MAX_DAYS, Meta, obs_var
from .roles import VILLAGER, WEREWOLF, SEER, DOCTOR, HUNTER, POWER_ROLES
from .village import VillagePlay
from .wolves import WolfPlay
from .worlds import WorldSpace



def _clip(x):
    return min(max(x, 0.0), 1.0)


class Player:
    __slots__ = ("role", "wolf", "new", "demeanor", "logic", "read_skill", "know")

    def __init__(self, role):
        self.role, self.wolf = role, role == WEREWOLF


def new_stats():
    return {
        "lynches": [],             # True if the lynched player was a wolf
        "doctor_saves": 0,
        "seer_claim_day": None,
        "counterclaimed": False,   # a wolf counter-claimed the real seer
        "seer_night_killed": False,
        "seer_lynched": False,
        "seer_doubt": [],          # room's P(real seer is a wolf), each day a fake contests them
        "seer_claimants": 0,       # most simultaneous public seer claimants
        "fake_seer_existed": False,
        "fake_seer_lynched": False,
        "hunter_shots": [],        # True if the hunter shot a wolf
        "no_lynch_days": 0,
        "bait_claimed": False,
        "bait_night_killed": False,
        "wolf_role_claims": 0,
        "wolf_role_escapes": 0,    # wolf claimed a power role and survived that day's vote
        "wolf_whispers": 0,
        "seer_whispers": 0,
        "seer_outed_to_wolf": False,
        "relays": 0,
        "fake_relays": 0,
        "both_seers_public_day": None,  # first day the real seer and a wolf both have public seer claims
        "first_out": None,              # who of (real seer, fake seer) died first, and how
        "fake_told_seer": False,        # the fake seer whispered to the real seer
    }


def new_behaviour():
    """Raw counts of what each type of player did, for calibration (see calibrate.py)."""
    return {
        "players": Counter(),                                   # type -> players
        "seer_claim": {t: Counter() for t in "WSL"},            # type -> kind -> players who made one
        "unclaimed": {t: [[0, 0] for _ in range(MAX_DAYS)] for t in "WSL"},  # [alive, not yet claimed]
        "said_wolf": {t: {c: [0, 0] for c in ("wolf", "good")} for t in "WSL"},  # [said WOLF, results]
        "vote": {t: {c: {x: [0, 0] for x in ("accuser", "wagon", "other")} for c in ("wolf", "good")}
                 for t in "WG"},                                            # [votes on, eligible targets]
        "wolves_same": [0, 0],
        "role_claim": {t: Counter() for t in "WG"},
        "relay": Counter(),
        # someone who privately claimed seer: [died that night, nights], by whether a wolf had heard them
        "whisper_kill": {"known": [0, 0], "unknown": [0, 0]},
    }


class Game(VillagePlay, WolfPlay):
    def __init__(self, cfg, rng, log=False, rates=None):
        self.cfg, self.rng = cfg, rng
        n = self.n = cfg.players
        roles = ([WEREWOLF] * cfg.wolves + [SEER] * cfg.seer + [DOCTOR] * cfg.doctor
                 + [HUNTER] * cfg.hunter)
        roles += [VILLAGER] * (n - len(roles))
        rng.shuffle(roles)  # seating order = index order
        self.roles = roles
        self.wolves = frozenset(i for i, r in enumerate(roles) if r == WEREWOLF)
        self.seer = roles.index(SEER) if SEER in roles else None
        self.doctor = roles.index(DOCTOR) if DOCTOR in roles else None
        self.alive = set(range(n))

        self.ws = WorldSpace.get(n, cfg.wolves)
        self.meta = Meta(cfg.assumed(), Counter(roles), rates)
        self.record = PublicRecord(self.ws, self.meta)
        # the public observer: what a villager with no private info would make of public talk
        self.room = Notebook(self.record, None, None, rng, cfg.trust, 0, cfg.vote_reading, cfg.forget, 0)

        s = cfg.skill_spread
        self.players = []
        for i, role in enumerate(roles):
            p = Player(role)
            p.new = rng.random() < cfg.new_players
            tell = rng.gauss(cfg.wolf_tell, cfg.wolf_tell_spread) if p.wolf else 0.0
            if p.new:  # new players can't hide what they are
                tell += cfg.new_tell if p.wolf else -cfg.new_tell
            p.demeanor = tell + rng.gauss(0, cfg.demeanor_noise)
            logic = cfg.new_logic if p.new else cfg.logic
            p.logic = _clip(rng.gauss(logic, s)) if s else logic
            if p.new:
                self.record.new_players.add(i)
            p.read_skill = _clip(rng.gauss(cfg.read_skill, s)) if s else cfg.read_skill
            trust = _clip(rng.gauss(cfg.trust, s)) if s else cfg.trust
            p.know = None if p.wolf else Notebook(self.record, i, role, rng, trust, p.read_skill,
                                                  cfg.vote_reading, cfg.forget, cfg.grudge)
            self.players.append(p)

        self.seer_checks = {}       # target -> is_wolf (the seer's private results)
        self.wolves_know_seer = False
        self.bait = None
        self.fake_seer = None       # the wolf playing seer (publicly or by whisper)
        self.fake_checks = {}       # wolf -> the fake seer results it has invented so far
        self.fake_check_day = {}    # wolf -> last day it invented one
        self.liars = []             # good players fake-claiming seer
        self.opening = False        # no public seer claim existed when today's claims began
        self.last_protected = None
        self.wolf_votes = [0] * n   # times each player has voted for a wolf (public)
        self.last_reads = {}        # sharer -> reads they last shared (public)
        self.claimed_seer = set()   # players who have ever publicly claimed seer
        self.day = 0
        self.night_no = 0
        self.logs = [] if log else None
        self.stats = new_stats()
        self.behaviour = new_behaviour()

    # ------------------------------------------------------------------ utils
    def name(self, p):
        return f"P{p + 1}({self.roles[p]})"

    def log(self, msg):
        if self.logs is not None:
            self.logs.append(msg)

    def know(self, p):
        return self.players[p].know

    def ptype(self, p):
        return "W" if p in self.wolves else "S" if p == self.seer else "L"

    def _argmax(self, items, key, resolution=None):
        """The best item by `key`, where differences smaller than what a person would notice
        (cfg.resolution) don't count: near-ties break at random. Otherwise imperceptible
        evidence, acted on identically by every player, would decide votes."""
        res = self.cfg.resolution if resolution is None else resolution
        return max(items, key=lambda x: (round(key(x) / res) if res > 0 else key(x), self.rng.random()))

    def alive_good(self):
        return [p for p in self.alive if p not in self.wolves]

    def listeners(self):
        """Notebooks that take in public talk: living good players + the public observer."""
        return [self.know(p) for p in self.alive_good()] + [self.room]

    def neighbours(self, p):
        out = []
        for step in (-1, 1):
            q = (p + step) % self.n
            while q not in self.alive and q != p:
                q = (q + step) % self.n
            if q != p and q not in out:
                out.append(q)
        return out

    def room_suspicion(self):
        return self.room.beliefs()

    def threatened(self, p):
        room = self.room_suspicion()
        return max(self.alive, key=lambda t: room[t]) == p

    def winner(self):
        w = len(self.alive & self.wolves)
        if w == 0:
            return "village"
        if w >= len(self.alive) - w:
            return "wolves"
        return None

    # ------------------------------------------------------- publishing claims
    def new_claim(self, p, role, audience=None, results=None, kind=None, circle=()):
        rec = self.record
        if kind is None:
            if audience is not None:
                kind = "whisper"
            elif role == SEER:
                # proactive claims made the same day as the first seer claim are simultaneous
                # (code order must not leak who is real); reactions pass kind="seer_counter"
                kind = "seer_first" if (self.opening or not rec.public_claims(SEER)) else "seer_counter"
            else:
                kind = "role_counter" if rec.public_claims(role) else "role_first"
        c = Claim(len(rec.claims), p, role, kind, self.day, audience)
        c.results.update(results or {})
        rec.claims.append(c)
        if role == SEER and p in self.wolves and self.fake_seer not in self.alive:
            self.fake_seer = p
        if audience is None:
            for old in rec.claims:  # a public claim supersedes this player's whispers
                if old.claimant == p and old.audience is not None and old.role == role and old.active:
                    old.active = False
                    if self.know(old.audience):
                        self.know(old.audience).claims_changed()
            if role == SEER:
                self.claimed_seer.add(p)
                if p == self.seer and self.stats["seer_claim_day"] is None:
                    self.stats["seer_claim_day"] = self.day
            for nb in self.listeners():
                nb.hear_claim(c)
        elif self.know(audience):
            self.know(audience).hear_claim(c, private=True, circle=circle)
            if role == SEER and p in self.wolves and audience == self.seer:
                self.stats["fake_told_seer"] = True
        for t, said in c.results.items():
            self._count_result(c, t, said)
        return c

    def add_result(self, c, t, said):
        c.results[t] = said
        if c.audience is None:
            for nb in self.listeners():
                nb.hear_result(c, t, said)
        elif self.know(c.audience):
            self.know(c.audience).hear_result(c, t, said, private=True)
        self._count_result(c, t, said)

    def retract(self, c):
        c.active = False
        for nb in self.listeners():
            nb.claims_changed()

    def publish(self, p, results, why=""):
        """Seer p publicly claims, or adds results to their existing public claim."""
        c = self.record.claim_of(p, SEER)
        if c is None:
            c = self.new_claim(p, SEER, results=results)
            self.log(f"  {self.name(p)} claims SEER{why}: {c.results_str()}.")
            return
        for t, r in results.items():
            if t not in c.results:
                self.add_result(c, t, r)
                self.log(f"  Seer {self.name(p)} reports P{t + 1} is {'a WOLF' if r else 'good'}{why}.")

    def relay(self, relayer, claimant, role, results, whisper=None, why=""):
        """`relayer` publicly says `claimant` privately claimed `role`. If `whisper` is None the
        relayer made it up. The claimant, if alive, confirms or denies on the spot."""
        rec = self.record
        r = Relay(len(rec.relays), relayer, claimant, role, results, self.day)
        rec.relays.append(r)
        for nb in self.listeners():
            nb.hear_relay(r)
        self.stats["relays"] += 1
        self.behaviour["relay"]["made_" + ("W" if relayer in self.wolves else "G")] += 1
        if whisper is None:
            self.stats["fake_relays"] += 1
            self.behaviour["relay"]["fabricated"] += 1
        self.log(f"  {self.name(relayer)} says{why} P{claimant + 1} privately claimed {role.upper()}: "
                 f"{fmt_results(r.results)}.")
        if claimant not in self.alive:
            return
        if whisper is None:
            r.response = "deny"
        elif claimant in self.wolves:
            self.behaviour["relay"]["true_W"] += 1
            if self.rng.random() < self.cfg.wolf_deny_relay:
                r.response = "deny"
                self.behaviour["relay"]["deny_W"] += 1
            else:
                r.response = "confirm"
        else:
            r.response = "confirm"
        self.log(f"  P{claimant + 1} {'confirms' if r.response == 'confirm' else 'denies'} it.")
        if r.response == "confirm":
            pub = self.record.claim_of(claimant, role)
            if pub is None:
                self.new_claim(claimant, role, results=results, kind="whisper")
            else:
                for t, said in results.items():
                    if t not in pub.results:
                        self.add_result(pub, t, said)
        for nb in self.listeners():
            nb.claims_changed()

    def _count_result(self, c, t, said):
        if c.role == SEER:
            cell = self.behaviour["said_wolf"][self.ptype(c.claimant)]["wolf" if t in self.wolves else "good"]
            cell[0] += said
            cell[1] += 1

    # ------------------------------------------------------------ demeanor
    def _observe_cues(self):
        gauss = self.rng.gauss
        for p in self.alive_good():
            pl = self.players[p]
            v = obs_var(pl.read_skill)
            if v is None:
                continue
            sd = math.sqrt(v)
            k = pl.know
            for t in self.alive:
                if t != p:
                    k.observe(t, self.players[t].demeanor + gauss(0, sd))

    def _share_reads(self, sharers, why=""):
        """Sharers state their reads publicly. Listeners weight each sharer by how likely
        they think the sharer is good (a wolf's 'reads' are made up)."""
        if not sharers:
            return
        listeners = self.listeners()
        snapshot = {id(k): k.beliefs() for k in listeners}
        for p in sharers:
            reads = self.wolf_fake_reads(p) if p in self.wolves else self.know(p).my_reads()
            reads = {t: r for t, r in reads.items() if t in self.alive and t != p}
            if not reads:
                continue
            self.last_reads[p] = reads
            for k in listeners:
                if k.me != p:
                    k.hear_share(p, reads, 1 - snapshot[id(k)][p])
            top = max(reads, key=lambda t: reads[t][0])
            self.log(f"  {self.name(p)} shares reads{why}; most suspects P{top + 1}.")

    # ------------------------------------------------------------------ death
    def whisper_circle(self, x):
        """Everyone x has privately told they're the seer."""
        return {c.audience for c in self.record.claims if c.claimant == x and c.role == SEER
                and c.audience is not None}

    def _die(self, p, cause):
        self.alive.discard(p)
        fake = self.fake_seer
        if self.stats["first_out"] is None and p in (self.seer, fake) and self.seer is not None and fake is not None:
            self.stats["first_out"] = ("seer" if p == self.seer else "fake") + ":" + cause
        rec = self.record
        if self.cfg.reveal_roles:
            self.log(f"  {self.name(p)} dies ({cause}).")
            rec.revealed[p] = self.roles[p]
            rec.add_role_fact(p, p in self.wolves)
        else:
            self.log(f"  P{p + 1} dies ({cause}); role hidden [{self.roles[p]}].")
            if cause == "night kill":
                rec.add_role_fact(p, False)
        if p not in self.wolves and self.rng.random() < self.cfg.last_words:
            self._last_words(p)
        if self.cfg.reveal_roles and p == self.seer:  # the seer's results, as each player remembers them, are facts
            for c in rec.claims:
                if c.claimant == p and c.role == SEER:
                    for nb in (self.listeners() if c.audience is None else [self.know(c.audience)]):
                        if nb is not None:
                            nb.confirm_seer(c)
        if p == self.bait and cause == "night kill":
            self.stats["bait_night_killed"] = True
        if self.roles[p] == HUNTER:
            self._hunter_shot(p)

    def _last_words(self, p):
        if p == self.seer and self.seer_checks:
            c = self.record.claim_of(p, SEER)
            if c is None or set(self.seer_checks) - set(c.results):
                self.publish(p, self.seer_checks, " (last words)")
        for c in [c for c in self.record.claims if c.active and c.audience == p]:
            self.relay(p, c.claimant, c.role, c.results, whisper=c, why=" in their last words")
        if any(self.know(p).cue_n):
            self._share_reads([p], " (last words)")

    def _hunter_shot(self, h):
        others = [t for t in self.alive if t != h]
        if not others:
            return
        t = self.hunter_target(h, others)
        self.log(f"  Hunter {self.name(h)} shoots {self.name(t)}.")
        self.stats["hunter_shots"].append(t in self.wolves)
        self._die(t, "shot by hunter")

    # ------------------------------------------------------------------ night
    def night(self):
        self.night_no += 1
        self.log(f"Night {self.night_no}")
        if self.seer in self.alive:
            self.seer_check()

        protect = None
        if self.doctor in self.alive:
            protect = self.doctor_choice()
            self.last_protected = protect
            self.log(f"  Doctor protects {self.name(protect)}.")

        if self.night_no == 1 and not self.cfg.first_night_kill:
            return
        kill = self.wolf_kill_target()
        died = kill != protect
        for x in self.alive_good():  # calibration: are private seer claimants killed once a wolf knows?
            circle = self.whisper_circle(x)
            if circle and not self.record.claim_of(x, SEER):
                cell = self.behaviour["whisper_kill"]["known" if circle & self.wolves else "unknown"]
                cell[0] += died and kill == x
                cell[1] += 1
        if kill == protect:
            self.stats["doctor_saves"] += 1
            self.log(f"  Wolves attack {self.name(kill)} but the doctor saves them.")
            if protect != self.doctor:  # nobody died and I protected X: X was attacked, so X is good
                self.know(self.doctor).add_fact(protect, False)
        else:
            if kill == self.seer:
                self.stats["seer_night_killed"] = True
            self._die(kill, "night kill")
            for nb in self.listeners():
                nb.hear_night_kill(kill)

    # -------------------------------------------------------------------- day
    def day_phase(self):
        self.day += 1
        self.log(f"Day {self.day}  (alive: {len(self.alive)}, wolves: {len(self.alive & self.wolves)})")
        self.record.day = self.day
        self._observe_cues()
        self._share_reads([p for p in sorted(self.alive) if self.rng.random() < self.cfg.share_reads])
        self._claims_phase()
        escapee = self._threat_claims()
        self._record_seer_doubt()
        if self.logs is not None:
            room = self.room_suspicion()
            top = sorted(self.alive, key=lambda t: -room[t])[:3]
            self.log("  Room suspects: " + ", ".join(f"P{t + 1} {room[t]:.0%}" for t in top))
        lynched = self._vote()
        if escapee is not None and lynched != escapee:
            self.stats["wolf_role_escapes"] += 1

    def _claims_phase(self):
        rec = self.record
        good_seer_claims_before = {c.claimant for c in rec.public_claims(SEER) if c.claimant not in self.wolves}
        self.opening = not rec.public_claims(SEER)

        # a bait claimer steps down once the real seer is out
        if self.bait is not None and rec.claim_of(self.seer, SEER) is not None:
            c = rec.claim_of(self.bait, SEER)
            if c is not None:
                self.retract(c)
                self.log(f"  {self.name(self.bait)} admits the seer claim was bait.")

        if self.seer in self.alive:
            self.seer_turn()
        self.bait_claim()
        self.liar_claims()
        self.wolf_claims(good_seer_claims_before)
        self.opening = False

        # whispers get repeated publicly; wolves may invent one
        for c in [c for c in rec.claims if c.active and c.audience in self.alive]:
            if self.rng.random() < self.cfg.share_info:
                self.relay(c.audience, c.claimant, c.role, c.results, whisper=c)
        self.wolf_fake_relays()

        if (self.stats["both_seers_public_day"] is None and self.seer in self.alive
                and rec.claim_of(self.seer, SEER)
                and any(c.claimant in self.wolves and c.claimant in self.alive for c in rec.public_claims(SEER))):
            self.stats["both_seers_public_day"] = self.day
        self.stats["seer_claimants"] = max(self.stats["seer_claimants"],
                                           len({c.claimant for c in rec.public_claims(SEER)}))
        if self.day <= MAX_DAYS:
            for p in self.alive:
                cell = self.behaviour["unclaimed"][self.ptype(p)][self.day - 1]
                cell[0] += 1
                cell[1] += p not in self.claimed_seer

    def _threat_claims(self):
        """Whoever is heading for the lynch may claim a power role; the real holder may call it out.
        Returns the wolf that role-claimed today, if any."""
        cfg, rng, rec = self.cfg, self.rng, self.record
        room = self.room_suspicion()
        top = self._argmax(list(self.alive), lambda x: room[x])
        if rec.claim_of(top):
            return None
        if top in self.wolves:
            role = self.wolf_role_to_claim()
            if role is None or rng.random() >= cfg.wolf_role_claim:
                return None
            self.new_claim(top, role)
            self.stats["wolf_role_claims"] += 1
            self.log(f"  {self.name(top)} (on the block) claims {role.upper()}.")
            self.role_counterclaims(role)
            return top
        if self.roles[top] in POWER_ROLES and rng.random() < cfg.threat_claim:
            self.new_claim(top, self.roles[top])
            self.log(f"  {self.name(top)} (on the block) claims {self.roles[top].upper()}.")
        return None

    def role_counterclaims(self, role):
        holders = [p for p in self.alive if self.roles[p] == role and not self.record.claim_of(p)]
        if holders and self.rng.random() < self.cfg.role_counterclaim:
            self.new_claim(holders[0], role)
            self.log(f"  {self.name(holders[0])} counter-claims {role.upper()}.")

    def _record_seer_doubt(self):
        fakes = [c for c in self.record.public_claims(SEER) if c.claimant in self.wolves and c.claimant in self.alive]
        if fakes:
            self.stats["fake_seer_existed"] = True
            if self.seer in self.alive and self.record.claim_of(self.seer, SEER):
                self.stats["seer_doubt"].append(self.room_suspicion()[self.seer])

    def accusers(self, p):
        """Living public seer claimants who have called p a wolf."""
        return [c.claimant for c in self.record.public_claims(SEER)
                if c.results.get(p) and c.claimant in self.alive and c.claimant != p]

    def vote_context(self, v, t, wagon):
        """The public reason anyone might cast this vote: v's accuser, the room's wagon, or other."""
        if t in self.accusers(v):
            return "accuser"
        return "wagon" if t == wagon else "other"

    def _vote(self):
        cfg, rng = self.cfg, self.rng
        voters = list(self.alive)
        rng.shuffle(voters)
        plan = self.wolf_vote_plan()
        room = self.room_suspicion()
        wagon = max(self.alive, key=lambda t: (room[t], -t))  # the room's top suspect going in
        tally = Counter()
        votes = []
        for v in voters:
            others = [t for t in self.alive if t != v]
            t = self.wolf_vote(v, tally, plan) if v in self.wolves else self.village_vote(v, tally, others)
            tally[t] += 1
            votes.append((v, t, self.vote_context(v, t, wagon)))
            if t in self.wolves and v not in self.wolves:
                self.wolf_votes[v] += 1
        self._count_votes(votes, wagon)

        top = max(tally.values())
        leaders = [t for t, k in tally.items() if k == top]
        lynched = None
        if len(leaders) == 1 or cfg.tie_rule == "random":
            lynched = rng.choice(leaders)
        if lynched is not None and cfg.majority and top * 2 <= len(self.alive):
            lynched = None

        self.log("  Votes: " + ", ".join(f"P{t + 1}x{k}" for t, k in tally.most_common()))
        self.log("  Vote contexts: " + ", ".join(f"P{v + 1}->P{t + 1} ({x})" for v, t, x in votes if x != "other"))
        for nb in self.listeners():
            nb.hear_votes(votes)
        if lynched is None:
            self.stats["no_lynch_days"] += 1
            self.log("  No lynch.")
            return None
        self.stats["lynches"].append(lynched in self.wolves)
        if lynched == self.seer:
            self.stats["seer_lynched"] = True
        if lynched in self.wolves and self.record.claim_of(lynched, SEER) is not None:
            self.stats["fake_seer_lynched"] = True
        self._die(lynched, "lynched")
        return lynched

    def _count_votes(self, votes, wagon):
        b = self.behaviour["vote"]
        for v, t, x in votes:
            vt = "W" if v in self.wolves else "G"
            for u in self.alive:
                if u != v:
                    b[vt]["wolf" if u in self.wolves else "good"][self.vote_context(v, u, wagon)][1] += 1
            b[vt]["wolf" if t in self.wolves else "good"][x][0] += 1
        b = self.behaviour
        wolf_targets = [t for v, t, x in votes if v in self.wolves and x == "other"]
        for i in range(len(wolf_targets)):
            for j in range(i + 1, len(wolf_targets)):
                b["wolves_same"][0] += wolf_targets[i] == wolf_targets[j]
                b["wolves_same"][1] += 1

    # ------------------------------------------------------------------- play
    def play(self, max_days=60):
        self.log("Seats: " + ", ".join(f"{self.name(p)} looks {self.players[p].demeanor:+.1f}"
                                       for p in range(self.n)))
        if self.cfg.start == "day":
            self.day_phase()
        while self.winner() is None and self.day < max_days:
            self.night()
            if self.winner():
                break
            self.day_phase()
        result = self.winner() or "draw"
        self.log(f"Winner: {result} after {self.day} days.")
        self.stats.update(winner=result, days=self.day, behaviour=self._final_behaviour())
        return self.stats

    def _final_behaviour(self):
        b = self.behaviour
        for p in range(self.n):
            t = self.ptype(p)
            b["players"][t] += 1
            if t != "W":
                b["players"]["G"] += 1
            mine = [c for c in self.record.claims if c.claimant == p]
            for kind in {c.kind for c in mine if c.role == SEER}:
                b["seer_claim"][t][kind] += 1
            for kind in {c.kind for c in mine if c.role != SEER}:
                b["role_claim"]["W" if t == "W" else "G"][kind] += 1
        return b
