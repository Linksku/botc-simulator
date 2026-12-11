"""What was said: role claims and relayed whispers.

These are records of statements only. How believable they are is worked out by each
player from their own memory of them (knowledge.py).
"""


def fmt_results(results):
    return ", ".join(f"P{t + 1}={'WOLF' if r else 'good'}" for t, r in results.items()) or "no results"


class Claim:
    """A claim to hold `role`. Seer claims carry results. `audience` is None for a
    public claim, or the single player it was whispered to."""
    __slots__ = ("id", "claimant", "role", "kind", "results", "audience", "day", "active")

    def __init__(self, cid, claimant, role, kind, day, audience=None):
        self.id = cid
        self.claimant = claimant
        self.role = role
        self.kind = kind          # seer_first / seer_counter / whisper / role_first / role_counter
        self.results = {}         # target -> claimed is_wolf (everything said; listeners may forget some)
        self.audience = audience
        self.day = day
        self.active = True

    def results_str(self):
        return fmt_results(self.results)


class Relay:
    """Public statement by `relayer`: "`claimant` privately claimed `role` to me, with these
    results". The claimant then confirms or denies it (`response`), unless dead."""
    __slots__ = ("id", "relayer", "claimant", "role", "results", "day", "response")

    def __init__(self, rid, relayer, claimant, role, results, day):
        self.id = rid
        self.relayer = relayer
        self.claimant = claimant
        self.role = role
        self.results = dict(results)
        self.day = day
        self.response = None      # "confirm", "deny", or None if the claimant couldn't answer
