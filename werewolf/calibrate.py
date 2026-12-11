"""Calibrate the village's beliefs about the meta by measuring sample games.

The village reasons with rates like "how often does a wolf counter-claim seer", "how
often does a fake seer's result call a villager a wolf", "how often do two wolves vote
together". Instead of guessing them, we play sample games of the same config (starting
from guess_rates), count what each type of player actually did, and use those counts.

Results are cached on disk per config, so each config is only calibrated once.
"""
import hashlib
import json
import os
from dataclasses import asdict

from .meta import guess_rates

VOTE_CONTEXTS = ("accuser", "wagon", "other")

CACHE_VERSION = 10
CACHE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".calibration_cache.json")
GAMES = 120       # second (final) pass
FIRST_PASS = 60   # quick first pass with guessed beliefs
PRIOR = 5  # pseudo-observations of the guess, to steady rates measured from few events

_memory = {}


def _merge(acc, b):
    """Add behaviour counts `b` into `acc` (nested dicts / lists / numbers)."""
    if isinstance(b, dict):
        for k, v in b.items():
            if k in acc:
                acc[k] = _merge(acc[k], v)
            else:
                acc[k] = json.loads(json.dumps(v))
        return acc
    if isinstance(b, list):
        return [_merge(x, y) for x, y in zip(acc, b)]
    return acc + b


def _rate(num, den, guess):
    return (num + PRIOR * guess) / (den + PRIOR)


def rates_from(beh, cfg):
    """Turn summed behaviour counts into the rate table Meta uses."""
    g = guess_rates(cfg)
    players = beh["players"]
    n_good = cfg.players - cfg.wolves
    out = {"seer_claim": {}, "unclaimed": {}, "said_wolf": {}, "vote": {}, "role_claim": {}}
    for t in "WSL":
        out["seer_claim"][t] = {k: _rate(beh["seer_claim"][t].get(k, 0), players.get(t, 0), g["seer_claim"][t][k])
                                for k in g["seer_claim"][t]}
        seq, prev = [], g["unclaimed"][t][0]
        for d, (alive, unclaimed) in enumerate(beh["unclaimed"][t]):
            prev = _rate(unclaimed, alive, prev if alive < PRIOR else g["unclaimed"][t][d])
            seq.append(prev)
        out["unclaimed"][t] = seq
        out["said_wolf"][t] = {c: _rate(*beh["said_wolf"][t][c], g["said_wolf"][t][c]) for c in ("wolf", "good")}
    out["said_wolf"]["S"] = g["said_wolf"]["S"]  # the seer's results are right by the rules
    for t in "WG":
        out["vote"][t] = {c: {x: _rate(*beh["vote"][t][c][x], g["vote"][t][c][x]) for x in VOTE_CONTEXTS}
                          for c in ("wolf", "good")}
        out["role_claim"][t] = {k: _rate(beh["role_claim"][t].get(k, 0), players.get(t, 0), g["role_claim"][t][k])
                                for k in g["role_claim"][t]}
    out["wolves_same_vote"] = _rate(*beh["wolves_same"], g["wolves_same_vote"])
    relay = beh["relay"]
    wk = beh["whisper_kill"]
    out["whisper_kill"] = {k: _rate(*wk[k], g["whisper_kill"][k]) for k in ("known", "unknown")}
    pairs = players.get("W", 0) * n_good  # (wolf, villager) pairs over all games
    out["relay"] = {
        "fabricate": _rate(relay.get("fabricated", 0), pairs, g["relay"]["fabricate"]),
        "true_deny": _rate(relay.get("deny_W", 0), pairs, g["relay"]["true_deny"]),
    }
    return out


def _key(cfg):
    blob = json.dumps({"v": CACHE_VERSION, "games": [FIRST_PASS, GAMES], "cfg": asdict(cfg)}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()


def _load():
    try:
        with open(CACHE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(key, rates):
    cache = _load()
    cache[key] = rates
    tmp = CACHE_FILE + f".{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(cache, f)
    os.replace(tmp, CACHE_FILE)


def _measure(cfg, games, seed, workers, rates):
    from .sim import run_games  # avoid a circular import
    beh = None
    for stats in run_games(cfg, games, seed=seed, workers=workers, rates=rates, keep_behaviour=True):
        beh = stats["behaviour"] if beh is None else _merge(beh, stats["behaviour"])
    return rates_from(beh, cfg)


def calibrate(cfg, games=GAMES, workers=None, seed=987654):
    """Rates measured from sample games of `cfg` (cached). Two passes: a quick one with guessed
    beliefs, then a full one with the first pass's beliefs - behaviour that depends on beliefs
    (who villagers vote for) shifts once beliefs change, so the second pass is close to a fixed point."""
    cfg = cfg.replace(village_assumes="actual")
    key = _key(cfg)
    if key in _memory:
        return _memory[key]
    rates = _load().get(key)
    if rates is None:
        first = _measure(cfg, FIRST_PASS, seed, workers, None)
        rates = _measure(cfg, games, seed + 1, workers, first)
        _save(key, rates)
    _memory[key] = rates
    return rates


def rates_for(cfg, workers=None):
    """The rate table the village should reason with for `cfg`: measured from games of the
    play it expects (its actual config, or the defaults if village_assumes='defaults')."""
    return calibrate(cfg.assumed(), workers=workers)
