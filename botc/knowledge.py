"""What each good player knows, and how they turn it into beliefs.

Same design as the werewolf simulator: the engine publishes public events to everyone and
private events to one player; each good player's beliefs come only from their own Notebook.

  public, always remembered (PublicRecord):
    deaths          nobody's character is revealed, but anyone who died and the game went on
                    wasn't the demon; a night-kill victim was probably good (the demon rarely
                    kills its own minions)
  public, each item kept with chance 1 - forget:
    nominations     who nominated whom
    votes           who voted yes / no on each nomination
    stated reads    what other players (alive or dead) say about who looks evil
  private:
    own alignment   "I'm good"
    own character   what they believe they are
    told            what others claimed to them privately (weighed in their own Grimoires)
    demeanor        their own daily observations of every player

Beliefs are over every (demon, minions) assignment; marginalising gives P(each player is
the demon) and P(each player is evil). Nominations and votes are scored with the measured
rates in Meta, by the nominator's / voter's and the nominee's type in each world.

Uninformative votes are skipped: anyone votes for their own nomination, and nobody's vote
on themselves says anything.
"""
import math

import numpy as np

from .characters.base import REGISTRY
from .meta import obs_var
from .statements import handler, registration_q, speaker_ll, statement_vector
from .worlds import BIG


