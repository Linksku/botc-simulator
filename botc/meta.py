"""What good players believe about how each side plays: how often a player of each type
(D = demon, M = minion, G = good) nominates, votes yes on, or kills a player of each type.

The table is measured from sample games (calibrate.py); guess_rates() is the first guess.
`meta_knowledge` blends it toward type-blind rates (both sides behave alike), and
`vote_reading` further limits how much of the difference players perceive.
"""
import math

from .characters import REGISTRY, SCRIPTS

FLOOR = 0.005
TYPES = ("D", "M", "G")


def obs_var(read_skill):
    """Variance of one day's demeanor observation, or None if the player can't read people."""
    if read_skill <= 0:
        return None
    return max(((1 - read_skill) / read_skill) ** 2, 1e-4)


def clamp(x):
    return min(max(x, FLOOR), 1 - FLOOR)


def guess_rates(cfg):
    return {
        # per day: P(a player of type A nominates one particular player of type B) - as played (60
        # games each of Trouble Brewing and Bad Moon Rising, 11 players, averaged): Minions nominate
        # their Demon about as often as good players do (distancing), good a little more than others
        "nominate": {"G": {"D": 0.06, "M": 0.05, "G": 0.03},
                     "M": {"D": 0.045, "M": 0.006, "G": 0.06},
                     "D": {"D": 0.0, "M": 0.005, "G": 0.065}},
        # P(a player of type A votes yes on a nominee of type B) - as played, the same games: good
        # hardly tells the Demon from anyone else by its votes; evil holds back on its own Demon
        "yes": {"G": {"D": 0.32, "M": 0.35, "G": 0.29},
                "M": {"D": 0.10, "M": 0.40, "G": 0.38},
                "D": {"D": 0.1, "M": 0.48, "G": 0.49}},
        "kill_minion": 0.02,  # P(a night death is evil: a minion killed, or the Demon passing)
        # P(the demon's victim is the r-th most killable player, by claims and trust)
        "kill_rank": [0.5 ** (r + 1) for r in range(cfg.players)],
        # P(a good player's ability result is wrong): drunk, poisoned, or Spy/Recluse registering
        # P(a sober good player's result is off anyway): a Spy or Recluse registering
        "info": {c.name: 0.05 for c in REGISTRY.values() if c.info},
        # ...when it involves a player who might register as something else (a Recluse)
        "info_odd": {c.name: 0.3 for c in REGISTRY.values() if c.info},
        # P(an evil player's made-up result happens to be true)
        "fake_true": {c.name: 0.3 for c in REGISTRY.values() if c.info},
        # P(a drunk or poisoned player's result is false): the Storyteller's lean
        "broken_false": {c.name: 0.7 for c in REGISTRY.values() if c.info},
        # P(an evil player who says only their type says "Townsfolk")
        "evil_kind_T": 0.8,
        # P(the Demon sinks its kill on a night another ability adds a death, a Gossip's)
        "sink": 0.5,
        # how much less likely a world nothing public explains is (the truth's rate over another world's)
        "logic_penalty": 0.15,
        # P(a good player's result came while they were the Drunk / poisoned)
        "drunk_rate": 0.05, "poison_rate": 0.08,
        "mood_scale": 0.6,  # how much of the town's raw mood on a nomination turns into hands
        # P(a player nominates at the last moment, nobody on the block) and P(never nominates on
        # a day with no execution), for good (G) and evil (E)
        "late_rates": {"G": 0.2, "E": 0.2}, "idle_rates": {"G": 0.7, "E": 0.7},
        # P(a nominee votes for their own execution), for claims willing to die or not
        "self_vote_rates": {"willing": {"G": 0.3, "E": 0.1}, "unwilling": {"G": 0.05, "E": 0.05}},
        # P(a nomination is of someone the town trusts), by nominator side, before the endgame and in it
        "against_rates": {"day": {"G": 0.15, "E": 0.25}, "end": {"G": 0.1, "E": 0.3}},
        # P(an endgame nomination is made first thing, before the town has had time)
        "rush_rates": {"G": 0.2, "E": 0.4},
    }


def _blend(a, b, k):
    if isinstance(a, dict):
        return {key: _blend(a[key], b[key], k) for key in a}
    return k * a + (1 - k) * b


def _pooled(table):
    """Same rate whatever the actor's type: the average over actor types."""
    targets = table["G"].keys()
    avg = {t: sum(table[a][t] for a in TYPES) / len(TYPES) for t in targets}
    return {a: dict(avg) for a in TYPES}


