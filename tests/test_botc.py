"""Rules and leak checks for the Blood on the Clocktower simulator.
Run: python -m tests.test_botc  (from the project root)"""
import json
import math
import random
import re
import sys
from collections import Counter

from botc import Config, run_many
from botc.calibrate import rates_for
from botc.engine import Game

NO_INFO = Config(script="none", evil_tell=0, new_players=0, read_skill=0, share_reads=0, vote_reading=0)


# every script the engine plays (botc/characters SCRIPTS) - but the bare structure ("none")
PLAYED = ("trouble_brewing", "bad_moon_rising", "sects_and_violets", "midnight_oasis", "catfishing", "pies_baking",
          "everyone_can_play", "uncertain_death", "hide_and_seek", "trust", "boozling", "extension_cord",
          "harold_holts_revenge", "a_grimm_chorus", "china_shop", "whose_cult_is_it_anyway", "extras")


def check(name, ok, detail):
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
    return ok


def _games(cfg, n, seed=0):
    rates = rates_for(cfg)
    for i in range(n):
        g = Game(cfg, random.Random(seed + i), log=True, rates=rates)
        g.play()
        yield g


def test_rules():
    """Win conditions, the night-1 rule, and once-a-day nominations, across player counts."""
    problems = Counter()
    games = 0
    for players in (5, 7, 10, 12):
        for g in _games(Config(players=players, script="none"), 60, seed=players * 1000):
            games += 1
            w = g.stats["winner"]
            if w == "good" and g.demon in g.alive:
                problems["good won with the demon alive"] += 1
            if w == "evil" and (g.demon not in g.alive or (len(g.alive) > 2 and g.alive - g.evil)):
                problems["evil won without the end condition"] += 1
            day, nominators, nominees = 0, set(), set()
            for line in g.logs:
                if line.startswith("Night 1") and any("killed in the night" in l for l in
                                                       g.logs[g.logs.index(line) + 1:g.logs.index(line) + 2]):
                    problems["kill on night 1"] += 1
                if line.startswith("Day "):
                    day, nominators, nominees = day + 1, set(), set()
                m = re.match(r"  P(\d+)\(.*?\) nominates P(\d+)\(", line)
                if m:
                    a, b = m.groups()
                    if a in nominators:
                        problems["nominated twice in a day"] += 1
                    if b in nominees:
                        problems["nominated-against twice in a day"] += 1
                    nominators.add(a)
                    nominees.add(b)
            deaths = g.n - len(g.alive)
            if g.stats["ghost_votes_used"] > deaths:
                problems["more ghost votes than dead players"] += 1
    return check("rules hold", not problems, dict(problems) or f"{games} games clean")


def test_no_info_no_edge():
    """With no tells, no reads and no vote reading, day-1 executions can't beat chance."""
    s = run_many(NO_INFO, 1500, seed=11)
    chance = 1 / NO_INFO.players
    se = math.sqrt(chance * (1 - chance) / 1500)
    return check("no information, no edge", s["first_execution_demon"] <= chance + 3 * se,
                 f"first execution hits the demon {s['first_execution_demon']:.3f} vs chance {chance:.3f}")


def test_reproducible():
    a = run_many(Config(players=8), 80, seed=5, workers=1)
    b = run_many(Config(players=8), 80, seed=5, workers=4)
    same = json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    return check("same seed, any number of workers", same, f"{a['good_win']:.3f} vs {b['good_win']:.3f}")



def test_trouble_brewing_rules():
    """Setup and character rules hold across many Trouble Brewing games."""
    from botc.characters import REGISTRY, SCRIPTS
    from botc.config import SETUPS
    KIND = {c: REGISTRY[c].kind for c in REGISTRY}
    TOWNSFOLK = [c for c in SCRIPTS["trouble_brewing"] if KIND[c] == "T"]
    problems = Counter()
    games = 0
    for players in (5, 7, 10):
        cfg = Config(players=players)
        rates = rates_for(cfg)
        for i in range(40):
            g = Game(cfg, random.Random(players * 7919 + i), log=True, rates=rates)
            start_chars = list(g.char)
            t, o, m, _ = SETUPS[players]
            if "Baron" in start_chars:
                t, o = t - 2, o + 2
            kinds = Counter(KIND[c] for c in start_chars)
            if (kinds["T"], kinds["O"], kinds["M"], kinds["D"]) != (t, o, m, 1):
                problems["character counts don't match the setup (with Baron)"] += 1
            if "Drunk" in start_chars:
                believed = g.thinks[start_chars.index("Drunk")]
                if believed not in TOWNSFOLK or believed in start_chars:
                    problems["Drunk believes something other than a not-in-play Townsfolk"] += 1
            if players >= 7 and (len(g.bluffs) != 3 or any(b in start_chars or b == "Drunk" for b in g.bluffs)):
                problems["bad demon bluffs"] += 1
            if players < 7 and g.bluffs:
                problems["bluffs given with fewer than 7 players"] += 1
            g.play()
            games += 1
            if any("Night 1" == l for l in g.logs) and any(
                    l.endswith("(killed in the night).") for l in g.logs[:g.logs.index("Day 1  (alive: %d, evil alive: %d)"
                                                                           % (players, m + 1))]):
                problems["a death on night 1"] += 1
            if g.stats["win_reason"] == "saint" and "Saint" not in start_chars:
                problems["Saint loss without a Saint"] += 1
            if g.stats["win_reason"] == "mayor" and "Mayor" not in start_chars:
                problems["Mayor win without a Mayor"] += 1
            if g.stats["scarlet_woman"] and g.char[g.demon] != "Imp":
                problems["Scarlet Woman took over but isn't the Imp"] += 1
            if g.stats["winner"] == "good" and g.demon in g.alive and g.stats["win_reason"] != "mayor":
                problems["good won with the Demon alive"] += 1
    return check("Trouble Brewing rules hold", not problems, dict(problems) or f"{games} games clean")


def test_rare_storyteller_choices():
    """Choices that are legal but rare, forced: a Recluse dying as the Demon so a Scarlet Woman
    becomes a second Imp - which the
    Storyteller never chooses, unless the Demon comes as several (here the Imp is made to, as
    Legion would): then two Demons, both killing, and good wins only when both are dead."""
    from botc.characters import REGISTRY
    from botc.meta import guess_rates
    problems, seen = Counter(), Counter()
    imp = type(REGISTRY["Imp"])
    for n, many in ((9, False), (9, True), (10, True), (12, True)):
        imp.many_demons = many
        cfg = Config(players=n, st_evil_lean=1.0)
        for i in range(60):
            g = Game(cfg, random.Random(i), rates=guess_rates(cfg))
            st = g.play()
            seen["second Demon (allowed)" if many else "second Demon (not allowed)"] += st["second_demon"] > 0
            living = [x for x in g.alive if g.kind_of(x) == "D"]
            if st["winner"] == "good" and living and st["win_reason"] != "mayor":
                problems["good won with a Demon alive"] += 1
            if st["winner"] == "evil" and not living and len(g.alive) > 2:
                problems["evil won with no Demon"] += 1
            if any(g.kind_of(x) == "D" and x not in g.evil for x in range(g.n)):
                problems["a good Demon"] += 1
    imp.many_demons = False
    if seen["second Demon (not allowed)"]:
        problems["two Demons when the Demon doesn't allow it"] += 1
    ok = not problems and seen["second Demon (allowed)"]
    return check("rare Storyteller choices", ok, dict(problems) or dict(seen))


def test_storyteller_leans_evil():
    """The Storyteller helping evil should lower good's win rate; never helping should raise it."""
    lo = run_many(Config(players=8, st_evil_lean=0, st_balance=0), 400, seed=21)
    hi = run_many(Config(players=8, st_evil_lean=1, st_balance=0), 400, seed=21)
    return check("Storyteller discretion helps evil", hi["good_win"] < lo["good_win"],
                 f"never helps evil: good {lo['good_win']:.3f}, always: good {hi['good_win']:.3f}")


def test_statement_semantics():
    """Each character's fast all-worlds likelihood (sober_vector) agrees with its one-world
    reference (sober), on statements from real games (results about alignment alone: the rest
    are read through the Grimoires)."""
    from botc.abilities import Abilities as Mechanics
    from botc.statements import handler
    made = []
    orig = Mechanics.statement

    def record(self, *a):
        st = orig(self, *a)
        made.append((st, self.ws, dict(self.record.claims)))
        return st
    Mechanics.statement = record
    try:
        cfg = Config(players=8)
        rates = rates_for(cfg)
        for i in range(15):
            Game(cfg, random.Random(i), rates=rates).play()
    finally:
        Mechanics.statement = orig
    bad = Counter()
    for st, ws, claims in made:
        h = handler(st.kind)
        if h.sober_vector(ws, st, claims) is None:
            continue
        ref = [h.sober(st, d, e, ws.n, ws.m, claims) for d, e in zip(ws.demon, ws.evil_sets)]
        if any(abs(a - b) > 1e-9 for a, b in zip(ref, h.sober_vector(ws, st, claims))):
            bad[st.kind] += 1
    kinds = sorted({st.kind for st, _, _ in made})
    return check("statement likelihoods agree", not bad, dict(bad) or f"{len(made)} statements, kinds: {kinds}")