class PublicRecord:
    """Everything public, shared by every notebook. Evidence is kept as keyed entries, never as
    running sums: recording the same thing twice is a no-op, and anything derived (the
    per-player leans, the facts' likelihood) is recomputed from the entries."""

    def __init__(self, ws, meta):
        self.ws, self.meta = ws, meta
        self.n = ws.n
        self._not_demon = {}         # player -> log-odds they're the Demon after dying while the game went on
        self._lean = {}              # key -> (player, log P(evidence | evil) / P(evidence | good))
        self._facts = {}             # statement id -> a public fact (a Slayer's kill, a Virgin's nomination)
        self.new_players = set()
        # hypothetical Grimoires, shared by every notebook (grimoire.py): set up by the engine
        self.script, self.rng, self.room = None, None, None
        self.death_window = np.full(self.n, np.inf)   # when each player died (for the Poisoner)
        self._grims, self._grims_key = None, None
        self._dealt = None           # the Grimoires as dealt (as the game began), before hidden changes
        self._evolved = None         # what they were last run forward with
        self._deals = 0              # how many sets of Grimoires have been dealt (each named apart)
        self.thin = False            # a picture drawn from them had too little support (grimoire.picture)
        self.night = 0               # the latest night begun
        self.fooled_prior = None     # P(a player believing they're good is evil without knowing: a Marionette)
        self.truthful_claims = False  # every good player claims what they believe they are (a puzzle's rule)
        self.claims = {}             # player -> the character they publicly claim
        self.kinds = {}              # player -> "T" / "O": said only that they're a Townsfolk / an Outsider
        self.night_killed = set()    # killed by the Demon (so, almost surely good)
        self.revivals = []           # (seat, death window, killed at night, night revived): seen dead, then back
        self.abilities_taken = {}    # character -> the night a Philosopher claimant started using it
        self.drunk_hints = []        # announced choices that make someone drunk (hint_drunk)
        self.kill_order = {}         # night -> the living, most killable first, as the public saw them then
        self.spartacus = {}          # day -> who publicly claimed to be Spartacus ("I Am Spartacus!")
        self.sober_hints = []        # (night, claimant, targets, character): said it made them sober (a Physician)
        self.nominations = []        # (day, nominator, nominee): every nomination, public
        self.duels = []              # (day, challenger, challenged): a Gladiator claimant's public challenges
        self.yes_votes = []          # (day, voter, nominee): every raised hand, public
        self.changes = []            # (night, player, was, now): characters publicly said to have changed
        self.storm = None            # the good character a Storm Catcher keeps from dying but by execution
        self.claims_ll = ws.zeros()  # per world: what the claims say (duplicates, the Outsider count)
        self.claims_version = 0
        self.claims_dealt, self._claims_snapshot = 0, None
        self._counter = None         # the Dealer's counting, for claims_fit
        self.day = 0
        self.version = 0
        self._shared = {}

    def dealt_claims(self, claims=None):
        """The claims as the Grimoires are dealt from: a good player now claiming an evil character it was made (a
        Pit-Hag's - on the public timeline, `changes`) is dealt as what it was; the hidden history
        makes it that character again (Character.grim_night)."""
        claims = dict(self.claims if claims is None else claims)
        for _night, x, was, now in self.changes:
            if claims.get(x) == now and now in REGISTRY and REGISTRY[now].kind in "MD" and was in REGISTRY:
                claims[x] = was
        return claims

    def lean(self, key, p, value):
        """Public evidence about one player's alignment (log P(it | evil) / P(it | good)), once per key."""
        self._add_lean(key, p, value)

    def _add_lean(self, key, p, value):
        if key not in self._lean:
            self._lean[key] = (p, value)
            self.version += 1

    @property
    def evil_lean(self):
        """Per player: log P(the night deaths so far | evil) / P(... | good)."""
        out = [0.0] * self.n
        for p, v in self._lean.values():
            out[p] = -BIG if v == -BIG or out[p] == -BIG else out[p] + v
        return out

    @property
    def not_demon(self):
        return [self._not_demon.get(p, 0.0) for p in range(self.n)]

    def grims(self):
        """The shared hypothetical Grimoires: dealt from the room's beliefs, given the claims;
        re-dealt when the claims change."""
        K = self.meta.cfg.grim_particles
        if not K or self.script is None or not any(c.claimable for c in self.script):
            return None  # nothing to reason about character by character (the bare structure)
        # re-dealt when the claims have changed - at most once a day (claims revealed mid-day are
        # taken in the next morning; until then the day's hypotheses stand) - and after every death,
        # and every quiet night that says something (deal_key) - and the morning after a picture
        # from them ran thin (few Grimoires fit what's been seen: deal again, from the beliefs now)
        key = self.deal_key()
        old = self._grims_key if isinstance(self._grims_key, tuple) else (self._grims_key, None, None)
        stale = self._grims is None or old[1:] != key[1:] or (
            (old[0] != key[0] or self.thin) and self._grims.day != self.day)
        if stale:
            self.thin = False
            self._deals += 1
            from .grimoire import Dealer
            from .history import hooks_in
            scores = self.room._scores(None)
            p = np.exp(scores - scores.max())
            p /= p.sum()
            if hooks_in([c.name for c in self.script]):
                # dealt as the game began: a dead player may have been the Demon then (a starpass, a
                # jump), or evil (a Fang Gu that jumped) - half the Grimoires are drawn as if the
                # deaths said nothing (the alignments can't hold such histories; the Grimoires can)
                soft = scores - self.ws.scores(self.ws.zeros(), self.evil_lean, self.not_demon) \
                    + (0 if self.ws.flat else self.ws.log_prior)
                q = np.exp(soft - soft.max())
                p = 0.5 * p + 0.5 * q / q.sum()
            # and a quarter as if no result could be trusted (a Vortox makes them all lie): the claims alone
            c = np.exp(self.claims_ll - self.claims_ll.max())
            p = 0.75 * p + 0.25 * c / c.sum()
            hidden = min(max(1 - len(self.claims) / self.n, 0.02), 0.98)
            hints = {}  # (what public statements point at: a twins claim's pair, the Evil Twin)
            for sts in self.room.blocks.values():
                for st in sts:
                    hints.update(handler(st.kind).type_hints(st))
            dealer = Dealer(self.ws, self.script, self.dealt_claims(), hide_good=hidden, hide_evil=hidden,
                            random_claim=self.meta.cfg.minion_random_claim, kinds=self.kinds,
                            evil_kind_T=self.meta.evil_kind_T, misclaims=not self.truthful_claims, hints=hints)
            G = None
            if self.meta.cfg.grim_build:  # every Grimoire, when there are few enough (grimoire.build)
                from .grimoire import build
                G = build(dealer, self, cap=self.meta.cfg.grim_build_cap)
                if G is not None:
                    G.proposal = np.zeros(G.K)  # (listed, not drawn: the weights are the priors themselves)
            if G is None:
                # drawn - part of them spread evenly over who's the Demon ("assume P is the Demon":
                # nobody who's the Demon in many middling worlds is left without any)
                lead = self.ws.demon + 1  # (-1: no Demon - one more group, as likely as any player's)
                counts = np.bincount(lead, minlength=self.ws.n + 1)
                even = 1.0 / np.count_nonzero(counts) / counts[lead]
                p = 0.75 * p + 0.25 * even
                # ...and, where a Demon's execution can let the game go on (a Mastermind's day, a Zombuul
                # seeming to die), a share for each player executed yesterday or today having been the
                # Demon: the alignments say they weren't (they died, the game went on) - the rules allow it
                if any(c.extra_day or c.seems_to_die for c in self.script):
                    dw = self.death_window
                    recent = [x for x in range(self.n) if x not in self.night_killed and self.day - 0.5 <= dw[x] < np.inf]
                    was = np.isin(self.ws.demon, recent)
                    if was.any():
                        p = 0.9 * p + 0.1 * was / was.sum()
                # ...never a world the claims can't be dealt in (the even share and the deaths-blind
                # one ignore the claims): drawn, it's a Grimoire that fails - a wasted slot
                fits = np.isfinite(self.claims_ll)
                if fits.any():
                    p = np.where(fits, p, 0.0)
                    p /= p.sum()
                G = dealer.deal(p, K, self.rng)
                G.proposal = np.log(p[G.w])
            G.serial = ("deal", self._deals)  # names this set in the shared cache (ids get reused)
            G.rates = self.meta
            G.death_window = self.death_window
            G.rec = self
            G.day = self.day
            self._dealt, self._grims, self._grims_key = G, G, key
            self.version += 1  # results about characters now read through these
        # the dealt Grimoires are run forward through the nights again at each dawn and dusk (so a
        # night's choices already allow for the day's execution - a Scarlet Woman taking over):
        # hidden changes, as what's been seen allows (history.py)
        key = (self._dealt.serial, self.day, self.night)
        if self._evolved != key:
            self._evolved = key
            from .history import evolve
            S = self._dealt
            G = evolve(S, self, self.rng, tries=self.meta.cfg.grim_histories)
            if G is not None:
                G.serial = key  # (names this set in the shared cache)
                self._grims = G
                self.version += 1
            elif self._grims is not S:
                self._grims = S
                self.version += 1
            self._grims.day = self.day
        return self._grims

    def deal_key(self):
        """What the hypothetical Grimoires were dealt for: the claims, every death and revival seen
        (a new one: dealt afresh), each night nobody died while a claimed character made that mean
        something (Character.quiet_tells: a Gossip, a Gambler, a Fool, a Tea Lady), and each public change
        of character (a Pit-Hag's)."""
        from .characters.base import REGISTRY
        deaths = int(np.isfinite(self.death_window).sum()) + len(self.revivals)
        telling = any(REGISTRY[c].quiet_tells for c in self.claims.values() if c in REGISTRY)
        quiet = sum(1 for t in range(2, int(self.night) + 1)
                    if not any(self.death_window[x] == t + 0.5 for x in self.night_killed)) if telling else 0
        return (self.claims_dealt, deaths, quiet, len(self.changes))  # (a public change of character: dealt afresh too)

    def survived(self, night, p, p_killed_if_good):
        """p wasn't the Demon's victim tonight, though a good p would have been with this chance."""
        self._add_lean(("survived", night, p), p, -math.log(1 - min(p_killed_if_good, 0.9)))

    def add_fact(self, st):
        if st.id not in self._facts:
            self._facts[st.id] = st
            self.version += 1

    @property
    def facts_ll(self):
        """Per world: the hard public facts alone (for 'confirmed by the facts')."""
        out = self.ws.zeros()
        for st in self._facts.values():
            out = out + self.statement_ll(st)
        return out

    def hint_drunk(self, night, holder, char, prob, target=None, target_char=None, unless_townsfolk=None,
                   kind_of=None):
        """Public: a `char` claimant (`holder`) says their ability made someone drunk that night -
        `target`, or whoever holds `target_char` (a Courtier's pick) - with this chance, if they're
        really that character; or `unless_townsfolk`, if the player `kind_of` (by default the
        target) isn't a Townsfolk (a Sailor's pick). The Grimoires weigh it in (grimoire.known_broken)."""
        self.drunk_hints.append({"night": night, "holder": holder, "char": char, "prob": prob,
                                 "target": target, "target_char": target_char, "unless_townsfolk": unless_townsfolk,
                                 "kind_of": target if kind_of is None else kind_of})

    def claims_fit(self, claims, kinds=None):
        """Per world: log P(these claims | who's evil), by the Dealer's own counting
        (grimoire.Dealer.claims_ll): duplicates, the Outsider count, bluffs of characters a good
        player also claims - whatever the setup rules make of them. `kinds`: partial claims."""
        if self.script is None or not any(c.claimable for c in self.script):
            return self.ws.zeros()
        kinds = self.kinds if kinds is None else kinds

        def compute():
            if self._counter is None:
                from .grimoire import Dealer
                self._counter = Dealer(self.ws, self.script, {}, random_claim=self.meta.cfg.minion_random_claim,
                                       evil_kind_T=self.meta.evil_kind_T)
            self._counter.recount(claims, kinds)
            return self._counter.claims_ll()
        return self.shared(("claims fit", frozenset(claims.items()), frozenset(kinds.items())), compute)

    def set_claims_ll(self, ll):
        snapshot = (frozenset(self.claims.items()), frozenset(self.kinds.items()))
        if snapshot != self._claims_snapshot:
            self._claims_snapshot = snapshot
            self.claims_dealt += 1
        self.claims_ll = ll
        self.claims_version += 1  # results that refer to characters read differently now
        self.version += 1

    def died_not_demon(self, p, hard=True, p_go_on=0.05):
        """p died and the game went on: not the Demon - or, if the game could have gone on with
        them the Demon (a Zombuul seeming to die, a Mastermind's extra day), less likely: by
        that chance, `p_go_on`."""
        v = -BIG if hard else math.log(max(p_go_on, 0.01))
        if self._not_demon.get(p, 0.0) > v:
            self._not_demon[p] = v
            self.version += 1

    def revived(self, p, seen=True):
        """p came back to life (a Professor, a Shabaloth) - in public if `seen` (one dead and
        back the same night, nobody saw die). The death stays on record: a night's deaths still
        add up with it, and the revival needs a reviver."""
        if seen:
            self.revivals.append((p, self.death_window[p], p in self.night_killed, self.night))
            # (a Professor brings back only a Townsfolk; a Shabaloth's Storyteller, mostly a good player)
            self._add_lean(("revived", p), p, -1.5)
        self.death_window[p] = np.inf
        self.night_killed.discard(p)
        self.version += 1

    def night_victim(self, p, n_alive_good, n_alive_minions):
        """The demon chose p: likely a good player, rarely one of its minions."""
        km = self.meta.kill_minion
        if n_alive_minions:
            self._add_lean(("victim", p), p, math.log((km / n_alive_minions) / ((1 - km) / max(n_alive_good, 1))))
        else:
            self._add_lean(("victim", p), p, -BIG)

    @property
    def reading(self):
        """What alignment-level readings of results depend on: the claims, and the Grimoires
        dealt so far (results about characters are read through them). The Grimoires are the
        latest dealt - never dealt here, since dealing itself reads the results."""
        return (self.claims_version, None if self._grims is None else self._grims.serial)

    def statement_ll(self, st, private=False):
        """Per-world log-likelihood of one statement on its own (facts; what-ifs)."""
        return self.shared(("stmt", st.id, private, self.reading), lambda: statement_vector(
            self.ws, st, registration_q(self.meta, st, self.claims), private, dict(self.claims), self._grims))

    def speaker_ll(self, speaker, sts, private):
        """Per-world log-likelihood of everything `speaker` has said (statements.speaker_ll),
        shared by every notebook that heard the same."""
        key = ("speaker", speaker, tuple(st.id for st in sts), private, self.reading)
        return self.shared(key, lambda: speaker_ll(self.ws, speaker, sts, private, dict(self.claims), self.meta,
                                                   self._grims))

    def shared(self, key, compute):
        v = self._shared.get(key)
        if v is None:
            if len(self._shared) > 4096:
                self._shared.clear()
            v = self._shared[key] = compute()
        return v


