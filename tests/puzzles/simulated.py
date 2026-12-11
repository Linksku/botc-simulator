"""Puzzles generated from simulated games, where the engine knows the truth - a held-out check of
the exact solver (the stored puzzles were solved while the solver was being written).

At the start of day `cut`: each seat claims what it believes (one playing evil - a Lunatic too -
its bluff); every result so far is said (good players' as they learned them, evil players'
inventions as they made them up), a Gossip's statements, the twins' claim; the deaths are the record's. And what a
complete puzzle would also state: good players' choices that make someone drunk (a Sailor's, an
Innkeeper's, a Courtier's), a Philosopher's choice, and every character change a player was told of
while good, from what it believed it was (a Pit-Hag's; the old Demon charmed into the Snake Charmer). "You" is a player good all
game. The solver must never rule out the true (dealt Demon, dealt Minions) pair."""
import random
from types import SimpleNamespace

import numpy as np

from botc import Config
from botc.characters import REGISTRY, SCRIPTS
from botc.engine import Game
from botc.meta import guess_rates
from botc.solver import Table, statement
from botc.statements import handler


LOG = False  # (True: keep each generated game's play-by-play, for diagnosing a puzzle)


def make(script, n, seed, cut):
    """(Table, truth (dealt Demon, dealt Minions), game) - or None if the game ended before day `cut`."""
    cfg = Config(players=n, script=script)
    g = Game(cfg, random.Random(seed), log=LOG, rates=guess_rates(cfg))
    truth = (next(iter(g.demons), -1), tuple(sorted(x for x in g.minions if REGISTRY[g.char[x]].kind == "M")))  # (dealt
    # Minions - not a Bounty Hunter's evil Townsfolk; -1: no Demon yet, a Summoner's)
    dealt = list(g.char)
    snap = {}
    orig = g.day_abilities

    def day_abilities():  # (as the day begins: before anything's done)
        if g.day == cut:
            snap.update(thinks=list(g.thinks), char=list(g.char), claims=dict(g.record.claims),
                        results={x: list(g.results[x]) for x in range(g.n)}, dw=list(g.record.death_window),
                        night_killed=set(g.record.night_killed), state=dict(g.state), gained=dict(g.gained),
                        drunk=set(g.drunk), plays_evil={x for x in range(g.n) if g.plays_evil(x)},
                        changes=list(g.state.get("all_changes", ())), believed=list(g.state.get("believed_before", ())),
                        gossip={d: list(v) for d, v in g.state.get("gossip_pairs", {}).items()},
                        revivals=list(g.record.revivals), twins=g.state.get("twins_public"),
                        events=[st for st in g.record._facts.values() if st.kind == "Al-Hadikhia"])
            chosen = g.state.get("ah_chosen")  # (last night's three: learned in the night, announced at dawn)
            if chosen is not None and chosen[0] == g.night_no:
                snap["events"].append(statement("Al-Hadikhia", None, chosen[1], True, g.night_no))
        return orig()
    g.day_abilities = day_abilities
    g.play()
    if "thinks" not in snap:
        return None
    unused = [c for c in g.script_chars("T") if c not in snap["char"]]

    def claim(x):
        if x in snap["plays_evil"]:  # (its public claim or bluff - else, if it was good, what it was)
            said = snap["claims"].get(x) or g.bluff_of.get(x)
            if said:
                return said
            return dealt[x] if REGISTRY[dealt[x]].kind in "TO" else unused[x % len(unused)]
        c = snap["char"][x]  # (it knows what it is - a Philosopher, its choice aside - unless it's the Drunk)
        return snap["thinks"][x] if REGISTRY[c].disguised or REGISTRY[c].believes_good else c
    claims = {x: claim(x) for x in range(g.n)}
    sts, by_day = [], set()
    for x in range(g.n):
        for st in snap["results"][x]:
            if st.speaker is not None and handler(st.kind).info:
                sts.append(st)
                if handler(st.kind).by_day:
                    by_day.add(st.id)
    for day, pairs in snap["gossip"].items():
        for speaker, about in pairs:
            if day < cut:
                st = statement("Gossip", speaker, (about,), True, day)
                sts.append(st)
                by_day.add(st.id)
    sts += snap["events"]  # (public events the deaths depend on: an Al-Hadikhia's three)
    if snap["twins"]:  # (the twins said so on day 1)
        a, b = snap["twins"]
        for speaker in (a, b):
            sts.append(statement("Evil Twin", speaker, (a, b), True, 1))
            by_day.add(sts[-1].id)
    deaths = [(x, int(w - 0.5), x in snap["night_killed"]) for x, w in enumerate(snap["dw"]) if np.isfinite(w)]
    deaths += [(x, int(w - 0.5), by_night) for x, w, by_night, _ in snap["revivals"]]  # (seen dead, then back)
    revived = [(x, night) for x, _, _, night in snap["revivals"]]
    evil0 = {truth[0], *truth[1]} - {-1}
    hints, taken = [], {}

    def hint(night, holder, char, prob, target=None, target_char=None, unless=None, kind_of=None):
        hints.append({"night": night, "holder": holder, "char": char, "prob": prob, "target": target,
                      "target_char": target_char, "unless_townsfolk": unless,
                      "kind_of": target if kind_of is None else kind_of})
    for x in range(g.n):
        if x in snap["plays_evil"]:
            continue
        for night in range(1, cut + 1):
            t = snap["state"].get(("Sailor", x, night))
            if t is not None and snap["thinks"][x] == "Sailor":
                hint(night, x, "Sailor", 0.85, target=t, unless=0.1)
                hint(night, x, "Sailor", 0.15, target=x, unless=0.9, kind_of=t)
            for t in snap["state"].get(("Innkeeper", x, night), ()):
                hint(night, x, "Innkeeper", 0.5, target=t)
        court = snap["state"].get(("Courtier", x))
        if court is not None and court[0] <= cut:
            for night in range(court[0], court[0] + 3):
                hint(night, x, "Courtier", 1.0, target_char=court[1])
        if x in snap["gained"]:
            taken.setdefault(snap["gained"][x], 1)
        elif REGISTRY[snap["char"][x]].gains_abilities and snap["thinks"][x] != snap["char"][x]:
            taken.setdefault(snap["thinks"][x], 1)  # (a Philosopher drunk as it chose: it says what it took)
    told = [(t, x, said, now) for (t, x, was, now), said in zip(snap["changes"], snap["believed"])  # (good right after it - or now, a charmed Demon - so told and said)
            if was != now and t <= cut and not (REGISTRY[now].disguised or REGISTRY[now].believes_good)  # (not told)
            and ((REGISTRY[now].kind in "TO" and (x not in evil0 or x not in snap["plays_evil"]))
                 or (REGISTRY[was].kind == "D" and REGISTRY[now].takes_demonhood))]
    rec = SimpleNamespace(drunk_hints=hints, abilities_taken=taken, night_killed=snap["night_killed"], meta=None,
                          death_window=np.array(snap["dw"]), claims=claims, _facts={}, changes=told,
                          revivals=snap["revivals"])
    you = next((x for x in range(g.n) if x not in snap["plays_evil"] and x not in snap["drunk"] and x not in evil0), None)
    table = Table(script=list(SCRIPTS[script]), n=g.n, claims=claims, statements=sts, deaths=deaths, me=you,
                  day_results=by_day, minions=cfg.minions, rec=rec, changes=told, revived=revived)
    return table, truth, g
