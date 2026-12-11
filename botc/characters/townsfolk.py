"""Townsfolk without information abilities: protection, day abilities, and the rest
(information Townsfolk are in info.py)."""
import numpy as np

from ..grimoire import EVIL_DRUNK, at_night, poison_odds
from ..outlook import kill_odds, win_chance
from ..util import named, nearest
from .base import REGISTRY, Character, P


class Townsfolk(Character):
    kind = "T"


# ================================================================ protection
class Monk(Townsfolk):
    """Each night (not the first), protects another player from the Demon."""
    name = "Monk"
    timing = "nightly"
    other_nights = 20
    stops_night_death = True

    def night(self, g, p):
        _, p_evil = g.decide_beliefs(p)
        t = g._argmax([x for x in g.alive if x != p], lambda x: g.claim_kill_value(x) * (1 - p_evil[x]) + 0.01)
        g.log(f"  Monk protects {g.name(t)}" + (" (no effect)" if g.broken(p) else "") + ".")
        g.state["monk"] = (g.night_no, p, t)
        if not g.broken(p):
            g.protected.add(t)

    def grim_protects(self, G, x, cause, night=None):
        """Someone else, from the Demon - x about as often as anyone (the Monk's trusted pick)."""
        if cause != "demon":
            return None
        return G.has(self.name) * ~G.is_(self.name)[:, x] / max(G.n - 1, 1)


class Soldier(Townsfolk):
    """Safe from the Demon."""
    name = "Soldier"
    kill_factor = 0.0  # wasted
    bluff_appeal = 2.0  # (evil's: it explains never being killed - the Demon's above all)
    stops_night_death = True
    demon_kill_chance = 0.0

    def safe_from_demon(self, g, p):
        return not g.broken(p)


class Mayor(Townsfolk):
    """With 3 alive and no execution, good wins. Attacked at night, another player might die
    instead (the Storyteller's choice)."""
    name = "Mayor"
    kill_factor = 0.6  # might bounce: usually takes two attacks
    bluff_appeal = 1.5  # (evil's: a final three that doesn't execute loses for good)
    stops_night_death = True
    demon_kill_chance = 0.5  # the Storyteller's call
    wins_without_execution = True

    def redirect(self, g, p):
        """The Storyteller's call, balancing the game: good winning - the Mayor dies, or the kill
        bounces onto a powerful Townsfolk; otherwise onto someone it costs good little (an
        Outsider), a Minion with no ability left to use (a Baron), or nobody (a dead player, the
        Soldier, a Monk's charge). Never the Demon, nor a Ravenkeeper (it would wake). None:
        nobody dies. A Mayor the town trusts, attacked again, dies: a second bounce would give the
        Storyteller away."""
        if g.broken(p):
            return p
        attacks = g.state[("mayor_attacked", p)] = g.state.get(("mayor_attacked", p), 0) + 1
        if attacks >= 2 and g.room.beliefs()[1][p] < 0.3:
            return p
        killable = [x for x in g.alive if x not in (p, g.demon) and x not in g.protected
                    and not g.character(x).safe_from_demon(g, x) and g.character(x).timing != "on_death"]
        if g.rng.random() < g.st.help():  # (helping evil: good is winning)
            strong = [x for x in killable if x not in g.evil and g.kind_of(x) == "T"]
            if not strong or g.rng.random() < 0.5:
                return p
            t = g._argmax(strong, lambda x: g.character(x).kill_value(g, x))
        else:
            soft = [x for x in killable if (x not in g.evil and g.kind_of(x) == "O")
                    or (x in g.minions and g.character(x).setup_only)]
            t = g.rng.choice(soft + [None])  # (None: onto a dead player, the Soldier... - nobody dies)
        g.stats["mayor_bounces"] += 1
        g.log(f"  ...the Mayor survives; " + (f"{g.name(t)} dies instead." if t is not None else "nobody dies."))
        return t

    def dusk(self, g, executed):
        if executed is None and len(g.alive) == 3 and any(g.works(p, self.name) for p in g.alive):
            g.stats["win_reason"] = "mayor"
            return "good"
        return None

    def blocks_execution(self, g, x, p_evil):
        return x in g.alive and p_evil[x] < 0.4


# ================================================================ day abilities
class Slayer(Townsfolk):
    """Once per game, during the day, publicly picks a player: if they're the Demon, they die."""
    name = "Slayer"
    by_day = True
    timing = "once"
    fact = True
    broken_value = False  # (drunk or poisoned, the shot does nothing)

    def day_start(self, g):
        # anyone claiming Slayer may take the shot (an evil claimant can fake one) - and a good
        # player who believes they're the Slayer but kept it quiet, saying so as they shoot
        for p in sorted(g.alive):
            claimed = g.record.claims.get(p) == self.name
            if p not in g.alive or (self.name, p) in g.used or not (
                    claimed or (g.thinks[p] == self.name and not g.plays_evil(p))):
                continue
            t = self.pick(g, p)
            if t is None:
                continue
            g.used.add((self.name, p))
            if not claimed:
                g.reveal(p, "taking the Slayer's shot")
            host = any(g.char[d] == "Lleech" and g.state.get(("lleech_host", d)) == t for d in g.living_demons())
            dies = g.works(p, self.name) and (g.registers(t, "D", evil_wants=True) or host)  # (jinx: the Lleech's host dies)
            g.announce(g.statement(self.name, p, (t, p), dies))
            g.log(f"  {g.name(p)} slays {g.name(t)}: {'they die!' if dies else 'nothing happens'}")
            if dies:
                g.stats["slayer_kills"] += 1
                w = g.ability_kill(t, "slain", reason="slayer")
                if w:
                    return w
        return None

    def pick(self, g, p):
        if g.plays_evil(p):  # a fake Slayer "clears" the Demon by shooting it (if they know it)
            if g.knows_team and g.demon != p and g.rng.random() < g.cfg.evil_fake_slay:
                return g.demon
            return None
        # a claimant the town won't execute (a Saint) is the shot only the Slayer can take
        p_demon = g.decide_beliefs(p)[0]

        def worth(x):
            c = g.claimed(x)
            return p_demon[x] * (1 + 0.5 * (c.execution_cost if c else 0.0))
        t = g._argmax([x for x in g.alive if x != p], worth)
        if worth(t) >= g.cfg.slayer_confidence or len(g.alive) <= 5:
            return t
        return None

    def is_fact(self, st):
        return st.value  # a death everyone saw: only a real, working Slayer causes one

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        t, shooter = st.args
        if st.value:  # the target registered as the Demon (if the game went on: a Recluse, or a Scarlet Woman took over)
            return float(t in evil and shooter not in evil)
        return float(t != demon)

    def grim_sober(self, G, st, latent=None):
        t, shooter = st.args
        hits = np.where(G.demon == t, 1.0, np.where(G.may_register("D")[:, t], 0.5,
                                                     np.where(G.has("Lleech"), 1.0 / G.n, 0.0)))  # (a Lleech's host)
        if not st.value:  # a miss, as the shooter tells it (judged with them, like any result)
            return 1 - hits
        # a death everyone saw: a real, working Slayer (not the Drunk, not poisoned) hit the Demon
        real = G.is_(self.name)[:, shooter] & (G.drunk != shooter)
        return real * (1 - poison_odds(G, st.window, G.rates, by_day=True)) * hits

    def sober_vector(self, ws, st, claims, latent=None):
        t, shooter = st.args
        if st.value:
            return (ws.is_evil[t] & ~ws.is_evil[shooter]).astype(float)
        return (~ws.is_demon[t]).astype(float)

    def describe(self, st):
        return f"slayer shot {P(st.args[0])}: {'they died' if st.value else 'nothing happened'}"


