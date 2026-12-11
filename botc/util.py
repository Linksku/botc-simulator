"""Small helpers shared across the simulator."""


def argmax(rng, items, key, resolution=0.0):
    """The best item by `key`, ties broken at random. Differences smaller than `resolution`
    (what a person would notice) don't count."""
    return max(items, key=lambda x: (round(key(x) / resolution) if resolution > 0 else key(x), rng.random()))


def named(about):
    """The seats a statement names - one, or several (a Gossip's "one of P5 and P7 is the Demon")."""
    return tuple(about) if isinstance(about, (tuple, list)) else (about,)


def nearest(x, step, n, keep):
    """The nearest seat to x one way round (step: +1 or -1) for which keep(seat) holds - None if none."""
    y = (x + step) % n
    while y != x:
        if keep(y):
            return y
        y = (y + step) % n
    return None


def pick(rng, pool, k):
    """k items from pool: distinct if there are enough (otherwise with repeats)."""
    return rng.sample(pool, k) if len(pool) >= k else [rng.choice(pool) for _ in range(k)]
