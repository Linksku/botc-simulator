"""A puzzle (tests/puzzles) as the solver's Table: seats by name, claims, deaths and results in the
engine's statement forms."""
from botc.characters.base import REGISTRY
from botc.solver import Table, statement


def table_for(p):
    seat = {name: i for i, name in enumerate(p["seats"])}
    script = [c for k in ("townsfolk", "outsider", "minion", "demon") for c in p["script"][k]]
    claims = {seat[x]: c for x, c in p["claims"].items()}
    deaths = [(seat[x], t, kind == "died") for kind, t, x in p["events"]]  # ("killed": by day, not executed)
    last = {}  # (a Balloonist's last player)
    sts, by_day = [], set()
    for r in p["said"]:
        if r.get("died_before_learning"):
            continue  # (a Juggler who died before learning: nothing to check)
        sts.append(_statement(r, seat, p, last))
        if "day" in r:
            by_day.add(sts[-1].id)
    return Table(script=script, n=len(p["seats"]), claims=claims, statements=sts, deaths=deaths,
                 me=seat["You"], outsiders=p.get("outsiders"), me_evil=tuple(p.get("you_might_be_evil", ())),
                 day_results=by_day, storyteller=STORYTELLER)


# puzzles' conventions for the Storyteller's calls (Config overrides): none - the rules alone decide
STORYTELLER = {}


def _alive_neighbours(p, x, night):
    """x's living neighbours on that night (dead players are skipped, as an Empath counts)."""
    n = len(p["seats"])
    dead = {p["seats"].index(who) for kind, t, who in p["events"] if t < night or (kind == "died" and t <= night - 1)}
    out = []
    for step in (-1, 1):
        y = (x + step) % n
        while y in dead and y != x:
            y = (y + step) % n
        out.append(y)
    return out


def _statement(r, seat, p, last):
    kind, by = r["kind"], seat[r["by"]]
    window = r.get("night", r.get("day"))
    ps = [seat[x] for x in r.get("players", [])]
    if kind == "Fortune Teller":
        return statement(kind, by, tuple(ps), r["yes"], window)
    if kind in ("Chef", "Clockmaker"):
        return statement(kind, by, None, r.get("pairs", r.get("steps")), window)
    if kind in ("Washerwoman", "Librarian", "Investigator"):
        if r.get("none"):  # ("there are no Outsiders in play")
            return statement(kind, by, None, True, window)
        return statement(kind, by, (ps[0], ps[1], r["character"]), True, window)
    if kind == "Gossip":  # ("Fraser is the Demon": a statement, its truth kills)
        return statement(kind, by, (seat[r["demon"]],), True, window)
    if kind == "Gambler":
        return statement(kind, by, (seat[r["player"]], r["character"]), r["lived"], window)
    if kind == "Acrobat":
        return statement(kind, by, (seat[r["player"]],), r["lived"], window)
    if kind == "Virgin":  # ("Dan nominated me and wasn't executed")
        return statement(kind, by, (seat[r["nominator"]], by), r["executed"], window)
    if kind in ("Ravenkeeper", "Undertaker"):
        return statement(kind, by, (seat[r["player"]], r["character"]), REGISTRY[r["character"]].kind in "MD", window)
    if kind == "Slayer":
        return statement(kind, by, (seat[r["target"]], by), r["died"], window)
    if kind == "Empath":
        nb = ps or _alive_neighbours(p, by, window)
        return statement(kind, by, tuple(nb), r["evil"], window)
    if kind in ("Knight", "Noble"):
        return statement(kind, by, tuple(ps), True, window)
    if kind == "Steward":
        return statement(kind, by, (seat[r["player"]],), True, window)
    if kind == "Seamstress":
        return statement(kind, by, tuple(ps), r["same"], window)
    if kind == "Chambermaid":
        return statement(kind, by, tuple(ps), r["woke"], window)
    if kind == "Juggler":
        return statement(kind, by, tuple((seat[x], c) for x, c in r["guesses"].items()), r["correct"], window)
    if kind == "Dreamer":
        good, evil = sorted(r["characters"], key=lambda c: REGISTRY[c].kind in "MD")
        return statement(kind, by, (seat[r["player"]], good, evil), True, window)
    if kind == "Snake Charmer":
        return statement(kind, by, (seat[r["player"]],), r["became_demon"], window)
    if kind == "Artist":
        return statement(kind, by, ("in play", r["in_play"]), r["answer"], window)
    if kind == "Widow":
        return statement(kind, by, None, True, window)
    if kind == "Balloonist":
        t = seat[r["player"]]
        args = (t,) if by not in last else (last[by], t)
        last[by] = t
        return statement(kind, by, args, True, window)
    raise NotImplementedError(f"puzzle results of the {kind} aren't encoded yet")