class Virgin(Townsfolk):
    """The first time they're nominated, a Townsfolk nominator is executed immediately."""
    name = "Virgin"
    by_day = True
    timing, confirmable = "once", True
    fact = True
    fact_q = 0.08
    broken_value = False  # (drunk or poisoned, nobody is executed)

    def on_nominated(self, g, nominator, nominee):
        # the real Virgin's first nomination, claimed or not (a claimant's tells the town too)
        claimed = g.record.claims.get(nominee) == self.name
        has = g.ability(nominee).name == self.name or g.extra_ability(nominee) == self.name  # (a Boffin's Demon)
        if not (claimed or has) or (self.name, nominee) in g.used:
            return False
        g.used.add((self.name, nominee))
        executes = g.works(nominee, self.name) and g.registers(nominator, "T", evil_wants=False)
        if not claimed and not executes:
            return False  # (nothing happened: nobody learns anything)
        if not claimed:
            g.reveal(nominee, "the Virgin's ability fired")
        g.announce(g.statement(self.name, None, (nominator, nominee), executes))
        if executes:
            g.log(f"  {g.name(nominator)} nominated the Virgin and is executed!")
            g.stats["virgin_executions"] += 1
        return executes

    def invites_test(self, g, x):
        return (self.name, x) not in g.used

    def avoid_nominating(self, g, p, x, p_evil):
        if (self.name, x) in g.used:
            return False
        if g.plays_evil(p):
            return True
        # nominating a real Virgin kills a Townsfolk
        return g.acts_as(p).kind == "T" and p_evil[x] < 0.6

    def grim_sober(self, G, st, latent=None):
        nominator, virgin = st.args
        real = (G.is_(self.name)[:, virgin] & (G.drunk != virgin)) | (G.has("Boffin") & (G.demon == virgin))
        townsfolk = np.where(G.kind[:, nominator] == "T", 1.0, np.where(G.may_register("T")[:, nominator], 0.5, 0.0))
        fires = real * (1 - poison_odds(G, st.window, G.rates, by_day=True)) * townsfolk
        return fires if st.value else 1 - fires

    def describe(self, st):
        return (f"{P(st.args[0])} nominated the Virgin {P(st.args[1])}: "
                + ("executed" if st.value else "nothing happened"))


def drunk_of_two(g, a, b):
    """Which of a and b the Storyteller, free to pick, makes drunk where one of them is evil: never the
    Demon (it would cost evil a kill), and with a good one to pick, rarely a Minion (the almanac: the
    drunk one "will almost always be good"). None: no such difference between them."""
    demon_a, demon_b = (x in g.demons and x in g.evil for x in (a, b))
    if demon_a != demon_b:
        return b if demon_a else a
    if (a in g.evil) == (b in g.evil):
        return None
    evil, good = (a, b) if a in g.evil else (b, a)
    return evil if g.rng.random() < EVIL_DRUNK else good


class Sailor(Townsfolk):
    """Each night, chooses an alive player: either they or the Sailor is drunk until dusk. The
    Sailor can't die while sober. Storyteller convention (the almanac): a Townsfolk chosen is
    usually the drunk one (sometimes the Sailor, to frame them, if being drunk changes little for
    them); an Outsider or a Minion, usually the Sailor; the Demon, always the Sailor; in the endgame (4 alive or
    fewer), the Sailor - an unkillable Sailor would stall the game. (Like any ability, it stops
    when the Sailor dies.)"""
    name = "Sailor"
    picks_players = True
    saves_executed = True
    timing = "nightly"
    first_night, other_nights = 3, 3
    kill_factor = 0.3
    demon_kill_chance = 0.0  # (sober)
    drunks_nightly = True
    drunk_self = 0.55  # (measured: the Sailor itself drunk on 78 of 141 Sailor nights, 120 Bad Moon Rising games)
    drinks_with_others = 0.9  # (the almanac's "usually": choosing a non-Townsfolk, the Sailor's the drunk one)
    tested_by_execution = True

    def night(self, g, p):
        cands = [x for x in g.alive if x != p]
        if not cands:
            return
        t = g.top_suspect(p, cands)
        g.state[(self.name, p, g.night_no)] = t  # (they say whom tomorrow, if they've claimed)
        if not g.chosen(p, t) or g.broken(p):
            return
        c = g.character(t)
        drunk = drunk_of_two(g, t, p)
        if len(g.alive) <= 4:
            drunk = p  # the endgame: an unkillable Sailor (and a Demon kept drunk) would stall it
        elif drunk is not None:
            pass
        elif c.kind == "T":  # usually the Townsfolk - unless being drunk changes little for them (then frame them)
            drunk = p if c.poison_value(g) < 1.0 and g.st.lean_evil() and g.rng.random() < 0.5 else t
        else:  # an Outsider: usually the Sailor
            drunk = t if g.rng.random() < 1 - self.drinks_with_others else p
        g.add_effect(drunk, "drunk", p, until=("dusk", g.night_no))

    def day_start(self, g):
        """Each Sailor claimant says whom they chose last night (an evil one, someone): either
        that player or the Sailor was drunk - if the claim is true (grimoire.known_broken)."""
        for x, c in sorted(g.record.claims.items()):
            if c != self.name or x not in g.alive or g.night_no < 1:
                continue
            t = g.state.get((self.name, x, g.night_no))
            if t is None and g.plays_evil(x):
                t = g.rng.choice([y for y in g.alive if y != x] or [x])
            if t is not None:  # (which of them, by the convention: whether t is a Townsfolk, in each Grimoire)
                o = self.drinks_with_others
                g.record.hint_drunk(g.night_no, x, self.name, 0.85, target=t, unless_townsfolk=1 - o)
                g.record.hint_drunk(g.night_no, x, self.name, 0.15, target=x, unless_townsfolk=o, kind_of=t)
        for x in sorted(g.alive):  # an unclaimed one tells its pick: they say so with their results
            t = g.state.get((self.name, x, g.night_no))
            if t is not None and t != x and g.record.claims.get(x) != self.name and g.char[x] == self.name \
                    and not g.plays_evil(x):
                g.record.hint_drunk(g.night_no, None, self.name, 0.85, target=t,
                                    unless_townsfolk=1 - self.drinks_with_others)
        return None

    def survives(self, g, p, cause):
        return not g.broken(p)

    def sober_survives(self, g, p, cause):
        return True

    def grim_protects(self, G, x, cause, night=None):
        return G.is_(self.name)[:, x] * 0.9  # unless drunk


class Innkeeper(Townsfolk):
    """Each night (not the first), chooses 2 players: they can't die tonight, but 1 is drunk until
    dusk (the Storyteller's pick: drunk_of_two - between two good ones, helping evil, the costlier)."""
    name = "Innkeeper"
    picks_players = True
    timing = "nightly"
    other_nights = 4
    stops_night_death = True
    hidden_choice = True  # (evil can't see tonight's guests)
    drunks_nightly = True

    def day_start(self, g):
        """Each Innkeeper claimant says whom they chose last night (an evil one, any two): one
        of them was drunk - if the claim is true (grimoire.known_broken). Unclaimed, nobody hears."""
        for x, c in sorted(g.record.claims.items()):
            if c != self.name or g.night_no < 2:
                continue
            picks = g.state.get((self.name, x, g.night_no))
            if picks is None and g.plays_evil(x) and x in g.alive:
                others = [y for y in g.alive if y != x]
                picks = tuple(g.rng.sample(others, min(2, len(others))))
            for t in picks or ():
                g.record.hint_drunk(g.night_no, x, self.name, 0.5, target=t)
        for x in sorted(g.alive):  # an unclaimed one tells its guests: they say so with their results
            picks = g.state.get((self.name, x, g.night_no))
            if picks and g.record.claims.get(x) != self.name and g.char[x] == self.name and not g.plays_evil(x):
                for t in picks:
                    if t != x:
                        g.record.hint_drunk(g.night_no, None, self.name, 0.5, target=t)
        return None

    def night(self, g, p):
        others = [x for x in g.alive if x != p]
        if not others:
            return
        p_evil = g.view(p).beliefs()[1]
        # the pair worth most protected, less what the Storyteller's drunk among them costs (it picks
        # the costliest: an information character's false result) - little for one whose ability won't
        # matter tonight (a Tinker's, a Grandmother's after the first night, a spent Fool's). Never
        # itself: it would be the drunk one, its protection undone
        def keep(x):
            return g.claim_kill_value(x) * (1 - p_evil[x])

        def cost(x):
            c = g.evil_view(x)
            spent = c.timing == "once" and (c.name, x) in g.used
            return (0.3 if spent else c.drunk_cost(g)) * (1 - p_evil[x])
        cands = sorted(others, key=lambda x: -keep(x))[:6]
        pairs = [(a, b) for i, a in enumerate(cands) for b in cands[i + 1:]] or [(cands[0], cands[0])]
        picks = list(max(pairs, key=lambda ab: (keep(ab[0]) + keep(ab[1]) - max(cost(ab[0]), cost(ab[1]))
                                                  + g.rng.random() * 0.1)))
        g.state[(self.name, p, g.night_no)] = tuple(picks)  # (they say whom tomorrow, if they've claimed)
        picks = [x for x in picks if g.chosen(p, x)]
        if g.broken(p) or not picks:
            return
        g.state[("inn", p)] = (g.night_no, tuple(picks))
        drunk = drunk_of_two(g, picks[0], picks[-1])
        if drunk is None:
            drunk = max(picks, key=lambda x: g.character(x).drunk_cost(g)) if g.st.lean_evil() else g.rng.choice(picks)
        g.add_effect(drunk, "drunk", p, until=("dusk", g.night_no))

    def protects(self, g, holder, p, cause):
        inn = g.state.get(("inn", holder))
        return g.phase == "night" and inn is not None and inn[0] == g.night_no and p in inn[1]

    def grim_protects(self, G, x, cause, night=None):
        """Two players a night can't die: the ones its holder said it chose that night (if real) -
        else x among them about as often as anyone."""
        if cause == "execution":
            return None
        rec = getattr(G, "rec", None)
        hints = [h for h in (rec.drunk_hints if rec is not None and night is not None else ())
                 if h["char"] == self.name and h["night"] == night]
        out = G.has(self.name) * min(2 / max(G.n - 1, 1), 1.0)
        for h in {h["holder"] for h in hints if h["holder"] is not None}:  # (a claimant who said whom: exactly those, if it's real)
            picks = {k["target"] for k in hints if k["holder"] == h}
            real = G.is_(self.name)[:, h]
            out = np.where(real, float(x in picks), out)
        return out