def _social_coefs(meta):
    """Per (actor type, target type): log-likelihood of a [nomination, yes vote, no vote]."""
    c = getattr(meta, "_social_coefs", None)
    if c is None:
        c = meta._social_coefs = {
            ta + tb: np.array([math.log(meta.nominate[ta][tb]), math.log(meta.yes[ta][tb]),
                               math.log(1 - meta.yes[ta][tb])])
            for ta in "DMG" for tb in "DMG"}
    return c


def social_ll(ws, meta, noms, votes):
    """Per-world log-likelihood of remembered nominations (a, b) and votes (voter, nominee, yes).

    Each record is scored by its actor's and target's type in the world (D, M or G). Start
    from "everyone is good"; each evil player then adds a correction for their own type, and
    each pair of evil players a further correction for both ends being evil. A world has one
    demon and a few minions, so each correction is a lookup by the world's evil players."""
    recs = {}  # (actor, target) -> [nominations, yes votes, no votes]
    for a, b in noms:
        recs.setdefault((a, b), [0, 0, 0])[0] += 1
    for v, x, said in votes:
        recs.setdefault((v, x), [0, 0, 0])[1 if said else 2] += 1
    if not recs:
        return ws.zeros()
    A = np.array([k[0] for k in recs])
    B = np.array([k[1] for k in recs])
    L = {tt: c @ np.array(list(recs.values()), dtype=float).T for tt, c in _social_coefs(meta).items()}
    n = ws.n
    # each player's correction for being the demon / a minion (as actor or target)
    single = {t: np.bincount(A, L[t + "G"] - L["GG"], n) + np.bincount(B, L["G" + t] - L["GG"], n) for t in "DM"}
    # both ends evil: the correction beyond the two singles
    pair = {}
    for tt in ("DM", "MD", "MM"):
        P = np.zeros((n, n))
        np.add.at(P, (A, B), L[tt] - L[tt[0] + "G"] - L["G" + tt[1]] + L["GG"])
        pair[tt] = P
    # (padded: index -1 - no Demon, an empty Minion slot - reads 0)
    single = {t: np.append(v, 0.0) for t, v in single.items()}
    pair = {tt: np.pad(P, ((0, 1), (0, 1))) for tt, P in pair.items()}
    d, ms = ws.demon, ws.minions
    out = single["D"][d] + single["M"][ms].sum(axis=1)
    out += (pair["DM"][d[:, None], ms] + pair["MD"][ms, d[:, None]]).sum(axis=1)
    for i in range(ms.shape[1]):
        for j in range(ms.shape[1]):
            if i != j:
                out += pair["MM"][ms[:, i], ms[:, j]]
    return out


