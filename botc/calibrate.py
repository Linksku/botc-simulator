"""Measure how each type of player actually nominates, votes and kills, how often good
players' information is wrong, and how the game's state predicts who wins - so good players'
beliefs about the meta (and the Storyteller's judgement) match reality. Cached on disk per config.

The measurement feeds back into play: e.g. telling good their information is rarely wrong
makes the room confident, the Storyteller then thinks good is ahead and lies more, and the
information turns out often wrong. So it's a damped fixed-point iteration: a quick pass with
guessed beliefs, then passes that each play with the average of the estimate so far and the
latest measurement, until it settles."""
import hashlib
import json
import os
from dataclasses import asdict

from .meta import guess_rates

CACHE_VERSION = 130
CACHE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".botc_calibration_cache.json")
FIRST_PASS = 100  # quick first pass with guessed beliefs
GAMES = 150       # each damped pass
PASSES = 2        # damped passes after the first
PRIOR = 5         # pseudo-observations of the guess, to steady rates measured from few events

_memory = {}


def _merge(acc, b):
    if isinstance(b, dict):
        for k, v in b.items():
            acc[k] = _merge(acc[k], v) if k in acc else json.loads(json.dumps(v))
        return acc
    if isinstance(b, list):
        return [_merge(x, y) for x, y in zip(acc, b)]
    return acc + b


def _average(a, b):
    """Halfway between two rate tables (missing entries: whichever has one)."""
    if a is None or b is None:
        return b if a is None else a
    if isinstance(a, dict):
        return {k: _average(a.get(k), b.get(k)) for k in a.keys() | b.keys()}
    if isinstance(a, list):
        return [(x + y) / 2 for x, y in zip(a, b)]
    return (a + b) / 2


def _rate(num, den, guess):
    return (num + PRIOR * guess) / (den + PRIOR)


def rates_from(beh, cfg):
    g = guess_rates(cfg)
    return {
        "nominate": {a: {b: _rate(*beh["nominate"][a][b], g["nominate"][a][b]) for b in "DMG"} for a in "DMG"},
        "yes": {a: {b: _rate(*beh["yes"][a][b], g["yes"][a][b]) for b in "DMG"} for a in "DMG"},
        "kill_minion": _rate(*beh["kills"], g["kill_minion"]),
        "kill_rank": [_rate(beh["kill_rank"].get(r, 0), sum(beh["kill_rank"].values()), v)
                      for r, v in enumerate(g["kill_rank"])],
        "info": {k: _rate(*beh.get("info", {}).get(k, [0, 0]), v) for k, v in g["info"].items()},
        "info_odd": {k: _rate(*beh.get("info_odd", {}).get(k, [0, 0]), v) for k, v in g["info_odd"].items()},
        "fake_true": {k: _rate(*beh.get("fake", {}).get(k, [0, 0]), v) for k, v in g["fake_true"].items()},
        "evil_kind_T": _rate(*beh.get("evil_kind", [0, 0]), g["evil_kind_T"]),
        "sink": _rate(*beh.get("sink", [0, 0]), g["sink"]),
        # the logic pass's worth: P(the truth looks unexplainable) / P(another world does)
        "logic_penalty": min(_rate(beh.get("logic", [0, 0, 1])[0], beh.get("logic", [0, 0, 1])[2], 0.1)
                             / max(_rate(beh.get("logic", [0, 0, 1])[1], beh.get("logic", [0, 0, 1])[2], 0.7), 1e-3), 1.0),
        "broken_false": {k: _rate(*beh.get("broken_false", {}).get(k, [0, 0]), v)
                         for k, v in g["broken_false"].items()},
        # per speaker: is this one the Drunk? per result of a sober speaker: poisoned that night?
        "drunk_rate": _rate(beh["speakers"][0], beh["speakers"][1], g["drunk_rate"]),
        "poison_rate": _rate(beh["broken"][1], beh["broken"][2] - beh["broken"][0], g["poison_rate"]),
        "mood_scale": (beh["mood"][1] + PRIOR * g["mood_scale"]) / (beh["mood"][0] + PRIOR),
        **{name: {s: _rate(*beh[key][s], g[name][s]) for s in "GE"}
           for name, key in (("late_rates", "late"), ("idle_rates", "idle"))},
        "self_vote_rates": {grp: {s: _rate(*beh["self_vote"][grp][s], g["self_vote_rates"][grp][s]) for s in "GE"}
                            for grp in ("willing", "unwilling")},
        "against_rates": {st: {s: _rate(*beh["against"][st][s], g["against_rates"][st][s]) for s in "GE"}
                          for st in ("day", "end")},
        "rush_rates": {s: _rate(*beh["rush"][s], g["rush_rates"][s]) for s in "GE"},
    }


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
    from .outlook import fit_logistic
    beh, samples = None, []
    for stats in run_games(cfg, games, seed=seed, workers=workers, rates=rates, keep_behaviour=True):
        beh = stats["behaviour"] if beh is None else _merge(beh, stats["behaviour"])
        won = stats["winner"] == "good"
        samples += [(x, won) for x in stats["st_samples"]]
    out = rates_from(beh, cfg)
    if len(samples) >= 50:  # the Storyteller's opinion: P(good wins | what it sees), from these games
        out["st_model"] = fit_logistic(samples)
    return out


def rates_for(cfg, workers=None, seed=987654):
    """The measured rate table for `cfg` (cached)."""
    key = _key(cfg)
    if key in _memory:
        return _memory[key]
    rates = _load().get(key)
    if rates is None:
        rates = _measure(cfg, FIRST_PASS, seed, workers, None)
        for k in range(PASSES):
            rates = _average(rates, _measure(cfg, GAMES, seed + 1 + k, workers, rates))
        _save(key, rates)
    _memory[key] = rates
    return rates
