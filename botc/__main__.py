"""Command-line interface: python -m botc --help"""
import argparse
import itertools
import json
import sys
from dataclasses import fields, asdict

from .config import Config
from .sim import run_many, play_one, format_summary
from .calibrate import rates_for


def _bool(s):
    if s.lower() in ("1", "true", "yes", "y", "on"):
        return True
    if s.lower() in ("0", "false", "no", "n", "off"):
        return False
    raise argparse.ArgumentTypeError(f"not a boolean: {s}")


def _caster(f):
    return _bool if f.type in (bool, "bool") else {"int": int, "float": float, "str": str}.get(f.type, f.type)


def build_parser():
    p = argparse.ArgumentParser(
        prog="python -m botc",
        description="Monte-Carlo Blood on the Clocktower simulator (any implemented script: --script; or the bare game structure).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--runs", type=int, default=2000, help="games to simulate per configuration")
    p.add_argument("--seed", type=int, default=0, help="random seed")
    p.add_argument("--workers", type=int, default=None, help="parallel processes (default: all cores)")
    p.add_argument("--verbose", action="store_true", help="print a play-by-play of a single game and exit")
    p.add_argument("--sweep", action="append", default=[], metavar="PARAM=V1,V2,...",
                   help="sweep a parameter; repeat for a grid (e.g. --sweep logic=0,0.5,1 --sweep wolves=1,2,3)")
    p.add_argument("--json", action="store_true", help="output results as JSON")
    p.add_argument("--uncalibrated", action="store_true",
                   help="skip measuring the meta from sample games; the village uses rough guesses")
    titles = {"setup": "setup", "storyteller": "storyteller", "cues": "social cues", "good": "good players",
              "evil": "evil players"}
    groups = {k: p.add_argument_group(v) for k, v in titles.items()}
    for f in fields(Config):
        groups[f.metadata["group"]].add_argument("--" + f.name.replace("_", "-"), dest=f.name, type=_caster(f),
                       default=f.default, choices=f.metadata.get("choices"), help=f.metadata["help"].replace("%", "%%"))
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    base = {f.name: getattr(args, f.name) for f in fields(Config)}
    try:
        cfg = Config(**base).validate()
    except ValueError as e:
        sys.exit(f"error: {e}")

    if args.verbose:
        rates = None if args.uncalibrated else rates_for(cfg, workers=args.workers)
        _, logs = play_one(cfg, args.seed, log=True, rates=rates)
        print("\n".join(logs))
        return

    casters = {f.name: _caster(f) for f in fields(Config)}
    axes = []
    for s in args.sweep:
        name, _, vals = s.partition("=")
        name = name.strip().replace("-", "_")
        if name not in casters:
            sys.exit(f"error: unknown parameter '{name}'")
        axes.append((name, [casters[name](v) for v in vals.split(",")]))

    rows = []
    for combo in itertools.product(*[vals for _, vals in axes]) if axes else [()]:
        overrides = {name: v for (name, _), v in zip(axes, combo)}
        try:
            c = cfg.replace(**overrides)
        except ValueError as e:
            print(f"skipping {overrides}: {e}", file=sys.stderr)
            continue
        summary = run_many(c, args.runs, seed=args.seed, workers=args.workers, calibrated=not args.uncalibrated)
        rows.append({"params": overrides, "summary": summary})
        if not args.json:
            if axes:
                print("  ".join(f"{k}={v}" for k, v in overrides.items())
                      + f"  ->  good {summary['good_win']:.1%} (±{summary['ci95']:.1%})"
                      + f", executions hit demon {summary['execution_hits_demon']:.1%}, {summary['avg_days']:.1f} days")
            else:
                print(cfg.setup_str())
                print(format_summary(summary))

    if args.json:
        print(json.dumps({"config": asdict(cfg), "results": rows}, indent=2))


if __name__ == "__main__":
    main()