def test_evidence_reasoning():
    """The joint evidence model on hand-made cases: results that can't all be true together
    make their speaker suspect; ones that confirm each other clear both players."""
    from botc.meta import Meta
    from botc.statements import Statement, speaker_ll
    from botc.worlds import BIG, WorldSpace
    cfg = Config(players=7)
    meta, ws = Meta(cfg), WorldSpace.get(7, 1)
    no_demon = [0.0] * 7

    def p_evil(ll, dead=()):
        demon_row = [-BIG if x in dead else 0.0 for x in range(7)]
        return ws.marginals(ws.scores(ll, no_demon, demon_row))[1]

    def ft(pairs):
        return [Statement(i, "Fortune Teller", 0, i, pair, True) for i, pair in enumerate(pairs)]
    disjoint = p_evil(speaker_ll(ws, 0, ft([(1, 2), (3, 4)]), False, {}, meta), dead=(1, 2, 3, 4))
    shared = p_evil(speaker_ll(ws, 0, ft([(1, 2), (2, 3)]), False, {}, meta), dead=(1, 2, 3))
    # results about characters: on hypothetical Grimoires
    import numpy as np
    from botc.characters import REGISTRY, SCRIPTS
    from botc.grimoire import Dealer, results_ll, speaker_parts
    script = [REGISTRY[c] for c in SCRIPTS["trouble_brewing"]]
    ww = Statement(9, "Washerwoman", 0, 0, (1, 2, "Chef"), True, window=1)

    def grim_p_evil(claims):
        G = Dealer(ws, script, claims).deal(np.ones(ws.size), 20000, np.random.default_rng(1))
        G.rates, G.death_window = meta, np.full(7, np.inf)
        lw = G.log_w + results_ll(G, [speaker_parts(G, 0, [ww], False, meta)])
        w = np.exp(lw - lw[np.isfinite(lw)].max())
        w[~np.isfinite(lw)] = 0
        return (w / w.sum()) @ G.evil
    others = grim_p_evil({0: "Washerwoman", 1: "Empath", 2: "Monk", 3: "Chef"})
    matched = grim_p_evil({0: "Washerwoman", 1: "Chef", 2: "Monk"})
    ok = disjoint[0] > shared[0] + 0.1 and others[0] > matched[0] + 0.1 and matched[1] < others[1]
    return check("evidence reasoning", ok,
                 f"FT yes on 2 dead pairs: P(FT evil) disjoint {disjoint[0]:.2f} vs sharing a player {shared[0]:.2f}; "
                 f"Washerwoman whose pair claim other characters (and someone else the Chef) {others[0]:.2f} vs one claims it {matched[0]:.2f} "
                 f"(that one: {matched[1]:.2f})")


def test_regressions():
    """Guards for classes of bug found before: evidence counted twice, results that skip a
    listener, the poison window, poison wearing off too early, calibration that can't see errors."""
    import numpy as np
    from botc.statements import Statement
    problems = []
    cfg = Config(players=10)
    rates = rates_for(cfg)
    g = Game(cfg, random.Random(3), rates=rates)
    good = sorted(set(range(g.n)) - g.evil)
    a, b, c = good[:3]
    nb = g.know(a)

    # a private claim heard twice counts once; two players privately claiming one character
    # makes one of them a liar; once public, the claims count publicly only
    from botc.grimoire import _weigh
    nb.hear_private_claim(b, "Chef")
    v = nb.version
    nb.hear_private_claim(b, "Chef")
    if nb.version != v:
        problems.append("a private claim heard twice counted twice")
    nb.hear_private_claim(c, "Chef")
    p_evil = nb.beliefs()[1]
    if p_evil[b] + p_evil[c] < 0.7:
        problems.append(f"two private claims of one character didn't make a liar ({p_evil[b]:.2f}, {p_evil[c]:.2f})")
    g.record.claims.update({b: "Chef", c: "Chef"})
    g.update_claims()
    g.record._grims = None  # dealt afresh with the claims public (as the next morning)
    G = g.record.grims()
    told = dict(nb.told)
    with_told = _weigh(G, nb)[0]
    nb.told = {}
    without = _weigh(G, nb)[0]
    nb.told = told
    if not np.allclose(with_told, without, equal_nan=True):
        problems.append("a duplicate claim was counted privately and publicly")
    # the public observer hears facts; a speaker knows their own result
    fact = g.statement("Virgin", None, (b, c), False)
    g.announce(fact)
    if fact.id not in g.room.heard:
        problems.append("the public observer missed a fact")
    shot = g.statement("Slayer", a, (c, a), False)
    g.announce(shot)
    if shot.id not in nb.heard:
        problems.append("a speaker didn't learn their own result")
    # results carry the night's poison window: night N's poison covers night N and day N
    g.night_no, g.day = 3, 2
    if g.statement("Empath", a, (b, c), 0).window != 3:
        problems.append("a night result has the wrong poison window")

    # a poisoned Mayor can't win
    for seed in range(400):
        g = Game(cfg, random.Random(seed), rates=rates)
        if "Mayor" not in g.char:
            continue
        mayor = g.char.index("Mayor")
        poisoner = next((x for x in g.evil if g.char[x] == "Poisoner"), None)
        if poisoner is None:
            continue
        g.alive = {mayor, g.demon, poisoner}
        g.poison(mayor, poisoner)
        if g.dusk(None) == "good":
            problems.append("a poisoned Mayor won")
        break
    else:
        problems.append("no game with a Mayor and a Poisoner to test")

    # calibration sees wrong results for every information character (registration happens)
    from botc.calibrate import _merge
    from botc.sim import run_games
    beh = None
    for st in run_games(cfg, 80, seed=4, rates=rates, keep_behaviour=True):
        beh = st["behaviour"] if beh is None else _merge(beh, st["behaviour"])
    wrong = {k: w for k, (w, n) in beh["info"].items()}
    if not any(wrong.get(k, 0) for k in ("Washerwoman", "Librarian", "Investigator")):
        problems.append("Washerwoman/Librarian/Investigator errors are never counted")
    return check("regressions", not problems, problems or "evidence once (private claims, then public), "
                 "every listener, poison window and timing, calibration errors counted")


# each script's filler for rig: a Townsfolk with nothing that could interfere (other test modules add their scripts')
FILLERS = {"bad_moon_rising": "Chambermaid", "sects_and_violets": "Clockmaker"}


def rig(script, n, seats, demon, minions, seed=0):
    """A game of `script` with chosen characters in chosen seats (the rest as dealt): `seats`
    {seat: character}; `demon` and `minions` the evil team. For testing one rule at a time."""
    from botc.meta import guess_rates
    cfg = Config(players=n, script=script)
    g = Game(cfg, random.Random(seed), log=True, rates=guess_rates(cfg))
    filler = FILLERS[script]
    for x in range(n):  # everyone else: a Townsfolk with nothing that could interfere
        g.char[x] = g.thinks[x] = seats.get(x, filler)
    g.drunk = set()
    g.deluded = set()
    g.demons = {demon}
    g.minions = frozenset(minions)
    g.evil = frozenset(minions) | {demon}
    for x in range(n):
        if g.know(x) is None and x not in g.evil:
            g.players[x].know = g.room.copy_for(x)
        g.players[x].know = None if x in g.evil else g.players[x].know
    g.bluff_of = {e: "Fool" for e in g.evil}
    return g


