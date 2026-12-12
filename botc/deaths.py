"""Deaths, survival, winning, statuses and characters changing - the mechanics every script shares,
mixed into the engine's Game. Characters plug in through hooks (characters/base.py):

  kill          every death goes through here: executed ("execution"), the Demon's attack
                ("demon"), or any other ability ("ability"). First protection - another living
                player's (protects: a Tea Lady's neighbours, an Innkeeper's guests, a Devil's
                Advocate's pick; the Monk's g.protected against the Demon) or the target's own
                (survives: a Soldier, a Fool, a Sailor) - unless it can't be stopped (the
                Assassin). Then the death: public (who died, never why), the dying character's own
                trigger (on_death: a Saint executed, a Klutz, a Sweetheart), everyone else's
                (after_death: a Grandmother's grandchild, a Minstrel's executed Minion), and a
                Demon's death (a Scarlet Woman takes over, a starpass). A Demon that "registers as
                dead" the first time (the Zombuul: fakes_death) only appears to die.
  execute       the day's execution - which the executed player may survive (a Pacifist, a
                Devil's Advocate, a Fool): it still counts as an execution (the Vortox)
  winning       `end` decides it (an ability, or the rules below); `over` says whether it's over:
                good wins when no Demon is left alive - unless something says not yet
                (blocks_good_win: an Evil Twin pair alive, a Mastermind's extra day); evil wins
                with two players left, or once nobody good is left alive
  effects       drunk / poisoned from any ability (add_effect): until a dusk or a night, and -
                for most - only while the source still has the ability (a dead Poisoner stops)
  changes       a player becomes another character, maybe changing alignment (change): a
                Pit-Hag's victim, a Barber's swap, a Snake Charmer's swap, a Fang Gu's jump, a
                starpass. Whoever turns good starts reasoning like a good player (a notebook of
                what the public knows, plus what they knew as evil).

The Storyteller never chooses to leave two Demons alive (allows_demons), except a Demon that
comes as several (many_demons: Legion); when the rules force it (a Pit-Hag making one), the
convention is to kill the spare (deaths are arbitrary then).
"""
import math

from .characters import REGISTRY