class Meta:
    def __init__(self, cfg, rates=None):
        self.cfg = cfg
        self.n, self.m = cfg.players, cfg.minions
        r = rates or guess_rates(cfg)
        k = cfg.meta_knowledge * cfg.vote_reading  # how much of the type difference players perceive
        self.nominate = {a: {b: clamp(v) for b, v in row.items()}
                         for a, row in _blend(r["nominate"], _pooled(r["nominate"]), k).items()}
        self.yes = {a: {b: clamp(v) for b, v in row.items()}
                    for a, row in _blend(r["yes"], _pooled(r["yes"]), k).items()}
        uniform = self.m / max(self.n - 1, 1)
        mk = cfg.meta_knowledge
        self.kill_minion = clamp(mk * r["kill_minion"] + (1 - mk) * uniform)
        ranks = r.get("kill_rank") or guess_rates(cfg)["kill_rank"]
        self.kill_rank = [mk * v + (1 - mk) / self.n for v in ranks]
        self.st_model = r.get("st_model")  # the Storyteller's learned P(good wins) model, if fitted
        # how often good players' information is wrong; public facts (slayer, virgin) rarely are
        info = r.get("info", guess_rates(cfg)["info"])
        self.info_q = {k: min(max(mk * v + (1 - mk) * 0.5, 0.02), 0.98) for k, v in info.items()}
        odd = r.get("info_odd", guess_rates(cfg)["info_odd"])
        self.info_q_odd = {k: min(max(mk * v + (1 - mk) * 0.5, 0.02), 0.98) for k, v in odd.items()}
        self.info_q.update({c.name: c.fact_q for c in REGISTRY.values() if c.fact and not c.info})
        fake = r.get("fake_true", guess_rates(cfg)["fake_true"])
        self.fake_true = {k: min(max(mk * v + (1 - mk) * 0.5, 0.01), 0.99) for k, v in fake.items()}
        # None where players don't know it: then a broken result is as likely to hold as by chance
        self.broken_false = {k: (min(max(v, 0.01), 0.99) if mk > 0 else None)
                             for k, v in r.get("broken_false", guess_rates(cfg)["broken_false"]).items()}
        self.meta_knowledge = mk
        self.evil_kind_T = min(max(r.get("evil_kind_T", guess_rates(cfg)["evil_kind_T"]), 0.05), 0.95)
        self.sink = min(max(r.get("sink", guess_rates(cfg)["sink"]), 0.02), 0.98)
        self.logic_penalty = min(max(r.get("logic_penalty", guess_rates(cfg)["logic_penalty"]), 0.01), 1.0)
        guess = guess_rates(cfg)
        self.drunk_rate = clamp(mk * r.get("drunk_rate", guess["drunk_rate"]) + (1 - mk) * 0.2)
        self.poison_rate = clamp(mk * r.get("poison_rate", guess["poison_rate"]) + (1 - mk) * 0.2)
        self.mood_scale = r.get("mood_scale", guess["mood_scale"])
        # for hypothetical Grimoires: P(a given player was poisoned on a night | a nightly poisoner
        # was alive), and how often a result is off for reasons the Grimoire doesn't model
        minions = [c for c in REGISTRY.values() if c.kind == "M" and c.name in SCRIPTS.get(cfg.script, ())]
        poisoners = [c for c in minions if c.poisons_nightly]
        p_poisoner = 1 - math.comb(len(minions) - len(poisoners), self.m) / math.comb(len(minions), self.m) \
            if poisoners and len(minions) >= self.m else 1.0
        self.poison_given_poisoner = clamp(self.poison_rate / max(p_poisoner, 1e-3))
        # measured: sober good players' results checked against the true Grimoire by the same rule
        # hooks (Trouble Brewing, Bad Moon Rising, Sects & Violets) - none of 600 contradicted it, so
        # this is about the 95% upper bound; a model gap found later should be fixed, not absorbed here
        self.residual_q = 0.005
        self.cfg = cfg
        # what people perceive of the difference between good and evil, as for votes
        for name in ("late_rates", "idle_rates"):
            measured = r.get(name, guess[name])
            pooled = (measured["G"] + measured["E"]) / 2
            setattr(self, name, {s: clamp(k * measured[s] + (1 - k) * pooled) for s in "GE"})
        ag = r.get("against_rates", guess["against_rates"])
        self.against_rates = {st: {s: clamp(mk * v[s] + (1 - mk) * (v["G"] + v["E"]) / 2) for s in "GE"}
                              for st, v in ag.items()}
        rr = r.get("rush_rates", guess["rush_rates"])
        self.rush_rates = {s: clamp(mk * rr[s] + (1 - mk) * (rr["G"] + rr["E"]) / 2) for s in "GE"}
        sv = r.get("self_vote_rates", guess["self_vote_rates"])
        self.self_vote_rates = {grp: {s: clamp(k * v[s] + (1 - k) * (v["G"] + v["E"]) / 2) for s in "GE"}
                                for grp, v in sv.items()}
        # demeanor (physics of the game, assumed known)
        self.tau = cfg.evil_tell
        self.dem_var = max(cfg.demeanor_noise ** 2, 1e-4)
        self.pop_obs_var = obs_var(cfg.read_skill) or 1e4

    def demeanor_means(self, new):
        """Average demeanor of a (good, evil) player; new players are transparent."""
        d = self.cfg.new_tell if new else 0.0
        return -d, self.tau + d