def test_new_mechanics():
    """Bad Moon Rising and Sects & Violets rules, one at a time on rigged seats: surviving
    (Tea Lady, Fool, Sailor, Pacifist, Devil's Advocate, Zombuul), killing (Assassin, Pukka,
    Shabaloth, Po), changing (Pit-Hag, Snake Charmer, Fang Gu, Barber, Goon), information
    (Vortox), and the special wins (Mastermind, Evil Twin, Klutz, Vortox)."""
    problems = []
    BMR, SNV = "bad_moon_rising", "sects_and_violets"
    # Tea Lady: both neighbours good, so they can't die; the Assassin's kill goes through anyway
    g = rig(BMR, 8, {0: "Tea Lady", 1: "Fool", 7: "Sailor", 4: "Zombuul", 5: "Assassin"}, 4, {5})
    g.phase = "night"
    if g.kill(1, "demon", source=4):
        problems.append("a Tea Lady's good neighbour died")
    if not g.kill(1, "ability", source=5, unstoppable=True):
        problems.append("the Assassin's kill was stopped")
    # Fool: the first death doesn't happen, the second does
    g = rig(BMR, 8, {2: "Fool", 4: "Zombuul"}, 4, {5})
    g.phase = "night"
    if g.kill(2, "demon") or not g.kill(2, "demon"):
        problems.append("the Fool didn't survive exactly once")
    # Sailor: can't die sober; drunk, can
    g = rig(BMR, 8, {2: "Sailor", 4: "Zombuul"}, 4, {5})
    g.phase = "night"
    if g.kill(2, "demon"):
        problems.append("a sober Sailor died")
    g.add_effect(2, "drunk", None, until=None, tied=False)
    if not g.kill(2, "demon"):
        problems.append("a drunk Sailor didn't die")
    # Zombuul: the first death only seems one; executing it again ends the game
    g = rig(BMR, 8, {4: "Zombuul"}, 4, {5})
    g.phase = "day"
    g.execute(4)
    if 4 in g.alive or 4 not in g.undead or g.winner:
        problems.append("the Zombuul's first death wasn't a fake")
    g.execute(4)
    if g.winner != "good":
        problems.append("executing the 'dead' Zombuul didn't win")
    # Devil's Advocate: their pick survives tomorrow's execution
    g = rig(BMR, 8, {5: "Devil's Advocate", 4: "Po"}, 4, {5})
    g.state[("advocate", 5)], g.state[("advocate_night", 5)] = 4, g.night_no
    g.phase = "day"
    g.execute(4)
    if 4 not in g.alive or g.winner:
        problems.append("the Devil's Advocate didn't save the executed Demon")
    # Mastermind: the Demon executed - one more day; executing a good player then loses for good
    g = rig(BMR, 8, {5: "Mastermind", 4: "Po", 1: "Fool"}, 4, {5})
    g.phase, g.day = "day", 2
    g.execute(4)
    if g.winner:
        problems.append("the Mastermind didn't give evil another day")
    g.day = 3
    g.state.pop("executed", None)
    g.execute(2)
    if g.winner != "evil":
        problems.append("executing good on the Mastermind's day didn't lose")
    # Evil Twin: good can't win while both live; executing the good twin loses
    g = rig(SNV, 8, {5: "Evil Twin", 4: "No Dashii", 2: "Clockmaker"}, 4, {5})
    g.state["twins"] = (5, 2)
    g.phase = "day"
    g.execute(4)
    if g.winner == "good":
        problems.append("good won with both twins alive")
    g = rig(SNV, 8, {5: "Evil Twin", 4: "No Dashii", 2: "Clockmaker"}, 4, {5})
    g.state["twins"] = (5, 2)
    g.phase = "day"
    g.execute(2)
    if g.winner != "evil":
        problems.append("executing the good twin didn't lose")
    # Snake Charmer: charming the Demon swaps characters and alignments
    g = rig(SNV, 8, {1: "Snake Charmer", 4: "No Dashii"}, 4, {5})
    g.night_no = 2
    g.room.beliefs()
    g.top_suspect = lambda p, cands: 4  # they're sure it's P5
    g.registry["Snake Charmer"].night(g, 1)
    if not (1 in g.demons and 1 in g.evil and 4 not in g.evil and g.char[4] == "Snake Charmer"
            and g.know(4) is not None):
        problems.append("the Snake Charmer's swap went wrong")
    # Fang Gu: killing an Outsider jumps
    g = rig(SNV, 8, {4: "Fang Gu", 2: "Klutz"}, 4, {5})
    g.night_no, g.phase = 2, "night"
    g.registry["Fang Gu"].choose_victim = lambda g_, p, exclude=(): 2
    g.registry["Fang Gu"].act(g, 4)
    del g.registry["Fang Gu"].choose_victim
    if not (2 in g.demons and 2 in g.evil and 4 not in g.alive and g.winner is None):
        problems.append("the Fang Gu didn't jump")
    # Vortox: a Townsfolk's information is false; a day with no execution loses
    g = rig(SNV, 8, {1: "Clockmaker", 4: "Vortox"}, 4, {5})
    g.night_no = 1
    g.registry["Clockmaker"].night(g, 1)
    st = g.results[1][-1]
    if g.registry["Clockmaker"].is_true(g, st):
        problems.append("a Townsfolk got true information with a Vortox alive")
    g.phase, g.day = "day", 1
    g.dusk(None)
    if g.winner != "evil":
        problems.append("a day with no execution didn't lose to the Vortox")
    # Klutz: choosing an evil player loses
    g = rig(SNV, 8, {1: "Klutz", 4: "No Dashii"}, 4, {5})
    g.know(1).beliefs = lambda: ([0.1] * 8, [0.0 if x == 5 else 0.5 for x in range(8)])  # they trust P6 completely
    g.registry["Klutz"].choose(g, 1)
    if g.winner != "evil":
        problems.append("a Klutz choosing evil didn't lose")
    # Witch: a cursed player who nominates dies
    g = rig(SNV, 8, {5: "Witch", 4: "No Dashii"}, 4, {5})
    g.day, g.phase = 2, "day"
    g.state["cursed"] = (1, 2, 5)
    g.nominated(1, 3)
    if 1 in g.alive:
        problems.append("a cursed nominator lived")
    # Goon: the first to choose them is drunk, and the Goon takes their alignment
    g = rig(BMR, 8, {2: "Goon", 4: "Po"}, 4, {5})
    g.night_no = 2
    works = g.chosen(5, 2)
    if works or not g.broken(5) or 2 not in g.evil:
        problems.append("the Goon didn't turn evil and make its chooser drunk")
    # Po: nobody one night, three the next
    g = rig(BMR, 10, {4: "Po"}, 4, {5, 6})
    g.night_no, g.phase = 2, "night"
    g.state["po_charged"] = True
    before = len(g.alive)
    g.registry["Po"].act(g, 4)
    if before - len(g.alive) != 3:
        problems.append(f"a charged Po killed {before - len(g.alive)}, not 3")
    # Pit-Hag: a Minion made the Demon - the old one dies, and the new one doesn't kill too
    g = rig(SNV, 10, {6: "Pit-Hag", 5: "Witch", 4: "No Dashii", 8: "Snake Charmer"}, 4, {5, 6})  # (so it can't become one)
    g.record.claims[8] = "Snake Charmer"  # (and says so: the Pit-Hag knows it's in play)
    g.night_no, g.phase = 2, "night"
    g.cfg.evil_logic = 1.0
    g.room.beliefs = lambda: ([0.9 if x == 4 else 0.01 for x in range(10)], [0.5] * 10)  # the town is onto P5
    g.registry["Pit-Hag"].night(g, 6)
    living = [x for x in g.alive if g.kind_of(x) == "D"]
    if len(living) != 1 or 4 in g.alive or g.registry[g.char[living[0]]].wakes(g, living[0]):
        problems.append("the Pit-Hag's new Demon went wrong")
    # --- edge cases
    # a Zombuul executed at the final 3 (the town's top suspect) seems dead: it looks like the
    # final 2, but the game goes on - so one of the dead is the Demon, and the town keeps to its
    # suspect and executes them again
    g = rig(BMR, 8, {4: "Zombuul"}, 4, {5})
    for x in (0, 3, 5, 6, 7):  # the final 3: P2, P3 and the Zombuul
        g.alive.discard(x)
        g.record.died_not_demon(x, hard=False)
        g.record.death_window[x] = 1.5
    g.record.lean(("suspected", 4), 4, math.log(6))  # (what made the town execute them)
    g.phase, g.day, g.night_no = "day", 4, 4
    g.execute(4)
    if g.winner or 4 not in g.undead:
        problems.append("a Zombuul executed at the final 3 ended the game")
    g.seeming_dead_demon()
    g.room._cache.clear()
    p_demon = g.room.beliefs()[0]
    if max(range(8), key=lambda x: p_demon[x]) != 4:
        problems.append("the town didn't work out that the 'dead' Zombuul is the Demon")
    g.execute(4)
    if g.winner != "good":
        problems.append("executing the seemingly dead Zombuul again didn't win")
    # the twins as the final two (the Demon dead): evil wins
    g = rig(SNV, 8, {5: "Evil Twin", 4: "No Dashii", 2: "Clockmaker"}, 4, {5})
    g.state["twins"] = (5, 2)
    g.alive = {2, 4, 5}
    g.phase = "day"
    g.execute(4)
    if g.winner != "evil":
        problems.append(f"twins as the final two: {g.winner}")
    # the Assassin assassinating the Goon: the Goon turns evil, and dies anyway
    g = rig(BMR, 8, {2: "Goon", 5: "Assassin", 4: "Po"}, 4, {5})
    g.night_no, g.phase = 3, "night"
    g.alive = {1, 2, 4, 5}  # late: the Assassin uses it
    g.evil_kill_choice = lambda p, exclude=(): 2
    g.cfg.evil_logic = 1.0
    g.registry["Assassin"].night(g, 5)
    if 2 not in g.evil or 2 in g.alive:
        problems.append("an assassinated Goon didn't turn evil and die")
    # a Snake Charmer's swap: the Minions don't know - the Pit-Hag still thinks the old Demon is
    # theirs; turning the new Demon into anything else ends the game
    g = rig(SNV, 10, {1: "Snake Charmer", 4: "No Dashii", 6: "Pit-Hag"}, 4, {5, 6})
    g.night_no, g.phase = 2, "night"
    g.alive = {0, 1, 2, 3, 4, 5}  # (late: the Snake Charmer goes for its top suspect)
    g.top_suspect = lambda p, cands: 4
    g.registry["Snake Charmer"].night(g, 1)
    if g.demon_of(6) != 4 or 1 in g.teammates(6) or g.teammates(1) != frozenset([1]):
        problems.append("the Minions learned of the Snake Charmer's swap")
    g.change(1, "Klutz")
    if g.over() != "good":
        problems.append("turning the new Demon into a non-Demon didn't end the game")
    # the Savant: one true, one false - under a Vortox, both false
    from botc.characters.info import _claim_holds
    for demon, want in (("No Dashii", 1), ("Vortox", 0)):
        g = rig(SNV, 10, {1: "Savant", 4: demon}, 4, {5, 6})
        g.day = 4
        for _ in range(5):
            n_true = sum(_claim_holds(c, g.demon, g.evil, g.char, g.n) for c in g.registry["Savant"].pair(g, 1))
            if n_true != want:
                problems.append(f"a Savant with a {demon} got {n_true} true statements")
                break
    # a publicly known alignment change re-reads what was said before it: the old Demon's results
    # are dropped (made up), the new Demon's kept as facts (said while good)
    from botc.statements import Statement
    g = rig(SNV, 10, {1: "Snake Charmer", 4: "No Dashii"}, 4, {5, 6})
    nb = g.know(2)
    old = Statement(900, "Dreamer", 4, 1, (3, "Oracle", "Vortox"), True, window=1)
    honest = Statement(901, "Snake Charmer", 1, 1, (6,), False, window=1)
    nb.hear_statement(old)
    nb.hear_statement(honest)
    nb.re_read(4, 2, was_good=False)
    nb.re_read(1, 2, was_good=True)
    if nb.blocks.get(4) or nb.blocks.get(1) or honest not in nb.facts or old in nb.facts:
        problems.append("re-reading after a public alignment change went wrong")
    # a character publicly changed: results from before are checked against what they were then
    from botc.grimoire import at_night
    g = rig(SNV, 10, {3: "Oracle", 4: "No Dashii"}, 4, {5, 6})
    g.record.claims[3] = "Klutz"
    g.record.changes.append((3, 3, "Oracle", "Klutz"))
    G = g.record.grims()
    before, after = at_night(G, 2), at_night(G, 3)
    klutz = ~G.evil[:, 3] & G.is_("Klutz")[:, 3]  # (a good Klutz now - not, say, a Mutant)
    if not klutz.any() or not (before.is_("Oracle")[klutz, 3].all() and after.is_("Klutz")[klutz, 3].all()):
        problems.append("the timeline of a changed character went wrong")
    # swaps make fresh characters (a Barber-swapped Philosopher can choose again, its old pick's
    # holder sobers up) - except the Snake Charmer's: the Demon becomes the same, spent, Philosopher
    g = rig(SNV, 10, {1: "Philosopher", 2: "Dreamer", 4: "No Dashii"}, 4, {5, 6})
    g.gained[1], g.thinks[1] = "Dreamer", "Dreamer"
    g.used.add(("Philosopher", 1))
    g.add_effect(2, "drunk", 1, until=None)
    g.change(1, "Clockmaker")
    g.change(3, "Philosopher")
    if g.broken(2) or ("Philosopher", 3) in g.used:
        problems.append("a Barber's swap didn't make a fresh Philosopher")
    g = rig(SNV, 10, {1: "Philosopher", 4: "No Dashii"}, 4, {5, 6})
    g.gained[1], g.thinks[1] = "Snake Charmer", "Snake Charmer"
    g.used.add(("Philosopher", 1))
    g.night_no, g.phase = 2, "night"
    g.alive = {0, 1, 2, 3, 4, 5}
    g.top_suspect = lambda p, cands: 4
    g.registry["Snake Charmer"].night(g, 1)
    if g.char[4] != "Philosopher" or ("Philosopher", 4) not in g.used or not g.broken(4) or 4 in g.gained:
        problems.append("a Philosopher-Snake Charmer's swap went wrong")
    # a Snake Charmer the Pit-Hag makes can't charm that night: it acts before the Pit-Hag
    if not g.registry["Snake Charmer"].other_nights < g.registry["Pit-Hag"].other_nights:
        problems.append("a Pit-Hag-made Snake Charmer could charm the same night")
    return check("new mechanics (BMR, S&V)", not problems, problems or "survival, protection, fake deaths, swaps, "
                 "jumps, false information, special wins, curses, the Goon, the Po; edge cases: a Zombuul at "
                 "the final 3, twins as the final 2, the Assassin on the Goon, Minions unaware of a charm, "
                 "a charmed Demon un-made")


