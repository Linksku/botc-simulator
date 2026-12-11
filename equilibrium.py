"""Strategy equilibrium, first pass: evil's strategy settings against a town calibrated to the default play.

For each evil setting, the same deals are played with it at 0 and at 1, the town's picture of how each side behaves
frozen at the calibrated default. Two questions per setting:
  detector  does moving the setting change any behaviour the town measures (calibrate.rates_from's counts)? If nothing
            moves, the town can't see the strategy, so no amount of recalibration will ever counter it.
  payoff    does evil win more at 0 or at 1 than at the default, on the same deals? Paired: only deals whose winner
            differs between the two runs carry information.
The default is also played twice, to check that the same deal gives the same game (the pairing depends on it).

Usage: python3 equilibrium.py [games per option, a multiple of 25]
"""
import math
import sys
from dataclasses import asdict, replace

from botc import calibrate, sim
from botc.config import Config

# (minion_random_claim is left out: the town's claim model reads it from the config instead of measuring it, so there
# is no frozen detector to test it against - and at 0 that model takes log(0))
SETTINGS = ["minion_shield", "evil_info_bluff", "evil_defend", "starpass_threat", "imp_frame", "evil_fake_slay",
            "evil_logic"]
SEED = 4242


def leaves(beh, path=()):
    """Every rate in a behaviour table as [count, out of], by path. Three shapes hold rates: [count, opportunities];
    [a, b, total] (each of a, b out of total: the logic check's morning counts); and {outcome: count} (each outcome out
    of the sum: which-ranked target the Demon kills). [float, int] pairs (the mood's running sum) aren't rates."""
    if isinstance(beh, dict) and beh and all(isinstance(v, int) for v in beh.values()):
        total = sum(beh.values())
        for k, v in beh.items():
            yield "/".join(path + (str(k),)), [v, total]
    elif isinstance(beh, dict):
        for k, v in beh.items():
            yield from leaves(v, path + (str(k),))
    elif isinstance(beh, list) and len(beh) in (2, 3) and all(isinstance(x, int) for x in beh):
        for i, x in enumerate(beh[:-1]):
            if 0 <= x <= beh[-1]:
                yield "/".join(path + ((str(i),) if len(beh) == 3 else ())), [x, beh[-1]]


def merged(results):
    acc = None
    for r in results:
        acc = r["behaviour"] if acc is None else calibrate._merge(acc, r["behaviour"])
    return acc


def moved(beh0, beh1, top=2):
    """The measured rates that differ most between two runs: (|z|, path, rate0, rate1, n0, n1)."""
    a, b = dict(leaves(beh0)), dict(leaves(beh1))
    out = []
    for k in a.keys() & b.keys():
        (x0, n0), (x1, n1) = a[k], b[k]
        if n0 < 5 or n1 < 5:
            continue
        p = (x0 + x1) / (n0 + n1)
        if p <= 0 or p >= 1:
            continue
        z = (x1 / n1 - x0 / n0) / math.sqrt(p * (1 - p) * (1 / n0 + 1 / n1))
        out.append((abs(z), k, x0 / n0, x1 / n1, n0, n1))
    return sorted(out, reverse=True)[:top]


def paired(base, arm):
    """Evil's gain over base on the same deals, its standard error, and how many deals changed winner."""
    up = sum(b["winner"] == "good" and a["winner"] != "good" for b, a in zip(base, arm))
    down = sum(b["winner"] != "good" and a["winner"] == "good" for b, a in zip(base, arm))
    n = len(base)
    return (up - down) / n, math.sqrt(up + down) / n, up + down


def main(games):
    base = Config()
    rates = calibrate.rates_for(base)
    arms = [("default", None, base), ("default again", None, base)]
    for s in SETTINGS:
        for v in (0.0, 1.0):
            cfg = replace(base, **{s: v})
            cfg.validate()
            arms.append((s, v, cfg))
    chunks = games // sim.CHUNK
    tasks = [(asdict(cfg), SEED * 1_000_003 + i, sim.CHUNK, rates, True) for _, _, cfg in arms for i in range(chunks)]
    out = sim._pool(4).map(sim._run_chunk, tasks)
    res = [[g for c in out[k * chunks:(k + 1) * chunks] for g in c] for k in range(len(arms))]

    d0, d1 = res[0], res[1]
    same = sum(a["winner"] == b["winner"] and a["days"] == b["days"] for a, b in zip(d0, d1))
    print(f"{games} games per option. Same deal, same game (default played twice): {same}/{games}")
    evil0 = 1 - sum(r["winner"] == "good" for r in d0) / games
    print(f"default: evil wins {evil0:.0%}\n")
    print(f"{'setting':22} {'value':>5} {'evil':>5} {'gain vs default':>16} {'deals changed':>14}  biggest change in what the town measures, 0 vs 1")
    for k, (s, v, cfg) in enumerate(arms[2:], 2):
        gain, se, changed = paired(d0, res[k])
        evil = 1 - sum(r["winner"] == "good" for r in res[k]) / games
        line = f"{s:22} {v:>5.1f} {evil:>5.0%} {gain:>+9.0%} ± {se:<4.0%} {changed:>10}/{games}"
        if v == 1.0:
            mv = moved(merged(res[k - 1]), merged(res[k]))
            line += "  " + "; ".join(f"{p} {r0:.2f}->{r1:.2f} (z {z:.1f}, n {n0}/{n1})" for z, p, r0, r1, n0, n1 in mv)
        print(line)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 25)
