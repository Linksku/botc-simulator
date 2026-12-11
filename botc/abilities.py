"""Ability mechanics shared by every character, mixed into the engine's Game. A character's class
(characters/) holds only what's special about it; everything here works for any script.

  setup         deal the script's characters by the setup table (characters like the Baron
                change the counts), who each player believes they are (the Drunk), Demon
                bluffs, and evil's shared story (so their fake results agree)
  status        a drunk or poisoned player has no working ability (broken); once-per-game
                abilities are marked in `used`
  registration  "might register as" (Spy, Recluse) applies wherever a rule checks a character
                type or alignment: might_register / registrations / registers, and the
                Storyteller decides each time
  information   results go through the Storyteller (info_outcome), become Statements, are
                held privately at once and shared at the next day; evil bluffers invent theirs
                from the story
  night         each character wakes at its place in the night order
  deaths        the Demon's attack (protection, redirection), night deaths, the Demon dying
                and who becomes the Demon
  day           claims, start-of-day abilities, nominations, executions, dusk

Rulings to respect when adding characters:
- "Might register as" applies to every check of a character type or alignment, not just to
  information abilities: a Spy can trigger the Virgin; the Storyteller could pass the Imp's
  Demonhood to a Recluse (not modelled: it would turn a good player evil).
- The Washerwoman can be shown herself as one of the two players, as her own character.
- The Recluse could legally be shown as a Minion in first-night Minion/Demon info, but
  Storytellers never do it in practice, so don't.
- A Drunk always believes they're a Townsfolk, never a Minion.
- Registering never grants an ability: a Spy registering as the Slayer can't slay.
"""
from .characters import REGISTRY
from .statements import Statement, handler
from .util import nearest
from .whispers import players_in


