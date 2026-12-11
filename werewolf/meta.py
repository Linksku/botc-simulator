"""What the village believes about how the game is played.

Every behaviour rate the village reasons with lives in one table ("rates"), keyed by
the *type* of player doing it:
  W = wolf,  S = the real seer,  L = any other good player,  G = any good player.

The table is measured from sample games (calibrate.py). Before that exists, guess_rates()
gives a rough first guess from the config. `meta_knowledge` blends each measured rate
toward the type-blind average, so meta_knowledge = 0 means "I don't know how wolves
behave differently from villagers".
"""

FLOOR = 0.005    # no behaviour is believed impossible
MAX_DAYS = 8     # per-day rates beyond this reuse the last day's value

SEER_KINDS = ("seer_first", "seer_counter", "whisper")
ROLE_KINDS = ("role_first", "role_counter", "whisper")


def obs_var(read_skill):
    """Variance of one day's demeanor observation, or None if the player can't read people."""
    if read_skill <= 0:
        return None
    return max(((1 - read_skill) / read_skill) ** 2, 1e-4)


def clamp(x):
    return min(max(x, FLOOR), 1 - FLOOR)


def guess_rates(cfg):
    """A rough first guess at every rate in the table, straight from the config."""
    k, n = cfg.wolves, cfg.players
    share = 1.0 if cfg.wolf_team_claim == "all" else 1.0 / k
    liar = cfg.villager_fake_seer + cfg.villager_bait_claim / max(n - k - cfg.seer, 1)
    seer_open = {"day1": 1.0, "on_wolf": 0.6, "threatened": 0.3, "never": 0.0}[cfg.seer_strategy]
    talks = float(cfg.seer_strategy != "never")
    decay = {"day1": 0.0, "on_wolf": 0.6, "threatened": 0.85, "never": 1.0}[cfg.seer_strategy]
    n_power = cfg.doctor + cfg.hunter
    whisper_seer = cfg.wolf_private_claim * share if cfg.wolf_whisper_role == "seer" else 0.0
    whisper_role = cfg.wolf_private_claim * share if cfg.wolf_whisper_role != "seer" else 0.0
    base_vote = 1 / (n - 1)
    return {
        "seer_claim": {
            "W": {"seer_first": cfg.wolf_preempt_claim * share, "seer_counter": cfg.wolf_fake_claim * share,
                  "whisper": whisper_seer},
            "S": {"seer_first": seer_open, "seer_counter": talks, "whisper": cfg.seer_whisper},
            "L": {"seer_first": liar, "seer_counter": liar, "whisper": 0.0},
        },
        "unclaimed": {
            "W": [1 - cfg.wolf_preempt_claim * share] * MAX_DAYS,
            "S": [decay ** d for d in range(1, MAX_DAYS + 1)],
            "L": [1 - liar] * MAX_DAYS,
        },
        "said_wolf": {  # P(a result says WOLF | its target is a wolf / a villager)
            "W": {"wolf": cfg.wolf_seer_bus, "good": 0.5},
            "S": {"wolf": 1.0, "good": 0.0},
            "L": {"wolf": k / (n - 1), "good": k / (n - 1)},
        },
        # P(a vote lands on one particular wolf / villager), by context: voting for your accuser,
        # voting with the room's wagon, anything else
        "vote": {
            "W": {"wolf": {"accuser": 0.7, "wagon": 0.2, "other": base_vote * cfg.bus_rate},
                  "good": {"accuser": 0.7, "wagon": 0.5, "other": base_vote * 1.3}},
            "G": {"wolf": {"accuser": 0.7, "wagon": 0.5, "other": base_vote * 1.3},
                  "good": {"accuser": 0.7, "wagon": 0.4, "other": base_vote * 0.9}},
        },
        "wolves_same_vote": 0.6,
        "role_claim": {
            "W": {"role_first": cfg.wolf_role_claim / k + cfg.wolf_role_preempt,
                  "role_counter": 0.0, "whisper": whisper_role},
            "G": {"role_first": cfg.threat_claim * n_power / (n - k), "role_counter": cfg.role_counterclaim
                  * n_power / (n - k), "whisper": 0.0},
        },
        # per (wolf, villager) pair per game - the two ways a repeated whisper ends up denied:
        # P(someone who has privately claimed seer dies tonight | a wolf heard them / no wolf did)
        "whisper_kill": {"known": 0.5, "unknown": 1 / (n - k)},
        "relay": {
            "fabricate": cfg.wolf_fake_relay * 3 / (n - k),  # the wolf invents a whisper from the villager
            "true_deny": cfg.wolf_private_claim * share * cfg.share_info * cfg.wolf_deny_relay * 2 / (n - k),
        },                                                  # the wolf whispered to them, it got repeated, they denied
    }