class Gossip(Townsfolk):
    """Each day, may make a public statement. Tonight, if it was true, a player dies (the
    Storyteller's pick). (Its two top suspects: "one of P5 and P7 is the Demon" - a death tonight
    narrows the Demon to them, none clears both - but not when that death could end the game: with
    today's execution and the Demon's kills, two would be left.)"""
    name = "Gossip"
    quiet_tells = True  # (a true statement kills: nobody dying says it was false)

    def grim_sober(self, G, st, latent=None):
        return np.ones(G.K)  # (a statement, not information: anything can be said - its truth kills)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """Its statement the day before ("X is the Demon"), if true, kills someone tonight - as a
        rule; with a death that would end the game (3 alive), the Storyteller may kill nobody."""
        if G.death_window is not None and self.dead_by_turn(G, holder, night):
            return set(), set(), 0, 0  # (dead by its turn - the Demon's pick, say: its statement kills nobody)
        for day, speaker, about in ctx.gossip:
            if speaker == holder and day == night - 1 and at_night(G, night - 1).demon[k] in named(about):
                few = G.death_window is not None and (G.death_window > night).sum() <= 3
                return set(), set(), 1, (0 if few else 1)
        return set(), set(), 0, 0

    def day_start(self, g):
        for p in sorted(g.alive):
            if g.record.claims.get(p) != self.name and g.ability(p).name != self.name:
                continue
            nb = g.room if g.plays_evil(p) else g.know(p)
            p_demon = nb.beliefs()[0]
            cands = [x for x in g.alive if x != p and (not g.plays_evil(p) or x not in g.teammates(p))]
            if not cands:
                continue
            kills = max(kill_odds(g, "public", True))  # (as the town expects: a charged Po's three)
            if len(g.alive) - 1 - kills - 1 <= 2:
                g.log(f"  {g.name(p)} (Gossip) says nothing: a true statement's death could end the game.")
                continue
            ranked = sorted(cands, key=lambda x: (-p_demon[x], g.rng.random()))
            t = tuple(sorted(ranked[:2]))  # (its two top suspects: one of them is the Demon)
            g.log(f"  {g.name(p)} (Gossip): \"one of {', '.join(g.name(x) for x in t)} is the Demon.\"")
            g.state["gossip_said"] = g.day
            g.state.setdefault("gossip_pairs", {}).setdefault(g.day, []).append((p, t))  # (public)
            # (true or not by day; whether it's drunk or poisoned counts tonight, as it resolves)
            if g.char[p] == self.name and any(g.registers(x, "D", evil_wants=False) for x in t):
                g.state["gossip"] = g.day
        return None

    @staticmethod
    def dead_by_turn(G, x, night):
        """Was x dead by its ability's turn on `night` - killed that night, or dead before it? (A
        death window of night + 0.5 is that night's or the next day's: only a night kill counts.)"""
        dw = G.death_window[x]
        rec = getattr(G, "rec", None)
        return dw < night + 0.5 or (dw == night + 0.5 and rec is not None and x in rec.night_killed)

    def grim_extra_deaths(self, G, night, pairs):
        """A real Gossip's true statement ("P5 is the Demon") kills someone that night - unless
        it's drunk or poisoned that night."""
        H = at_night(G, night - 1)
        out = np.zeros(G.K)
        for speaker, about in pairs:
            if G.death_window is not None and self.dead_by_turn(G, speaker, night):
                continue  # (it died tonight - the Demon's pick, say - before its ability's turn: no death)
            real = H.is_(self.name)[:, speaker] & np.isin(H.demon, named(about))
            out = 1 - (1 - out) * (1 - real * (1 - poison_odds(G, night, G.rates)))
        return out


    def storyteller_night(self, g, holder):
        if g.state.get("gossip") == g.night_no - 1 and g.char[holder] == self.name and holder in g.alive \
                and not g.broken(holder):
            g.state["gossip"] = None
            if len(g.alive) <= 3 and not g.st.lean_evil():
                return  # (a death would end the game at once: the Storyteller "kills" a dead player)
            # (best practice: someone who will actually die - not one protected from it)
            good = [x for x in g.alive if x not in g.evil and x != holder and not g.death_prevented(x, "ability", holder)]
            if good:
                t = g._argmax(good, lambda x: g.evil_view(x).kill_value(g, x)) if g.st.lean_evil() else g.rng.choice(good)
                g.kill(t, "ability")


class Courtier(Townsfolk):
    """Once per game, at night, chooses a character: if it's in play, that player is drunk for 3
    nights and 3 days. (It waits until the Demon's type is clear - a Shabaloth's two, a Po's three,
    a Pukka's late death: its likeliest Demon at 60% of its picture - or, with 10+ players, may take
    a Minion on the first night: with two or three of them dealt, a likely hit.)"""
    name = "Courtier"
    timing = "once"
    first_night, other_nights = 4, 5
    drunks_demon_unseen = 0.13  # (measured: 4 of 30 such nights, 120 Bad Moon Rising games - a small sample)

    def wakes(self, g, p):
        return p in g.alive and (self.name, p) not in g.used

    def night(self, g, p):
        from ..grimoire import share
        guess = None
        if g.night_no == 1:
            if g.n >= 10 and g.rng.random() < 0.3:
                guess = g.rng.choice(g.script_chars("M"))
        else:
            nb = g.view(p)
            demon = g.likeliest_demon_type(p)
            sure = share(nb, lambda G: G.demon_type() == G.code[demon]) if demon in g.script_chars("D") else None
            if (sure is not None and sure >= 0.6) or g.night_no >= 5:
                guess = demon
        if guess is None:
            return
        g.used.add((self.name, p))
        g.state[(self.name, p)] = (g.night_no, guess)  # (they say it tomorrow, if they've claimed)
        if g.broken(p):
            return
        for x in range(g.n):
            if g.char[x] == guess and g.active(x):  # (a Zombuul seeming dead too)
                g.add_effect(x, "drunk", p, until=("dusk", g.night_no + 2))
                g.log(f"  The Courtier makes the {guess} ({g.name(x)}) drunk.")


    def day_start(self, g):
        """A Courtier claimant says what they chose (an evil one makes it up, once, early): whoever
        holds it was drunk three nights - if the claim is true (grimoire.known_broken)."""
        for x, c in sorted(g.record.claims.items()):
            if c != self.name or ("announced", self.name, x) in g.used:
                continue
            choice = g.state.get((self.name, x))
            if choice is None and g.plays_evil(x) and g.day <= 2 and g.rng.random() < 0.5:
                choice = (g.night_no, g.rng.choice(g.script_chars("D") + g.script_chars("M")))
            if choice is None:
                continue
            g.used.add(("announced", self.name, x))
            for night in range(choice[0], choice[0] + 3):
                g.record.hint_drunk(night, x, self.name, 1.0, target_char=choice[1])
        return None