class Deaths:
    # ------------------------------------------------------------------ winning
    def end(self, team, reason):
        """The game is decided (the first decision stands)."""
        if self.winner is None:
            if any(self.character(x).flips_result(self, x) for x in range(self.n)):  # (a Heretic, even if dead)
                team, reason = ("evil" if team == "good" else "good"), f"heretic ({reason})"
            self.winner = team
            self.stats["win_reason"] = reason
            self.log(f"  {team} wins ({reason}).")
        return self.winner

    def living_demons(self):
        """Demons still in the game - alive, or alive but registering as dead (the Zombuul)."""
        return self.demons & (self.alive | self.undead)

    def over(self, reason="demon dead"):
        """The winner if the game is over now, else None."""
        if self.winner:
            return self.winner
        if getattr(self, "deferring", False):  # mid-way through something atomic (a Shabaloth's night)
            return None
        for q in range(self.n):  # a character's own end (the twins as the final two)
            w = self.ability(q).decides(self, q)
            if w:
                return self.end(w, self.ability(q).name.lower())
        living = self.living_demons()
        if self.state.get("good_demons_dont_count"):  # (a good Demon isn't evil's: good wins without the evil ones)
            living = living & self.evil
        if not living:
            return self.end("good", reason) if self.good_can_win() else None  # (a Mastermind's day...)
        if len(self.alive | self.undead) <= 2:  # (a Zombuul that seems dead is still one of them)
            return self.end("evil", "two left")
        if self.alive <= self.evil:
            return self.end("evil", "no good left")
        return None

    def good_can_win(self):
        """Nothing in play says good can't win yet (an Evil Twin pair alive; a Mastermind)."""
        return not any(self.ability(q).blocks_good_win(self, q) for q in range(self.n))

    # ------------------------------------------------------------------ deaths
    def redirect_target(self, p):
        """Tonight's redirects (a pair an ability ties: anything aimed at one might fall on the other) - p, or
        whom it falls on instead. "Might": the Storyteller's call - as often as its stance (help())
        says, for the side it's helping (onto evil to help good, onto good to help evil); else as
        the ability reads (it falls on the other)."""
        for (night, a, b) in self.state.get("redirects", ()):
            if night == self.night_no and p in (a, b):
                other = b if p == a else a
                h = self.st.help()
                if self.rng.random() < abs(h) and (other in self.evil) != (h < 0):
                    return p
                if other in self.alive:
                    self.log(f"  (redirected from {self.name(p)} to {self.name(other)})")
                    return other
        return p

    def death_prevented(self, p, cause, source):
        """Would p's death be stopped - by someone else's ability, or their own?"""
        if cause == "demon" and p in self.protected:
            return "protected"
        for q in sorted(self.alive):
            if not self.broken(q) and self.ability(q).protects(self, q, p, cause):
                return self.ability(q).name
        if self.ability(p).survives(self, p, cause):
            return self.ability(p).name
        for c in self.script:  # (the Storyteller's: a Storm Catcher's favoured character)
            if c.kind == "F" and c.protects(self, None, p, cause):
                return c.name
        for c in self.script:  # (a dead player's lasting effect)
            if c.prevents_death(self, p, cause):
                return c.name
        extra = self.extra_ability(p)
        if extra is not None and self.registry[extra].survives(self, p, cause):
            return extra
        return None

    def kill(self, p, cause, source=None, unstoppable=False, reason="demon dead"):
        """p would die now (see the module docstring). True if they died (or seem to)."""
        if self.phase == "night" and cause in ("demon", "ability") and not unstoppable:
            p = self.redirect_target(p)  # (a tied pair: aimed at one, it falls on the other)
        if p not in self.alive and p not in self.undead:
            return False
        if not unstoppable:
            why = self.death_prevented(p, cause, source)
            if why:
                self.log(f"  {self.name(p)} doesn't die ({why}).")
                if cause == "demon":
                    self.stats["night_saves"] += 1
                if source is not None and source != p:
                    self.malfunctioned(source)  # (an attack that didn't kill)
                return False
            if self.broken(p) and self.ability(p).sober_survives(self, p, cause):
                self.malfunctioned(p)  # (sober, they'd have lived: a Soldier, a Sailor, a Fool)
            monk = self.state.get("monk")
            if cause == "demon" and monk and monk[0] == self.night_no and monk[2] == p and self.broken(monk[1]):
                self.malfunctioned(monk[1])  # (a drunk Monk's charge died)
        n_before = len(self.alive)
        c = self.ability(p)
        # registers as dead, but lives on - unless nothing could stop this death (an Assassin's): then it dies
        if p in self.alive and not unstoppable and c.fakes_death(self, p):
            self.undead.add(p)
            if self.phase == "night":
                self.died_tonight.add(p)  # (a death everyone sees)
            self._die(p, "killed" if self.phase == "night" else cause)
            if self.phase == "day":
                self.state.setdefault("day_deaths", {})[self.day] = True  # it "died" today
            self.public_death(p, cause)
            return True
        self.undead.discard(p)
        if p in self.alive:
            self._die(p, "killed in the night" if self.phase == "night" else cause)
        if self.phase == "night":
            self.died_tonight.add(p)
            if cause == "demon":
                self.state.setdefault("demon_killed", set()).add(p)
        else:
            self.state.setdefault("day_deaths", {})[self.day] = True
        self.stats["deaths"][cause] = self.stats["deaths"].get(cause, 0) + 1
        c.on_death(self, p, cause)
        for q in range(self.n):
            if q != p:
                self.ability(q).after_death(self, q, p, cause)
        if p in self.demons:
            self.demon_death(p, n_before, starpass=cause == "demon" and source == p)
        else:
            self.might_be_demon_death(p, n_before)
        if not self.over(reason):
            self.public_death(p, cause)
        return True

    def public_death(self, p, cause):
        """What the table learns from a death: who, and - the game going on - that they weren't
        the Demon (or, with a Demon on the script that can seem to die, probably weren't); a
        night death was probably good (the Demon rarely kills its own)."""
        # (with a Demon that can seem to die, a Mastermind to play on after its execution, or an
        # Evil Twin keeping good from winning, a death with the game going on only makes it less
        # likely they were the Demon - by how likely such a character is in play)
        from .characters import Character
        demons = [c for c in self.script if c.kind == "D"]
        minions = [c for c in self.script if c.kind == "M"]
        in_play = min(self.cfg.minions / max(len(minions), 1), 1.0)  # (one given Minion)
        go_on = [1 / len(demons) for c in demons if c.seems_to_die]
        go_on += [in_play for c in minions if c.extra_day and cause == "execution"]
        go_on += [c.goes_on_chance(self, p, in_play) for c in minions
                  if type(c).blocks_good_win is not Character.blocks_good_win]
        self.record.died_not_demon(p, hard=not go_on, p_go_on=1 - math.prod(1 - x for x in go_on))
        if self.phase == "night":
            n_alive = len(self.alive) + 1
            self.stats["minions_night_killed"] += p in self.minions
            self.state.setdefault("night_killed", set()).add(p)
            self.record.night_killed.add(p)
            self.record.night_victim(p, n_alive - 1 - self.cfg.minions, self.cfg.minions)
            b = self.behaviour["kills"]
            b[0] += p in self.evil  # a Minion, or the Demon itself (a starpass)
            b[1] += 1

    def demon_attack(self, target, source=None):
        """The Demon attacks `target`: protection, then redirection (the Mayor), then death."""
        demon = self.demon if source is None else source
        if target not in self.alive and target not in self.undead:
            return False  # (a dead player: the kill sunk)
        if not self.chosen(demon, target):  # (a Goon: the Demon is drunk tonight - no kill)
            return False
        for q in sorted(self.alive):  # (someone takes the attack instead: a guard's)
            r = self.ability(q).intercepts(self, q, target, demon)
            if r is not None and not self.broken(q):
                self.log(f"  {self.name(r)} takes the attack meant for {self.name(target)}.")
                target = r
                break
        if target in self.protected or self.character(target).safe_from_demon(self, target):
            self.state["failed_kill"] = (self.night_no, target)
            self.state.setdefault("failed_kills", {})[self.night_no] = target
            self.log("  ...but they're safe. Nobody dies.")
            self.stats["night_saves"] += 1
            return False
        ranks = self.kill_ranks()
        victim = self.character(target).redirect(self, target)
        if victim is None:  # (bounced where nobody dies: a Mayor's)
            self.state["failed_kill"] = (self.night_no, target)
            self.state.setdefault("failed_kills", {})[self.night_no] = target
            return False
        died = self.kill(victim, "demon", source=demon)
        if not died:
            self.state["failed_kill"] = (self.night_no, victim)
            self.state.setdefault("failed_kills", {})[self.night_no] = victim
        if died and victim in ranks:
            self.passed_over(ranks, victim)
        return died

    def ability_kill(self, p, cause, reason="demon dead"):
        """A day ability kills p (the Slayer's shot). Returns a winner or None."""
        self.kill(p, "ability", reason=reason)
        return self.over()

    def execute(self, p):
        """The day's execution. It counts as one even if p survives it (a Pacifist, a Devil's
        Advocate, a Fool) or was already dead."""
        self.stats["executions"].append(self.T(p))
        self.state["executed"] = p
        self.state["last_executed_before"] = self.state.get("last_executed")
        self.state["last_executed"] = (self.day, p)
        dead_already = p not in self.alive and p not in self.undead
        if self.kill(p, "execution"):
            self.executed_today = p if p not in self.alive else None
        elif dead_already:
            self.log(f"  {self.name(p)} (already dead) is executed.")
            # (the town's one try at a seeming-dead Demon, or its one at a Mastermind's extra day:
            # yesterday's executee again - neither is tried twice)
            kind = "mastermind_tried" if self.state.get("last_executed_before") == (self.day - 1, p) else "dead_executed"
            self.state[kind] = self.state.get(kind, 0) + 1
            self.record.died_not_demon(p)  # (and the game goes on: not a Demon only seeming dead)
        else:
            self.log(f"  {self.name(p)} is executed but survives.")
            self.announce(self.statement("Survived Execution", None, (p,), True))
        for q in range(self.n):
            self.ability(q).after_execution(self, q, p)
        return self.over()

    # ------------------------------------------------------------------ Demons
    def demon_death(self, p, n_before, starpass=False):
        """Demon p just died (n_before were alive): a Minion may take over (catches_demon), or,
        if it killed itself, whoever the Storyteller passes it to (starpass_heir)."""
        old = self.character(p)
        minions = sorted((self.alive & self.minions) - self.fooled)  # (not one who thinks it's good)
        others = self.living_demons() - {p}  # another Demon lives on (a Pit-Hag made one): nobody takes over
        heir = None if others else next(
            (m for m in minions if self.ability(m).catches_demon(self, m, n_before)), None)
        if heir is None and starpass and not others:
            heir = old.starpass_heir(self, minions)
        if heir is None and not others:
            heir = old.heir_on_death(self, p, n_before)  # (its own rule: a Crassus that claimed Spartacus)
        self.demons.discard(p)
        self.last_demon = p
        baby = next((c for c in self.script if not c.seated and c.held_by(self, p)), None)  # (Lil' Monsta's babysitter)
        if heir is not None and baby is not None:
            baby.pass_to(self, heir, lock=True)  # (jinx: a Scarlet Woman babysits for the rest of the game)
            self.log(f"  {self.name(heir)} babysits {baby.name} now.")
        elif heir is not None:
            self.become_demon(heir, old.name)
            self.log(f"  {self.name(heir)} becomes the {old.name}.")
        elif not self.living_demons():
            self.demons.add(p)  # the last one: the game's decided by over()

    def become_demon(self, p, name):
        """p becomes the Demon: a Minion (evil) - or a Recluse, who stays good."""
        self.change(p, name, alignment="evil" if p in self.evil else None, quiet=True)

    def might_be_demon_death(self, p, n_before):
        """p (not a Demon) just died. If they might register as the Demon (a Recluse), the
        Storyteller could let the death count as the Demon's for a Minion who'd take over (a
        Scarlet Woman), who becomes another Demon - its call, if it helps evil and the result is
        one it would allow (allows_demons)."""
        if p in self.demons or "D" not in self.might_register(p) or self.broken(p):
            return
        catcher = next((m for m in sorted(self.alive & self.minions)
                        if self.ability(m).would_catch_demon(self, m, n_before)), None)
        name = self.character(self.demon).name
        if catcher is None or not self.allows_demons(self.demons | {catcher}, name) or not self.st.lean_evil():
            return
        if self.character(catcher).catches_demon(self, catcher, n_before):
            self.become_demon(catcher, name)
            self.stats["second_demon"] += 1
            self.log(f"  {self.name(p)} registered as the Demon: {self.name(catcher)} becomes a second one.")

    def allows_demons(self, demons, name):
        """Would the Storyteller choose to leave these players alive as Demons (the new ones
        becoming `name`)? Never two or more - unless they're all a character that comes as
        several (many_demons: Legion). (When the rules force it - a Demon dying and a Scarlet
        Woman catching it - there's no choice.)"""
        living = [d for d in demons if d in self.alive or d in self.undead]
        chars = {self.character(d) for d in living if d in self.demons} | {REGISTRY[name]}
        return len(living) <= 1 or all(c.many_demons for c in chars)

    # ------------------------------------------------------------------ statuses
    def add_effect(self, target, kind, source, until=None, tied=True, tag=None):
        """target is drunk or poisoned (`kind`) by source's ability: until `until` - ("dusk", d)
        ends at day d's dusk, ("night", n) when night n begins, ("dawn", n) when night n ends,
        None never - and, if `tied`, only
        while source is alive and still has that ability (a Poisoner who dies stops at once).
        `tag`: what it's for, to find it again (a Cannibal's poison, lifted by its next meal)."""
        self.effects.append({"target": target, "kind": kind, "source": source, "until": until, "tied": tied,
                             "char": None if source is None else self.char[source], "tag": tag})

    def poison(self, target, source):
        """Poisoned tonight and tomorrow (until dusk), while the source keeps the ability."""
        self.add_effect(target, "poisoned", source, until=("dusk", self.night_no))

    def poisoned_by(self, p, team):
        """Is p drunk or poisoned right now by an ability of one of `team` (evil planning its night:
        its Poisoner's pick)?"""
        return any(e["target"] == p and e["source"] in team and self.effect_active(e) for e in self.effects)

    def expire(self, when, number):
        """A dusk or a night begins: effects that last until then end."""
        self.effects = [e for e in self.effects if e["until"] != (when, number)]

    def effect_active(self, e):
        """A tied effect lasts while its source keeps a working ability: alive, still that
        character, and not drunk or poisoned itself (a Philosopher's copied player sobers up
        while the Philosopher is drunk; a Poisoner made drunk stops poisoning)."""
        if e["tied"] and e["source"] is not None:
            s = e["source"]
            if not ((s in self.alive or s in self.undead) and self.char[s] == e["char"]):
                return False
            if s == e["target"]:
                return True  # (on themselves - a Sailor drunk by their own choice: it can't undo itself)
            checking = self.__dict__.setdefault("_tied_check", set())
            if s in checking:  # (effects on each other in a loop: taken as working)
                return True
            checking.add(s)
            try:
                return not self.broken(s)
            finally:
                checking.discard(s)
        return True

    def broken(self, p):
        """No working ability: the Drunk, or drunk or poisoned by an ability - or kept poisoned
        by someone's passive one (the No Dashii's neighbours) - unless made sober and healthy
        tonight (a Physician's)."""
        if self.phase == "night" and p in self.state.get("made_sober", {}).get(self.night_no, ()):
            return False  # (sober and healthy tonight - a Physician's)
        if p in self.drunk or p in self.fooled:
            return True
        if any(e["target"] == p and self.effect_active(e) for e in self.effects):
            return True
        if getattr(self, "_aura_check", False):  # (an aura-holder's own status: no auras within auras)
            return False
        self._aura_check = True
        try:
            for q in self.aura_holders():
                if q != p and p in self.ability(q).poisons(self, q) and not self.broken(q):
                    return True
        finally:
            self._aura_check = False
        return False

    def aura_holders(self):
        """Living players whose passive ability poisons others (the No Dashii)."""
        if not self.auras:
            return ()
        return [q for q in self.alive | self.undead if self.ability(q).name in self.auras]

    # ------------------------------------------------------------------ changes
    def change(self, p, name, alignment=None, thinks=None, quiet=False, by=None):
        """p becomes character `name` (and believes it, unless `thinks` says otherwise),
        turning good or evil if `alignment` says so. The Demons, Minions and evil team follow;
        the Drunk who becomes something else is no longer the Drunk. The player is told - their
        character and any alignment change - unless it's one that thinks it's something else
        (the Drunk, the Marionette): shown a Townsfolk, usually the one they thought they were,
        they may think nothing happened."""
        old = self.char[p]
        believed = old if p in self.gained else self.thinks[p]  # (a Philosopher, a Cannibal: itself, its gain aside)
        new = REGISTRY[name]
        if thinks is None and (new.disguised or new.believes_good):
            unused = [c for c in self.script_chars("T") if c not in self.char and c not in self.thinks]
            thinks = believed if REGISTRY[believed].kind == "T" or not unused else self.rng.choice(unused)
        self.char[p] = name
        self.gained.pop(p, None)
        if not REGISTRY[name].believes_good:
            self.fooled.discard(p)  # (a Marionette made something else knows what it is now)
        self.used.discard((name, p))  # a new character: its once-per-game ability is fresh
        self.thinks[p] = thinks or name
        if alignment is not None and (alignment == "evil") != (p in self.evil) and old == name:
            # (its alignment alone changed - a Mezepheles's word: grimoire.true_grims has no history of it)
            self.state.setdefault("realigned", set()).add(p)
        if alignment == "evil" and p not in self.evil:
            if hasattr(self, "bluff_of"):  # (at setup - a Bounty Hunter's Townsfolk: the bluffs come later)
                self.bluff_of.setdefault(p, believed)  # keeps saying what they were
            self.deluded.discard(p)
        self.state.setdefault("changed", {})[p] = (believed, self.thinks[p], by)
        if old != name:  # (every change, for grimoire.true_grims: announcements pop "changed")
            self.state.setdefault("all_changes", []).append((self.night_no, p, old, name))
            self.state.setdefault("believed_before", []).append(believed)  # (what it'd say it was: a Drunk unaware)
        self.drunk.discard(p)
        if new.disguised:
            self.drunk.add(p)
        if new.believes_good:
            self.fooled.add(p)
        evil = set(self.evil)
        if alignment == "evil":
            evil.add(p)
        elif alignment == "good":
            evil.discard(p)
        if REGISTRY[name].kind == "D":
            self.demons.add(p)
        elif p in self.demons:
            self.demons.discard(p)
            self.last_demon = p
        self.evil = frozenset(evil)
        self.minions = frozenset(evil - self.demons)
        self.stats["changes"] += 1
        if p not in self.evil or p in self.fooled:  # (good - or believing it: made a Marionette, by a Barber's swap)
            self.make_good_notebook(p)
            self.know(p).my_char = self.thinks[p]
        if not quiet:
            self.log(f"  {self.name(p)} becomes the {name} (was the {old}).")
        for q in range(self.n):
            self.ability(q).after_change(self, q, p)

    def realign(self, p, side, knows_demon=None, fooled=False, team_knows=False):
        """p turns `side` ("good" or "evil"), keeping its character - told so (unless `fooled`: it plays
        on as good, an Ogre), the rest of its new team not: evil, it knows only itself (and its Demon,
        `knows_demon`), and the team doesn't know it (unless `team_knows`: a Mezepheles's convert)."""
        if (side == "evil") == (p in self.evil):
            return
        self.change(p, self.char[p], alignment=side, thinks=self.thinks[p], quiet=True)
        unannounced = self.state.setdefault("unannounced", set())
        if side == "evil":
            if not team_knows:
                unannounced.add(p)
            if fooled:
                self.fooled.add(p)
            else:
                self.set_team_view(p, [p], knows_demon)
        else:
            unannounced.discard(p)
            self.set_team_view(p, None, None)

    def make_good_notebook(self, p):
        """p reasons as a good player now: what the public knows (the public observer's
        notebook), as themselves - plus, if they were evil, the team they knew."""
        if self.players[p].know is not None:
            return
        nb = self.room.copy_for(p)
        for x in self.state.get("knew_team", {}).get(p, ()):
            if x != p:
                nb.evil_facts[x] = 10.0
        self.players[p].know = nb

    def revive(self, p):
        """p comes back to life (a Professor, a Shabaloth)."""
        if p in self.alive:
            return
        self.alive.add(p)
        self.ghost.discard(p)
        # its ability back - a once-a-game one fresh again, a first-night one used again (the almanac)
        self.used = {u for u in self.used if not (len(u) == 2 and u[1] == p)}
        c = self.registry[self.thinks[p]]
        if c.first_night is not None and c.other_nights is None:
            self.state.setdefault("relearn", set()).add(p)
        # (a death undone the night it happened - a Professor's pick - is never announced)
        seen = not (self.phase == "night" and self.record.death_window[p] == self.night_no + 0.5)
        self.record.revived(p, seen)
        self.log(f"  {self.name(p)} comes back to life.")