def test_new_scripts_rules():
    """Whole games of every script past Trouble Brewing keep the rules: a winner only when the
    game's really decided, never two living Demons, the Lunatic and changed characters consistent."""
    from botc.meta import guess_rates
    problems = Counter()
    seen = Counter()
    for script in PLAYED[1:]:
        for n in (7, 9, 12):
            cfg = Config(players=n, script=script)
            for i in range(25):
                g = Game(cfg, random.Random(i), rates=guess_rates(cfg))
                st = g.play()
                w = st["winner"]
                seen[f"{script} {w}"] += 1
                living = sorted(g.living_demons() | {x for x in g.alive | g.undead if g.kind_of(x) == "D"})  # (a babysitter too)
                if w == "good" and living and st["win_reason"] not in ("mastermind", "mayor", "fearmonger", "cult leader"):
                    problems["good won with a Demon alive"] += 1
                if w == "evil" and not living and len(g.alive) > 2 and st["win_reason"] not in (
                        "evil twin", "klutz", "mastermind", "no good left"):
                    problems[f"evil won with no Demon ({st['win_reason']})"] += 1
                if len([x for x in living if x in g.evil]) > 1:  # (a good one - a Pit-Hag's - may live on)
                    problems["two living evil Demons"] += 1
                if any(x in g.evil for x in g.deluded):
                    problems["an evil Lunatic"] += 1
                if w == "draw":
                    problems["a draw"] += 1
    return check("the newer scripts' rules hold", not problems, dict(problems) or dict(seen))


def test_rules_audit():
    """Rules an audit found missing: a drunk Zombuul dies for real; the Goon stops a Pukka's
    poison and every kill of a Shabaloth's night; an exorcised Pukka's victim still dies; a drunk
    Po's choices still count; a drunk Philosopher's copied player sobers up; a real Virgin fires
    unclaimed; a Moonchild brought back chooses again."""
    problems = []
    BMR, SNV = "bad_moon_rising", "sects_and_violets"
    g = rig(BMR, 8, {4: "Zombuul"}, 4, {5})
    g.add_effect(4, "poisoned", None, until=None, tied=False)
    g.phase = "day"
    g.execute(4)
    if g.winner != "good":
        problems.append("a poisoned Zombuul faked its death")
    g = rig(BMR, 8, {4: "Pukka", 2: "Goon"}, 4, {5})
    g.phase, g.night_no = "night", 2
    g.registry["Pukka"].choose_victim = lambda g_, p, exclude=(): 2
    g.state["pukka_poisoned"] = 1
    g.registry["Pukka"].act(g, 4)
    if 1 not in g.alive or g.broken(2) or 2 not in g.evil:
        problems.append("the Pukka choosing the Goon wasn't drunk (or the Goon didn't turn)")
    del g.registry["Pukka"].choose_victim
    g = rig(BMR, 8, {4: "Pukka"}, 4, {5})
    g.phase, g.night_no = "night", 3
    g.state["pukka_poisoned"], g.state["exorcised"] = 1, (3, 4)
    g.registry["Pukka"].storyteller_night(g, 4)
    if 1 in g.alive:
        problems.append("an exorcised Pukka's victim didn't die")
    for picks, dead in (([1, 2], {1}), ([2, 1], set())):  # (in order: the attacks before the Goon resolve)
        g = rig(BMR, 8, {4: "Shabaloth", 2: "Goon"}, 4, {5})
        g.phase, g.night_no = "night", 2
        g.registry["Shabaloth"].attack_all(g, 4, picks)
        if {1, 2} - g.alive != dead:
            problems.append(f"a Shabaloth attacking {picks} (P3 the Goon) killed {sorted({1, 2} - g.alive)}")
    g = rig(BMR, 8, {4: "Po"}, 4, {5})
    g.phase, g.night_no = "night", 2
    g.cfg.po_charge = 1.0
    g.add_effect(4, "drunk", None, until=None, tied=False)
    g.registry["Po"].night(g, 4)
    if not g.state.get("po_charged") or len(g.alive) != 8:
        problems.append("a drunk Po choosing nobody didn't charge")
    g = rig(SNV, 8, {1: "Philosopher", 2: "Dreamer", 4: "No Dashii"}, 4, {5})
    g.add_effect(2, "drunk", 1, until=None)
    g.add_effect(1, "poisoned", None, until=None, tied=False)
    if g.broken(2):
        problems.append("a poisoned Philosopher's copied player stayed drunk")
    g = rig(BMR, 8, {2: "Sailor", 4: "Zombuul"}, 4, {5})
    g.add_effect(2, "drunk", 2, until=None)  # (the Sailor drunk by their own choice)
    if not g.broken(2):
        problems.append("a Sailor's drunkenness on themselves undid itself")
    from botc.characters import REGISTRY
    tb = rig(BMR, 8, {}, 4, {5})
    tb.char[3] = tb.thinks[3] = "Virgin"
    if not REGISTRY["Virgin"].on_nominated(tb, 2, 3):
        problems.append("an unclaimed Virgin didn't fire")
    g = rig(BMR, 8, {3: "Moonchild", 4: "Zombuul"}, 4, {5})
    g.state["moonchild"], g.state["moonchild_pick"] = 3, (1, 0, True)
    g.day = 0
    REGISTRY["Moonchild"].storyteller_night(g, 3)
    if g.state.get("moonchild_pick") is not None:
        problems.append("a Moonchild's resolved choice wasn't cleared")
    return check("rules from the audit", not problems, problems or "all hold")

def test_solver_on_simulated_games():
    """The exact solver on puzzles generated from simulated games (tests/puzzles/simulated.py), where
    the engine knows the truth: it must never rule out the true Demon and Minions - a check the
    stored puzzles can't give, having been solved while the solver was written."""
    from tests.puzzles.simulated import make
    from botc.solver import solve, verdict
    seen, wrong = Counter(), []
    for script in PLAYED:
        for seed in range(500, 508):
            m = make(script, 7, seed, 2 + seed % 2)
            if m is None:
                continue
            table, truth, _ = m
            G, ok = solve(table)
            v = verdict(G, ok) if G is not None else {"status": "unknown", "pairs": set()}
            seen[v["status"]] += 1
            if truth not in v["pairs"]:
                wrong.append((script, seed, v["status"]))
    return check("the solver keeps the truth in simulated games", not wrong, wrong or dict(seen))


def test_puzzles():
    """Weekly puzzles (tests/puzzles), solved exactly (botc/solver.py): the verdict must be the
    published answer - "certain", the one Demon / Minion pair left - or, if the encoded rules
    aren't enough, "several" with the answer among them; never "unknown" (nothing fits) for a
    puzzle that has an answer, and never a wrong certainty."""
    from botc.solver import solve, verdict
    from tests.puzzles import PUZZLES
    from tests.puzzles.load import table_for
    from botc.roles import version_notes
    certain, open_, problems, versions = [], [], [], []
    for p in PUZZLES:
        names = p["seats"]
        types = {c: {"townsfolk": "T", "outsider": "O", "minion": "M", "demon": "D"}[k]
                 for k, cs in p["script"].items() for c in cs}
        versions += [f"#{p['id']} {n}" for n in version_notes(types)]
        try:
            v = verdict(*solve(table_for(p)))
        except NotImplementedError as e:
            open_.append(f"#{p['id']}: not encodable yet ({e})")
            continue
        pairs = {(names[d], names[m[0]]) for d, m in v["pairs"]}
        want = (p["answer"]["demon"], p["answer"]["minion"])
        if want not in pairs:
            problems.append(f"#{p['id']}: {v['status']}, {sorted(pairs)} - not the answer {want}")
        elif v["status"] == "certain":
            certain.append(f"#{p['id']}")
        else:
            open_.append(f"#{p['id']}: {len(pairs)} pairs")
    return check("puzzles: the verdict is the answer", not problems,
                 {"certain": certain, "several": open_, "wrong or unknown": problems,
                  "older character versions?": versions or "none"})


def test_characters_official():
    """Every character the engine defines is the type the official data (botc/roles.py) gives it -
    or a placeholder (the plain "Townsfolk", "Minion"... of the bare structure); and every official
    jinx between two of them is implemented (characters.JINXES)."""
    from botc.characters import REGISTRY, SCRIPTS, HOMEBREW
    from botc.roles import kind
    homebrew = {c for k in HOMEBREW for c in SCRIPTS[k]} - {c for k, cs in SCRIPTS.items() if k not in HOMEBREW and k != "test" for c in cs}  # ("test": other tests' tables)
    odd = [f"{n}: {c.kind} vs {kind(n)}" for n, c in sorted(REGISTRY.items())
           if c.claimable and kind(n) is not None and kind(n) != c.kind]
    missing = [n for n, c in sorted(REGISTRY.items()) if c.claimable and kind(n) is None and n not in
               ("Townsfolk", "Outsider", "Minion", "Demon") and n not in homebrew and not n.startswith("Blank ")]
    # every official jinx between two implemented characters is implemented (characters.JINXES)
    from botc.characters import JINXES
    names = {re.sub(r"[^a-z]", "", n.lower()): n for n in REGISTRY}
    jinxes = json.load(open("botc/data/jinxes.json"))
    pairs = [(names.get(re.sub(r"[^a-z]", "", j["id"])), names.get(re.sub(r"[^a-z]", "", x["id"])))
             for j in jinxes for x in j["jinx"]]
    unjinxed = [f"jinx {a} + {b}" for a, b in pairs if a and b and (a, b) not in JINXES]
    return check("characters match the official data", not odd and not missing and not unjinxed,
                 odd + missing + unjinxed or f"{len(REGISTRY)} checked, {len(JINXES)} jinxes")