class Professor(Townsfolk):
    """Once per game, at night (not the first), chooses a dead player: if they're a Townsfolk,
    they come back to life. (Someone valuable and trusted, killed at night.) A result: (target,)
    and whether they came back - nothing happening says they weren't a Townsfolk (or the
    Professor was drunk or poisoned). Nobody sees a choice that didn't work: they say it."""
    name = "Professor"
    picks_players = True
    timing = "once"
    info, vortox_proof = True, True  # (a revival isn't information the Storyteller gives)
    revives = True
    other_nights = 39.9
    broken_value = False  # (drunk or poisoned, nobody comes back)

    def wakes(self, g, p):
        return p in g.alive and (self.name, p) not in g.used

    def night(self, g, p):
        if g.char[p] != self.name and p in g.evil and p not in g.fooled:  # (a Spy bluffing it: no revival to show)
            return self.fake(g, p)
        planned = g.state.get(("professor_plan", p))
        if planned is not None and planned[0] == g.day and planned[1] not in g.alive:
            t = planned[1]  # (whom it said it would, today)
        else:
            t = self.target(g, p)
            if t is None:
                return
        g.used.add((self.name, p))
        if not g.chosen(p, t):
            return
        back = not g.broken(p) and g.kind_of(t) == "T"
        if back:
            g.revive(t)
        g.deliver(p, g.statement(self.name, p, (t, g.state.get(("professor_plan", p), (None, None))[1] == t), back))

    def fake(self, g, e):
        """Evil bluffing a Professor: now and then, once, "I chose them and nothing happened" -
        a dead good player's word made doubtful."""
        if g.night_no < 2 or (self.name, e) in g.used or g.rng.random() > 0.15:
            return
        dead = [x for x in range(g.n) if x not in g.alive and x not in g.evil and g.record.claims.get(x)]
        if dead:
            g.used.add((self.name, e))
            g.hold(e, g.statement(self.name, e, (g.rng.choice(dead),), False))

    def target(self, g, p):
        """Whom it would bring back now: someone valuable and trusted - none yet while plenty live."""
        dead = [x for x in range(g.n) if x not in g.alive and x not in g.undead]
        if not dead:
            return None
        p_evil = g.view(p).beliefs()[1]
        t = g._argmax(dead, lambda x: g.claim_kill_value(x) * (1 - p_evil[x]))
        return None if g.claim_kill_value(t) < 2.0 and len(g.alive) > 5 else t

    def day_start(self, g):
        """A claimed Professor (good, its ability unspent) says by day whom it'll bring back tonight -
        which no liar could match: only a Shabaloth brings anyone else back, and not to order."""
        for p, c in sorted(g.record.claims.items()):
            if c != self.name or p not in g.alive or g.plays_evil(p) or (self.name, p) in g.used:
                continue
            t = self.target(g, p)
            if t is not None:
                g.state[("professor_plan", p)] = (g.day, t)
                g.log(f"  {g.name(p)} (Professor) says they'll bring back {g.name(t)} tonight.")
        return None

    def base_of(self, st):
        # (a liar can only claim a revival that happened anyway - a Shabaloth's, rare - and one it named
        # the day before is all but impossible to match)
        if st.value:
            return 0.03 if len(st.args) > 1 and st.args[1] else 0.15
        return self.base

    def is_true(self, g, st):
        return (g.kind_of(st.args[0]) == "T") == st.value

    def grim_sober(self, G, st, latent=None):
        t = (G.kind[:, st.args[0]] == "T").astype(float)
        return t if st.value else 1 - t

    def describe(self, st):
        return f"chose {P(st.args[0])}: {'they came back' if st.value else 'nothing happened'}"


class Minstrel(Townsfolk):
    """When a Minion dies by execution, all other players are drunk until dusk tomorrow. (The
    town allows for it after any execution, claimed or not: grimoire.known_broken.)"""
    name = "Minstrel"
    drunks_all_on_minion_execution = True

    def after_death(self, g, holder, p, cause):
        if cause == "execution" and holder in g.alive and g.char[holder] == self.name and not g.broken(holder) \
                and g.registers(p, "M", evil_wants=False):
            for x in range(g.n):
                if x != holder:
                    g.add_effect(x, "drunk", holder, until=("dusk", g.day + 1))
            g.log("  The Minstrel: everyone else is drunk until dusk tomorrow.")


class TeaLady(Townsfolk):
    """If both their alive neighbours are good, those neighbours can't die. (On day 1 it tells a
    neighbour it trusts; a good neighbour who believes the claim volunteers to be executed to test
    it - surviving, all three are trusted (Claims.execution_test). An evil neighbour volunteers only
    where its Devil's Advocate keeps it alive: a Tea Lady bluff "confirmed".)"""
    name = "Tea Lady"
    saves_executed = True
    stops_night_death = True

    def day_start(self, g):
        if g.day != 1:
            return None
        for x in sorted(g.alive):
            if g.thinks[x] != self.name or g.plays_evil(x) or ("tea_told", x) in g.state:
                continue
            p_evil = g.view(x).beliefs()[1]
            nbs = [y for y in g.alive_neighbours(x) if y != x]
            if nbs:
                y = min(nbs, key=lambda y: (p_evil[y], g.rng.random()))
                g.state[("tea_told", x)] = y
                if g.know(y) is not None:
                    g.know(y).hear_private_claim(x, self.name)
        return None

    def test_volunteers(self, g, x):
        out = []
        for y in {y for y in g.alive_neighbours(x) if y != x}:
            if g.plays_evil(y):  # (covered by its Devil's Advocate tonight: it survives the "test")
                if any(g.char[d] == "Devil's Advocate" and d in g.alive and g.state.get(("advocate", d)) == y
                       and g.state.get(("advocate_night", d)) == g.night_no for d in g.teammates(y)):
                    out.append(y)
            elif g.state.get(("tea_told", x)) == y or g.view(y).beliefs()[1][x] < 0.3:
                out.append(y)
        return out

    def protects(self, g, holder, p, cause):
        nbs = g.alive_neighbours(holder)
        return holder in g.alive and p in nbs and all(x not in g.evil for x in nbs)

    def grim_protects(self, G, x, cause, night=None):
        here = G.is_(self.name)
        if night is None:
            night = getattr(G, "at", None)  # (as of that night - else now)
        if G.death_window is None:
            alive = np.ones(G.n, dtype=bool)
        else:
            alive = G.death_window > night if night is not None else ~np.isfinite(G.death_window)
        alive[x] = True

        def next_alive(y, step):  # (neighbours are the nearest living players)
            z = nearest(y, step, G.n, lambda q: alive[q])
            return y if z is None else z
        out = np.zeros(G.K)
        for step in (-1, 1):  # x sits next to a living Tea Lady whose other living neighbour is good too
            t = next_alive(x, step)
            if t == x:
                continue
            other = next_alive(t, step)
            out = np.maximum(out, here[:, t] & ~G.evil[:, x] & ~G.evil[:, other])
        return out


class Pacifist(Townsfolk):
    """Executed good players might not die - the Storyteller's call. Convention: even odds each
    time, until it's saved one."""
    name = "Pacifist"
    saves_executed = True

    def protects(self, g, holder, p, cause):
        if cause != "execution" or p in g.evil or g.state.get(("pacifist", holder)):
            return False
        if g.rng.random() < 0.5:
            g.state[("pacifist", holder)] = 1
            return True
        return False

    def grim_protects(self, G, x, cause, night=None):
        if cause != "execution":
            return None
        return G.has(self.name) * ~G.evil[:, x] * 0.3  # (the Storyteller's sparing call - unless it's saved one already)


class Fool(Townsfolk):
    """The first time they die, they don't."""
    name = "Fool"
    saves_executed = True
    kill_factor = 0.3
    demon_kill_chance = 0.3  # (only a second death)
    tested_by_execution = True

    def survives(self, g, p, cause):
        if (self.name, p) in g.used or g.broken(p):
            return False
        g.used.add((self.name, p))
        return True

    def sober_survives(self, g, p, cause):
        return (self.name, p) not in g.used

    def grim_protects(self, G, x, cause, night=None):
        return G.is_(self.name)[:, x] * 0.9  # (the first time)


