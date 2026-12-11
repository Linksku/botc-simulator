"""What each player knows, and how they turn it into beliefs.

Information flows one way: the engine (game.py) publishes public events to everyone and
private events to one player. Each good player keeps a Notebook of what *they* hold:

  public, but only what they remember (each item kept with chance 1 - forget):
    claims          who claimed which role (always remembered) and the results they gave
    relays          "X privately claimed seer to me" statements, and X's confirm/deny
    votes           who voted for whom
    shares          other players' stated reads
  public and always remembered:
    hard facts      deaths, revealed roles, night-kill victims being good (PublicRecord)
  private:
    own role        a villager knows they aren't the seer; the seer knows they are; a
                    doctor knows any other doctor claimant is lying
    facts           seer results, "I saved X so X is good", a revealed seer's results
    cues            their own daily observations of each player's demeanor
    whispers        claims told to them privately
    grudges         irrational suspicion of whoever voted for them

Beliefs are computed only from the notebook: over every possible wolf set (a "world"),
sum the log-likelihood of everything the player holds, then marginalise to get
P(player t is a wolf). The likelihoods use Meta's rates, which are measured from sample
games, so a claim, a vote or a result is believed exactly as much as such things turn
out to be reliable - nobody is believed outright except by the rules of the game.

Social cues
-----------
Each player has a persistent *demeanor*: N(0, demeanor_noise) for villagers, plus a
per-wolf tell ~ N(wolf_tell, wolf_tell_spread) for wolves. A shady-looking villager
looks shady to everyone, all game. Each day a player sees demeanor + N(0, obs_sd),
obs_sd = (1 - read_skill) / read_skill. Their own observations and trusted shares are
pooled into a precision-weighted mean and the shared demeanor is integrated out.
"""
import math
from collections import Counter

from .meta import obs_var
from .roles import SEER, POWER_ROLES
from .worlds import BIG

LOG_IMPOSSIBLE = math.log(1e-4)  # e.g. two good players both truly holding a unique role


class PublicRecord:
    """Public facts nobody forgets (deaths and reveals), every statement ever made, and a
    cache shared by players whose memories happen to be identical."""

    def __init__(self, ws, meta):
        self.ws, self.meta = ws, meta
        self.hard = [0.0] * ws.size
        self.revealed = {}          # dead player -> role, when roles are revealed
        self.claims = []            # every claim made, public or whispered
        self.relays = []
        self.new_players = set()    # everyone knows who's new to the game
        self.day = 0
        self.version = 0            # bumps on hard facts
        self._shared = {}

    def public_claims(self, role=None):
        return [c for c in self.claims if c.active and c.audience is None and (role is None or c.role == role)]

    def claim_of(self, p, role=None):
        return next((c for c in self.public_claims(role) if c.claimant == p), None)

    def known_seer(self):
        return next((p for p, r in self.revealed.items() if r == SEER), None)

    def not_seer(self):
        return frozenset(p for p, r in self.revealed.items() if r != SEER)

    def add_role_fact(self, t, is_wolf):
        sets = self.ws.sets
        self.hard = [h - BIG if (t in s) != is_wolf else h for h, s in zip(self.hard, sets)]
        self.version += 1

    def shared(self, key, compute):
        v = self._shared.get(key)
        if v is None:
            if len(self._shared) > 512:
                self._shared.clear()
            v = self._shared[key] = compute()
        return v