def test_logic_tells_truth_apart():
    """The town's logic pass (logic.logic_ok) finds the true Grimoire unexplainable from what's
    public far less often than another (shuffled) one - what makes it worth a penalty, measured each
    morning by the engine (behaviour "logic", calibrated into Meta.logic_penalty). The truth can
    look unexplainable: a cause nobody announced (an unclaimed Sailor's pick)."""
    from botc.meta import guess_rates
    out, problems = {}, []
    for script in PLAYED:
        cfg = Config(players=10, script=script)
        tally = [0, 0, 0]
        for i in range(8):
            g = Game(cfg, random.Random(i), rates=guess_rates(cfg))
            g.play()
            tally = [a + b for a, b in zip(tally, g.behaviour["logic"])]
        truth, other = tally[0] / max(tally[2], 1), tally[1] / max(tally[2], 1)
        out[script] = f"truth {truth:.2f}, another world {other:.2f} ({tally[2]} mornings)"
        if not (truth <= 0.4 * other and truth <= 0.3):  # (causes nobody announced: the penalty's measured, not set)
            problems.append(script)
    return check("the logic pass tells the truth apart", not problems, out)


def test_hooks_match_truth():
    """Every result a sober good player gets is possible in the true Grimoire, by the characters'
    own grim_* hooks - what the town's reasoning (and the exact solver) rely on. A result the hooks
    call impossible is a gap in the model (it would otherwise hide in the residual error)."""
    import numpy as np
    from botc.grimoire import Grims
    from botc.meta import guess_rates
    from botc.statements import handler
    from botc.worlds import WorldSpace
    bad, seen = [], [0]
    orig = Game.deliver

    def deliver(self, p, st):
        orig(self, p, st)
        h = handler(st.kind)
        if p in self.evil or self.broken(p) or self.falsified(p) or not h.info or not self.demons:
            return
        since = h.judged_at(st)  # (about the day before - a Juggler's guesses: the true Grimoire's now, not then)
        if since < st.window and any(c[0] > since for c in self.state.get("all_changes", ())):
            return
        names = [c.name for c in self.script]
        code = {c: i for i, c in enumerate(names)}
        ws, w = self.ws, self.truth_world()
        if w is None or self.state.get("baby_moved") or any(c not in code for c in self.char):
            return
        demon = int(ws.demon[w])
        G = Grims(ws, names, np.array([w]), np.array([[code[c] for c in self.char]]),
                  np.array([[code[c] for c in self.thinks]]), np.array([min(self.drunk) if self.drunk else -1]),
                  np.zeros(1), dict(self.record.claims), evil=np.array([[x in self.evil for x in range(self.n)]]),
                  demon=np.array([demon]))
        G.death_window, G.rec, G.rates = self.record.death_window, self.record, self.room.meta
        if h.grim_latents(G, p) is not None:
            S = h.grim_sober_matrix(G, st, [self.state.get("red_herring")])
        else:
            S = h.grim_sober(G, st)[:, None]
        seen[0] += 1
        if S[0].max() <= 0:
            bad.append((self.cfg.script, st.kind, st.args, st.value))
    Game.deliver = deliver
    try:
        for script in PLAYED:
            cfg = Config(players=10, script=script)
            for i in range(8):
                Game(cfg, random.Random(i), rates=guess_rates(cfg)).play()
    finally:
        Game.deliver = orig
    return check("the rule hooks match the truth", not bad, bad[:5] or f"{seen[0]} sober results, all possible")

def _public_rig(chars, seats, claims, day, seed):
    """A table of `chars` (a made-up script) with these seats (P5 the Demon, P6 and P7 its
    Minions) and public claims, on `day`: for checking what the town makes of the public record."""
    from botc.characters import SCRIPTS
    from botc.meta import guess_rates
    SCRIPTS["test"] = tuple(chars)
    cfg = Config(players=len(seats), script="test")
    g = Game(cfg, random.Random(seed), rates=guess_rates(cfg))
    g.char, g.thinks = list(seats), list(seats)
    g.drunk, g.deluded, g.demons, g.minions = set(), set(), {4}, frozenset({5, 6})
    g.evil = g.minions | {4}
    g.record.claims.update(claims)
    g.update_claims()
    g.record.day = g.day = day
    return g


def _public_death(g, x, night, at_night=True):
    g.record.death_window[x] = night + 0.5
    if at_night:
        g.record.night_killed.add(x)
        g.record.night_victim(x, g.n - 4, 2)
    g.record.died_not_demon(x)


def _public_result(g, kind, speaker, args, value, window):
    st = g.statement(kind, speaker, args, value)
    st.window = window
    g.announce(st)


def _town_picture(g, fn):
    """The public observer's weight on fn(G) (a K boolean), over its hypothetical Grimoires."""
    nb = g.room
    nb.version += 1
    nb.picture()
    G, w = nb.grim_weights
    return float(w @ fn(G))


def test_hidden_changes():
    """Changes nobody announces, deduced: each hypothetical Grimoire is run forward night by
    night (history.py) and every result checked against the Grimoire of its own night. A Fang Gu
    that jumped (an Oracle counting its body), a Pit-Hag changing the Demon to or from a Vortox
    on a night nobody died (an Artist's "is 1 + 1 = 2?"), a Scarlet Woman taking over (an
    Undertaker seeing the Imp); and each kind of change happens in a run when its rules allow
    (a starpass, a Barber's swap, a Goon turning, a quiet charm)."""
    import numpy as np
    from botc.characters import SCRIPTS
    from botc.grimoire import at_night
    from botc.history import Run
    problems, seen = [], {}
    T = ["Clockmaker", "Dreamer", "Flowergirl", "Town Crier", "Oracle", "Seamstress", "Sage", "Artist",
         "Juggler", "Mathematician", "Savant", "Philosopher"]

    def mean(f, seeds=3):
        return np.mean([f(seed) for seed in range(seeds)], axis=0)

    # the Fang Gu (P5) died on night 2 - jumping into the Klutz (P8)? The Oracle: 1 dead evil, or 0
    chars = T + ["Klutz", "Sweetheart", "Mutant", "Witch", "Cerenovus", "Fang Gu", "No Dashii"]
    seats = ["Clockmaker", "Flowergirl", "Seamstress", "Oracle", "Fang Gu", "Witch", "Cerenovus", "Klutz",
             "Dreamer", "Sage"]
    claims = {0: "Clockmaker", 1: "Flowergirl", 2: "Seamstress", 3: "Oracle", 4: "Artist", 5: "Juggler",
              6: "Savant", 7: "Klutz", 8: "Dreamer", 9: "Sage"}

    def jumped(value):
        def one(seed):
            g = _public_rig(chars, seats, claims, 2, seed)
            _public_death(g, 4, 2)
            _public_result(g, "Oracle", 3, (4,), value, 2)
            return _town_picture(g, lambda G: (G.demon == 7) & G.evil[:, 4])
        return mean(one)
    seen["jump into P8 (Oracle 1 / 0)"] = (round(jumped(1), 2), round(jumped(0), 2))
    if not seen["jump into P8 (Oracle 1 / 0)"][0] > max(0.02, 3 * seen["jump into P8 (Oracle 1 / 0)"][1]):
        problems.append("an Oracle counting a dead Fang Gu didn't suggest a jump")

    # nobody died on night 3; the Artist's "is 1 + 1 = 2?" on day 3
    chars = T + ["Klutz", "Sweetheart", "Witch", "Pit-Hag", "No Dashii", "Vortox"]
    seats = ["Clockmaker", "Artist", "Seamstress", "Oracle", "No Dashii", "Pit-Hag", "Witch", "Sage",
             "Dreamer", "Juggler"]
    claims = {0: "Clockmaker", 1: "Artist", 2: "Seamstress", 3: "Oracle", 4: "Savant", 5: "Juggler",
              6: "Town Crier", 7: "Sage", 8: "Dreamer", 9: "Mathematician"}

    def vortox(answer):
        def one(seed):
            g = _public_rig(chars, seats, claims, 3, seed)
            _public_death(g, 8, 2)
            _public_result(g, "Night Deaths", None, None, (0, False), 3)
            _public_result(g, "Artist", 1, ("truism",), answer, 3)

            def now(G):
                return G.is_("Vortox")[np.arange(G.K), G.demon]

            def before(G):
                H = at_night(G, 2)
                return H.is_("Vortox")[np.arange(H.K), H.demon]
            return (_town_picture(g, now), _town_picture(g, lambda G: before(G) & ~now(G)),
                    _town_picture(g, lambda G: now(G) & ~before(G)))
        return mean(one)
    yes, no = vortox(True), vortox(False)
    seen["Vortox now / changed away / changed to (Artist yes)"] = tuple(np.round(yes, 2))
    seen["... (Artist no)"] = tuple(np.round(no, 2))
    if not (yes[0] < no[0] and yes[1] > yes[2] and no[2] > no[1]):
        problems.append("the Artist's answer didn't tell when the Demon was a Vortox")

    # Trouble Brewing: P5 executed on day 2, the game went on; the Undertaker saw an Imp (or a Virgin)
    chars = SCRIPTS["trouble_brewing"]
    seats = ["Chef", "Undertaker", "Empath", "Monk", "Imp", "Scarlet Woman", "Poisoner", "Mayor", "Soldier",
             "Slayer"]
    claims = {0: "Chef", 1: "Undertaker", 2: "Empath", 3: "Monk", 4: "Virgin", 5: "Ravenkeeper",
              6: "Washerwoman", 7: "Mayor", 8: "Soldier", 9: "Slayer"}

    def former(shown):
        def one(seed):
            g = _public_rig(chars, seats, claims, 3, seed)
            _public_death(g, 4, 2, at_night=False)
            _public_death(g, 8, 3)
            _public_result(g, "Undertaker", 1, (4, shown), shown == "Imp", 3)
            return _town_picture(g, lambda G: G.is_("Imp")[:, 4] & (G.demon != 4))
        return mean(one)
    seen["P5 was the Imp, someone took over (Undertaker: Imp / Virgin)"] = (round(former("Imp"), 2),
                                                                            round(former("Virgin"), 2))
    imp, virgin = seen["P5 was the Imp, someone took over (Undertaker: Imp / Virgin)"]
    if not imp > max(0.1, 5 * virgin):
        problems.append("an Undertaker seeing the executed Imp didn't suggest a Scarlet Woman")

    # each hook, on its own: a run forward with what the table saw
    class Seen:
        def __init__(self, n, night_deaths=(), day_deaths=()):
            from botc.config import Config as C
            self.n, self.cfg = n, C()
            self.nd, self.dd = dict(night_deaths), dict(day_deaths)

        def alive_night(self, t):
            return [x for x in range(self.n) if not any(x == d and night < t for d, night in self.nd.items())
                    and not any(x == d and day < t for d, day in self.dd.items())]

        def alive_after(self, t):
            return [x for x in self.alive_night(t) if self.nd.get(x) != t]

        def died_night(self, t):
            return [x for x, night in self.nd.items() if night == t]

        def died_day(self, d):
            return [x for x, day in self.dd.items() if day == d]

        def result(self, *a):
            return None

    def runs(chars, seen_, nights, tries=300):
        out = []
        for i in range(tries):
            r = Run(list(dict.fromkeys(chars + ["Vortox", "No Dashii", "Snake Charmer"])), chars, chars,
                    [4, 5, 6], 4, seen_, random.Random(i))
            for t in range(1, nights + 1):
                r.step(t)
            out.append(r)
        return out
    base = ["Clockmaker", "Dreamer", "Sage", "Oracle", "Imp", "Poisoner", "Spy", "Recluse", "Barber", "Goon"]
    rs = runs(base, Seen(10, night_deaths={4: 2}), 2)  # the Imp died in the night: a starpass
    if not all(r.demon in (5, 6, 7) and r.char[r.demon] == "Imp" for r in rs):
        problems.append("a starpass didn't pass the Imp on")
    rs = runs(base, Seen(10, night_deaths={8: 2}), 2)   # the Barber died: maybe a swap
    if not any(r.demon in (5, 6) and r.char[4] in ("Poisoner", "Spy") for r in rs):
        problems.append("a Barber's death never led to a swap")
    if not any(9 in r.evil for r in rs):
        problems.append("a Goon never turned")
    sc = ["Snake Charmer"] + base[1:]
    rs = runs(sc, Seen(10), 1)
    charmed = [r for r in rs if r.demon == 0]
    if not charmed or not all(r.char[4] == "Snake Charmer" and 4 not in r.evil and r.poisoned.get(4) == 1
                              for r in charmed):
        problems.append("a quiet charm went wrong")
    return check("hidden changes deduced", not problems, problems or seen)