class Philosopher(Townsfolk):
    """Once per game, at night, chooses a good character: gains that ability (still being, and
    registering as, the Philosopher). If that character is in play, its player is drunk. (A
    valuable one nobody has claimed yet, early.)"""
    name = "Philosopher"
    secret = gains_abilities = True
    malfunctions = 0.3
    timing = "once"
    first_night, other_nights = 1, 1

    def wakes(self, g, p):
        return p in g.alive and (self.name, p) not in g.used and g.thinks[p] == self.name

    def grim_night(self, run, holder, night):
        """A Philosopher who said it took a character's ability (from then on) uses it as that
        character would - a Snake Charmer's charm, nobody owning up."""
        out = []
        for c, since in getattr(run.seen, "taken", {}).items():
            if night >= since and c in REGISTRY:
                out += REGISTRY[c].grim_night(run, holder, night)
        return out

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """Deaths the ability it took may cause - the one it said, else (unannounced) any good one on
        the script it could have taken (a Gambler's wrong guess): who may have died of it, how many
        more it may kill (lenient: none it must)."""
        taken = getattr(getattr(G, "rec", None), "abilities_taken", None) or {}
        names = [c for c, since in taken.items() if night >= since] if taken else \
            [c for c in G.names if REGISTRY[c].kind == "T" and c != self.name]
        maybe, more = set(), 0
        for c in names:  # (only those with night-death rules of their own: the rest add nothing)
            if c in REGISTRY and c != self.name and type(REGISTRY[c]).grim_night_deaths is not Character.grim_night_deaths:
                f, m, mo, _ = REGISTRY[c].grim_night_deaths(G, k, holder, night, ctx)
                maybe, more = maybe | f | m, max(more, mo)
        return set(), maybe, more, 0

    def night(self, g, p):
        if g.night_no == 1 and g.rng.random() < 0.7:
            return  # waits for the claims: taking a character in play makes its holder drunk
        claimed = set(g.record.claims.values())
        # (one whose ability works only the first night - a Clockmaker - is no use later)
        options = [c for c in g.script if c.kind == "T" and c.name != self.name and c.claimable
                   and c.name not in claimed and c.timing in ("nightly", "first_night", "once", "on_death")
                   and (g.night_no == 1 or c.timing != "first_night")]
        if not options:
            return
        c = max(options, key=lambda c: (c.kill_value(g), g.rng.random()))
        g.used.add((self.name, p))
        if g.broken(p):  # believes it gained it - acts as it, with no ability
            g.thinks[p] = c.name
            g.add_effect(p, "drunk", None, until=None, tied=False)
            return
        holders = [x for x in g.holders(c.name) if x != p]
        g.gained[p] = c.name  # they keep being (and registering as) the Philosopher
        g.thinks[p] = c.name
        g.log(f"  {g.name(p)} (Philosopher) gains the {c.name}'s ability.")
        if c.name == "Bounty Hunter" and g.rng.random() < 0.5:  # (jinx: a Townsfolk might turn evil)
            from .info import turn_evil
            good = [x for x in g.alive if g.kind_of(x) == "T" and x not in g.evil and x != p]
            if good:
                turn_evil(g, g.rng.choice(good))
        for x in holders:
            g.add_effect(x, "drunk", p, until=None)


# ================================================================ Midnight Oasis (experimental)
class Engineer(Townsfolk):
    """Once per game, at night, chooses which Minions or which Demon is in play: they become them.
    (A good one remakes the Demon early, as the one the town would rather face - an Al-Hadikhia,
    whose chosen decide who dies - and says so; the Demon is told.)"""
    name = "Engineer"
    timing = "once"
    first_night, other_nights = 1.5, 1.5
    info, vortox_proof = True, True  # (its result: what it chose)
    prefers = ("Al-Hadikhia",)
    changes_characters = True  # (the Demon's)

    def wakes(self, g, p):
        return p in g.alive and (self.name, p) not in g.used

    def night(self, g, p):
        if g.char[p] != self.name and p in g.evil and p not in g.fooled:  # (a Grimoire-seeing bluffer)
            return self.fake(g, p)
        demons = g.script_chars("D", held=True)
        if not demons or (g.night_no == 1 and g.rng.random() < 0.5):
            return
        pick = next((d for d in self.prefers if d in demons), g.rng.choice(demons))
        g.used.add((self.name, p))
        if not g.broken(p):
            for d in sorted(g.living_demons()):
                if g.char[d] != pick:
                    g.change(d, pick, quiet=True)  # (the Demon's told what it is now)
            g.log(f"  The Engineer {g.name(p)} makes the Demon a {pick}.")
        g.deliver(p, g.statement(self.name, p, ("D", pick), True))

    def fake(self, g, e):
        if (self.name, e) in g.used or g.night_no > 2:
            return
        g.used.add((self.name, e))
        g.hold(e, g.statement(self.name, e, ("D", g.rng.choice(g.script_chars("D", held=True))), True))

    def grim_night(self, run, holder, night):
        """It said which Demon it chose that night: a good, working one made the Demon that."""
        said = run.seen.result(holder, self.name, night)
        if said is None or holder in run.evil or said.args[1] not in run.names or run.char[run.demon] == said.args[1]:
            return []

        def remake(r, pick=said.args[1]):
            r.acts.append((night, holder))
            r.become(night, r.demon, pick)
        return [(0.9, remake)]  # (else it was drunk or poisoned)

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        return np.ones(G.K)  # (a choice: what it did shows in the Demon's nights)

    def describe(self, st):
        return f"chose the {st.args[1]} as the Demon"


class Huntsman(Townsfolk):
    """Once per game, at night, chooses a living player: the Damsel, if chosen, becomes a
    not-in-play Townsfolk. [+the Damsel] (It waits for the claims, then picks whoever looks
    most like a hiding Damsel: an Outsider claim, or someone quiet and trusted.)"""
    name = "Huntsman"
    picks_players = True
    timing = "once"
    other_nights = 21
    brings = "Damsel"

    def wakes(self, g, p):
        return p in g.alive and (self.name, p) not in g.used and g.night_no >= 2

    def night(self, g, p):
        if g.rng.random() < 0.4:
            return  # (more claims tomorrow)
        nb = g.know(p) or g.room
        p_evil = nb.beliefs()[1]

        def damsel_like(x):
            c = g.claimed(x)
            return (2.0 if c is not None and c.name == "Damsel" else 1.0 if c is None or c.kind == "O" else 0.3) * (1 - p_evil[x])
        cands = [x for x in g.alive if x != p]
        if not cands:
            return
        t = g._argmax(cands, damsel_like)
        g.used.add((self.name, p))
        if g.chosen(p, t) and not g.broken(p) and g.char[t] == "Damsel":
            free = [c for c in g.script_chars("T") if c not in g.char]
            if free:
                g.log(f"  The Huntsman {g.name(p)} finds the Damsel {g.name(t)}.")
                g.change(t, g.rng.choice(free), by=self.name)


class Farmer(Townsfolk):
    """When they die at night, an alive good player becomes a Farmer (they're told - and say so)."""
    name = "Farmer"

    def on_death(self, g, p, cause):
        if g.phase != "night" or g.broken(p):
            return
        good = [x for x in g.alive if x not in g.evil and x != p]
        if good:
            t = g.rng.choice(good)  # (the Storyteller's pick)
            g.change(t, self.name)


class PoppyGrower(Townsfolk):
    """Minions and Demons don't know each other. If it dies, they learn who each other are that
    night. (A Drunk who believes it's the Poppy Grower hides nothing.)"""
    name = "Poppy Grower"

    def setup(self, g):
        if self.name not in g.char:
            return
        g.state["poppy"] = g.char.index(self.name)
        for x in sorted(g.evil):  # (each knows only itself; the Demon still learns its bluffs)
            g.set_team_view(x, [x], x if x in g.demons else None)

    def on_death(self, g, p, cause):
        if g.state.get("poppy") == p:
            g.state["poppy"] = None
            for x in sorted(g.evil):
                g.set_team_view(x, None, None)
            if any(REGISTRY[c].knows_characters for c in g.char) and g.knows_team:  # (jinxes: from now on)
                g.evil_knows_roles = True
            g.log("  The Poppy Grower is dead: the evil team learns who each other are.")


