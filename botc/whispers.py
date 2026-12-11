"""Private conversations: who tells whom what, and what each listener can work out from it.

Each day, before nominations, every living player talks privately with a few others
(whisper_partners): good players with those they think most likely good and those their own
results are about; evil players with whoever they know least about. In each conversation both
say what they are - good players the truth, to someone they trust (hidden ones included:
that's how they share while staying out of the Demon's sight), evil players their bluff - and
what their abilities told them. A confirmed-good player hears from everyone.

What a listener can work out is whatever the rules make of it: a private claim is weighed in
the hypothetical Grimoires the listener reasons over (grimoire.personal), like a public one -
so two players claiming one character (privately or publicly), a Washerwoman naming the
listener's real unclaimed character, or the listener's own result naming the teller as the
character they now claim, all count without rules of their own. The risk: an evil listener
learns the teller's real character.
"""
def players_in(args):
    """Every player a statement's arguments mention."""
    if isinstance(args, bool):  # (a flag, not a seat: a Professor's "named the day before")
        return set()
    if isinstance(args, int):
        return {args}
    if isinstance(args, (tuple, list)):
        return set().union(*(players_in(a) for a in args)) if args else set()
    return set()


class Whispers:
    def hold(self, p, st):
        """p now has result `st` (their ability's, or an evil bluffer's invention): to share
        publicly at the next day, and privately with anyone they talk to."""
        self.pending[p].append(st)
        self.results[p].append(st)
        if self.plays_evil(p) and p not in self.deluded:  # calibration: how often evil's inventions happen to be true
            f = self.behaviour["fake"].setdefault(st.kind, [0, 0])
            f[0] += bool(self.registry[st.kind].is_true(self, st))
            f[1] += 1

    def whisper(self):
        """The day's private conversations."""
        k = self.cfg.whisper_partners
        if not k or not any(c.claimable for c in self.script):
            return
        rng = self.rng
        talked = set()
        talkers = sorted(self.alive)
        rng.shuffle(talkers)
        for p in talkers:
            for q in self.whisper_partners(p, k, talked):
                self.converse(p, q)
                talked.add(frozenset((p, q)))
        hub = self.confirmed_good()
        if hub is not None:  # everyone tells the confirmed player everything
            for p in sorted(self.alive):
                if p != hub and frozenset((p, hub)) not in talked:
                    self.converse(p, hub)

    def whisper_partners(self, p, k, talked):
        rng = self.rng
        others = [x for x in self.alive if x != p and frozenset((p, x)) not in talked]
        if self.plays_evil(p):  # learn about whoever evil knows least about
            team = self.teammates(p)
            pool = [x for x in others if x not in team]
            return sorted(pool, key=lambda x: (x in self.evil_known, rng.random()))[:k]
        p_evil = self.know(p).beliefs()[1]
        about = set().union(*(players_in(st.args) for st in self.results[p])) if self.results[p] else set()
        return sorted(others, key=lambda x: (-(1 - p_evil[x]) - 0.5 * (x in about), rng.random()))[:k]

    def trusts(self, a, b):
        """Does good player a trust b enough to tell them? Cagey at first (well above average
        trust), more open as the game goes on (anyone not suspected)."""
        prior = (self.cfg.minions + 1) / self.n
        return self.know(a).beliefs()[1][b] < prior * (0.6 + 0.6 * (1 - self.time_left()))

    def converse(self, a, b):
        self.tell(a, b)
        self.tell(b, a)

    def tell(self, a, b):
        """a tells b privately what they are and what they've learned."""
        me = self.presents_as(a)
        if me is None or not me.claimable:
            return
        if not self.plays_evil(a) and not self.trusts(a, b):
            return  # good players only tell people they trust
        self.state.setdefault("whispered", set()).add(a)
        if b in self.evil and b not in self.fooled:  # the risk of trusting the wrong person (a Marionette: it's told)
            if a not in self.evil:
                self.evil_known[a] = me.name
            return
        self.state.setdefault("whispered", set()).add(a)  # (the Storyteller hears what they claim)
        nb = self.know(b)
        nb.hear_private_claim(a, me.name)
        for st in self.results[a]:  # a's results, as a says them
            nb.hear_statement(st)