def test_gossip_read_by_deaths():
    """A Gossip's "P5 is the Demon" is read through the next night's death count: one more death
    than the Demon's rhythm says it was true - unless the Demon sank its kill to hide it, so a
    normal count clears P5 only partly."""
    import numpy as np
    from botc.characters import SCRIPTS
    chars = SCRIPTS["bad_moon_rising"]
    seats = ["Gossip", "Sailor", "Chambermaid", "Exorcist", "Pukka", "Assassin", "Godfather", "Innkeeper",
             "Courtier", "Professor"]
    claims = {0: "Gossip", 1: "Sailor", 2: "Chambermaid", 3: "Exorcist", 4: "Gambler", 5: "Minstrel",
              6: "Tea Lady", 7: "Innkeeper", 8: "Courtier", 9: "Professor"}
    out = {}
    for said, k in ((False, 1), (True, 1), (True, 2)):
        vals = []
        for seed in range(3):
            g = _public_rig(chars, seats, claims, 3, seed)
            _public_death(g, 8, 2)
            for x in (6, 7)[:k]:  # last night's deaths
                _public_death(g, x, 3)
            pairs = ((0, 4),) if said else ()
            _public_result(g, "Night Deaths", None, pairs, (k, False), 3)
            vals.append(_town_picture(g, lambda G: G.demon == 4))
        out[("Gossip named P5" if said else "no Gossip") + f", {k} died"] = round(float(np.mean(vals)), 2)
    a, b, c = out.values()
    return check("a Gossip read by the deaths", c > b and c > a, out)


def test_no_demon_twins():
    """The Demon executed and the game going on: with two players publicly the twins (both
    alive), "that was the Demon - none in play now, the Evil Twin keeping good from winning" stays
    open (EvilTwin.grim_successors, goes_on_chance; the twins claim steers the Dealer); without, it's
    ruled out."""
    import numpy as np
    from botc.characters import SCRIPTS
    chars = SCRIPTS["sects_and_violets"]
    seats = ["Clockmaker", "Dreamer", "Seamstress", "Oracle", "Vortox", "Evil Twin", "Witch", "Sage", "Artist",
             "Juggler"]
    claims = {0: "Clockmaker", 1: "Dreamer", 2: "Seamstress", 3: "Oracle", 4: "Savant", 5: "Mathematician",
              6: "Town Crier", 7: "Sage", 8: "Artist", 9: "Juggler"}
    out = {}
    for twins in (False, True):
        vals = []
        for seed in range(3):
            g = _public_rig(chars, seats, claims, 2, seed)
            g.record.night, g.phase = 2, "day"
            if twins:
                g.state["twins_public"] = (2, 5)
                _public_result(g, "Evil Twin", 5, (2, 5), True, 1)
            g.record.death_window[4] = 1.5  # P5 executed on day 1
            g.public_death(4, "execution")
            vals.append(_town_picture(g, lambda G: G.demon == 4))
        out["twins claimed" if twins else "no twins"] = round(float(np.mean(vals)), 3)
    return check("no Demon, the twins alive", out["twins claimed"] > 0.015 and out["no twins"] < 0.005, out)


def test_revival_needs_reviver():
    """Someone seen dead and then alive again needs a working Professor or a Shabaloth Demon
    (logic.deaths_ok): the town believes a Professor claimant who brought back a player seen
    dead. (A death the Professor undoes the same night is never announced: nothing to see.)"""
    import numpy as np
    from botc.characters import SCRIPTS
    chars = SCRIPTS["bad_moon_rising"]
    seats = ["Professor", "Sailor", "Chambermaid", "Exorcist", "Po", "Assassin", "Godfather", "Innkeeper",
             "Courtier", "Gossip"]
    claims = {0: "Professor", 1: "Sailor", 2: "Chambermaid", 3: "Exorcist", 4: "Gambler", 5: "Minstrel",
              6: "Tea Lady", 7: "Innkeeper", 8: "Courtier", 9: "Gossip"}
    out = {}
    for back in (False, True):
        vals = []
        for seed in range(3):
            g = _public_rig(chars, seats, claims, 3, seed)
            g.record.night = 3
            _public_death(g, 2, 2)  # P3 killed on night 2...
            if back:  # ...and back on night 3
                g.record.revived(2)
            vals.append(_town_picture(g, lambda G: G.is_("Professor")[:, 0] | G.is_("Shabaloth")[np.arange(G.K), G.demon]))
        out["P3 back" if back else "P3 still dead"] = round(float(np.mean(vals)), 2)
    return check("a revival needs a Professor or a Shabaloth", out["P3 back"] > 0.9 and out["P3 back"] > out["P3 still dead"] + 0.1,
                 out)  # (a soft penalty: Meta.logic_penalty, uncalibrated here)

