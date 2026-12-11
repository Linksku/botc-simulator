"""Run a battery of experiments and write results/RESULTS.md (+ results.json).

    python experiments.py              # ~500 games per cell, ~4 minutes (less once calibration is cached)
    python experiments.py --runs 200   # quick pass

Keep the whole battery under ~5 minutes on a cold calibration cache: trim cells or runs
rather than letting it grow. Validate model changes with small runs (and tests/) first.
"""
import argparse
import json
import os
import time

from werewolf import Config, run_many
from werewolf.sim import FLOAT_STATS

BASE = Config()

COLNAMES = {
    "village_win": "village win",
    "lynch_accuracy": "lynch accuracy",
    "first_lynch_accuracy": "day-1 lynch acc.",
    "avg_days": "avg days",
    "seer_claim_rate": "seer claims",
    "counterclaim_rate": "counter-claimed",
    "seer_night_killed": "seer night-killed",
    "doctor_saves_per_game": "doctor saves/game",
    "hunter_hit_rate": "hunter hits wolf",
    "bait_night_killed": "bait night-killed",
    "wolf_role_claims_per_game": "wolf role-claims/game",
    "wolf_role_escape_rate": "role-claiming wolf survives vote",
    "seer_outed_to_wolf": "seer whispered to a wolf",
    "relays_per_game": "whispers relayed/game",
    "seer_lynched": "real seer lynched",
    "seer_claimants": "seer claimants",
    "seer_doubt": "room doubts real seer",
    "fake_seer_lynched": "fake seer lynched",
    "both_seers_public": "both claims public",
    "first_out_seer_lynched": "seer lynched first",
    "first_out_seer_killed": "seer night-killed first",
    "first_out_fake": "fake dies first",
}
DEFAULT_COLS = ["village_win", "lynch_accuracy", "avg_days"]


def fmt(col, v):
    if v != v:  # nan
        return "-"
    return f"{v:.2f}" if col in FLOAT_STATS else f"{v:.0%}"