class Cannibal(Townsfolk):
    """Has the ability of the recently killed executee. If they were evil, it's poisoned until a
    good player dies by execution (and believes it has the ability they claimed). (It plays as
    what it ate - so it knows it has a Butler's or a Zealot's (jinxes); a Juggler executed on its
    first day after guessing: tonight the Cannibal learns how many were right (jinx).)"""
    name = "Cannibal"
    eats_executees = True

    def after_execution(self, g, holder, p):
        if g.char[holder] != self.name or holder not in g.alive or p == holder or p in g.alive:
            return
        g.effects = [e for e in g.effects if not (e["target"] == holder and e["tag"] == "cannibal")]
        if p in g.evil:
            g.add_effect(holder, "poisoned", None, until=None, tied=False, tag="cannibal")
            shown = g.record.claims.get(p)
            taken = shown if shown in [c.name for c in g.script] and REGISTRY[shown].kind == "T" else None
        else:
            taken = g.char[p] if REGISTRY[g.char[p]].kind in "TO" else None
        g.gained.pop(holder, None)
        g.thinks[holder] = self.name
        if taken == "Juggler" and g.state.get(("juggled_day", p)) == g.day:  # (jinx)
            for k in ("juggled", "juggled_right", "juggled_day"):
                g.state[(k, holder)] = g.state.get((k, p))
        if taken is not None and taken != self.name:
            g.gained[holder] = taken
            g.thinks[holder] = taken
            g.log(f"  The Cannibal {g.name(holder)} has the {taken}'s ability now.")


# ================================================================ more Townsfolk
class Princess(Townsfolk):
    """On its first day, if it nominated and executed a player, the Demon doesn't kill tonight. (It
    nominates its top suspect first thing on day 1.)"""
    name = "Princess"

    def insists_on_nominating(self, g, p, cands, block):
        if g.day != 1 or block is not None or g.plays_evil(p):
            return None
        return g.top_suspect(p, cands)

    def on_nominated(self, g, nominator, nominee):
        if g.day == 1 and g.char[nominator] == self.name:
            g.state["princess_nominee"] = (nominator, nominee)
        if g.char[nominator] == "Cannibal" and g.char[nominee] == self.name:
            g.state["cannibal_princess"] = (g.day, nominator, nominee)  # (jinx)
        return False

    def dusk(self, g, executed):
        nom = g.state.pop("princess_nominee", None)
        if nom is not None and executed == nom[1] and g.works(nom[0], self.name):
            g.state.setdefault("no_kill_nights", set()).add(g.day + 1)
            g.log(f"  The Princess {g.name(nom[0])} nominated today's executee: the Demon won't kill tonight.")
        ate = g.state.pop("cannibal_princess", None)  # (jinx: a Cannibal nominated, executed and killed the Princess)
        if ate is not None and ate[0] == g.day and executed == ate[2] and executed not in g.alive \
                and g.works(ate[1], "Cannibal"):
            g.state.setdefault("no_kill_nights", set()).add(g.day + 1)
            g.log("  The Cannibal executed the Princess: the Demon won't kill tonight.")
        return None


class Preacher(Townsfolk):
    """Each night, chooses a player: a Minion, if chosen, learns this - and has no ability while the
    Preacher's works. (It preaches to its likeliest Minion each night, a new one each time.)"""
    name = "Preacher"
    picks_players = True
    timing = "nightly"
    first_night, other_nights = 8.5, 8.5  # (before the Minions)

    def night(self, g, p):
        done = g.state.setdefault((self.name, p), set())
        cands = [x for x in g.alive if x != p and x not in done]
        if not cands:
            return None
        p_demon, p_evil = g.view(p).beliefs()
        t = g._argmax(cands, lambda x: p_evil[x] - p_demon[x])
        done.add(t)
        if g.broken(p) or not g.chosen(p, t) or g.kind_of(t) != "M":
            return None
        g.add_effect(t, "drunk", p, until=None, tied=True)
        g.log(f"  The Preacher {g.name(p)} preaches to the Minion {g.name(t)}: no ability now.")
        return None


class Nightwatchman(Townsfolk):
    """Once per game, at night, chooses a player: they learn who the Nightwatchman is (a drunk or
    poisoned one's choice tells them nothing). It shows itself, from the second night, to the
    player it trusts most - to be trusted back. A result: the chosen player's (Nightwatchman,)."""
    name = "Nightwatchman"
    picks_players = True
    timing = "once"
    info = vortox_proof = confirms_good = True  # (the result's the chosen player's - not the Storyteller's information)
    other_nights = 44.8
    base = 0.6

    def wakes(self, g, p):
        return g.active(p) and (self.name, p) not in g.used and g.night_no >= 2

    def night(self, g, p):
        g.used.add((self.name, p))
        p_evil = g.view(p).beliefs()[1]
        cands = [x for x in g.alive if x != p]
        if not cands:
            return None
        t = g._argmax(cands, lambda x: -p_evil[x])
        if g.broken(p) or not g.chosen(p, t):
            return None
        g.log(f"  The Nightwatchman {g.name(p)} shows itself to {g.name(t)}.")
        if t in g.evil:
            g.evil_known[p] = self.name
        g.deliver(t, g.statement(self.name, t, (p,), True))
        return None

    def fake(self, g, e):
        """A bluffing "Nightwatchman", once: a teammate says it was shown them."""
        mates = [x for x in g.alive & g.teammates(e) if x != e]
        if (self.name, e) in g.used or g.night_no < 2 or not mates or g.rng.random() < 0.5:
            return
        g.used.add((self.name, e))
        m = g.rng.choice(mates)
        g.hold(m, g.statement(self.name, m, (e,), True))

    def is_true(self, g, st):
        return g.char[st.args[0]] == self.name

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        return float(st.args[0] not in evil)

    def sober_vector(self, ws, st, claims, latent=None):
        return (~ws.is_evil[st.args[0]]).astype(float)

    def grim_sober(self, G, st, latent=None):
        return G.is_(self.name)[:, st.args[0]].astype(float)

    def describe(self, st):
        return f"{P(st.args[0])} is the Nightwatchman"


class Magician(Townsfolk):
    """The Demon thinks it's a Minion; Minions think it's a Demon - shown two players as the Demon,
    they guess which (half the time wrong). (With the Marionette in play, the Demon doesn't know
    which neighbour that is - jinx: it counts both.) The Magician plays as any Townsfolk - and
    the evil team watches the votes: a real Demon doesn't vote to execute its Minions, a Minion
    not its Demon, so whoever does is the Magician."""
    name = "Magician"

    def setup(self, g):
        mags = {x for x in range(g.n) if g.char[x] == self.name}
        if not mags or not g.knows_team or "Vizier" in g.char:  # (jinx: a Vizier in play - no ability)
            return
        mag = min(mags)
        for d in sorted(g.demons):
            team = g.teammates(d) | mags
            marionettes = [x for x in g.minions if g.char[x] == "Marionette"]
            if marionettes:
                team |= {(d - 1) % g.n, (d + 1) % g.n}
            g.set_team_view(d, team, d)
        for m in sorted(g.minions - g.fooled):
            g.set_team_view(m, g.teammates(m) | mags, mag if g.rng.random() < 0.5 else g.demon_of(m))
        g.state["magician_views"] = True

    def after_execution(self, g, holder, p):
        """Jinx: with a Wraith in play, after each execution the living Magician may guess it publicly -
        right, the Demon must choose the Wraith tonight."""
        if g.char[holder] != self.name or holder not in g.alive or "Wraith" not in g.char or g.plays_evil(holder):
            return
        p_evil = g.view(holder).beliefs()[1]
        cands = [x for x in g.alive if x != holder]
        if cands:
            t = max(cands, key=lambda x: (p_evil[x], -x))
            if g.char[t] == "Wraith":
                g.state["demon_must"] = (g.night_no + 1, t)
                g.log(f"  The Magician {g.name(holder)} guesses {g.name(t)} is the Wraith: right.")

    def dusk(self, g, executed):
        if not g.state.get("magician_views"):
            return None
        votes = g.state.get("votes_for", {}).get(g.day, [])
        mags = {x for x in range(g.n) if g.char[x] == self.name}
        on_team = lambda x, team: any(v == x and t in team and t != x for v, t in votes)
        for d in sorted(g.demons):  # (a "Minion" that voted on us is no Minion)
            team = g.teammates(d)
            fake = {x for x in team & mags if on_team(x, team)}
            if fake:
                g.set_team_view(d, team - fake, d)
        for m in sorted(g.minions - g.fooled):  # (of its two "Demons", the one that voted on the team isn't)
            team, guess = g.teammates(m), g.demon_of(m)
            cands = sorted(team & (mags | g.demons))
            voters = [x for x in cands if on_team(x, team)]
            if len(cands) == 2 and len(voters) == 1:
                other = cands[1 - cands.index(voters[0])]
                if other != guess:
                    g.set_team_view(m, team, other)
        return None