class Notebook:
    """One good player's knowledge. `me` is None for the public observer: a virtual good
    player who only hears public talk - evil uses it to read the room."""

    def __init__(self, record, me, rng, trust, read_skill, forget, attention=0):
        self.rec, self.meta, self.ws = record, record.meta, record.ws
        n = self.ws.n
        self.me = me
        self.rng = rng
        self.trust, self.forget = trust, forget
        self.evil_facts = [0.0] * n
        self.demon_facts = [0.0] * n
        if me is not None:  # I'm not evil - unless as one who wouldn't know (a Marionette): then rarely
            self.evil_facts[me] = -BIG if record.fooled_prior is None else math.log(record.fooled_prior)
            self.demon_facts[me] = -BIG
        self.cue_sum = [0.0] * n
        self.cue_n = [0] * n
        self.obs_var = obs_var(read_skill)
        self.shares = {}                       # sharer -> (weight, {target: (mean, count)})
        self.social_days = {}                  # day -> nominations and votes remembered
        # Evidence is a ledger of keyed entries, never a running sum: the same thing heard twice
        # counts once, and entries that depend on the public claims are recomputed from them.
        self.blocks = {}                       # speaker -> their results, judged together
        self.facts = []                        # public facts (a Slayer's kill, a Virgin's execution)
        self._said = (None, None)
        self.attention = attention             # how many of other players' results one can track (0: all)
        self.bluffing = False                  # my own public claim is a bluff (the claims read differently to me)
        self.trusted = set()                   # players I take as good and sober (blind trust; grimoire.py)
        self.my_char = None                    # what I believe I am
        self.heard = set()                     # statement ids already taken in
        self.told = {}                         # player -> the character they told this player privately
        self.version = 0
        self._cache = {}

    def re_read(self, x, before, was_good):
        """x's alignment changed at night `before` (publicly known: a Demon charmed into the Snake
        Charmer said so). What x said before then was said as the other side: made up if they were
        evil - dropped; honest if they were good - kept as plain facts (no speaker to doubt)."""
        old = [st for st in self.blocks.get(x, []) if st.window < before]
        if not old:
            return
        self.blocks[x] = [st for st in self.blocks[x] if st.window >= before]
        if was_good:
            self.facts.extend(old)
        self.trusted.discard(x)
        self.version += 1

    def copy_for(self, me):
        """A notebook for player `me`, who starts reasoning as a good player now (they turned
        good mid-game): everything this one (the public observer's) holds."""
        nb = Notebook(self.rec, me, self.rng, self.trust, 0.3, self.forget, self.attention)
        nb.shares = dict(self.shares)
        nb.social_days = dict(self.social_days)
        nb.blocks = {sp: list(sts) for sp, sts in self.blocks.items()}
        nb.facts = list(self.facts)
        nb.heard = set(self.heard)
        nb.version += 1
        return nb

    def _keep(self):
        return self.forget <= 0 or self.rng.random() >= self.forget

    # ---------------------------------------------------------------- updates
    def observe(self, t, y):
        self.cue_sum[t] += y
        self.cue_n[t] += 1
        self.version += 1

    def my_reads(self):
        return {t: (self.cue_sum[t] / k, k) for t, k in enumerate(self.cue_n) if k}

    def hear_share(self, sharer, reads, p_good):
        if self._keep():
            self.shares[sharer] = (self.trust * p_good, reads)
            self.version += 1

    def hear_statement(self, st, private=False):
        """An ability result: shared publicly, or (private) this player's own. Nobody can track
        everyone's results: past `attention` of other players' results, a random one already
        held is forgotten. Your own results and public facts (a Slayer's shot, a Virgin's
        nomination, a duplicate claim) are always kept."""
        if st.id in self.heard:  # already heard it (privately, then again in public)
            return
        self.heard.add(st.id)
        if handler(st.kind).is_fact(st):
            self.facts.append(st)
        else:
            if self.attention and st.speaker != self.me:
                held = [(sp, x) for sp, sts in self.blocks.items() if sp != self.me for x in sts]
                if len(held) >= self.attention:
                    sp, x = held[self.rng.randrange(len(held))]
                    self.blocks[sp].remove(x)
            self.blocks.setdefault(st.speaker, []).append(st)
        self.version += 1

    def statements_ll(self):
        """Per world: the results and facts I've heard, scored on alignments alone."""
        total = self.ws.zeros()
        for st in self.facts:
            total += self.rec.statement_ll(st)
        for speaker, sts in self.blocks.items():
            if sts:
                total += self.rec.speaker_ll(speaker, sts, private=speaker == self.me)
        return total

    @property
    def said(self):
        """Per-world log-likelihood of everything this player has heard said: each speaker's
        results judged together (statements.speaker_ll), and public facts."""
        key = (self.version, self.rec.reading)
        if self._said[0] != key:
            self._said = (key, self.statements_ll())
        return self._said[1]

    def hear_private_claim(self, x, char):
        """x privately said they're `char`. It's weighed in the Grimoires this player reasons
        over (grimoire.personal): two players telling one character, a claim that doesn't fit a
        result, a result naming the teller's real character - all follow from the rules."""
        if self.told.get(x) != char:
            self.told[x] = char
            self.version += 1

    def hear_day(self, noms, votes):
        """A day's nominations and votes. Each is remembered with chance 1 - forget."""
        noms = tuple(x for x in noms if self._keep())
        votes = tuple(x for x in votes if self._keep())
        if noms or votes:
            self.social_days[self.rec.day] = self.rec.shared(
                ("social", noms, votes), lambda: social_ll(self.ws, self.meta, noms, votes))
        self.version += 1

    # ---------------------------------------------------------------- beliefs
    def cue_llr(self, t):
        """log P(demeanor seen | t is evil) / P(demeanor seen | t is good)."""
        prec = s1 = 0.0
        if self.cue_n[t] and self.obs_var:
            prec = self.cue_n[t] / self.obs_var
            s1 = self.cue_sum[t] / self.obs_var
        pop = self.meta.pop_obs_var
        for sharer, (w, reads) in self.shares.items():
            if sharer in self.rec.night_killed:  # the Demon killed them: they were good after all
                w = self.trust
            r = reads.get(t)
            if r and w > 0:
                p = w * r[1] / pop
                prec += p
                s1 += p * r[0]
        if prec <= 0:
            return 0.0
        y, v = s1 / prec, 1 / prec
        m = self.meta
        mu0, mu1 = m.demeanor_means(t in self.rec.new_players)
        var = m.dem_var + v
        return -(y - mu1) ** 2 / (2 * var) + (y - mu0) ** 2 / (2 * var)

    def _rows(self):
        rec = self.rec
        evil_row = [f + p + self.cue_llr(t) for t, (f, p) in enumerate(zip(self.evil_facts, rec.evil_lean))]
        demon_row = [f + p for f, p in zip(self.demon_facts, rec.not_demon)]
        return evil_row, demon_row

    def _cached(self, key, compute):
        b = self._cache.get(key)
        if b is None:
            b = compute()
            self._cache = {k: v for k, v in self._cache.items() if k[0] != key[0]}
            self._cache[key] = b
        return b

    def beliefs(self):
        """(P(each player is the demon), P(each player is evil)), using everything this player holds."""
        def compute():
            return self._blend()[:2]
        return self._cached(("full", self.rec.version, self.version), compute)

    def _blend(self):
        """The Grimoire picture, leaned on as far as it has support (grim_min_support Grimoires
        for half weight), the alignment-only view for the rest: (P(demon), P(evil), world weights)."""
        def compute():
            pic = self.picture()
            s = self._scores(None)
            ex = np.exp(s - s.max())
            ex /= ex.sum()
            align = self.ws.marginals(s)
            if pic is None:
                return align[0], align[1], ex
            built = getattr(getattr(self, "grim_weights", (None,))[0], "built", False)
            a = 1.0 if built else pic[3] / (pic[3] + self.meta.cfg.grim_min_support)
            mix = lambda x, y: (a * np.asarray(x) + (1 - a) * np.asarray(y)).tolist()  # noqa: E731
            return mix(pic[0], align[0]), mix(pic[1], align[1]), a * pic[2] + (1 - a) * ex
        return self._cached(("blend", self.rec.version, self.version), compute)

    def picture(self):
        """Beliefs from hypothetical Grimoires (grimoire.picture), cached; None to fall back."""
        from .grimoire import picture
        return self._cached(("picture", self.rec.version, self.version), lambda: picture(self))

    def beliefs_with(self, extra):
        """Beliefs as they'd be after also hearing `extra` (a per-world log-likelihood), uncached."""
        return self.ws.marginals(self._scores(extra))

    def world_weights(self):
        """How much this player believes in each world (sums to 1)."""
        return self._blend()[2]

    @property
    def social(self):
        """The nominations' and votes' evidence - discounted: hands on one nomination mostly follow
        the same public read (cfg.vote_weight)."""
        out = self.ws.zeros()
        for ll in self.social_days.values():
            out = out + ll
        return self.meta.cfg.vote_weight * out

    def claims_ll(self):
        """The public claims' evidence, as I read it: if my own claim is a bluff, I count them
        with what I really am."""
        if self.bluffing and self.my_char is not None and self.rec.claims.get(self.me) != self.my_char:
            return self.rec.claims_fit(self.rec.dealt_claims({**self.rec.claims, self.me: self.my_char}))
        return self.rec.claims_ll

    def _scores(self, extra):
        """Per-world log-weights from everything this player holds (plus `extra`)."""
        evil_row, demon_row = self._rows()
        base = self.social + self.said + self.claims_ll()
        if extra is not None:
            base = base + extra
        return self.ws.scores(base, evil_row, demon_row)