class Report:
    def __init__(self, runs):
        self.runs = runs
        self.md = []
        self.data = {}
        self.t0 = time.time()

    def run(self, cfg, runs=None, calibrated=True):
        return run_many(cfg, runs or self.runs, seed=1, calibrated=calibrated)

    def section(self, title, blurb=""):
        print(f"[{time.time() - self.t0:5.0f}s] {title}", flush=True)
        self.md += [f"### {title}", ""] + ([blurb, ""] if blurb else [])

    def heading(self, title):
        self.md += [f"## {title}", ""]

    def table(self, header, rows):
        self.md.append("| " + " | ".join(header) + " |")
        self.md.append("|" + "---|" * len(header))
        for r in rows:
            self.md.append("| " + " | ".join(str(c) for c in r) + " |")
        self.md.append("")

    def sweep(self, key, title, param, values, blurb="", base=BASE, cols=DEFAULT_COLS):
        """1-D sweep: one row per value."""
        self.section(title, blurb)
        rows, out = [], {}
        for v in values:
            s = self.run(base.replace(**{param: v}))
            out[str(v)] = s
            rows.append([v] + [fmt(c, s[c]) for c in cols])
        self.table([param] + [COLNAMES[c] for c in cols], rows)
        self.data[key] = out

    def grid(self, key, title, p_row, rows, p_col, cols, blurb="", base=BASE, runs=None):
        """2-D sweep of village win rate."""
        self.section(title, blurb)
        out, table = {}, []
        for r in rows:
            line = [f"**{r}**"]
            for c in cols:
                try:
                    cfg = base.replace(**{p_row: r, p_col: c})
                except ValueError:
                    line.append("")
                    continue
                s = self.run(cfg, runs)
                out[f"{r},{c}"] = s
                line.append(fmt("village_win", s["village_win"]))
            table.append(line)
        self.table([f"{p_row} \\ {p_col}"] + [str(c) for c in cols], table)
        self.data[key] = out

    def variants(self, key, title, variants, blurb="", cols=DEFAULT_COLS):
        """Named configurations compared side by side."""
        self.section(title, blurb)
        rows, out = [], {}
        for name, cfg, *opts in variants:
            s = self.run(cfg, **(opts[0] if opts else {}))
            out[name] = s
            rows.append([name] + [fmt(c, s[c]) for c in cols])
        self.table(["variant"] + [COLNAMES[c] for c in cols], rows)
        self.data[key] = out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=500)
    ap.add_argument("--out", default="results")
    args = ap.parse_args()
    R = Report(args.runs)
    b = BASE

    R.heading("Setup")
    R.section("Baseline", f"Default settings: {b.setup_str()}.")
    s = R.run(b, args.runs * 4)
    R.data["baseline"] = s
    R.table(["stat", "value"], [[COLNAMES[k], fmt(k, s[k])] for k in COLNAMES if s[k] == s[k]])

    R.grid("balance", "Balance: village win rate by player count and wolf count",
           "players", [8, 9, 10, 12], "wolves", [1, 2, 3, 4],
           "Seer + doctor + villagers, default behaviour. ~50% is a balanced game.",
           runs=max(args.runs // 2, 150))
    R.variants("role_value", "What is each role worth?", [
        ("baseline (seer + doctor)", b),
        ("no seer", b.replace(seer=0)),
        ("no doctor", b.replace(doctor=0)),
        ("+ hunter", b.replace(hunter=1)),
        ("hunter instead of doctor", b.replace(doctor=0, hunter=1)),
    ], "Replacing a power role with a plain villager (same player count).",
        cols=["village_win", "lynch_accuracy", "avg_days", "hunter_hit_rate"])
    R.variants("rules", "Rule variants", [
        ("baseline", b),
        ("roles hidden on death", b.replace(reveal_roles=False)),
        ("no first-night kill", b.replace(first_night_kill=False)),
        ("start with day", b.replace(start="day")),
        ("lynch needs majority", b.replace(majority=True)),
    ], cols=["village_win", "lynch_accuracy", "first_lynch_accuracy", "avg_days"])

    R.heading("Social cues")
    R.grid("new_x_read", "New players x how well players read people", "new_players", [0, 0.2, 0.5],
           "read_skill", [0, 0.3, 0.6],
           "Experienced players' lies are undetectable (wolf_tell=0). New players are transparent: new wolves "
           "look evil, new villagers look trustworthy (new_tell=1), and they reason less (new_logic=0.4).")
    R.sweep("new_tell", "How transparent new players are", "new_tell", [0, 0.5, 1.0, 2.0],
            base=b.replace(new_players=0.5))
    R.sweep("wolf_tell", "What if experienced liars were detectable?", "wolf_tell", [0, 0.5, 1.0],
            "Research says people spot lies at about chance; this shows what a visible tell would do.",
            base=b.replace(read_skill=0.6))
    R.grid("share_reads", "Sharing reads publicly x read skill", "share_reads", [0, 0.5, 1.0],
           "read_skill", [0.2, 0.6])

    R.heading("Village reasoning")
    R.sweep("logic", "Village logic", "logic", [0, 0.4, 0.8, 1.0],
            "Chance a villager uses full deduction; otherwise they vote on gut (cues, facts, grudges).")
    R.sweep("forget", "Forgetting public info", "forget", [0, 0.2, 0.5, 0.8],
            "Chance each player fails to retain each vote, claimed result and shared read.")
    R.sweep("grudge", "Grudges against your voters", "grudge", [0, 0.2, 0.5, 1.0],
            "Irrational suspicion (log-odds) added against each player who votes for you, doubled for "
            "whoever starts the wagon.")
    R.sweep("herding", "Herding / bandwagoning", "herding", [0, 0.2, 0.5, 0.8])
    lying = b.replace(wolf_fake_claim=1, wolf_preempt_claim=0.5, wolf_private_claim=0.5, wolf_role_claim=1)
    R.sweep("meta", "Village meta-knowledge (with wolves lying a lot)", "meta_knowledge", [0, 0.5, 1.0],
            base=lying, blurb="0 = the village can't tell how wolves behave differently from villagers.")
    R.variants("calibration", "Measured vs guessed meta", [
        ("default game, measured meta", b),
        ("default game, guessed meta", b, {"calibrated": False}),
        ("lying wolves, measured meta", lying),
        ("lying wolves, guessed meta", lying, {"calibrated": False}),
    ], "The village's beliefs about how each side plays, measured from sample games vs a rough guess.")
    R.grid("votes_x_style", "Vote reading x how wolves vote", "vote_reading", [0, 0.2, 1.0],
           "wolf_vote_style", ["mimic", "pack"],
           "'mimic' wolves vote like a villager reading the room; 'pack' wolves push a villager together and "
           "almost never vote a partner - which is what makes votes informative.")
    R.sweep("bus", "Pack wolves bussing a suspected partner", "bus_rate", [0, 0.1, 0.4],
            base=b.replace(wolf_vote_style="pack"))

    R.heading("Claims & information sharing")
    R.variants("seer_strategy", "Seer reveal strategy", [
        (strat, b.replace(seer_strategy=strat)) for strat in ("never", "day1", "on_wolf", "threatened")],
        cols=["village_win", "lynch_accuracy", "seer_claim_rate", "counterclaim_rate", "seer_night_killed"])
    R.sweep("bait", "Villager bait-claims seer on day 1", "villager_bait_claim", [0, 0.5, 1.0],
            "A plain villager claims seer to draw the night kill, stepping down once the real seer claims.",
            cols=["village_win", "lynch_accuracy", "bait_night_killed", "seer_night_killed"])
    R.grid("whispers", "Seer whispering results x wolves whispering seer claims", "seer_whisper", [0, 1.0],
           "wolf_private_claim", [0, 1.0])
    whisper = b.replace(wolf_private_claim=0.5)
    R.sweep("relays", "Repeating whispers publicly (wolves whisper half the days)", "share_info", [0, 0.5, 1.0],
            base=whisper, blurb="The named player confirms or denies. Wolves deny their own whispers "
                                "(wolf_deny_relay=0.7).", cols=["village_win", "lynch_accuracy", "relays_per_game"])
    R.sweep("fake_relays", "Wolves inventing whispers", "wolf_fake_relay", [0, 0.3, 0.6],
            "A wolf says a villager privately claimed seer to them, accusing someone; the villager denies it.",
            cols=["village_win", "lynch_accuracy", "relays_per_game"])
    R.sweep("deny", "Wolves denying their own whispers when repeated", "wolf_deny_relay", [0, 1.0],
            base=whisper.replace(share_info=0.5))
    R.variants("role_claims", "Wolves claiming doctor/hunter (hunter in play)", [
        (f"on the block {w:.0%}, real holder counters {c:.0%}",
         b.replace(hunter=1, wolf_role_claim=w, role_counterclaim=c)) for w in (0, 1.0) for c in (0, 1.0)]
        + [(f"claims on day 1 {p:.0%}", b.replace(hunter=1, wolf_role_preempt=p)) for p in (0.5, 1.0)],
        cols=["village_win", "wolf_role_claims_per_game", "wolf_role_escape_rate", "lynch_accuracy"])
    R.heading("Fake-seer scenarios")
    A = dict(wolf_preempt_claim=1, wolf_team_claim="all")
    B = dict(wolf_private_claim=1, wolf_team_claim="all", wolf_fake_claim=0)
    C = dict(villager_fake_seer=1, wolf_preempt_claim=1, wolf_team_claim="all", seer_strategy="day1")
    R.variants("seer_scenarios", "Seer-claim scenarios", [
        ("baseline", b),
        ("A. all wolves claim seer on day 1", b.replace(**A)),
        ("A. ... as a surprise", b.replace(**A, village_assumes="defaults")),
        ("B. all wolves whisper seer claims to their neighbours", b.replace(**B)),
        ("B. ... as a surprise", b.replace(**B, village_assumes="defaults")),
        ("C. everyone claims seer", b.replace(**C)),
        ("C. ... as a surprise", b.replace(**C, village_assumes="defaults")),
        ("C. ... roles hidden on death", b.replace(**C, reveal_roles=False)),
    ], "Lying villagers' results are random. 'As a surprise' = the village reasons as if everyone "
       "plays the default way (village_assumes=defaults).",
        cols=["village_win", "lynch_accuracy", "first_lynch_accuracy", "seer_lynched", "seer_claimants"])
    one = [("no fake seer", dict(wolf_fake_claim=0))] + [
        (f"{label}, names a partner {bus:.0%}{surprise}",
         dict(kw, wolf_seer_bus=bus, village_assumes="defaults" if surprise else "actual"))
        for label, kw in (("counter-claims", dict(wolf_fake_claim=1)),
                          ("claims first", dict(wolf_fake_claim=0, wolf_preempt_claim=1)))
        for bus in (0, 1) for surprise in ("", " (surprise)")]
    R.variants("one_fake_seer", "One wolf fake-claims seer, sometimes naming a partner", [
        (name, b.replace(**kw)) for name, kw in one],
        "'Counter-claims' answers the real seer's claim; 'claims first' claims on day 1 before anyone. "
        "'Room doubts real seer' = the public's P(real seer is a wolf) while a wolf contests them.",
        cols=["village_win", "seer_doubt", "seer_lynched", "fake_seer_lynched"])
    R.sweep("fake_lie", "How much a fake seer lies (claims first on day 1)", "wolf_fake_lie", [0, 0.5, 1.0],
            base=b.replace(wolf_preempt_claim=1),
            blurb="0 = after the opening accusation it only clears real villagers; 1 = only accusations "
                  "of villagers and clears of partners.",
            cols=["village_win", "seer_doubt", "seer_lynched", "fake_seer_lynched"])

    whisper_table = dict(seer_strategy="never", seer_whisper=1, wolf_private_claim=1, wolf_fake_claim=0,
                         wolf_deny_relay=0, wolf_spare_seer=1, share_info=0.3, seer_check="random",
                         seer_whisper_to="neighbours", wolf_fake_lie=0.5, wolf_lie_accuse=0.67)
    nothing = dict(wolf_tell=0, wolf_tell_spread=0, read_skill=0, share_reads=0, vote_reading=0,
                   reveal_roles=False, last_words=0)
    R.variants("whisper_seers", "A seer and one fake seer, both only whispering", [
        ("check anyone, tell both neighbours", b.replace(**whisper_table)),
        ("check a neighbour, tell them if good", b.replace(**{**whisper_table, "seer_check": "neighbour",
                                                              "seer_whisper_to": "cleared"})),
        ("check anyone, tell both neighbours; nothing checkable", b.replace(**whisper_table, **nothing)),
    ], "Both 'seers' whisper their results every day and never claim publicly; listeners repeat whispers "
       "30% of the time and the fake stands by its story. The fake copies the seer's habits and accusation "
       "rate, accuses its rival, and the wolves never kill anyone it accused. 'Nothing checkable' = no "
       "demeanor reads, no vote reading, roles hidden on death. 'First' columns: of games where one of the "
       "two died, which went first.",
        cols=["village_win", "both_seers_public", "first_out_seer_lynched", "first_out_seer_killed",
              "first_out_fake", "seer_doubt"])

    R.heading("Wolves")
    R.sweep("wolf_logic", "Wolf logic", "wolf_logic", [0, 0.5, 1.0],
            "How often wolves make the strategic kill/vote instead of a random one.")
    R.variants("wolf_kill", "Who the wolves kill", [
        (mode, b.replace(wolf_kill=mode)) for mode in ("outed_roles", "dangerous", "trusted", "random")],
        cols=["village_win", "seer_night_killed", "doctor_saves_per_game"])
    R.variants("archetypes", "Table archetypes", [
        ("default table", b),
        ("perfect logicians, can't read people", b.replace(logic=1, read_skill=0, herding=0)),
        ("vibes players", b.replace(logic=0.3, read_skill=0.7, vote_reading=0, trust=0.3)),
        ("sheep", b.replace(herding=0.7)),
        ("chatty table", b.replace(share_reads=1, share_info=1, last_words=1, seer_whisper=0.5)),
        ("forgetful, grudge-holding table", b.replace(forget=0.5, grudge=0.7)),
        ("casual table vs pro wolves", b.replace(logic=0.5, read_skill=0.25, wolf_logic=1)),
        ("pro table vs casual wolves", b.replace(logic=1, read_skill=0.6, vote_reading=0.6, forget=0,
                                                 wolf_logic=0.4, wolf_vote_style="pack")),
    ])

    os.makedirs(args.out, exist_ok=True)
    elapsed = time.time() - R.t0
    header = ["# Werewolf simulation results", "",
              f"Generated by `experiments.py` with {args.runs} games per cell "
              f"(95% CI about ±{1.96 * (0.25 / args.runs) ** 0.5:.0%} at 50%) in {elapsed:.0f}s. "
              f"Every experiment changes one or two things from the defaults "
              f"({b.setup_str()}); run `python -m werewolf --help` to see them.", ""]
    with open(os.path.join(args.out, "RESULTS.md"), "w") as f:
        f.write("\n".join(header + R.md))
    with open(os.path.join(args.out, "results.json"), "w") as f:
        json.dump(R.data, f, indent=1)
    print(f"done in {elapsed:.0f}s -> {args.out}/RESULTS.md")


if __name__ == "__main__":
    main()