class Alchemist(Townsfolk):
    """Has a Minion ability (usually one not in play; the Storyteller may prompt other choices) - and
    stays good. (Here one whose use by a good player is modelled - a Poisoner's: poisons its top
    suspect each night; an Assassin's: once, kills the player it's sure is the Demon; a Devil's
    Advocate's: keeps its most trusted player from execution; a Fearmonger's: fears its top suspect
    and nominates them when the town would execute them - executed, their team loses. The jinxed
    ones - Spy, Widow, Marionette, Mastermind, Boffin - it's never given.) Its picks are its own;
    what they do is the Minion's own rules (Character.wields: a gift counts as the ability)."""
    name = "Alchemist"
    picks_players = True
    timing = "nightly"
    first_night, other_nights = 10.4, 10.4
    poisons_nightly = kills_once = saves_executed = True  # (for the hard logic: what it might do)
    GIVEN = ("Poisoner", "Assassin", "Devil's Advocate", "Fearmonger")

    def setup(self, g):
        for p in g.holders(self.name):
            free = [c for c in self.GIVEN if c in REGISTRY and c not in g.char]
            on_script = [c for c in free if c in g.script_chars("M")]
            if on_script or free:
                g.state[("gift", p)] = g.rng.choice(on_script or free)
                g.log(f"  The Alchemist {g.name(p)} has the {g.state[('gift', p)]}'s ability.")

    def gift(self, g, p):
        return g.state.get(("gift", p)) if g.char[p] == self.name and g.works(p, self.name) else None

    def night(self, g, p):
        gift = self.gift(g, p)
        if gift is None:
            return None
        p_demon, p_evil = g.view(p).beliefs()
        others = [x for x in g.alive if x != p]
        if not others:
            return None
        if gift == "Poisoner":
            t = g._argmax(others, lambda x: p_evil[x])
            if g.chosen(p, t):
                g.poison(t, p)
        elif gift == "Assassin" and g.night_no >= 2 and (self.name, p) not in g.used:
            t = g._argmax(others, lambda x: p_demon[x])
            if p_demon[t] >= 0.6:
                g.used.add((self.name, p))
                g.log(f"  The Alchemist-Assassin {g.name(p)} kills {g.name(t)}.")
                if g.chosen(p, t):
                    g.kill(t, "ability", source=p, unstoppable=True)
        elif gift == "Devil's Advocate":
            last = g.state.get(("advocate", p))
            t = g._argmax([x for x in others if x != last] or others, lambda x: -p_evil[x])
            g.state[("advocate", p)], g.state[("advocate_night", p)] = t, g.night_no
        elif gift == "Fearmonger":
            old = g.state.get(("Fearmonger", p))
            if old is None or old not in g.alive:
                g.state[("Fearmonger", p)] = g._argmax(others, lambda x: p_evil[x])
                g.state["fear_new"] = g.night_no  # (everyone learns: the Fearmonger's announcement)
        return g.over()

    def protects(self, g, holder, p, cause):  # (as the Devil's Advocate does)
        return self.gift(g, holder) == "Devil's Advocate" and REGISTRY["Devil's Advocate"].protects(g, holder, p, cause)

    def grim_night_deaths(self, G, k, holder, night, ctx):
        return set(), set(), 1, 0  # (an Assassin's ability: once - kills_once)

    def grim_protects(self, G, x, cause, night=None):
        return G.has(self.name) * 0.05 if cause == "execution" else None

    def insists_on_nominating(self, g, p, cands, block):
        t = g.state.get(("Fearmonger", p))
        if self.gift(g, p) != "Fearmonger" or t not in cands or block is not None:
            return None
        return t if g.pass_chance(t) >= 0.6 else None  # (its nomination and execution: the Fearmonger's own rules)


class Alsaahir(Townsfolk):
    """Each day, if it publicly guesses which players are the Minions and which the Demon, good
    wins. (It guesses every day - its likeliest Demon and Minions; a wrong guess does nothing.)"""
    name = "Alsaahir"

    def day_start(self, g):
        for p in sorted(g.alive):
            if g.char[p] != self.name or g.plays_evil(p):
                continue
            p_demon, p_evil = g.view(p).beliefs()
            others = [x for x in range(g.n) if x != p]
            demon = max(others, key=lambda x: (p_demon[x], -x))
            minions = set(sorted((x for x in others if x != demon), key=lambda x: (-p_evil[x], x))[:g.cfg.minions])
            real_minions = {x for x in range(g.n) if g.kind_of(x) == "M"}
            right = demon in g.demons and minions == real_minions and g.works(p, self.name)
            g.log(f"  The Alsaahir {g.name(p)} guesses: Demon {g.name(demon)}, Minions "
                  f"{', '.join(g.name(x) for x in sorted(minions))} - {'right' if right else 'wrong'}.")
            if right:
                return "good"
        return None


class Banshee(Townsfolk):
    """If the Demon kills it, everyone learns this; from then on it may nominate twice a day and
    vote twice per nomination (voting.py: a dead one too - here once a day it nominates)."""
    name = "Banshee"
    fact = True

    def on_death(self, g, p, cause):
        if cause == "demon" and g.char[p] == self.name and not g.broken(p):
            g.state.setdefault("banshees", set()).add(p)
            g.state["banshee_news"] = (p, g.night_no)

    def day_start(self, g):
        news = g.state.pop("banshee_news", None)
        if news is not None:
            g.announce(g.statement(self.name, None, (news[0],), True))
        return None

    def is_true(self, g, st):
        return True

    def grim_sober(self, G, st, latent=None):
        return G.is_(self.name)[:, st.args[0]].astype(float)

    def sober_vector(self, ws, st, claims, latent=None):
        return (~ws.is_evil[st.args[0]]).astype(float)

    def describe(self, st):
        return f"the Demon killed the Banshee {P(st.args[0])}"


class Lycanthrope(Townsfolk):
    """Each night*, chooses an alive player: if good, they die and the Demon doesn't kill tonight.
    One good player (its "faux paw") registers as evil - here, only to it: it can't kill them. (It
    picks its top evil suspect - or, with nobody suspected much, a good player whose ability is
    spent, taking the night's death.)"""
    name = "Lycanthrope"
    picks_players = True
    timing = "nightly"
    other_nights = 29

    def setup(self, g):
        for p in g.holders(self.name):
            good = [x for x in range(g.n) if x != p and x not in g.evil]
            if good:
                g.state[("faux paw", p)] = g.rng.choice(good)

    def night(self, g, p):
        others = [x for x in g.alive if x != p]
        if not others or g.night_no < 2:
            return None
        p_demon, p_evil = g.view(p).beliefs()
        top = max(others, key=lambda x: (p_evil[x], -x))
        spent = [x for x in others if (c := g.claimed(x)) is not None and (
            c.timing == "first_night" or (c.timing == "once" and (c.name, x) in g.used))]
        t = top if p_evil[top] >= 0.5 or not spent else min(spent, key=lambda x: (p_evil[x], x))
        if g.broken(p) or not g.chosen(p, t) or t in g.evil or t == g.state.get(("faux paw", p)):
            return None
        g.log(f"  The Lycanthrope {g.name(p)} kills {g.name(t)}.")
        if g.kill(t, "ability", source=p):
            g.state.setdefault("no_kill_nights", set()).add(g.night_no)
        return None

    def grim_night_deaths(self, G, k, holder, night, ctx):
        return set(), set(), 1, 0  # (one good player - instead of the Demon's kill)


class CultLeader(Townsfolk):
    """Each night, it becomes the alignment of an alive neighbour (the Storyteller's pick: either);
    it knows which. If all good players choose to join its cult, its team wins (they do only if it's
    confirmed good - the room all but sure)."""
    name = "Cult Leader"
    timing = "nightly"
    first_night, other_nights = 13.5, 13.5

    def night(self, g, p):
        if g.char[p] != self.name or g.broken(p):
            return None
        t = g.rng.choice(g.alive_neighbours(p))
        side = "evil" if t in g.evil else "good"
        if side == "good" and g.state.get(("evil cult leader", p)):
            return None  # (jinx: an evil one a Pit-Hag made can't turn good)
        if (p in g.evil) != (side == "evil"):
            g.realign(p, side)
            g.log(f"  The Cult Leader {g.name(p)} is {side} now.")
        return None

    def day_start(self, g):
        p_evil = g.room.beliefs()[1]
        for p in sorted(g.alive):
            if g.char[p] == self.name and g.works(p, self.name) and p_evil[p] < 0.03:
                g.log(f"  The good players join the Cult Leader {g.name(p)}'s cult.")
                return "evil" if p in g.evil else "good"
        return None

    def grim_night(self, run, holder, night):
        """Each night: a neighbour's alignment - the Storyteller's pick when they differ."""
        alive = run.seen.alive_night(night)
        n = len(run.char)
        nbrs = [y for step in (-1, 1) if (y := nearest(holder, step, n, lambda q: q in alive)) is not None]
        sides = {y in run.evil for y in nbrs if y != holder}
        if len(sides) != 2 and (holder in run.evil) in sides:
            return []

        def to(r, evil):
            r.become(night, holder, r.char[holder], evil=evil)
        if len(sides) == 1:
            evil = sides.pop()
            return [(1.0, lambda r: to(r, evil))]
        return [(0.5, lambda r: to(r, True)), (0.5, lambda r: to(r, False))]