# ---------------------------------------------------------------------------- likelihoods
def seer_mixture(ws, meta, entries, denials, day, known_seer, not_seer):
    """Seer claims, averaged over *who the real seer is*.

    entries: [(claimant, kind, remembered results, consistent)]
    In world w each claimant is a wolf (if in w), otherwise the real seer or a lying good
    player (L). Per world:
        log L(w) = sum over claimants of log f_W or log f_L        (base)
                 + #wolves who haven't claimed * log(uW / uL)
                 + log S(w),   S(w) = sum over good seer candidates of f_S / f_L
    where f_T = P(type T makes this kind of claim) * P(its results | type T, world), and a
    good non-claimant contributes P(seer hasn't claimed) / P(liar hasn't claimed) to S.
    Returns (base, S, per-claimant seer terms, non-claimant seer term)."""
    m = meta
    rW, rS, rL = m.seer_rate["W"], m.seer_rate["S"], m.seer_rate["L"]
    sw = m.said_wolf
    tr = m.trust
    uW, uL, uS = m.unclaimed("W", day), m.unclaimed("L", day), m.unclaimed("S", day)
    nc = uS / uL
    log_nc_wolf = math.log(uW / uL)

    def logp(t, cat, said):
        p = sw[t][cat]
        return math.log(p if said else 1 - p)

    # per result: log P(result | type, target's category)
    table = {}
    for said in (True, False):
        for cat in ("wolf", "good"):
            lw, ll = logp("W", cat, said), logp("L", cat, said)
            ps = sw["S"][cat] if said else 1 - sw["S"][cat]
            pl = math.exp(ll)
            table[(said, cat)] = (lw, ll, (tr * ps + (1 - tr) * pl) / pl)

    claimants = {e[0] for e in entries}
    candidates = frozenset(range(m.n)) - claimants - not_seer
    W = ws.size
    base = [0.0] * W
    S = [0.0] * W
    terms = {}
    for c, kind, res, consistent in entries:
        lw0, ll0, rs0 = math.log(rW[kind]), math.log(rL[kind]), rS[kind] / rL[kind]
        seer_ok = consistent and c not in not_seer
        term = [0.0] * W
        for i, w in enumerate(ws.sets):
            if c in w:
                x = lw0
                for t, said in res.items():
                    x += table[(said, "wolf" if t in w else "good")][0]
                base[i] += x
            else:
                x, r = ll0, rs0
                for t, said in res.items():
                    e = table[(said, "wolf" if t in w else "good")]
                    x += e[1]
                    r *= e[2]
                base[i] += x
                if seer_ok:
                    term[i] = r
                    S[i] += r
        terms[c] = term

    fab, true_deny = meta.relay["fabricate"], meta.relay["true_deny"]
    for i, w in enumerate(ws.sets):
        base[i] += log_nc_wolf * sum(1 for t in w if t not in claimants)
        S[i] += nc * (len(candidates) - len(candidates & w))
        if known_seer is not None:
            S[i] = terms[known_seer][i] if known_seer in claimants else 1.0
        # a denied relay: either the relayer made it up, or the claimant whispered and now lies
        for relayer, claimant in denials:
            base[i] += math.log((fab if relayer in w else 0.0) + (true_deny if claimant in w else 0.0) + 1e-6)
    return base, S, terms, nc


def role_claims_ll(ws, meta, claims, me=None, my_role=None):
    """Doctor/hunter claims: wolves claim at their rate, good players at theirs, and a role
    can't have more good holders than the setup has (counting yourself, if it's your role)."""
    W = ws.size
    if not claims:
        return [0.0] * W
    rate = meta.role_rate
    out = [0.0] * W
    for i, w in enumerate(ws.sets):
        ll = 0.0
        good = {}
        for c in claims:
            if c.claimant in w:
                ll += math.log(rate["W"][c.kind] / rate["G"][c.kind])
            else:
                good.setdefault(c.role, set()).add(c.claimant)
        if my_role is not None:
            good.setdefault(my_role, set()).add(me)
        for role, who in good.items():
            ll += LOG_IMPOSSIBLE * max(len(who) - meta.role_counts[role], 0)
        out[i] = ll
    return out


def day_votes_ll(ws, meta, votes):
    """One day's remembered votes, per world. Each vote is (voter, target, context), where the
    context is public: voting for your accuser, voting with the room's wagon, or other. A vote
    counts as evidence only as far as wolves and villagers vote differently *in that context*
    (measured), plus how often the world's wolves picked the same off-wagon target."""
    L = {(t, c, x): math.log(r) for t, d in meta.vote_rate.items() for c, dx in d.items() for x, r in dx.items()}
    by, received = {}, {}
    for v, t, x in votes:
        by[v] = (t, x)
        received.setdefault(t, []).append((v, x))
    others = [t for _, t, x in votes if x == "other"]
    n = len(others)
    counts = Counter(others)
    base_same = min(max(sum((k / n) ** 2 for k in counts.values()), 0.05), 0.95) if n else 0.5
    same = meta.vote_reading * meta.wolves_same_vote + (1 - meta.vote_reading) * base_same
    log_same = math.log(same / base_same)
    log_diff = math.log((1 - same) / (1 - base_same))
    out = []
    for w in ws.worlds:
        ll = 0.0
        tg = []
        for a in w:
            if a in by:
                t, x = by[a]
                ll += L[("W", "wolf" if t in w else "good", x)] - L[("G", "good", x)]
                if x == "other":
                    tg.append(t)
            for v, x in received.get(a, ()):
                if v not in w:
                    ll += L[("G", "wolf", x)] - L[("G", "good", x)]
        for j in range(len(tg)):
            for k in range(j + 1, len(tg)):
                ll += log_same if tg[j] == tg[k] else log_diff
        out.append(ll)
    return out