class Abilities:
    registry = REGISTRY  # every character's rules, by name
    def character(self, p):
        """What p really is."""
        return REGISTRY[self.char[p]]

    def ability(self, p):
        """Whose ability p has: their character's - or one they gained (a Philosopher's choice),
        while still registering as what they are."""
        return REGISTRY[self.gained.get(p, self.char[p])]

    def view(self, p):
        """The notebook p reasons with: their own - or, playing evil (no notebook), the room's."""
        return self.know(p) or self.room

    def holders(self, name):
        """The seats holding this character."""
        return [x for x in range(self.n) if self.char[x] == name]

    def acts_as(self, p):
        """What p believes they are, and so acts as (the Drunk: their Townsfolk)."""
        return REGISTRY[self.thinks[p]]

    def kind_of(self, p):
        return self.character(p).kind

    def script_chars(self, kind, held=False):
        """The script's characters of that kind (`held`: only those a player can become - not Lil' Monsta)."""
        return [c.name for c in self.script if c.kind == kind and (c.seated or not held)]

    def good_chars(self, bluffable=False):
        return [c.name for c in self.script if c.kind in "TO" and c.claimable and (c.bluffable or not bluffable)]

    def active(self, p):
        """p's ability is in the game: alive - or alive but registering dead (a Zombuul), or dead
        but keeping it (a Vigormortis's Minion), or dead but woken for tonight by another ability."""
        if p in self.alive or p in self.undead:
            return True
        if self.phase == "night" and p in self.state.get("awake_tonight", {}).get(self.night_no, ()):
            return True
        # kept by a Vigormortis - for as long as it's alive (abilities end with their source) - a
        # Mastermind for good (jinx)
        return p in self.kept and (self.char[p] == "Mastermind" or any(
            self.ability(d).keeps_killed_minions and not self.broken(d) for d in self.living_demons()))

    def puppet(self, p, t):
        """Whom p's ability chooses when p chose t: t - unless a working character that controls choices made p
        its puppet tonight and picked for it (Character.puppet_pick)."""
        for q in sorted(self.alive):
            r = self.ability(q).puppet_pick(self, q, p, t)
            if r is not None and not self.broken(q):
                if r != t:
                    self.log(f"  ({self.name(p)}'s ability is pulled to {self.name(r)})")
                return r
        return t

    def reads_evil(self, x):
        """Is x evil to an ability reading alignment? Their alignment - unless a character's rule makes them
        register otherwise (Character.registers_good)."""
        if x not in self.evil:
            return False
        return not any(self.ability(q).registers_good(self, q, x) for q in sorted(self.alive | self.undead)
                       if not self.broken(q))

    def chosen(self, p, t):
        """p's ability picks t. Some characters react to being picked (the Goon). True if p's
        ability still works."""
        self.state.setdefault("chosen_log", []).append((self.night_no, self.phase, p, t))
        return self.character(t).on_chosen(self, t, p)

    def top_suspect(self, p, cands):
        """The player p thinks most likely the Demon among `cands` (as p sees it)."""
        nb = self.know(p) if self.know(p) is not None and not self.plays_evil(p) else self.room
        p_demon = nb.beliefs()[0]
        return self._argmax(cands, lambda x: p_demon[x])

    def likeliest_demon_type(self, p):
        """The Demon character p thinks likeliest in play: its share of p's hypothetical Grimoires
        (the deaths, the claims and the results tell) - else any of the script's."""
        from .grimoire import share
        demons = self.script_chars("D")
        nb = self.know(p) if self.know(p) is not None else self.room
        shares = {d: share(nb, lambda G, d=d: G.has(d)) for d in demons}
        if any(v is None for v in shares.values()):
            return self.rng.choice(demons)
        return max(demons, key=lambda d: (shares[d], self.rng.random()))

    def falsified(self, p):
        """Is p's information false tonight - a Townsfolk while a Vortox lives, or a character whose
        information always is (a Bad Omen) - unless it's made true tonight (a Physician's)?"""
        if self.phase == "night" and p in self.state.get("made_sober", {}).get(self.night_no, ()):
            return False
        if self.phase == "night" and p in self.state.get("falsified", {}).get(self.night_no, ()):
            return True  # (an ability makes them false tonight)
        if self.phase == "night" and self.state.get("false_night") == self.night_no and self.kind_of(p) == "T":
            return True  # (the night after a death that falsifies it)
        if self.character(p).false_info:
            return True
        return self.kind_of(p) == "T" and any(self.ability(d).falsifies_info and not self.broken(d)
                                               for d in self.living_demons())

    def malfunctioned(self, p):
        """p's ability just worked abnormally because of another character's (the Mathematician
        counts): information that came out false (drunk, poisoned, a Vortox, misregistration), or a
        mechanical outcome that didn't happen as it should (a kill stopped, a drunk Demon...). Not
        the Drunk's - that's its own character - unless a Mathematician's in play (jinx)."""
        if p not in self.drunk or "Mathematician" in self.char:
            self.state.setdefault("malfunctions", []).append((self.day, p))

    def malfunctions_since_dawn(self, me=None):
        """How many players (not `me`) malfunctioned since dawn - each once, however often."""
        return len({p for d, p in self.state.get("malfunctions", []) if d >= self.day and p != me})

    def sees_grimoire(self, p):
        """Does p see the Grimoire (a Spy, a Widow) - not while a Poppy Grower has its ability (jinx)?"""
        return self.character(p).sees_grimoire and not any(
            self.char[x] == "Poppy Grower" and x in self.alive and not self.broken(x) for x in range(self.n))

    def works(self, p, name):
        if self.extra_ability(p) == name:
            return self.active(p)  # (a Demon's Boffin-given one: even drunk or poisoned)
        return self.ability(p).name == name and self.active(p) and not self.broken(p)

    def nomination_rules(self, p):
        """(nominations a day, may renominate?) the Storyteller allows p: its character's, if that
        ability works (drunk or poisoned, a holder allowed two nominations makes one, like anyone) - a public act only
        those characters can make (grimoire.acts_ll reads it back)."""
        c = self.character(p)
        if (c.nominations, c.renominates) != (1, False) and self.works(p, c.name):
            return c.nominations, c.renominates
        return 1, False

    def babysits(self, p):
        """Is p babysitting a Demon no player holds (Lil' Monsta)?"""
        return any(c.held_by(self, p) for c in self.script if not c.seated)

    def extra_ability(self, p):
        """A good character's ability p has besides its own (a Boffin's Demon's) - None."""
        gift = self.state.get("boffin")
        if gift is None or gift[0] != p:
            return None
        return gift[1] if any(self.char[b] == "Boffin" and b in self.alive and not self.broken(b) for b in range(self.n)) else None

    def alive_neighbours(self, p):
        """The nearest living player each way (p itself if there's nobody)."""
        out = [nearest(p, step, self.n, lambda q: q in self.alive) for step in (-1, 1)]
        return [p if q is None else q for q in out]

    def might_register(self, p):
        """The character types p might register as - and, made to register as the opposing
        alignment for now (a Glykon's nominee), that side too."""
        kinds = set(self.character(p).registers_as(self, p))
        swap = self.state.get("register_swap", {}).get(self.night_no)  # (each registers as the other)
        if swap and p in swap:
            other = swap[1] if p == swap[0] else swap[0]
            kinds |= set(self.character(other).registers_as(self, other))
        d = self.state.get("register_flip", {}).get(p)  # (flipped on day d: until the dawn after)
        if d is not None and ((self.phase == "day" and self.day == d) or (self.phase == "night" and self.night_no == d + 1)):
            kinds |= {"T", "O"} if p in self.evil else {"M"}
        if p not in self.evil:  # (a good player who nominated it, until the dawn after: Character.accusers_register)
            for d, a, t in self.state.get("nomination_log", ()):
                if a == p and self.character(t).accusers_register and \
                        ((self.phase == "day" and self.day == d) or (self.phase == "night" and self.night_no == d + 1)):
                    kinds |= set(self.character(t).accusers_register)
        return kinds

    def registers(self, p, kind, evil_wants):
        """Does p register as `kind` for this check? Their own type always does; another type
        they might register as is the Storyteller's call (`evil_wants`: whether it helps evil)."""
        if self.kind_of(p) == kind:
            return True
        if kind not in self.might_register(p):
            return False
        if evil_wants:
            return self.st.lean_evil()
        return self.rng.random() < -self.st.help()  # (against evil: only a Storyteller helping good)

    def registrations(self, involved):
        """Ways the players in `involved` might register: (evil team, demon) variants, the truth first."""
        demon, evil = self.demon, self.evil
        variants = [(evil, demon)]
        for p in involved:
            ks = self.might_register(p)
            if p not in evil:
                new = [(e | {p}, d) for e, d in variants] if "M" in ks else []
                new += [(e | {p}, p) for e, d in variants] if "D" in ks else []
                variants += new
            elif p != demon and ("T" in ks or "O" in ks):
                variants += [(e - {p}, d) for e, d in variants]
        return variants

    def shown_as(self, p):
        """(character, evil?) an ability learning p's character could see; the truth first."""
        return self.character(p).shown_as(self, p)

    def statement(self, kind, speaker, args, value):
        st = Statement(self.next_sid, kind, speaker, self.day, args, value, window=self.night_no)
        self.next_sid += 1
        return st

    def info_outcome(self, p, kind, natural, sober_options, free_options):
        """The Storyteller picks what p learns: within what registration allows if p's ability
        works, from anything plausible if they're drunk or poisoned - and, while a Vortox works, a
        Townsfolk learns something false, drunk or poisoned or not (the Drunk isn't a Townsfolk)."""
        def make(o):
            return self.statement(kind, p, o[0], o[1])
        if self.falsified(p):
            false = [o for o in free_options + sober_options if not REGISTRY[kind].is_true(self, make(o))]
            if false:
                return self.st.choose(false, self.rng.choice(false), make)
        broken = self.broken(p) and self.rng.random() >= self.plausible_poison(p)
        options = free_options if broken else sober_options
        return self.st.choose(options, natural, make, avoid=natural if broken else None)

    def plausible_poison(self, p):
        """How often p's poisoned information comes out true anyway (a Lleech's host)."""
        return max([REGISTRY[e["char"]].poison_plausible for e in self.effects
                    if e["target"] == p and e["char"] is not None and self.effect_active(e)], default=0.0)

    def pair_options(self, p, shown_pool, char_of):
        """(a, b, character) outcomes: one of a pair is shown as a character, the other a decoy."""
        rng = self.rng
        out = []
        for s in shown_pool:
            decoys = [x for x in range(self.n) if x not in (s, p)]
            for d in rng.sample(decoys, min(3, len(decoys))):
                a, b = (s, d) if rng.random() < 0.5 else (d, s)
                out.append(((a, b, char_of(s)), True))
        return out

    def deliver(self, p, st):
        """Player p's ability told them `st`: they know it now, and will share it tomorrow (and
        with anyone they talk to before then)."""
        self.hold(p, st)
        if self.know(p) is None:  # a Grimoire-seeing bluffer's true result: theirs to share as their own
            return
        self.know(p).hear_statement(st, private=True)
        if "Heretic" in str(st.args):  # (shown it: they know whoever wins, loses)
            self.state.setdefault("heretic_knowers", set()).add(p)
        true = handler(st.kind).is_true(self, st)
        if not true and st.kind != "Mathematician":  # (information that came out false: a +1 for a Mathematician)
            self.malfunctioned(p)
        self.log(f"  {self.name(p)} learns: {st.describe()}" + ("" if true else " (false)"))
        # calibration: how often good players' results come while Drunk or poisoned, and how
        # often a sober one is off anyway (registration) - judged from the truth, by the character
        drunk = p in self.drunk
        poisoned = self.broken(p) and not drunk
        broken = self.behaviour["broken"]
        broken[0] += drunk
        broken[1] += poisoned
        broken[2] += 1
        speakers = self.behaviour["speakers"]  # the Drunk is one speaker: count speakers, not results
        if p not in self.state.setdefault("info_speakers", set()):
            self.state["info_speakers"].add(p)
            speakers[0] += drunk
            speakers[1] += 1
        if drunk or poisoned:  # how often the Storyteller's results for them are false (its lean)
            f = self.behaviour["broken_false"].setdefault(st.kind, [0, 0])
            f[0] += not true
            f[1] += 1
        else:
            involved = players_in(st.args) if st.args is not None else set(range(self.n))
            odd = any(self.character(x).registers_otherwise for x in involved)
            b = self.behaviour["info_odd" if odd else "info"].setdefault(st.kind, [0, 0])
            b[0] += not true
            b[1] += 1

    def announce(self, st):
        """Make a result public - the one way results reach people. The speaker knows their own
        result; every listener (alive or dead, and the public observer) hears it once; a fact goes
        on the public record. (Anyone who can check it against what they privately know - a result
        naming their real character - does so in their own Grimoires: grimoire.personal.)"""
        h = handler(st.kind)
        claim = self.record.claims.get(st.speaker) if st.speaker is not None else None
        if claim and self.registry[claim].gains_abilities and st.kind != claim and st.kind in self.registry \
                and self.registry[st.kind].kind == "T":  # a Philosopher's results as another: its holder is drunk
            self.record.abilities_taken.setdefault(st.kind, st.window)
        if st.speaker is not None and self.know(st.speaker) is not None:
            self.know(st.speaker).hear_statement(st, private=True)
        if h.is_fact(st):
            self.record.add_fact(st)
        for nb in self.listeners():
            nb.hear_statement(st)  # the speaker's own copy is already held (and not re-counted)
        if st.speaker is not None:
            self.log(f"  {self.name(st.speaker)} says: {st.describe()}")

    def true_bluff(self, c, e):
        """A Grimoire-seeing bluffer (the Spy) gives the true result, to look confirmed - unless
        it would point at themselves; then they make one up like anyone else."""
        held = len(self.results[e])
        c.night(self, e)
        new = self.results[e][held:]
        if any(e in players_in(st.args) for st in new):
            for st in new:
                self.results[e].remove(st)
                self.pending[e].remove(st)
            c.fake(self, e)

    def night_abilities(self):
        """Every character wakes at its place in the night order. Players act as who they
        believe they are; evil players bluffing an information character invent its result."""
        attr = "first_night" if self.night_no == 1 else "other_nights"
        self.phase = "night"
        self.expire("night", self.night_no)
        self.died_tonight = set()
        self.protected = set()
        self.woke = set()  # who woke tonight to use their ability (the Chambermaid counts them)
        order = sorted((c for c in self.script if getattr(c, attr) is not None), key=lambda c: getattr(c, attr))
        for c in order:
            for p in [p for p in c.night_actors(self) if c.wakes(self, p)]:
                self.woke.add(p)
                winner = c.night(self, p)
                if winner:
                    self.end(winner, self.stats["win_reason"] or c.name.lower())
                if self.over():  # (a Pit-Hag may have just un-made the last Demon)
                    return self.winner
            if c.info:  # evil bluffers invent a result - or, seeing the Grimoire, give the true one
                awake = self.died_tonight if c.timing == "on_death" else self.alive  # (a "Ravenkeeper": only dying)
                for e in sorted(awake & (self.evil | self.deluded)):
                    if self.bluff_of.get(e) == c.name and self.char[e] != c.name:  # (one who really is it: its own)
                        if self.sees_grimoire(e) and c.wakes(self, e):
                            self.true_bluff(c, e)
                        elif not self.sees_grimoire(e):
                            c.fake(self, e)
        for p in sorted(self.state.pop("relearn", ())):  # (brought back: a first-night ability, again - a Grandmother's)
            if p in self.alive:
                self.registry[self.thinks[p]].night(self, p)
        for q in range(self.n):  # the Storyteller's own moves (a Tinker, a Gossip's or Moonchild's death)
            if self.winner is None:
                self.ability(q).storyteller_night(self, q)
        self.executed_today = None
        return self.over()

    def kill_ranks(self):
        """Everyone alive, ranked by how much the Demon would gain killing them, as the public
        sees it: what they claim (kill_value) and how much the room trusts them."""
        _, p_evil = self.room.beliefs()
        return sorted(self.alive, key=lambda x: (-self.claim_kill_value(x) * (1 - p_evil[x]), x))

    def passed_over(self, ranks, victim):
        """Who the Demon didn't kill is evidence too. A player high in the kill order who keeps
        surviving is more likely evil - the Demon doesn't kill its own - though it sometimes
        spares one to frame them. How strong, the Demon's measured choices say: meta.kill_rank
        is how often its victim is the r-th most killable player."""
        r = ranks.index(victim)
        b = self.behaviour["kill_rank"]
        b[r] = b.get(r, 0) + 1
        share = self.meta.kill_rank
        for i, x in enumerate(ranks):
            if x != victim and x in self.alive and i < len(share):
                self.record.survived(self.night_no, x, share[i])

    def day_abilities(self):
        """Claims (day 1, then reveals), yesterday's and last night's results shared, start-of-day
        abilities."""
        if self.day == 1:
            self.make_claims()
        else:
            self.announce_changes()
            self.reveal_claims()
        self.go_mad()
        self.update_claims()
        for p in range(self.n):  # everyone - alive or dead - shares what they learned, once out
            if p in self.hidden or p in self.bait:  # (a bluff keeps its own results back until it owns up)
                continue
            for st in self.pending[p]:
                self.announce(st)
            self.pending[p] = []
        for c in self.script:
            winner = c.day_start(self)
            if winner:
                self.end(winner, self.stats["win_reason"] or c.name.lower())
            if self.winner:
                return self.winner
        return self.over()

    def nominated(self, nominator, nominee):
        """True if an ability executed the nominator on the spot (the day's nominations end)."""
        return any(c.on_nominated(self, nominator, nominee) for c in self.script)

    def counted_votes(self, cast):
        for c in self.script:
            cast = c.filter_votes(self, cast)
        return cast

    def dusk(self, executed):
        """End of the day: abilities that trigger now (still poisoned, if so), then what lasts
        until dusk wears off."""
        for c in self.script:
            w = c.dusk(self, executed)
            if w:
                self.end(w, self.stats["win_reason"] or c.name.lower())
        self.expire("dusk", self.day)
        if self.state.get("executed") is None and self.winner is None and \
                any(c.loses_without_execution for c in self.script):  # the game went on: no working Vortox
            self.announce(self.statement("No Execution", None, None, True))
        return self.over()