def test_worked_cases():
    """Rules checked against concrete game states, worked out by hand (each a legal state) -
    rather than trusted from how they read: the Shabaloth's checkmate rule for bringing a Minion
    back, a Gossip dead by its turn, statement flags that aren't seats, liars' safe outcomes."""
    from botc.characters import REGISTRY
    from botc.characters.demons import Shabaloth
    from botc.characters.townsfolk import Gossip
    from botc.whispers import players_in
    problems = []

    class G:
        pass

    def shab(alive_after, evil_after, good_ghosts, advocate):
        assert evil_after >= 2, "the Shabaloth itself and the revived Minion"
        g = G()
        g.alive, g.evil = set(range(alive_after - 1)), set(range(evil_after - 1))
        g.ghost = set(range(100, 100 + good_ghosts))
        g.char = ["Devil's Advocate" if advocate else "Poisoner"] * 200
        return Shabaloth.checkmate_with(g, 150)  # (150: the Minion brought back)
    cases = [  # (alive after, evil after (the Shabaloth too), good ghost votes, a Devil's Advocate, checkmate?)
        (5, 2, 0, True, False),   # saved once, two die, 3 left: the Shabaloth is exposed the next day
        (4, 2, 2, True, True),    # good out-votes - but the Devil's Advocate saves it, two die, 2 left
        (4, 2, 2, False, False),  # good's 2 + 2 ghosts out-vote evil's 2: executed
        (6, 3, 2, False, False),  # good's 3 + 2 ghosts out-vote evil's 3
        (6, 3, 0, False, True),   # evil ties every nomination, every day, while the Shabaloth kills
        (7, 2, 0, True, False),   # saved once, two die, 5 left
    ]
    for alive, evil, ghosts, adv, expect in cases:
        if shab(alive, evil, ghosts, adv) != expect:
            problems.append(f"Shabaloth checkmate {alive} alive, {evil} evil, {ghosts} ghosts, advocate {adv}: not {expect}")

    class R:  # (a record: who was killed at night)
        night_killed = {1}

    class Gr:
        rec = R()
        death_window = [2.5, 2.5, 1.5]  # P1 executed on day 2; P2 killed on night 2; P3 dead before
    for x, night, expect in ((0, 2, False), (1, 2, True), (2, 2, True)):  # (executed the next day: alive at its turn)
        if Gossip.dead_by_turn(Gr, x, night) != expect:
            problems.append(f"Gossip dead by its turn: seat {x}, night {night}: not {expect}")

    if players_in((9, True)) != {9}:
        problems.append("a statement's flag (True) read as a seat")

    class St:
        def __init__(self, args, value):
            self.args, self.value = args, value
    if REGISTRY["Gambler"].base_of(St((3, "Chef"), True)) < 0.9:
        problems.append("a liar's Gambler result isn't its safe one (it always lives)")
    if REGISTRY["Professor"].base_of(St((3, True), True)) > REGISTRY["Professor"].base_of(St((3, False), True)):
        problems.append("a Professor's revival named the day before is no harder to fake")
    # hypothetical Grimoires dealt afresh: after every death, and a quiet night only when a claim makes
    # it mean something (night 2 a death; day 2 an execution; night 3 quiet with a Gossip claimed;
    # night 3 quiet with nothing claimed that a quiet night tells about)
    from botc.characters import SCRIPTS
    g = _public_rig(SCRIPTS["bad_moon_rising"], ["Gossip", "Chambermaid", "Grandmother", "Exorcist", "Po", "Godfather",
                                                   "Assassin", "Gambler", "Courtier", "Minstrel"], {}, 2, 0)
    rec = g.record
    k0 = rec.deal_key()
    rec.night = 2
    rec.death_window[3] = 2.5
    rec.night_killed.add(3)
    k1 = rec.deal_key()
    rec.death_window[2] = 2.5  # (executed on day 2)
    k2 = rec.deal_key()
    rec.night = 3
    k3 = rec.deal_key()  # (quiet night 3, nothing claimed that it tells about)
    rec.claims[0] = "Gossip"
    k4 = rec.deal_key()  # (the same night, a Gossip claimed)
    for name, a, b, differ in (("a night death", k0, k1, True), ("an execution the same day", k1, k2, True),
                               ("a quiet night, nothing telling", k2, k3, False),
                               ("a quiet night, a Gossip claimed", k3, k4, True)):
        if (a[1:] != b[1:]) != differ:
            problems.append(f"Grimoires dealt afresh after {name}: {'expected' if differ else 'not expected'}")
    # ...and the morning after a picture from them ran thin - not the same day (day 3: thin; day 4: no
    # new deaths or claims, dealt afresh)
    rec.grims()
    dealt = rec._deals
    rec.thin = True
    if rec.grims() is None or rec._deals != dealt:
        problems.append("Grimoires dealt afresh the same day a picture ran thin")
    rec.day = g.day = 4
    rec.grims()
    if rec._deals != dealt + 1 or rec.thin:
        problems.append("Grimoires not dealt afresh the morning after a picture ran thin")
    # a Goon's turn is likelier after a night with fewer deaths than expected: an Imp that chose the
    # Goon is drunk, kills nobody (11 alive on night 3: Imp seat 0, Assassin 1, Innkeeper 2, Goon 5)
    import math
    import random
    from botc.history import Run
    names = ["Imp", "Assassin", "Innkeeper", "Goon", "Chef"]

    class Seen:
        def __init__(self, deaths):
            self.deaths = deaths

        def alive_night(self, t):
            return list(range(11))

        def died_night(self, t):
            return self.deaths.get(t, [])

        def died_day(self, d):
            return [9] if d == 2 else []

    def goon_run(deaths, goon_evil, seed=0):
        chars = ["Imp", "Assassin", "Innkeeper", "Chef", "Chef", "Goon"] + ["Chef"] * 5
        r = Run(names, chars, chars, [0, 1] + ([5] if goon_evil else []), 0, Seen(deaths), random.Random(seed), {"Goon"})
        r.tonight = 3
        return r
    opts = REGISTRY["Goon"].grim_night(goon_run({}, False), 5, 3)
    # each chooser picks the Goon 1 time in 10, in night order: the Innkeeper (4) first - good, it changes
    # nothing seen, but leaves the Imp (30) first only 0.9 x 0.1, the Assassin (38) 0.81 x 0.1
    if [(round(w, 3), q) for w, _, q in opts] != [(0.09, True), (0.081, False)]:
        problems.append(f"good Goon's turns on night 3: {[(round(w, 3), q) for w, _, q in opts]}, not Imp 0.09 (quiet), Assassin 0.081")
    opts = REGISTRY["Goon"].grim_night(goon_run({}, True), 5, 3)
    # turned: the Innkeeper (order 4) first, 0.1, turns it good; the Imp still chooses it 0.09 of the time (quiet)
    if [(round(w, 3), q) for w, _, q in opts] != [(0.1, False), (0.09, True)]:
        problems.append(f"evil Goon's turns on night 3: {[(round(w, 3), q) for w, _, q in opts]}, not Innkeeper 0.1, Imp 0.09 (quiet)")
    for deaths, quieter in (({}, True), ({3: [4]}, False)):  # nobody died night 3 / one died
        if goon_run(deaths, False).quieter(3) != quieter:
            problems.append(f"night 3 with {len(deaths.get(3, []))} deaths: quieter than an Imp's should be {quieter}")
    for deaths, least, most in (({}, 0.3, 0.45), ({3: [4]}, 0.07, 0.13)):
        drew, ratio = 0, 0.0
        for seed in range(3000):
            r = goon_run(deaths, False, seed)
            r.pick(REGISTRY["Goon"].grim_night(r, 5, 3), forced=False)
            drew += 3 in r.quiet
            ratio += math.exp(r.log_ratio)
        if not least <= drew / 3000 <= most:
            problems.append(f"Imp-chose-the-Goon drawn {drew / 3000:.2f} of the time with deaths {deaths}")
        if abs(ratio / 3000 - 1) > 0.05:  # (an importance sample: its chance over its draw's averages 1)
            problems.append(f"history draw weights average {ratio / 3000:.3f}, not 1")
    # a Pit-Hag guesses what's in play from what it knows (11 players: 1 Outsider; a No Dashii adds
    # none): every good player has claimed truly but the Mutant (P11) - one unclaimed player, one
    # Outsider unaccounted for: each of the 4 unclaimed Outsiders is in play 1 time in 4, an
    # unclaimed Townsfolk never, the Demon's bluff never, a claimed one surely, another Demon never
    sv = SCRIPTS["sects_and_violets"]
    seats = ["Clockmaker", "Dreamer", "Snake Charmer", "Mathematician", "No Dashii", "Pit-Hag", "Witch",
             "Flowergirl", "Seamstress", "Artist", "Mutant"]
    g = _public_rig(sv, seats, {x: c for x, c in enumerate(seats) if x not in (4, 5, 6, 10)}, 2, 0)
    g.bluffs = ["Oracle", "Savant", "Philosopher"]
    hag = REGISTRY["Pit-Hag"]
    for name, expect in (("Mutant", 0.25), ("Klutz", 0.25), ("Juggler", 0.0), ("Oracle", 0.0), ("Dreamer", 1.0),
                         ("Fang Gu", 0.0)):
        got = g.in_play_odds(5, REGISTRY[name])
        if abs(got - expect) > 1e-9:
            problems.append(f"Pit-Hag's odds {name} is in play: {got:.2f}, not {expect}")
    if hag.make(g, 0, "Dreamer") or g.char[0] != "Clockmaker":  # (in play: nothing happens)
        problems.append("a Pit-Hag's choice already in play changed a character")
    # trust at 90% is for everyone trusted together: 25 equal Grimoires, a different one of players 0-9
    # evil in each of the first 10 (each 24 in 25 good): two of them are trusted (together 23 in 25),
    # not a third (22 in 25), let alone all ten; players 10 and 11, good in every Grimoire, are too
    import numpy as np
    from botc.grimoire import grant_trust
    sober_good = np.ones((25, 12), dtype=bool)
    sober_good[np.arange(10), np.arange(10)] = False
    got = grant_trust(set(), np.full(25, 1 / 25), sober_good, None, 0.9)
    if len(got & set(range(10))) != 2 or not {10, 11} <= got:
        problems.append(f"trust granted to {sorted(got)}: not two of 0-9 and both 10, 11")
    # a made-up count is never the true one evil knows (a fake Chef: the real number of evil pairs
    # tells good something true): the story's 1 when the truth is 1 -> 0 or 2; the story's 0 when
    # the truth is 1 -> 0; evil not knowing the truth -> the story's
    from botc.characters.base import Character
    vals = {Character.fake_value(g, 1, 1, (0, 1, 2)) for _ in range(50)}
    if 1 in vals or not vals <= {0, 2}:
        problems.append(f"a fake count equal to the truth evil knows: {sorted(vals)}")
    if Character.fake_value(g, 0, 1, (0, 1, 2)) != 0 or Character.fake_value(g, 1, None, (0, 1, 2)) != 1:
        problems.append("a fake count that differs from the truth (or with the truth unknown) not the story's")
    return check("worked cases", not problems, problems or f"{len(cases) + 31} cases hold")


