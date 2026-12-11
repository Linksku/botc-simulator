"""Run many games (in parallel) and aggregate the results."""
import atexit
import math
import os
import random
from dataclasses import asdict
from multiprocessing import Pool

from .calibrate import rates_for
from .config import Config
from .engine import Game

CHUNK = 25  # games per task; fixed, so a seed gives the same results on any number of CPUs
_pools = {}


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
            del stats["st_samples"]
        out.append(stats)
    return out


def _pool(workers):
    if workers not in _pools:
        _pools[workers] = Pool(workers)
        atexit.register(_pools[workers].terminate)
    return _pools[workers]


def run_games(cfg, runs, seed=0, workers=None, rates=None, keep_behaviour=False):
    cfg.validate()
    sizes = [CHUNK] * (runs // CHUNK) + ([runs % CHUNK] if runs % CHUNK else [])
    tasks = [(asdict(cfg), seed * 1_000_003 + i, n, rates, keep_behaviour) for i, n in enumerate(sizes)]
    workers = workers or os.cpu_count() or 1
    if workers == 1 or len(tasks) == 1:
        return [r for t in tasks for r in _run_chunk(t)]
    return [r for chunk in _pool(workers).map(_run_chunk, tasks) for r in chunk]


def run_many(cfg, runs, seed=0, workers=None, calibrated=True):
    rates = rates_for(cfg, workers=workers) if calibrated else None
    return summarize(run_games(cfg, runs, seed, workers, rates))


def _rate(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def summarize(results):
    n = len(results)
    gw = sum(r["winner"] == "good" for r in results) / n
    execs = [x for r in results for x in r["executions"]]
    first = [r["executions"][0] for r in results if r["executions"]]
    return {
        "games": n,
        "good_win": gw,
        "ci95": 1.96 * math.sqrt(gw * (1 - gw) / n),
        "draws": sum(r["winner"] == "draw" for r in results) / n,
        "avg_days": _rate([r["days"] for r in results]),
        "execution_hits_evil": _rate([x != "G" for x in execs]),
        "execution_hits_demon": _rate([x == "D" for x in execs]),
        "first_execution_demon": _rate([x == "D" for x in first]),
        "executions_per_game": _rate([len(r["executions"]) for r in results]),
        "no_execution_days": _rate([r["no_execution_days"] for r in results]),
        "nominations_per_day": _rate([x for r in results for x in r["nominations"]]),
        "ghost_votes_per_game": _rate([r["ghost_votes_used"] for r in results]),
        "final_three": _rate([r["final_three"] for r in results]),
        "minions_night_killed": _rate([r["minions_night_killed"] for r in results]),
        "shields_per_game": _rate([r["shields"] for r in results]),
        "shield_saves_demon": (sum(r["shields_saved"] for r in results) / max(sum(r["shields"] for r in results), 1)
                               if any(r["shields"] for r in results) else float("nan")),
        "first_nominee_survives": _rate([x for r in results for x in r["first_nominee_survived"]]),
        "executed_position": _rate([x for r in results for x in r["executed_position"]]),
        "first_nom_passes": _rate([x for r in results for x in r["first_nom_passed"]]),
        "held_back_per_game": _rate([r["held_back"] for r in results]),
        "ties_broken": _rate([x for r in results for x in r["ties_broken"]]),
        "tied_days_per_game": _rate([r["tied_days"] for r in results]),
        **{f"win_{k}": sum(r.get("win_reason") == k for r in results) / n
           for k in ("demon dead", "slayer", "imp suicide", "two left", "no good left", "saint", "mayor")},
        "st_interventions": _rate([r.get("st_interventions", 0) for r in results]),
        "st_good_calls": _rate([r.get("st_good_calls", 0) for r in results]),
        "poisonings": _rate([r.get("poisonings", 0) for r in results]),
        "night_saves": _rate([r.get("night_saves", 0) for r in results]),
        "starpasses": _rate([r.get("starpasses", 0) for r in results]),
        "scarlet_woman": _rate([r.get("scarlet_woman", 0) for r in results]),
        "slayer_kills": _rate([r.get("slayer_kills", 0) for r in results]),
        "virgin_executions": _rate([r.get("virgin_executions", 0) for r in results]),
        "mayor_bounces": _rate([r.get("mayor_bounces", 0) for r in results]),
        "explained_noms_executed": _rate([e for r in results for why, e, _ in r["good_nominations"] if why]),
        "unexplained_noms_executed": _rate([e for r in results for why, e, _ in r["good_nominations"] if not why]),
    }


LABELS = {
    "good_win": "Good win rate",
    "avg_days": "Average game length (days)",
    "executions_per_game": "Executions per game",
    "execution_hits_evil": "Executions that hit evil",
    "execution_hits_demon": "Executions that hit the demon",
    "first_execution_demon": "First execution is the demon",
    "no_execution_days": "Days with no execution per game",
    "nominations_per_day": "Nominations per day",
    "ghost_votes_per_game": "Ghost votes used per game",
    "final_three": "Games reaching the final three",
    "minions_night_killed": "Minions killed at night per game",
    "shields_per_game": "Minion shields of the demon per game",
    "shield_saves_demon": "...demon survives that day",
    "first_nominee_survives": "First nominee of the day survives",
    "executed_position": "When the execution's nomination came (0-1)",
    "first_nom_passes": "First nomination of the day passes",
    "held_back_per_game": "Votes held back (already enough) per game",
    "ties_broken": "Mid-vote ties that get broken",
    "tied_days_per_game": "Days ending in a tie (no execution)",
    "explained_noms_executed": "Good nominations with a reason: executed",
    "unexplained_noms_executed": "Good nominations without one: executed",
    "win_demon dead": "Good wins: Demon executed",
    "win_slayer": "Good wins: Slayer shot",
    "win_mayor": "Good wins: Mayor",
    "win_two left": "Evil wins: two left",
    "win_no good left": "Evil wins: no good player left",
    "win_saint": "Evil wins: Saint executed",
    "st_interventions": "Storyteller evil-leaning calls per game",
    "st_good_calls": "Storyteller good-helping calls per game",
    "poisonings": "Poisonings per game",
    "night_saves": "Monk/Soldier saves per game",
    "mayor_bounces": "Mayor bounces per game",
    "starpasses": "Imp starpasses per game",
    "scarlet_woman": "Scarlet Woman takeovers per game",
    "slayer_kills": "Slayer kills per game",
    "virgin_executions": "Virgin executions per game",
    "draws": "Draws (hit day cap)",
}
FLOAT_STATS = {"avg_days", "executions_per_game", "no_execution_days", "nominations_per_day",
               "ghost_votes_per_game", "minions_night_killed", "shields_per_game", "executed_position",
               "held_back_per_game", "tied_days_per_game", "st_interventions", "st_good_calls", "poisonings", "night_saves",
               "starpasses", "scarlet_woman", "slayer_kills", "virgin_executions", "mayor_bounces"}


def format_summary(s):
    lines = []
    for k, label in LABELS.items():
        v = s[k]
        if isinstance(v, float) and math.isnan(v):
            continue
        if k == "good_win":
            lines.append(f"  {label:<34} {v:6.1%}  (±{s['ci95']:.1%}, n={s['games']})")
        elif k in FLOAT_STATS:
            lines.append(f"  {label:<34} {v:6.2f}")
        else:
            lines.append(f"  {label:<34} {v:6.1%}")
    return "\n".join(lines)