def _mean(items):
    """Element-wise mean of equally shaped nested dicts / lists / numbers."""
    first = items[0]
    if isinstance(first, dict):
        return {k: _mean([x[k] for x in items]) for k in first}
    if isinstance(first, list):
        return [_mean([x[i] for x in items]) for i in range(len(first))]
    return sum(items) / len(items)


def _type_blind(rates):
    """Pool every type's rate into one: what you'd assume knowing nothing about how the sides differ."""
    def avg(d):
        return _mean(list(d.values()))
    out = {}
    for key, d in rates.items():
        if key in ("wolves_same_vote", "relay", "whisper_kill"):
            out[key] = d
            continue
        pooled = avg(d)
        out[key] = {t: pooled for t in d}
    # a fake result is a fake result: pool wolves and liars, but the seer's info is right by the rules
    sw = rates["said_wolf"]
    pooled = {c: (sw["W"][c] + sw["L"][c]) / 2 for c in ("wolf", "good")}
    out["said_wolf"] = {"W": pooled, "L": pooled, "S": sw["S"]}
    return out


def _blend(a, b, mk):
    if isinstance(a, dict):
        return {k: _blend(a[k], b[k], mk) for k in a}
    if isinstance(a, list):
        return [_blend(x, y, mk) for x, y in zip(a, b)]
    return mk * a + (1 - mk) * b


class Meta:
    def __init__(self, cfg, role_counts, rates=None):
        self.n, self.k, self.cfg = cfg.players, cfg.wolves, cfg
        self.role_counts = role_counts
        self.trust = cfg.trust
        rates = rates or guess_rates(cfg)
        if cfg.meta_knowledge < 1:
            rates = _blend(rates, _type_blind(rates), cfg.meta_knowledge)
            rates["relay"] = _blend(rates["relay"], {k: 0.5 for k in rates["relay"]}, cfg.meta_knowledge)
        self.rates = rates

        r = rates
        self.seer_rate = {t: {kind: clamp(r["seer_claim"][t][kind]) for kind in SEER_KINDS} for t in "WSL"}
        self.said_wolf = {t: {c: clamp(r["said_wolf"][t][c]) for c in ("wolf", "good")} for t in "WSL"}
        # players perceive only `vote_reading` of the real difference between how wolves and
        # villagers vote; the rest of the way, votes look the same whoever casts them
        vr, pooled = cfg.vote_reading, _mean([r["vote"]["W"], r["vote"]["G"]])
        self.vote_rate = {t: {c: {x: clamp(vr * v + (1 - vr) * pooled[c][x]) for x, v in r["vote"][t][c].items()}
                              for c in ("wolf", "good")} for t in "WG"}
        self.vote_reading = vr
        self.wolves_same_vote = clamp(r["wolves_same_vote"])
        self.role_rate = {t: {kind: clamp(r["role_claim"][t][kind]) for kind in ROLE_KINDS} for t in "WG"}
        self.relay = {k: clamp(v) for k, v in r["relay"].items()}
        self.whisper_kill = {k: clamp(v) for k, v in r["whisper_kill"].items()}

        # demeanor (physics of the game, assumed known)
        self.tau = cfg.wolf_tell
        self.dem_var = max(cfg.demeanor_noise ** 2, 1e-4)
        self.tell_var = cfg.wolf_tell_spread ** 2
        self.pop_obs_var = obs_var(cfg.read_skill) or 1e4

    def demeanor_means(self, new):
        """Average demeanor of a (villager, wolf); new players are transparent."""
        d = self.cfg.new_tell if new else 0.0
        return -d, self.tau + d

    def unclaimed(self, t, day):
        """P(a player of type t hasn't publicly claimed seer by `day`)."""
        if day < 1:
            return 1.0
        seq = self.rates["unclaimed"][t]
        return clamp(seq[min(day, len(seq)) - 1])