def test_storyteller_drunk_choice():
    """Where the Storyteller freely picks which of two players is drunk (an Innkeeper's guests, a
    Sailor or its pick): never the Demon, and almost never a Minion with a good player to pick
    instead - whichever side it's helping; and the town reads the choice that way, whether the
    ability's holder claimed it or not."""
    import numpy as np
    from botc.characters import SCRIPTS
    from botc.grimoire import known_broken
    problems = []
    BMR = "bad_moon_rising"

    def drunk_seats(seats, alive, holder, picked=None, lean=1.0):
        out = []
        for seed in range(60):
            g = rig(BMR, 8, {**seats, 4: "Po", 5: "Assassin"}, 4, {5}, seed=seed)
            g.alive = set(alive)
            g.st.help = lambda: lean
            g.phase, g.night_no, g.day = "night", 2, 1
            if picked is not None:
                g.top_suspect = lambda p, cands: picked
            g.registry[g.char[holder]].night(g, holder)
            out += [e["target"] for e in g.effects if e["kind"] == "drunk"]
        return out
    for lean in (1.0, 0.0, -1.0):
        got = drunk_seats({2: "Innkeeper"}, {0, 2, 4}, 2, lean=lean)
        if set(got) != {0}:
            problems.append(f"Innkeeper, the Demon and a good guest, help {lean}: drunk {sorted(set(got))}")
        got = drunk_seats({2: "Innkeeper"}, {2, 4, 5}, 2, lean=lean)
        if set(got) != {5}:
            problems.append(f"Innkeeper, the Demon and a Minion, help {lean}: drunk {sorted(set(got))}")
        got = drunk_seats({2: "Innkeeper"}, {0, 2, 5}, 2, lean=lean)
        if not 0 < got.count(5) <= 15 or len(got) != 60:
            problems.append(f"Innkeeper, a Minion and a good guest, help {lean}: the Minion drunk {got.count(5)}/{len(got)}")
        got = drunk_seats({2: "Sailor"}, range(8), 2, picked=4, lean=lean)
        if set(got) != {2}:
            problems.append(f"Sailor choosing the Demon, help {lean}: drunk {sorted(set(got))}")
    got = drunk_seats({2: "Innkeeper"}, {0, 1, 2}, 2, lean=0.0)
    if set(got) != {0, 1}:
        problems.append(f"Innkeeper, two good guests: drunk {sorted(set(got))}")

    # the town's reading: on night 2 the Innkeeper (7) chose 4 and 3; the Sailor (1) chose 4
    chars = SCRIPTS[BMR]
    seats = ["Gossip", "Sailor", "Chambermaid", "Exorcist", "Pukka", "Assassin", "Godfather", "Innkeeper",
             "Courtier", "Professor"]
    claims = {0: "Gossip", 1: "Sailor", 2: "Chambermaid", 3: "Exorcist", 4: "Gambler", 5: "Minstrel",
              6: "Tea Lady", 7: "Innkeeper", 8: "Courtier", 9: "Professor"}
    for char, holder, hints in (("Innkeeper", 7, [(0.5, 4, None, None), (0.5, 3, None, None)]),
                                ("Innkeeper", None, [(0.5, 4, None, None), (0.5, 3, None, None)]),
                                ("Sailor", 1, [(0.85, 4, 0.1, None), (0.15, 1, 0.9, 4)]),
                                ("Sailor", None, [(0.85, 4, 0.1, None)])):
        g = _public_rig(chars, seats, claims, 2, 0)
        for prob, target, unless, of in hints:
            g.record.hint_drunk(2, holder, char, prob, target=target, unless_townsfolk=unless, kind_of=of)
        base = _public_rig(chars, seats, claims, 2, 0)

        def check_reading(G):
            got = known_broken(G, 4, 2)
            G.__dict__.pop("_known_broken", None)
            held, G.rec = G.rec, base.record
            without = known_broken(G, 4, 2)
            G.rec = held
            G.__dict__.pop("_known_broken", None)
            demon, minion = G.demon == 4, G.evil[:, 4] & (G.demon != 4)
            if demon.any() and np.abs(got - without)[demon].max() > 1e-9:
                problems.append(f"{char} ({holder}): the Demon drunk, as the town reads it")
            if minion.any() and got[minion].max() > max(0.1, without[minion].max()) + 1e-9 and char == "Sailor":
                problems.append(f"{char} ({holder}): a Minion drunk {got[minion].max():.2f}")
            if not demon.any():
                problems.append(f"{char} ({holder}): no Grimoire has the Demon there")
            if holder is not None:
                other = hints[1][1]
                o = known_broken(G, other, 2)
                real = G.is_(char)[:, holder] & ~G.evil[:, holder] & ~G.evil[:, other]
                if (demon & real).any() and o[demon & real].min() < 1 - 1e-9:
                    problems.append(f"{char}: the Demon's fellow guest drunk only {o[demon & real].min():.2f}")
            return demon
        _town_picture(g, check_reading)
    return check("the Storyteller's drunk choices", not problems, problems or "never the Demon")


def test_fall_of_rome_rules():
    """Fall of Rome's rules on concrete states, worked out by hand (11 players; P5 the Demon, P6
    and P7 Minions unless a case says otherwise)."""
    from botc.characters import SCRIPTS, REGISTRY
    rome = SCRIPTS["fall_of_rome"]
    problems = []
    leg = REGISTRY["Legionary"]
    # Legionaries at P1 and P4, all alive: P1 counts P2, P3; P4 counts P5..P11 (round to P1)
    is_leg = lambda y: y in (0, 3)  # noqa: E731
    if leg.span(11, 0, lambda y: True, is_leg) != [1, 2] or leg.span(11, 3, lambda y: True, is_leg) != list(range(4, 11)):
        problems.append("Legionary spans between Legionaries")
    if leg.span(5, 2, lambda y: y != 4, lambda y: y == 2) != [3, 0, 1]:  # (alone: all the way round, the dead skipped)
        problems.append("a lone Legionary's span: everyone else living")
    seats = ["Sculptor", "Physician", "Spartacus", "Mortician", "Crassus", "Glykon", "Augur",
             "Bad Omen", "Centurion", "Trumpeter", "Actor"]
    g = _public_rig(rome, seats, {}, 2, 0)
    sp = REGISTRY["Spartacus"]
    g.state["spartacus"] = {2: {2}}
    if g.might_register(2) != {"O", "T"}:
        problems.append("Spartacus claimed today: might register as a Townsfolk")
    g.state["spartacus"] = {2: set()}
    if g.might_register(2) != {"O"}:
        problems.append("Spartacus not claimed today: registers only as itself")
    g.night_no = 2
    if not g.falsified(7):
        problems.append("a Bad Omen's information is false")
    g.state["made_sober"] = {2: {7}}
    if g.falsified(7) or g.broken(7):
        problems.append("a Physician's pick gets true information, even a Bad Omen")
    g.state["made_sober"] = {}
    # the Augur (P7) nominated by a Townsfolk (P4, the Mortician): a Bad Omen now, still believing Mortician
    g.state.pop("spartacus", None)
    REGISTRY["Augur"].on_nominated(g, 3, 6)
    if g.char[3] != "Bad Omen" or g.thinks[3] != "Mortician" or 3 not in g.drunk:
        problems.append(f"Augur's nominator: {g.char[3]}, believing {g.thinks[3]}")
    # Cleopatra: no good player nominated (only its Minions) - evil wins at dusk; one good one did - no
    g2 = _public_rig(rome, ["Sculptor", "Physician", "Mortician", "Actor", "Cleopatra", "Glykon", "Augur",
                            "Centurion", "Trumpeter", "Merchant", "Gladiator"], {}, 2, 0)
    g2.state["nominators"] = {2: {5, 6}}
    if REGISTRY["Cleopatra"].dusk(g2, None) != "evil":
        problems.append("Cleopatra: no good player nominated - evil wins")
    g2.state["nominators"] = {2: {5, 6, 0}}
    if REGISTRY["Cleopatra"].dusk(g2, None) is not None:
        problems.append("Cleopatra: a good player (the Sculptor) nominated - the game goes on")
    # Hannibal dealt: two of them, evil, believing they're good; 11 characters
    from botc import Config
    from botc.meta import guess_rates
    cfg = Config(players=11, script="fall_of_rome")
    for s in range(60):
        g3 = Game(cfg, random.Random(s), rates=guess_rates(cfg))
        if "Hannibal" in g3.char:
            hs = [x for x in range(11) if g3.char[x] == "Hannibal"]
            if len(g3.char) != 11 or len(hs) != 2 or not all(x in g3.evil and x in g3.fooled for x in hs) \
                    or any(REGISTRY[g3.thinks[x]].kind != "T" for x in hs):
                problems.append(f"Hannibal deal (seed {s}): {g3.char}, believing {[g3.thinks[x] for x in hs]}")
            break
    # the Glykon (P6) nominates the Sculptor (P1) on day 2: P1 might register evil today and tonight
    # (night 3), not on day 3
    g4 = _public_rig(rome, seats, {}, 2, 0)
    g4.phase, g4.night_no = "day", 2
    REGISTRY["Glykon"].on_nominated(g4, 5, 0)
    seen = []
    for phase, day, night in (("day", 2, 2), ("night", 2, 3), ("day", 3, 3)):
        g4.phase, g4.day, g4.night_no = phase, day, night
        seen.append("M" in g4.might_register(0))
    if seen != [True, True, False]:
        problems.append(f"Glykon's flip until dawn: {seen}")
    # a Winemaker (P3) next to a Townsfolk learning only on night 1 (the Vestal Virgin, P2): its
    # neighbours drunk on night 1 - the Winemaker sober on odd nights
    g5 = _public_rig(rome, ["Sculptor", "Vestal Virgin", "Winemaker", "Mortician", "Crassus", "Glykon", "Augur",
                            "Physician", "Centurion", "Trumpeter", "Actor"], {}, 1, 0)
    REGISTRY["Winemaker"].setup(g5)
    g5.night_no = 1
    if g5.state["winemaker_odd"] or 1 not in REGISTRY["Winemaker"].poisons(g5, 2):
        problems.append("Winemaker: a night-1-only neighbour drunk on night 1")
    # dealing: Legionaries' claims repeat, up to its copies; a Haruspex brings Spartacus, in a Townsfolk's place
    from botc.grimoire import _too_many, Dealer
    if _too_many(["Legionary"] * 3) or not _too_many(["Legionary"] * 4) or not _too_many(["Sculptor"] * 2):
        problems.append("repeated claims: up to 3 Legionaries, 1 Sculptor")
    dl = Dealer(g.ws, g.script, {}, kinds={})
    base = {"T": 7, "O": 1, "M": 2, "D": 1}
    if dl._brought("Crassus", ("Haruspex", "Glykon")) != ("Spartacus",) or \
            REGISTRY["Haruspex"].count_options(base) != [base, {"T": 6, "O": 2, "M": 2, "D": 1}] or \
            REGISTRY["Haruspex"].count_options(base, brought=False) != [base]:
        problems.append("a Haruspex brings Spartacus: dealt anyway, or one more Outsider (the deal brings it itself)")
    # a claiming Spartacus shows the Haruspex a Townsfolk; the believes-good prior counts both Hannibals:
    # 1/4 the Demon x 2 copies / 9 good-looking seats
    g.state["spartacus"] = {g.day: {2}}
    if REGISTRY[sp.shown_as(g, 2)[-1][0]].kind != "T":
        problems.append("Haruspex on a claiming Spartacus: a Townsfolk")
    if abs(g.record.fooled_prior - 0.25 * 2 / 9) > 1e-9:
        problems.append(f"believes-good prior with Hannibal: {g.record.fooled_prior:.4f}, not {0.25 * 2 / 9:.4f}")
    # the first Hannibal to die: good now, and says it was a Hannibal (true there in every Grimoire where it is)
    for s_ in range(60):
        g6 = Game(cfg, random.Random(s_), rates=guess_rates(cfg))
        if "Hannibal" in g6.char:
            h = [x for x in range(11) if g6.char[x] == "Hannibal"][0]
            g6.kill(h, "execution")
            said = [st for st in g6.pending[h] if st.kind == "Hannibal"]
            if h in g6.evil or not said or not REGISTRY["Hannibal"].is_true(g6, said[0]):
                problems.append("the first Hannibal to die: good, and says so")
            break
    return check("Fall of Rome rules", not problems, problems or "16 cases hold")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    ok = all([t() for t in tests])
    sys.exit(0 if ok else 1)