# ------------------------------------------------------------------------------ notebook
class Notebook:
    """One player's knowledge. `me` is None for the public observer: a virtual villager who
    only hears public talk - the wolves use it to read the room."""

    def __init__(self, record, me, role, rng, trust, read_skill, vote_reading, forget, grudge):
        self.rec, self.meta, self.ws = record, record.meta, record.ws
        n = self.ws.n
        self.me, self.role = me, role
        self.rng = rng
        self.trust, self.vote_reading = trust, vote_reading
        self.forget, self.grudge = forget, grudge
        self.facts = [0.0] * n            # private log-odds that t is a wolf
        if me is not None:
            self.facts[me] = -BIG
        self.bias = [0.0] * n             # grudges
        self.cue_sum = [0.0] * n
        self.cue_n = [0] * n
        self.obs_var = obs_var(read_skill)
        self.shares = {}                  # sharer -> (weight, {target: (mean, count)})
        self.claims = {}                  # claim id -> (claim, results I remember)
        self.relays = []
        self.vote_ll = [0.0] * self.ws.size
        self.circles = {}                 # whisperer -> everyone they told they're seer
        self.kill_ll = [0.0] * self.ws.size  # night kills of people who whispered to me
        self.version = 0                  # facts, cues, shares, votes, grudges
        self.claims_version = 0           # claims, results, relays
        self._cache = {}

    def _keep(self):
        return self.forget <= 0 or self.rng.random() >= self.forget

    # ---------------------------------------------------------------- private info
    def add_fact(self, t, is_wolf):
        self.facts[t] = BIG if is_wolf else -BIG
        self.version += 1

    def observe(self, t, y):
        self.cue_sum[t] += y
        self.cue_n[t] += 1
        self.version += 1

    def my_reads(self):
        return {t: (self.cue_sum[t] / k, k) for t, k in enumerate(self.cue_n) if k}

    # ----------------------------------------------------------------- public info
    def hear_share(self, sharer, reads, p_good):
        """A newer share from the same player replaces their older one (it already includes it)."""
        if self._keep():
            self.shares[sharer] = (self.trust * p_good, reads)
            self.version += 1

    def hear_claim(self, c, private=False, circle=()):
        """Who claimed what is always remembered; each result only with chance 1 - forget.
        A whisperer also says who else they told (`circle`)."""
        res = dict(c.results) if private else {t: r for t, r in c.results.items() if self._keep()}
        self.claims[c.id] = (c, res)
        if circle:
            self.circles[c.claimant] = self.circles.get(c.claimant, frozenset()) | frozenset(circle)
        self.claims_version += 1

    def hear_night_kill(self, victim):
        """Someone who privately told me they're the seer was killed in the night. If they also
        told others, the wolves may have learned it from one of them."""
        others = self.circles.get(victim, frozenset()) - {self.me}
        if not others:
            return
        wk = self.meta.whisper_kill
        lr = math.log(wk["known"] / wk["unknown"])
        self.kill_ll = [v + (lr if others & w else 0.0) for v, w in zip(self.kill_ll, self.ws.sets)]
        self.version += 1

    def hear_result(self, c, t, said, private=False):
        entry = self.claims.get(c.id)
        if entry is not None and (private or self._keep()):
            entry[1][t] = said
            self.claims_version += 1

    def claims_changed(self):
        """A claim was retracted or a relay answered."""
        self.claims_version += 1

    def hear_relay(self, r):
        self.relays.append(r)
        self.claims_version += 1

    def confirm_seer(self, c):
        """The claimant was revealed as the real seer: their results (as I remember them) are facts."""
        entry = self.claims.get(c.id)
        if entry is not None:
            for t, said in entry[1].items():
                self.add_fact(t, said)

    def hear_votes(self, votes):
        """A day's votes, in order. Grudges against my own voters are never forgotten."""
        if self.me is not None and self.grudge:
            first = {}
            for v, t, _ in votes:
                first.setdefault(t, v)
                if t == self.me:
                    self.bias[v] += self.grudge * (2 if first[t] == v else 1)
        kept = tuple(vote for vote in votes if self._keep())
        if kept:
            day_ll = self.rec.shared(("votes", self.rec.day, kept),
                                     lambda: day_votes_ll(self.ws, self.meta, kept))
            self.vote_ll = [a + b for a, b in zip(self.vote_ll, day_ll)]
        self.version += 1

    # --------------------------------------------------------------------- beliefs
    def cue_llr(self, t):
        """log P(cues about t | t is a wolf) / P(cues | t is good)."""
        prec = s1 = 0.0
        if self.cue_n[t] and self.obs_var:
            prec = self.cue_n[t] / self.obs_var
            s1 = self.cue_sum[t] / self.obs_var
        pop = self.meta.pop_obs_var
        for w, reads in self.shares.values():
            r = reads.get(t)
            if r and w > 0:
                p = w * r[1] / pop
                prec += p
                s1 += p * r[0]
        if prec <= 0:
            return 0.0
        y, v = s1 / prec, 1 / prec
        m = self.meta
        mu0, mu1 = m.demeanor_means(t in self.rec.new_players)
        v0 = m.dem_var + v
        v1 = v0 + m.tell_var
        return -0.5 * math.log(v1 / v0) - (y - mu1) ** 2 / (2 * v1) + (y - mu0) ** 2 / (2 * v0)

    def row(self):
        return [f + b + self.cue_llr(t) for t, (f, b) in enumerate(zip(self.facts, self.bias))]

    def claims_ll(self):
        """Per-world log-likelihood of every claim and relay this player holds."""
        rec = self.rec
        key = ("claims", self.claims_version, rec.day, len(rec.revealed))
        hit = self._cache.get(key)
        if hit is not None:
            return hit

        seer, roles = {}, []
        for c, res in self.claims.values():
            if not c.active:
                continue
            if c.role == SEER:
                e = seer.setdefault(c.claimant, [c.claimant, c.kind, {}, True])
                if KIND_ORDER[c.kind] < KIND_ORDER[e[1]]:
                    e[1] = c.kind
                for t, r in res.items():
                    if e[2].get(t, r) != r:
                        e[3] = False  # told different people different things
                    e[2][t] = r
            else:
                roles.append(c)
        entries = tuple((c, kind, tuple(sorted(res.items())), ok) for c, kind, res, ok in seer.values())
        denials = tuple((r.relayer, r.claimant) for r in self.relays if r.response == "deny")
        known, not_seer = rec.known_seer(), rec.not_seer()
        mix_key = ("seer", entries, denials, rec.day, known, not_seer)
        base, S, terms, nc = rec.shared(mix_key, lambda: seer_mixture(
            self.ws, self.meta, [(c, k, dict(r), ok) for c, k, r, ok in entries], denials,
            rec.day, known, not_seer))

        # my own role: the seer knows it's the seer; anyone else knows they aren't
        if self.me is not None and known is None:
            own = terms.get(self.me)
            if self.role == SEER:
                S = own if own is not None else [nc] * len(S)
            elif own is not None:
                S = [s - o for s, o in zip(S, own)]
            else:
                S = [s - nc for s in S]
        ll = [b + math.log(max(s, 1e-300)) for b, s in zip(base, S)]

        if roles:
            mine = self.role if self.me is not None and self.role in POWER_ROLES else None
            ll = [a + b for a, b in zip(ll, role_claims_ll(self.ws, self.meta, roles, self.me, mine))]
        self._cache = {k: v for k, v in self._cache.items() if k[0] != "claims"}
        self._cache[key] = ll
        return ll

    def _cached(self, key, compute):
        b = self._cache.get(key)
        if b is None:
            b = compute()
            self._cache = {k: v for k, v in self._cache.items() if k[0] != key[0]}
            self._cache[key] = b
        return b

    def beliefs(self):
        """P(t is a wolf) for each t, using everything this player holds."""
        rec = self.rec

        def compute():
            base = [h + c + v + k for h, c, v, k in zip(rec.hard, self.claims_ll(), self.vote_ll, self.kill_ll)]
            return self.ws.marginals(self.ws.add_row(base, self.row()))

        return self._cached(("full", rec.version, self.claims_version, rec.day, len(rec.revealed),
                             self.version), compute)

    def gut(self):
        """Beliefs from hard facts, cues and grudges only - no reasoning about claims or votes."""
        rec = self.rec
        return self._cached(("gut", rec.version, self.version),
                            lambda: self.ws.marginals(self.ws.add_row(rec.hard, self.row())))


KIND_ORDER = {"seer_first": 0, "seer_counter": 1, "whisper": 2}
