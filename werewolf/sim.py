"""Run many games (in parallel) and aggregate the results."""
import atexit
import math
import os
import random
from dataclasses import asdict
from multiprocessing import Pool

from .config import Config
from .calibrate import rates_for
from .game import Game


def play_one(cfg, seed, log=False, rates=None):
    g = Game(cfg, random.Random(seed), log=log, rates=rates)
    stats = g.play()
    return stats, g.logs


def _run_chunk(args):
    cfg_dict, seed, count, rates, keep_behaviour = args
    cfg = Config(**cfg_dict)
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        stats = play_one(cfg, rng.getrandbits(64), rates=rates)[0]
        if not keep_behaviour:
            del stats["behaviour"]
        out.append(stats)
    return out


CHUNK = 25  # games per task; fixed, so a seed gives the same results on any number of CPUs
_pools = {}


def _pool(workers):
    if workers not in _pools:
        _pools[workers] = Pool(workers)
        atexit.register(_pools[workers].terminate)
    return _pools[workers]


def run_games(cfg, runs, seed=0, workers=None, rates=None, keep_behaviour=False):
    """Play `runs` games of `cfg` across worker processes; returns each game's stats."""
    cfg.validate()
    sizes = [CHUNK] * (runs // CHUNK) + ([runs % CHUNK] if runs % CHUNK else [])
    tasks = [(asdict(cfg), seed * 1_000_003 + i, n, rates, keep_behaviour) for i, n in enumerate(sizes)]
    workers = workers or os.cpu_count() or 1
    if workers == 1 or len(tasks) == 1:
        return [r for t in tasks for r in _run_chunk(t)]
    return [r for chunk in _pool(workers).map(_run_chunk, tasks) for r in chunk]


def run_many(cfg, runs, seed=0, workers=None, calibrated=True):
    """Play `runs` games of `cfg` and summarize them. With `calibrated`, the village's beliefs
    about the meta are first measured from sample games (see calibrate.py)."""
    rates = rates_for(cfg, workers=workers) if calibrated else None
    return summarize(run_games(cfg, runs, seed, workers, rates))


def _rate(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def summarize(results):
    n = len(results)
    vw = sum(r["winner"] == "village" for r in results) / n
    lynches = [x for r in results for x in r["lynches"]]
    day1 = [r["lynches"][0] for r in results if r["lynches"]]
    claimed = [r for r in results if r["seer_claim_day"] is not None]
    shots = [x for r in results for x in r["hunter_shots"]]
    return {
        "games": n,
        "village_win": vw,
        "ci95": 1.96 * math.sqrt(vw * (1 - vw) / n),
        "draws": sum(r["winner"] == "draw" for r in results) / n,
        "avg_days": _rate([r["days"] for r in results]),
        "lynch_accuracy": _rate(lynches),
        "first_lynch_accuracy": _rate(day1),
        "seer_claim_rate": len(claimed) / n,
        "counterclaim_rate": _rate([r["counterclaimed"] for r in claimed]),
        "seer_night_killed": _rate([r["seer_night_killed"] for r in results]),
        "doctor_saves_per_game": _rate([r["doctor_saves"] for r in results]),
        "hunter_hit_rate": _rate(shots),
        "no_lynch_days_per_game": _rate([r["no_lynch_days"] for r in results]),
        "bait_night_killed": _rate([r["bait_night_killed"] for r in results if r["bait_claimed"]]),
        "wolf_role_claims_per_game": _rate([r["wolf_role_claims"] for r in results]),
        "wolf_role_escape_rate": (sum(r["wolf_role_escapes"] for r in results)
                                  / max(sum(r["wolf_role_claims"] for r in results), 1)
                                  if any(r["wolf_role_claims"] for r in results) else float("nan")),
        "seer_outed_to_wolf": _rate([r["seer_outed_to_wolf"] for r in results]),
        "seer_whispers_per_game": _rate([r["seer_whispers"] for r in results]),
        "wolf_whispers_per_game": _rate([r["wolf_whispers"] for r in results]),
        "relays_per_game": _rate([r["relays"] for r in results]),
        "seer_lynched": _rate([r["seer_lynched"] for r in results]),
        "seer_claimants": _rate([r["seer_claimants"] for r in results]),
        "seer_doubt": _rate([x for r in results for x in r["seer_doubt"]]),
        "both_seers_public": _rate([r["both_seers_public_day"] is not None for r in results]),
        "both_seers_public_day": _rate([r["both_seers_public_day"] for r in results
                                        if r["both_seers_public_day"] is not None]),
        "first_out_seer_lynched": _rate([r["first_out"] == "seer:lynched" for r in results if r["first_out"]]),
        "first_out_seer_killed": _rate([r["first_out"] == "seer:night kill" for r in results if r["first_out"]]),
        "first_out_fake": _rate([r["first_out"].startswith("fake") for r in results if r["first_out"]]),
        "fake_told_seer": _rate([r["fake_told_seer"] for r in results if r["first_out"]]),
        "fake_seer_lynched": _rate([r["fake_seer_lynched"] for r in results if r["fake_seer_existed"]]),
    }


LABELS = {
    "village_win": "Village win rate",
    "avg_days": "Average game length (days)",
    "lynch_accuracy": "Lynches that hit a wolf",
    "first_lynch_accuracy": "First lynch hits a wolf",
    "seer_claim_rate": "Seer claims publicly",
    "counterclaim_rate": "...and gets counter-claimed",
    "seer_night_killed": "Seer killed at night",
    "doctor_saves_per_game": "Doctor saves per game",
    "hunter_hit_rate": "Hunter shots that hit a wolf",
    "no_lynch_days_per_game": "No-lynch days per game",
    "bait_night_killed": "Bait claimer killed at night",
    "wolf_role_claims_per_game": "Wolf role-claims per game",
    "wolf_role_escape_rate": "...that dodge the lynch",
    "seer_whispers_per_game": "Seer whispers per game",
    "seer_outed_to_wolf": "Seer whispered to a wolf",
    "wolf_whispers_per_game": "Wolf whispers per game",
    "relays_per_game": "Whispers relayed per game",
    "seer_lynched": "Real seer lynched",
    "seer_claimants": "Seer claimants (max at once)",
    "seer_doubt": "Room's P(real seer is wolf) while contested",
    "fake_seer_lynched": "Fake seer gets lynched",
    "both_seers_public": "Seer and a fake both public",
    "both_seers_public_day": "...on day",
    "first_out_seer_lynched": "Of seer vs fake: seer lynched first",
    "first_out_seer_killed": "...seer night-killed first",
    "first_out_fake": "...fake dies first",
    "fake_told_seer": "Fake whispered to the real seer",
    "draws": "Draws (hit day cap)",
}
FLOAT_STATS = {"avg_days", "doctor_saves_per_game", "no_lynch_days_per_game", "wolf_role_claims_per_game",
               "wolf_whispers_per_game", "relays_per_game", "seer_claimants",
               "seer_whispers_per_game", "both_seers_public_day"}


def format_summary(s):
    lines = []
    for k, label in LABELS.items():
        v = s[k]
        if isinstance(v, float) and math.isnan(v):
            continue
        if k == "village_win":
            lines.append(f"  {label:<32} {v:6.1%}  (±{s['ci95']:.1%}, n={s['games']})")
        elif k in FLOAT_STATS:
            lines.append(f"  {label:<32} {v:6.2f}")
        else:
            lines.append(f"  {label:<32} {v:6.1%}")
    return "\n".join(lines)
