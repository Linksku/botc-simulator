"""Expected win rate: P(good wins) from any point of view, now or after a what-if.

One model, fitted to sample games (calibrate.py), scores a world - who's the demon, who's
evil - in the current state: how sure the room is of that demon, how exposed that evil team
is, how many are alive, how much of them is evil, how many executions good has left. A point
of view averages it over the worlds it thinks possible, weighted by its beliefs:

  "truth"   the Storyteller, who sees the Grimoire - and so the evil team, who know who's evil
            (with the Spy they know every character too, but the model only uses alignment)
  "public"  the room: public information only
  p         player p's own information: a good player's notebook; an evil player who knows
            their team sees the truth; one who doesn't (under 7 players) sees the room's view,
            knowing only that they're evil

What-ifs: `removed` players gone (executed, or a Demon that killed itself), `kills` more good
players dead (nights to come). A world whose Demon is removed is a good win.

Uses (not exhaustive): the Storyteller balancing its calls, the Imp weighing a starpass,
good deciding whether an execution is worth it on a day off.
"""
import numpy as np

FEATURES = ("bias", "room's P(demon)", "evil team's exposure", "alive", "evil share", "shots left")


def world_features(g, removed=(), kills=0):
    """Per world: the model's features, whether the Demon is still alive, and how many are."""
    ws = g.ws
    p_demon, p_evil = (np.asarray(x) for x in g.room.beliefs())
    A = np.zeros(g.n + 1, dtype=bool)  # (index -1: no Demon, an empty Minion slot - never alive)
    A[list(g.alive)] = True
    A[list(removed)] = False
    alive = int(A.sum()) - kills
    p_demon, p_evil = ws.pad(p_demon), ws.pad(p_evil)
    d, ms = ws.demon, ws.minions
    demon_alive, minions_alive = A[d], A[ms]
    evil_alive = demon_alive + minions_alive.sum(axis=1)
    exposed = (p_evil[d] * demon_alive + (p_evil[ms] * minions_alive).sum(axis=1)) / np.maximum(evil_alive, 1)
    demon_alive = np.where(d >= 0, demon_alive, minions_alive.any(axis=1))  # (no Demon yet: a Summoner's to come)
    X = np.column_stack([
        np.ones(ws.size), p_demon[d], np.where(evil_alive > 0, exposed, 1.0),
        np.full(ws.size, alive / g.n), evil_alive / max(alive, 1), np.full(ws.size, ((alive - 1) // 2) / g.n)])
    return X, demon_alive, evil_alive, alive


def world_wins(g, removed=(), kills=0):
    """Per world: P(good wins) from the state after the what-if. It depends only on public
    information, so it's shared by every point of view (cached until the room learns more)."""
    key = (g.record.version, g.room.version, tuple(sorted(removed)), kills, len(g.alive))
    cache = g.__dict__.setdefault("_world_wins", {})
    if key not in cache:
        if len(cache) > 64:
            cache.clear()
        cache[key] = _world_wins(g, removed, kills)
    return cache[key]


def _world_wins(g, removed, kills):
    X, demon_alive, evil_alive, alive = world_features(g, removed, kills)
    w = g.meta.st_model
    if w:
        p = 1 / (1 + np.exp(-np.clip(X @ np.asarray(w), -30, 30)))
    else:  # before a model is fitted: the room's read of the demon, over the shots left - as the
        # living thin out to `alive`, the others' share of suspicion shrinks with them (a charged Po
        # at six: skipping the execution leaves three to choose from, not six)
        now = max(len(g.alive - set(removed)) - 1, 1)
        q = X[:, 1]
        f = max(alive - 1, 1) / now
        q = q / np.maximum(q + (1 - q) * f, 1e-9)
        p = 1 - (1 - q) ** max(1, (alive - 1) // 2)
    p = np.where(evil_alive >= alive, 0.0, p)  # nobody good left to stop them
    if alive <= 2:
        p = np.zeros_like(p)
    return np.where(demon_alive, p, 1.0)


def weights(g, view):
    """How much `view` believes in each world (sums to 1)."""
    ws = g.ws
    knowing = view != "truth" and view != "public" and view in g.evil and view not in g.fooled  # (not a Marionette)
    truth = g.truth_world() if view == "truth" or (knowing and g.knows_team) else None
    if truth is not None:
        out = ws.zeros()
        out[truth] = 1.0
        return out
    if view == "truth" or knowing and g.knows_team:  # (no world fits the truth: the evil team's shape changed)
        w = g.room.world_weights() * ws.is_evil[sorted(g.evil)].all(axis=0)
        return w / w.sum() if w.sum() > 0 else g.room.world_weights()
    if view == "public":
        return g.room.world_weights()
    if knowing:  # knows only that they're evil
        w = g.room.world_weights() * ws.is_evil[view]
        return w / w.sum()
    return g.know(view).world_weights()


def win_chance(g, view="truth", removed=(), kills=0):
    """P(good wins) as `view` sees it, after the what-if."""
    return float(weights(g, view) @ world_wins(g, removed, kills))


def kill_odds(g, view, executed):
    """{kills: P}: how many can die tonight - by which Demon the town believes it is (the public
    Grimoire picture; `view` for later), and its state: a Po that chose nobody last night kills three, a Zombuul nobody after
    a day with a death; and more with an Outsider executed and a Godfather alive. `executed`: the
    seat executed today, True (someone), or None (nobody)."""
    from .characters.base import REGISTRY, Character
    rec = g.record
    quiet = g.night_no >= 2 and not any(rec.death_window[x] == g.night_no + 0.5 for x in rec.night_killed)
    death_today = executed is not None or bool(g.state.get("day_deaths", {}).get(g.day))
    demons = [c for c in g.script if c.kind == "D"]
    bonus = [c for c in g.script if type(c).grim_kill_bonus is not Character.grim_kill_bonus]
    if len({c.most_kills(quiet, death_today) for c in demons}) == 1 and not bonus:  # (every Demon alike: no need to ask)
        return {demons[0].most_kills(quiet, death_today): 1.0}
    nb = g.room  # (which Demon it is, a Godfather there: the town's shared reading - each player's own costs too much)
    if nb.picture() is None or getattr(nb, "grim_weights", None) is None:  # (no Grimoire picture: each Demon alike)
        out = {}
        for c in demons:
            k = c.most_kills(quiet, death_today)
            out[k] = out.get(k, 0.0) + 1 / len(demons)
        return out
    G, w = nb.grim_weights
    most = np.array([REGISTRY[c].most_kills(quiet, death_today) if REGISTRY[c].kind == "D" else 0 for c in G.names] + [0])
    k = most[G.demon_type()]  # (-1: no Demon yet - none)
    for c in G.names:
        bonus = REGISTRY[c].grim_kill_bonus(G, executed)
        if bonus is not None:
            k = k + bonus
    return {int(v): float(w[k == v].sum()) for v in np.unique(k)}


def demon_urgency(g):
    """Per player: how many they'd kill tonight if they're the Demon, relative to the average - by the
    town's picture of which Demon each would be (a likely Po that held back last night: three; a
    likely Pukka: one, and not until tomorrow) - so between two suspects, the deadlier goes first.
    None without a picture."""
    from .characters.base import REGISTRY
    key = (g.record.version, g.room.version, g.day)
    cache = g.__dict__.setdefault("_urgency", {})
    if key in cache:
        return cache[key]
    nb, out = g.room, None
    if nb.picture() is not None and getattr(nb, "grim_weights", None) is not None:
        G, w = nb.grim_weights
        rec = g.record
        quiet = g.night_no >= 1 and not any(rec.death_window[x] == g.night_no + 0.5 for x in rec.night_killed)
        most = np.array([REGISTRY[c].most_kills(quiet, False) if REGISTRY[c].kind == "D" else 0 for c in G.names] + [0])
        k = most[G.demon_type()].astype(float)
        has = G.demon >= 0
        num = np.bincount(G.demon[has], weights=(w * k)[has], minlength=g.n)
        den = np.bincount(G.demon[has], weights=w[has], minlength=g.n)
        mean = float((w * k)[has].sum() / max(w[has].sum(), 1e-12))
        out = [float(num[x] / den[x]) / mean if den[x] > 1e-9 and mean > 0 else 1.0 for x in range(g.n)]
    cache.clear()
    cache[key] = out
    return out


def execution_pays(g, view, x):
    """Is executing x today worth more than no execution, as `view` sees it? Tonight the Demon
    kills as `view` expects it can (kill_odds: a Shabaloth two; a Zombuul none after a day with a
    death); executing also removes x - the win, if x is the Demon."""
    with_x = sum(p * win_chance(g, view, removed=(x,), kills=k) for k, p in kill_odds(g, view, x).items())
    without = sum(p * win_chance(g, view, kills=k) for k, p in kill_odds(g, view, None).items())
    return with_x >= without


def features(g):
    """The model's features for the true world now (what calibration fits the model on)."""
    X = world_features(g)[0]
    return X[weights(g, "truth").argmax()].tolist()


def fit_logistic(samples, iters=25, ridge=1e-3):
    """Logistic regression by Newton's method: samples are (features, won) pairs."""
    X = np.array([x for x, _ in samples], dtype=float)
    y = np.array([float(won) for _, won in samples])
    w = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        grad = X.T @ (y - p) - ridge * w
        hess = (X * (p * (1 - p))[:, None]).T @ X + ridge * np.eye(len(w))
        w = w + np.linalg.lstsq(hess, grad, rcond=None)[0]
    return w.tolist()