# ================================================================ Fall of Rome
class Centurion(Townsfolk):
    """If they nominate and execute a living player, that player's team loses. Safe from the Demon.
    Drunk until dawn if they publicly claimed to be Spartacus today (so it never does). (It
    nominates its likeliest evil player once that's a better bet than good's chances as they
    stand: executed, an outright win that often - even 60% beats a game good is likelier to lose.)"""
    name = "Centurion"
    execution_decides = True
    kill_factor = 0.0
    demon_kill_chance = 0.0
    def spartacus_odds(self, g, p):
        return 0.0

    def safe_from_demon(self, g, p):
        return not g.broken(p)

    def sober_survives(self, g, p, cause):
        return cause == "demon"

    def insists_on_nominating(self, g, p, cands, block):
        p_evil = (g.know(p) or g.room).beliefs()[1]
        best = max((x for x in cands if x in g.alive), key=lambda x: p_evil[x], default=None)
        return best if best is not None and p_evil[best] > max(self.floor, win_chance(g, p)) else None

    floor = 0.6  # (60% to win outright is very good - but not a gamble below it, whatever the outlook says)

    def after_execution(self, g, holder, p):
        if g.char[holder] != self.name or g.broken(holder) or p in g.alive or g.executed_today != p:
            return
        if any(d == g.day and n == holder and t == p for d, n, t in g.state.get("nomination_log", ())):
            g.stats["win_reason"] = "centurion"
            g.end("good" if p in g.evil else "evil", "centurion")

    def grim_protects(self, G, x, cause, night=None):
        return G.is_(self.name)[:, x] * 1.0 if cause == "demon" else None


class Blacksmith(Townsfolk):
    """The 1st time the Demon kills them, they live and gain a not-in-play Townsfolk's ability
    (they become it, and are shown it)."""
    name = "Blacksmith"
    kill_factor = 0.2
    demon_kill_chance = 0.0  # (the first time)

    def survives(self, g, p, cause):
        if cause != "demon" or (self.name, p) in g.used or g.broken(p):
            return False
        g.used.add((self.name, p))
        unused = [c for c in g.script_chars("T") if c not in g.char and c != self.name]
        if unused:
            g.change(p, g.rng.choice(unused), by=self.name)
        return True

    def sober_survives(self, g, p, cause):
        return cause == "demon" and (self.name, p) not in g.used

    def grim_protects(self, G, x, cause, night=None):
        return G.is_(self.name)[:, x] * 0.9 if cause == "demon" else None


class Gladiator(Townsfolk):
    """Once per game, by day, publicly chooses a living player; that night they duel (rock, paper,
    scissors): whoever loses dies - an even chance between two playing to win. (It picks its top
    Demon suspect once it's fairly sure, or late; with none, a trusted player the town can't execute
    without harm - the Twins - who says what they'll throw and loses: gone without the harm, and
    the duel shows the Gladiator real.)"""
    name = "Gladiator"
    timing = "once"
    other_nights = 29.5
    bluff_appeal = 0.3  # (a bluffed duel kills nobody: the bluff shows)

    def day_start(self, g):
        # yesterday's duel, as everyone saw it: who died of the two, if anyone (a real one's kills one)
        for p in range(g.n):
            duel = g.state.get(("duel", p))
            if duel is not None and duel[0] == g.day - 1:
                died = next((x for x in (p, duel[1]) if x in g.record.night_killed
                             and g.record.death_window[x] == g.day + 0.5), -1)  # (last night: window day + 0.5)
                g.announce(g.statement("Duel", None, (p, duel[1]), died))
        for p in sorted(g.alive):
            if g.acts_as(p).name != self.name or (self.name, p) in g.used or g.day < 2:
                continue
            nb = g.know(p) if not g.plays_evil(p) else g.room
            p_demon, p_evil = (nb or g.room).beliefs()
            cands = [x for x in g.alive if x != p]
            t = max(cands, key=lambda x: p_demon[x], default=None)
            # with no strong suspect: a trusted claimant the town can't execute without harm (the Twins) - a
            # duel kills one of them without it, and shows them both good (a fake's duel kills nobody)
            spare = [x for x in cands if g.claimed(x) is not None and g.claimed(x).execution_harms and p_evil[x] < 0.3]
            agreed = False
            if (t is None or p_demon[t] < 0.35) and spare and len(g.alive) > 5:
                t = min(spare, key=lambda x: p_evil[x])
                agreed = True  # (they say what they'll throw: the Twin loses, as agreed)
            elif t is None or (p_demon[t] < 0.35 and len(g.alive) > 5):
                continue
            if g.plays_evil(p):  # (an evil one bluffing: its "duel" can't happen - it waits)
                continue
            g.used.add((self.name, p))
            g.state[("duel", p)] = (g.day, t, agreed)
            g.record.duels.append((g.day, p, t))  # (public)
            g.log(f"  {g.name(p)} (Gladiator) challenges {g.name(t)}" + (" (agreed: they'll lose)." if agreed else "."))
        return None

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """The night after its public challenge: one of the two."""
        rec = getattr(G, "rec", None)
        duels = getattr(rec, "duels", ()) if rec is not None else ()
        return set(), set(), (1 if any(d == night - 1 and x == holder for d, x, _ in duels) else 0), 0

    def night(self, g, p):
        duel = g.state.get(("duel", p))
        if duel is None or duel[0] != g.day or g.broken(p):
            return None
        t = duel[1]
        if t not in g.alive or p not in g.alive:
            return None
        # an agreed duel: the challenged says their throw and loses (a good one wanting to go - the Twins);
        # else each plays to win: an even chance
        loser = t if duel[2] and t not in g.evil else (p if g.rng.random() < 0.5 else t)
        g.log(f"  The duel: {g.name(loser)} loses.")
        g.kill(loser, "ability", source=p)
        return g.over()


class Scholar(Townsfolk):
    """The 1st time they nominate a living Outsider, that player becomes a not-in-play Townsfolk at
    once (learning it at dusk). [+1 Outsider.] (It nominates its most trusted Outsider claimant.)"""
    name = "Scholar"
    timing = "once"

    def count_options(self, counts, brought=True):
        return [{**counts, "T": counts["T"] - 1, "O": counts["O"] + 1}] if counts["T"] > 0 else [counts]

    def setup(self, g):
        """[+1 Outsider], at the deal: a good Townsfolk's place goes to an Outsider not in play."""
        if self.name not in g.char:
            return
        spots = [x for x in range(g.n) if g.kind_of(x) == "T" and g.char[x] != self.name and x not in g.evil]
        outs = [c for c in g.script_chars("O") if c not in g.char and g.registry[c].seated and not g.registry[c].disguised]
        if spots and outs:
            x = g.rng.choice(spots)
            g.char[x] = g.thinks[x] = g.setup_char[x] = g.rng.choice(outs)

    def insists_on_nominating(self, g, p, cands, block):
        if (self.name, p) in g.used:
            return None
        p_evil = (g.know(p) or g.room).beliefs()[1]
        outs = [x for x in cands if x in g.alive and g.claimed(x) is not None and g.claimed(x).kind == "O"]
        return min(outs, key=lambda x: p_evil[x]) if outs else None

    def on_nominated(self, g, nominator, nominee):
        if g.char[nominator] != self.name or (self.name, nominator) in g.used or nominee not in g.alive:
            return False
        if g.broken(nominator) or not g.registers(nominee, "O", evil_wants=False):
            return False
        g.used.add((self.name, nominator))
        unused = [c for c in g.script_chars("T") if c not in g.char]
        if unused:
            g.change(nominee, g.rng.choice(unused), by=self.name)
            g.log(f"  The Scholar makes {g.name(nominee)} a {g.char[nominee]}.")
        return False
