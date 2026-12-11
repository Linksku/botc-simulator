"""Setting up a game's characters: dealing the script by the setup table (characters like the
Baron change the counts), who each player believes they are (the Drunk), the Demon's bluffs,
which character each evil player claims, and evil's shared story (good scapegoats framed as the
evil team, so their fake results agree)."""
import math
from .characters import REGISTRY, SCRIPTS, Character
from .config import SETUPS
from .storyteller import Storyteller
from .util import pick


class Setup:
    def deal(self):
        """Pick the characters by the setup table and seat them (index order = seating order)."""
        rng = self.rng
        self.script = [REGISTRY[c] for c in SCRIPTS[self.cfg.script]]
        counts = dict(zip("TOMD", SETUPS[self.n]))
        evil = pick(rng, self.script_chars("D"), counts["D"])
        if any(REGISTRY[d].chooses_minions for d in evil):  # (a Kazali makes them: Townsfolk dealt instead)
            counts = {**counts, "T": counts["T"] + counts["M"], "M": 0}
        extra = sum(REGISTRY[d].extra_minions for d in evil)  # (+1 Minion: a Lord of Typhon, Lil' Monsta)
        evil += pick(rng, self.script_chars("M"), counts["M"] + extra)
        for d in [c for c in evil if REGISTRY[c].kind == "D" and REGISTRY[c].extra_copies]:  # [+1 Hannibal]: more of itself
            for i in range(REGISTRY[d].extra_copies):
                evil[len(evil) - 1 - i] = d
        if any(REGISTRY[c].world_shape == "no demon" for c in evil):  # [No Demon]: a Summoner
            minions = [c for c in evil if REGISTRY[c].kind == "M"]
            keep = [c for c in minions if REGISTRY[c].world_shape] + [c for c in minions if not REGISTRY[c].world_shape]
            evil = keep[:counts["M"]]
        self.unseated = [c for c in evil if not REGISTRY[c].seated]  # (Lil' Monsta: no player holds it)
        evil = [c for c in evil if REGISTRY[c].seated]
        if not any(REGISTRY[c].kind == "D" for c in evil):  # (a Marionette enters play only after a Demon: jinxes)
            spare = [c for c in self.script_chars("M") if c not in evil and not REGISTRY[c].believes_good
                     and not REGISTRY[c].world_shape]
            evil = [c if not REGISTRY[c].believes_good or not spare else spare.pop(rng.randrange(len(spare)))
                    for c in evil]
        for c in list(dict.fromkeys(evil)) + [c.name for c in self.script if c.kind == "F"]:  # (and the Fabled: a
            # Sentinel; each character's setup change once - not again for its copies: [+1 Hannibal])
            counts = rng.choice(REGISTRY[c].count_options(counts, brought=False))  # (a brought one: brought below)
        chars = evil + pick(rng, self.script_chars("T"), counts["T"]) + pick(rng, self.script_chars("O"), counts["O"])
        for c in list(chars):  # (jinxes: only 1 jinxed character can be in play - another of its kind instead)
            if set(REGISTRY[c].exclusive_with) & set(chars):
                spare = [d for d in self.script_chars(REGISTRY[c].kind) if d not in chars]
                if spare:
                    chars[chars.index(c)] = rng.choice(spare)
        rng.shuffle(chars)
        demon = next((i for i, c in enumerate(chars) if REGISTRY[c].kind == "D"), -1)
        if demon >= 0:  # (the evil team where its Demon wants it: a Lord of Typhon's line)
            chars = REGISTRY[chars[demon]].seat_team(self, chars, demon, rng)
        for i, c in enumerate(chars):  # a character that must sit somewhere (the Marionette: by the Demon)
            if demon >= 0 and REGISTRY[c].kind != "D" and not REGISTRY[c].grim_setup_ok(self.n, i, demon):
                spots = [j for j, d in enumerate(chars) if REGISTRY[d].kind in "TO"
                         and REGISTRY[c].grim_setup_ok(self.n, j, demon)]
                if spots:
                    j = rng.choice(spots)
                    chars[i], chars[j] = chars[j], chars[i]
        if demon >= 0 and REGISTRY[chars[demon]].chooses_minions:  # (a Kazali makes its Minions of dealt players)
            chars = REGISTRY[chars[demon]].make_minions(self, chars, demon, rng)
        on_script = {c.name for c in self.script}
        for c in list(chars):  # [+the King]: a character in play brings another, for a good Townsfolk
            b = REGISTRY[c].brings
            spots = [i for i, d in enumerate(chars) if REGISTRY[d].kind == "T" and d != c]
            if b in on_script and b not in chars and spots:
                chars[rng.choice(spots)] = b
        self.char = chars
        self.setup_char = list(chars)  # as dealt (characters change: a Pit-Hag, a Barber...)
        return [REGISTRY[c].kind for c in chars]

    def setup_abilities(self):
        self.st = Storyteller(self)
        self.thinks = list(self.char)  # what each player believes they are
        self.drunk = set()             # abilities that never work
        self.gained = {}               # player -> a character's ability they gained (a Philosopher's), still registering as theirs
        self.effects = []              # drunk / poisoned by an ability (deaths.add_effect)
        self.protected = set()         # safe from the Demon tonight
        self.woke = set()              # who woke tonight to use their ability
        self.used = set()              # (character, player) once-per-game abilities spent
        self.state = {}                # anything else an ability keeps between phases
        self.pending = {p: [] for p in range(self.n)}  # results to share at the next day
        self.results = {p: [] for p in range(self.n)}  # every result each player has (to tell privately)
        self.evil_known = {}                           # characters good players have told an evil player
        self.executed_today = None     # who died by execution today (the Undertaker learns them)
        self.died_tonight = set()
        self.next_sid = 0
        self.evil_knows_roles = False  # evil knows every character (the Spy, with 7+ players)
        self.hidden = set()            # players who haven't said what they are yet
        self.bait = {}                 # good players claiming a character they aren't, to draw the Demon
        self.auras = {c.name for c in self.script if type(c).poisons is not Character.poisons}  # passive poisoners
        for c in self.script:
            c.setup(self)
        self.bluffs = []
        if self.knows_team and not self.unseated:  # Demon info: three good characters not in play (not Lil' Monsta's)
            pool = [c for c in self.good_chars(bluffable=True) if c not in self.char and c not in self.thinks]
            self.bluffs = self.rng.sample(pool, min(3, len(pool)))
        if self.knows_team or self.unseated:  # (a Storm Catcher's not-in-play pick: each evil player is told)
            self.bluffs += [b for c in self.script for b in c.free_bluffs(self) if b not in self.bluffs]
        self.bluff_of = self.evil_bluffs()
        self.story = self.evil_story()

    def evil_bluffs(self):
        """Which good character each evil player will claim. The Demon takes the bluff the
        town is least keen to execute early (execution_priority - a Saint if it can: nobody
        executes one while executing is optional). Minions take the other bluffs, preferring
        information characters (evil_info_bluff). (A Minion may instead counter-claim someone,
        on purpose, once it hears their claim: claims.counter_claim.)"""
        rng, cfg, out, taken = self.rng, self.cfg, {}, set()
        for p in sorted((self.evil - self.fooled) | self.deluded, key=lambda p: p != self.demon_of(p)):  # the Demon first
            # (not one who believes it's good - a Marionette: it plays what it believes)
            if self.kind_of(p) in "TO":  # (a good character evil from the start - a Bounty Hunter's Townsfolk: itself)
                out[p] = self.char[p]
                taken.add(out[p])
                continue
            anything = [c for c in self.good_chars(bluffable=True) if REGISTRY[c].kind == "T" and c not in taken]
            pool = [c for c in self.known_safe_claims(p) if c not in taken]
            # (not a claim an execution would expose - a Fool with no Devil's Advocate - while there's another;
            # with none, usually a guess at a Townsfolk instead - one claimed before its turn is swapped:
            # claims.refresh_bluff)
            exposed = [c for c in pool if REGISTRY[c].untestable_bluff(self) is False]
            pool = [c for c in pool if c not in exposed] or \
                (pool if not anything or p == self.demon_of(p) or rng.random() < 0.25 else [])
            info = [c for c in pool if REGISTRY[c].info]
            quiet = [c for c in pool if not REGISTRY[c].info]
            favoured = self.character(p).preferred_bluff(self, p, pool, taken)
            if favoured is not None:  # (its character's own: a Scarlet Woman's Saint)
                pick = [favoured]
            elif not pool:  # nothing known to be safe: guess at a Townsfolk and hope it isn't in play
                pick = anything
            elif p == self.demon_of(p) and rng.random() < cfg.evil_logic:
                pick = [min(pool, key=lambda c: (REGISTRY[c].bluff_risk(self), rng.random()))]
            elif self.sees_grimoire(p) and info:
                pick = info  # true results from the Grimoire make them look confirmed
            else:
                pick = info if info and (rng.random() < cfg.evil_info_bluff or not quiet) else quiet
            if pick:  # (the claims that explain surviving or deter execution, more often: bluff_appeal - and
                # riskier ones less often, as the Demon judges them: bluff_risk)
                out[p] = rng.choices(pick, weights=[REGISTRY[c].bluff_weight(self) * math.exp(-max(REGISTRY[c].bluff_risk(self), 0.0))
                                                    for c in pick])[0]
                taken.add(out[p])
            gift = self.state.get("boffin")
            if gift is not None and gift[0] == p:  # (a Boffin's Demon claims the ability it has)
                out[p] = gift[1]
                taken.add(gift[1])
        return out

    def known_safe_claims(self, p):
        """Good characters evil player p knows aren't in play: the Demon's three bluffs (if
        they know their team), and - seeing the Grimoire (the Spy) - everything not in play."""
        if p in self.deluded:  # the Lunatic was given its own three
            return list(self.state.get("lunatic_bluffs", {}).get(p, []))
        safe = list(self.bluffs) if self.knows_team else []
        safe += [c.name for c in self.script if max(c.copies) > 0 and c.bluffable and c.name not in safe]  # (a Legionary:
        # copies of it are expected - claiming one in play is no slip)
        safe += [c for c in self.state.get("minion_bluffs", {}).get(p, ()) if c not in safe]  # (a Snitch's)
        known_out = self.state.get("outsiders_known")  # (a Godfather's: the Outsiders not in play are safe)
        if known_out is not None and self.knows_team:
            safe += [c for c in self.script_chars("O") if c not in known_out and c not in safe
                     and REGISTRY[c].bluffable]
        if self.sees_grimoire(p):
            safe += [c for c in self.good_chars(bluffable=True)
                     if c not in self.char and c not in self.thinks and c not in safe]
        return safe

    def evil_story(self):
        """Evil's story: good scapegoats framed as the evil team. With 7+ players the team
        shares one, so their fake results agree. Never a new player (they visibly look good)."""
        rng, n, m = self.rng, self.n, self.cfg.minions

        def make(team):  # (framing anyone its tellers don't know to be their team)
            goods = [p for p in range(n) if p not in team]
            pool = [p for p in goods if p not in self.record.new_players] or goods
            fd = rng.choice(pool)
            rest = [p for p in pool if p != fd]
            return fd, frozenset([fd] + rng.sample(rest, min(m, len(rest))))

        if self.knows_team:
            shared = make(self.evil)
            out = {e: shared for e in self.evil}
        else:
            out = {e: make(self.teammates(e)) for e in self.evil}
        out.update({e: make(self.teammates(e)) for e in self.deluded})  # a Lunatic makes up its own
        return out

    def evil_story_of(self, e):
        """(fake Demon, fake evil team) e is telling - reframed if the fake Demon has died. One
        turned evil since the setup (a Mezepheles's word, a Goon) takes up its Demon's story."""
        if e not in self.story:
            own = self.story.get(self.demon_of(e)) if self.demon_of(e) is not None else None
            good = [p for p in self.alive if p not in self.evil] or [p for p in range(self.n) if p != e]
            self.story[e] = own or (good[0], frozenset(good[:1 + self.cfg.minions]))
        fd, fe = self.story[e]
        if fd not in self.alive:
            cands = [p for p in self.alive if p not in self.evil and p not in self.record.new_players] or \
                [p for p in self.alive if p not in self.evil]
            if cands:
                nd = self.rng.choice(cands)
                new = (nd, (fe - {fd}) | {nd})
                for x in (self.evil if self.knows_team and e in self.evil else [e]):
                    self.story[x] = new
        return self.story[e]
