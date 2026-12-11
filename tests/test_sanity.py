"""Sanity and leak checks. Run: python -m tests.test_sanity  (from the project root)"""
import json
import math
import random
import sys

from werewolf import Config, run_many
from werewolf.game import Game
from werewolf.sim import run_games

# Every information source switched off: no power roles, no tells, no reads, wolves never claim.
NO_INFO = Config(seer=0, doctor=0, wolf_tell=0, wolf_tell_spread=0, read_skill=0, share_reads=0,
                 vote_reading=0, grudge=0, wolf_fake_claim=0, wolf_role_claim=0, last_words=0)


def check(name, ok, detail):
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
    return ok


def test_no_info_no_edge():
    """With nothing to go on, day-1 lynches can't beat picking at random (wolves vote as a
    bloc for a villager, so they should do worse)."""
    s = run_many(NO_INFO, 2000, seed=11)
    alive = NO_INFO.players - 1                      # after the night-1 kill
    chance = NO_INFO.wolves / alive
    se = math.sqrt(chance * (1 - chance) / 2000)
    return check("no information, no edge", s["first_lynch_accuracy"] <= chance + 3 * se,
                 f"day-1 lynch accuracy {s['first_lynch_accuracy']:.3f} vs chance {chance:.3f}")


def test_no_info_votes_only_bloc():
    """Turning vote reading back on may help (wolves vote as a bloc - real info), but beliefs
    must not see anything else: still no edge before the first vote."""
    s = run_many(NO_INFO.replace(vote_reading=1), 2000, seed=12)
    chance = NO_INFO.wolves / (NO_INFO.players - 1)
    se = math.sqrt(chance * (1 - chance) / 2000)
    return check("vote reading can't help before any votes", s["first_lynch_accuracy"] <= chance + 3 * se,
                 f"day-1 lynch accuracy {s['first_lynch_accuracy']:.3f} vs chance {chance:.3f}")


def test_reproducible():
    a = run_many(Config(), 200, seed=5, workers=1)
    b = run_many(Config(), 200, seed=5, workers=4)
    same = json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)  # NaN-safe comparison
    return check("same seed, any number of workers", same, f"{a['village_win']:.3f} vs {b['village_win']:.3f}")


def test_beliefs_are_distributions():
    """Each player's marginals should sum to the number of wolves and lie in [0, 1]."""
    g = Game(Config(villager_fake_seer=0.5, wolf_preempt_claim=1, wolf_team_claim="all"), random.Random(3))
    g.night()
    g.day_phase()
    worst = 0.0
    for p in g.alive_good():
        b = g.know(p).beliefs()
        worst = max(worst, abs(sum(b) - g.cfg.wolves), max(abs(min(b, default=0)), max(b) - 1, 0))
    return check("beliefs are proper distributions", worst < 1e-6, f"worst error {worst:.2e}")


def test_forgetting_hides_info():
    """Forgetting everything should cost the village; forgetting nothing shouldn't."""
    lo = run_many(Config(forget=0), 1500, seed=7)
    hi = run_many(Config(forget=0.9), 1500, seed=7)
    return check("forgetting public info hurts the village", hi["village_win"] < lo["village_win"],
                 f"forget=0: {lo['village_win']:.3f}, forget=0.9: {hi['village_win']:.3f}")


def test_calibration_is_stable():
    """Re-measuring behaviour with calibrated beliefs shouldn't move the vote rates much
    (calibration runs two passes so behaviour that depends on beliefs has settled)."""
    from werewolf.calibrate import rates_for, rates_from, _merge
    cfg = Config()
    rates = rates_for(cfg)
    beh = None
    for st in run_games(cfg, 400, seed=99, rates=rates, keep_behaviour=True):
        beh = st["behaviour"] if beh is None else _merge(beh, st["behaviour"])
    again = rates_from(beh, cfg)
    # relative drift, but rates under 5% (built from few events) are judged on an absolute scale
    drift = max(abs(rates["vote"][t][c][x] - again["vote"][t][c][x]) / max(rates["vote"][t][c][x], 0.05)
                for t in "WG" for c in ("wolf", "good") for x in ("wagon", "other"))
    return check("calibration roughly a fixed point", drift < 0.25, f"largest relative drift in vote rates {drift:.2f}")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    ok = all([t() for t in tests])
    sys.exit(0 if ok else 1)
