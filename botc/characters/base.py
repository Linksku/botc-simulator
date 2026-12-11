"""The rules interface every character implements.

A character is one class: what its ability does (hooks the engine and the shared mechanics
call at fixed points), how players use it (its choices), and what its information means (how
likely each result is in each world). Every hook defaults to doing nothing, so a character's
class holds only what's special about it - and what other characters' rules share is an
attribute here, not a name checked elsewhere (outsider_shifts, knows_characters, broken_value...).
Anything characters have in common lives in the engine's mixins: drunkenness and poisoning,
"might register as", the Storyteller's discretion (abilities.py); deaths, the Demon's attack,
who inherits the Demon, alignment changes (deaths.py); claims and bluffs (claims.py, setup.py);
nominations and votes (voting.py). How results read in hypothetical Grimoires: grimoire.py,
logic.py, history.py.

Players act as the character they *believe* they are (g.acts_as): the Drunk wakes as their
Townsfolk, but with no working ability (g.broken). Hooks about what a player really is (the
Saint's execution, the Recluse's registration) are called on the true character.

Statements: a character with `info` or `fact` defines `grim_sober` (P(a working ability
reports this result) in a hypothetical Grimoire: who is what) and `describe`; and, if its
results are about alignment alone, `sober` / `sober_vector` (the same per alignment world).
Info results have a speaker who may be lying; facts (`fact`) are public events the engine
announces, e.g. a Slayer's shot.
"""
import math

import numpy as np

REGISTRY = {}  # name -> the one instance of each character
DEMON_SLOT = 30  # where the Demons wake in the night order (demons.py: 30 and a fraction)


class Character:
    name = None
    kind = None                 # "T" Townsfolk, "O" Outsider, "M" Minion, "D" Demon
    first_night = None          # position in the first night's order (None: doesn't wake)
    other_nights = None         # position in every other night's order
    # what the ability is like - both teams' shared judgement (which characters the Demon goes
    # for, the Poisoner poisons, the town executes early, evil bluffs, players hide or bait
    # with) is derived from these, never written per character
    timing = None               # when it acts: "first_night" (once, on night 1), "nightly", "once" (once per
                                # game, any time), "on_death" (when killed at night), None (always on / passive)
    false_info = False          # its holder's information is always false (a Bad Omen) - unless made true (a Physician's)
    also_registers = ""         # other character types it might register as - "TO" (the Spy: good), "MD" (the
                                # Recluse: evil); read by abilities and by the hypothetical Grimoires alike
    harmful = False             # a true one hurts good (the Recluse's registering, the Butler's vote...)
    accuses = False             # its information names evil players - so evil may keep it alive to frame
    confirms_good = False       # its information can clear good players (Washerwoman, Librarian, an Empath's 0)
    confirmable = False         # others can check the claim (testing a Virgin; whoever a Washerwoman saw)
    execution_cost = 0.0        # good loses if a true one is executed (Saint: 1)
    disguised = False           # its holder believes they're a Townsfolk they aren't (the Drunk)
    deluded_as = None           # its holder believes they're this type ("D": the Lunatic) - and plays it
    misclaims = False           # how often a good holder claims a character they aren't (the Lunatic, the Mutant:
                                # always - True; a Damsel: mostly, hiding from the Minions' guesses)
    reveals_late = False        # a good misclaimer that owns up only near the end (5 alive) or once dead (a Goon)
    keeps_cover = False         # a misclaimer that keeps its claim through a nomination - giving it up only
                                # once it's on the block (a Pixie: to stay "mad")
    decoy_claim = 0.0           # how often a good player with little to lose claims it, to waste what hunts it
                                # (a Damsel: a Minion's guess)
    kill_factor = 1.0           # how likely a Demon's attack on a working one kills it
    stops_night_death = False   # can stop a night death (so an even number alive isn't a free day off)
    demon_kill_chance = 1.0     # if a sober one is attacked by the Demon, the chance they die (a Soldier: 0)
    many_demons = False         # a Demon that comes as several (Legion): the Storyteller may make more alive
    wins_without_execution = False  # a day with no execution can win for good (the Mayor)
    falsifies_after_death = False  # its death makes the next night's Townsfolk information false
    kill_bonus = 0.0            # evil gains this much more by its death (a death that cancels the next day's nominations)
    only_execution_kills = False  # nothing but execution kills it
    wins_at_end = False         # its own win at the very end (alone with the Demon, say): evil's target as the end nears
    sees_grimoire = False       # knows every character in play (the Spy)
    knows_characters = False    # in play, evil knows every character (a Spy, a Widow seeing the Grimoire;
                                # a Wraith watching who wakes) - not while a Poppy Grower has its ability
    claimable = True            # players claim it publicly (False for the plain no-ability characters)
    bluffable = True            # evil can bluff it (never the Drunk: nobody claims to be the Drunk)
    info = False                # its ability gives private information the player shares
    binary = False              # its results are yes/no: the one false answer is the other one
    vortox_proof = False        # its results aren't information the Storyteller gives (so a Vortox can't falsify them)
    hidden_choice = False       # its protection follows a secret nightly choice (an Innkeeper's guests): evil
                                # can't plan its kill around it - only around what's said in public
    bluff_appeal = 1.0          # how readily evil bluffs it, a safe bluff: more for a claim that explains
                                # surviving the night or deters execution (a Saint, a Soldier, a Mayor) -
                                # the town's model of evil's claims knows it too (grimoire.Dealer)
    tested_by_execution = False  # a real one survives execution, so a bluff is caught by one (a Fool)
    secret = False              # better kept quiet if a player is made it (a Snake Charmer, a Philosopher)
    keeps_killed_minions = False  # Minions it kills keep their abilities (the Vigormortis)
    gains_abilities = False     # gains another character's ability (the Philosopher)
    takes_demonhood = False     # can take the Demonhood from the Demon (the Snake Charmer)
    outsider_death_kills = False  # an Outsider's death today lets it kill (the Godfather)
    clears = None               # (kind, "nominate"/"vote"): its "no" clears players who did that (a Town Crier)
    malfunctions = 0.0          # how many abilities it typically makes malfunction a day (for a Mathematician)
    fact = False                # its results can be public events (no speaker who could lie): see is_fact
    base = 0.5                  # chance a made-up result happens to match any given world
    fact_q = 0.1                # for facts: how often one misleads anyway

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        if cls.name:
            REGISTRY[cls.name] = cls()

    # ------------------------------------------------------------------ setup
    outsider_shifts = (0,)      # how it can change the setup's Outsider count - the Storyteller picks one
                                # (a Baron: +2; a Godfather: +1 or -1; a Sentinel: 0, +1 or -1)

    def count_options(self, counts, brought=True):
        """Every way this character can change the setup's {"T", "O", "M", "D"} counts (by default its
        outsider_shifts - and a Huntsman's Damsel: dealt anyway, or one more; `brought` off: not that
        one more - the deal brings it in a Townsfolk's place itself). None possible (no Outsider to
        remove): the counts as they are."""
        shifts = set(self.outsider_shifts) | ({1} if brought and self.brings and REGISTRY[self.brings].kind == "O" else set())
        out = [{**counts, "T": counts["T"] - d, "O": counts["O"] + d}
               for d in sorted(shifts) if counts["O"] + d >= 0 and counts["T"] - d >= 0]
        return out or [counts]

    def setup(self, g):
        """Once per game, whether or not in play (check g.char / g.thinks)."""

    def cover_claim(self, g, p):
        """For a misclaimer (misclaims): the character p claims instead - None: a quiet Townsfolk
        nobody's claimed (a Pixie claims the one it was shown)."""
        return None

    def drunk_value(self, g, p):
        """How much evil gains if the player in seat p believes they're this character but is
        the Drunk: the Storyteller picks the Drunk's seat and character by this."""
        return self.poison_value(g)

    # ------------------------------------------- shared judgement, from the attributes
    @property
    def registers_otherwise(self):
        """A good character that might register as something else (the Recluse): results
        involving one are less reliable, and the town knows it from the claim."""
        return self.kind in "TO" and bool(set(self.also_registers) - {self.kind})

    @property
    def quiet_tells(self):
        """Claimed, does a night nobody died say something about who's what (a deal of hypothetical
        Grimoires is drawn afresh then)? A protector's (a Tea Lady, an Innkeeper, a Monk), one the
        Demon can't kill (a Soldier, a Sailor), one that survives execution (a Fool) - and a few
        whose missing death tells (a Gossip's statement, a Gambler's guess)."""
        return self.stops_night_death or self.tested_by_execution or self.kill_factor < 0.5

    @property
    def wants_night_death(self):
        """Gains from the Demon's attack - dies with information (a Ravenkeeper), can't be killed by
        it (a Soldier, a Fool, a Sailor): may as well draw the attack with a valuable claim. (Not a
        passive one: a Tea Lady alive protects, a Pacifist's claim must be believed to matter.)"""
        return self.timing == "on_death" or self.kill_factor < 0.5

    def willing_to_die(self, g):
        """How readily someone playing this character votes for their own execution: as
        little as good loses by it - a harmful one (a Recluse) gladly, a spent or minor one
        fairly readily, a valuable one rarely, a Saint never."""
        if self.execution_cost:
            return 0.0
        if self.harmful:
            return 1.0
        return max(0.0, 1 - max(self.kill_value(g), 0.0) / 2.5)

    def share_need(self):
        """How much a player of this character needs the town to know it: information that
        names or clears players is wasted unsaid; a claim others can confirm wants confirming;
        a once-per-game ability or a win condition needs believing; a Saint must be known not
        to be executed. Nothing for the rest (a Butler, a Chef with nothing to say)."""
        need = 0.0
        if self.accuses or self.confirms_good:
            need = max(need, 0.7)
        if self.confirmable:
            need = max(need, 0.5)
        if self.timing == "once":
            need = max(need, 0.4)
        if self.wins_without_execution:
            need = max(need, 0.3)
        if self.execution_cost:
            need = max(need, 0.5)
        return need

    def kill_value(self, g, p=None):
        """How much evil gains by killing a working one tonight - what both teams expect the
        Demon to go for. A trusted good voice and vote (less for an Outsider, less still for a
        harmful one); much more for an ability that acts every night; more for an unspent
        once-per-game ability or a spent one that left them confirmed good; a win condition,
        more urgent as the final three nears; less for information evil would rather frame;
        negative if the attack gives good something; scaled by how likely the attack is to work.
        Gives roughly Fortune Teller / Monk / Empath / Undertaker > Slayer / Mayor / spent
        Virgin > Chef / Washerwoman / Librarian > Investigator / Outsiders > Soldier > Ravenkeeper."""
        if self.kind in "DM":
            return 0.0
        v = 1.0 if self.kind == "T" else 0.3  # (an Outsider: little to lose by it)
        if self.harmful:  # evil wants it alive: its ability works against good
            return v - 0.5
        if self.timing == "nightly":
            v += 2
        elif self.timing == "first_night" and g.night_no >= 1:
            v -= 0.6  # (its information is given: little left to gain - a Washerwoman, a Chef)
        elif self.timing == "once":
            if p is None or (self.name, p) not in g.used:
                v += 1.5
            elif self.confirmable and g.room.beliefs()[1][p] < 0.1:  # spent, and confirmed good by it (a Virgin)
                v += 1.0
            else:
                v -= 0.6  # (spent: a used Slayer - little left to gain)
        elif self.timing == "on_death":  # (its information on dying - unless its team poisoned it tonight:
            # then that information is false, and killing it pays - a Ravenkeeper poisoned and killed)
            v += 3 if p is not None and g.phase == "night" and g.knows_team and g.poisoned_by(p, g.evil) else -2
        if self.wins_without_execution or self.wins_at_end:
            v += 2 + 2 * (1 - g.time_left())
        if self.accuses and self.timing not in ("nightly", "first_night"):
            v -= 0.5
        v -= self.execution_cost  # a Saint alive might yet be executed: better left alone
        v += self.kill_bonus
        return v * self.kill_factor

    def poison_value(self, g):
        """How much evil gains by poisoning (or making drunk) a true one: what its ability would
        do for good while poisoned - tonight's information, a once-per-game ability, information
        on dying, a win condition about to trigger (a Mayor near the final three: the poison
        lasts into the day). Nothing for a harmful one."""
        if self.kind in "DM" or self.harmful or self.execution_cost:
            return 0.0  # (a Saint poisoned can be executed safely: that helps good)
        v = {"nightly": 3.0, "once": 2.0, "on_death": 3.0,
             "first_night": 3.0 if g.night_no <= 1 else 0.0}.get(self.timing, 0.5)
        if self.timing == "on_death" and g.knows_team:
            v += 1.5  # (poisoned, the Demon kills it tonight: its information on dying is false - a Ravenkeeper)
        if self.wins_without_execution:
            v += 4.0 if len(g.alive) <= 4 else 0.5
        if self.kill_factor < 0.5:
            v += 1.0  # a poisoned Soldier can be killed
        return v

    @staticmethod
    def in_play_share(g, attr):
        """How much of the room's picture has a character with attribute `attr` in play (once a day)
        - before any picture, the chance a random setup does."""
        from ..grimoire import share
        key = ("in play share", attr, g.day)
        if key not in g.state:
            names = [c.name for c in g.script if getattr(c, attr)]
            s = share(g.room, lambda G: np.any([G.has(c) for c in names], axis=0)) if names else 0.0
            g.state[key] = s if s is not None else min(len(names) / max(len(g.script_chars("M")), 1), 1.0)
        return g.state[key]

    def spartacus_odds(self, g, p):
        """(With "I Am Spartacus!" on the script) the chance p, acting as this character, publicly
        claims Spartacus today. It matters against a character that learns characters and so could
        find the real Spartacus for evil to guess (a Haruspex): good players claim to hide it among
        many, as likely as one's in play; evil, as often, to blend in - less as likely as something
        counts evil claimants (a Trumpeter)."""
        hunt = self.in_play_share(g, "hunts_spartacus")
        if g.plays_evil(p):
            counter = [x for x, c in g.record.claims.items() if x in g.alive and REGISTRY[c].counts_spartacus]
            if counter:  # (a Trumpeter claimed: one of the team joins in, so its count isn't a clean 0)
                return 0.5
            return 0.6 * hunt * (1 - self.in_play_share(g, "counts_spartacus"))
        return 0.6 * hunt

    hunts_spartacus = False     # it learns characters, so it can find Spartacus for evil to guess (a Haruspex)

    counts_spartacus = False    # its ability counts evil players claiming Spartacus (a Trumpeter)
    execution_decides = False   # its holder's nomination, executed, ends the game for the executee's team (a Centurion)
    execution_harms = False     # executing a true one hurts good, short of losing (the Twins: every Townsfolk drunk)
    flips_nominees = False      # its nominees register as the opposing alignment until dawn (a Glykon)
    accusers_register = ""      # types a good player who nominated it might register as, until the dawn after ("MD": a Minion or the Demon)
    kills_nominators = False    # its kills fall on the day's nominators (Cleopatra): nominating is a risk while it may be in play
    mimics_nominator_kills = False  # the Storyteller's kills for it copy a nominator-killer's on its script (a Hannibal)
    floor = 0.6                 # (for such a nomination) the least chance of an outright win worth taking

    def drunk_cost(self, g):
        """What good loses if a true one is made drunk tonight: its ability's worth (poison_value) -
        twice that for an information character, told false things (worse than nothing: they
        mislead). Whoever's choice makes someone drunk weighs this (an Innkeeper's guests; the
        Storyteller picking which guest is the drunk one)."""
        return self.poison_value(g) * (2 if self.info else 1)

    def execution_priority(self, g):
        """How keen the town is to execute a believed one early (both teams judge it alike):
        more if a true one hurts good, less the more it's worth alive - and less for an Outsider
        when its execution would give a Minion a kill (a Godfather on the script)."""
        v = (1.0 if self.harmful else 0.0) - 0.3 * max(self.kill_value(g), 0.0) - (1.5 if self.execution_harms else 0.0)
        if self.kind == "O" and any(c.outsider_death_kills for c in g.script):
            v -= 1.0
        return v

    def bluff_risk(self, g):
        """How risky a bluff this is for the Demon: how keen the town is to execute one early,
        minus the protection of an execution cost (nobody executes a believed Saint early),
        plus the danger of a claim others can check, plus - for an Outsider - how badly one
        more Outsider claim fits the count the town expects."""
        risk = self.execution_priority(g) - 2.0 * self.execution_cost + (0.5 if self.confirmable else 0.0)
        if self.kind == "O":
            risk -= math.log(g.outsider_bluff_odds())
        if self.kind in {c.preys_on for c in g.script if c.kind == "D"}:
            risk += 3.0  # a Demon on the script hunts this type: the town executes its claimants
        if self.untestable_bluff(g) is False:
            risk += 1.5
        return risk

    def untestable_bluff(self, g):
        """For a claim an execution tests (a Fool, a Sailor: a real one survives it): can evil's
        bluff pass that test - a Devil's Advocate on the team? None for any other claim."""
        if not self.tested_by_execution:
            return None
        return any(g.character(x).saves_executed for x in g.evil)

    def bluff_weight(self, g):
        """How readily an evil player picks this bluff among its safe ones: its appeal - and, for
        one an execution tests, hardly ever unless the team can make the test pass."""
        return self.bluff_appeal * (0.15 if self.untestable_bluff(g) is False else 1.0)

    # ------------------------------------------------------------------ night
    def wakes(self, g, p):
        """Whether p, acting as this character, wakes tonight (at its place in the night order)."""
        return g.active(p)

    def night(self, g, p):
        """p's night ability. May return a winner ("good" / "evil")."""

    def fake(self, g, e):
        """Evil player e bluffs this character: invent tonight's result (into g.pending[e]). A
        good fake can't be disproved: where a result names a character, one nobody ever claims
        (unclaimable: the Drunk, an evil character, a Goon); where it's a count or a yes, about
        as often what real ones get - not a run of noes."""

    @staticmethod
    def fake_value(g, story, true, plausible, weights=None):
        """A made-up count or answer: the story's - unless it's the true one evil knows (that would
        tell good something true), then another of the plausible ones, the commoner the likelier
        (`weights`: by default, the first most common)."""
        if true is None or story != true:
            return story
        others = [v for v in plausible if v != true]
        if not others:
            return story
        w = weights or [1 / (i + 1) for i in range(len(plausible))]
        return g.rng.choices(others, weights=[w[plausible.index(v)] for v in others])[0]

    @staticmethod
    def unclaimable(g, kind=None):
        """The script's characters (of `kind`) no claim can rule out - nobody says they're one:
        the Drunk (believes it's a Townsfolk), evil characters, good ones that misclaim (a Goon)."""
        return [c.name for c in g.script if (kind is None or c.kind == kind) and c.seated
                and (c.disguised or c.kind in "MD" or c.misclaims)]

    # ------------------------------------------------------- shared mechanics
    def registers_as(self, g, p):
        """The character types p might register as (the Spy and Recluse: more than their own -
        also_registers)."""
        return {self.kind} | set(self.also_registers)

    def shown_as(self, g, p):
        """(character, evil?) p could be shown as when an ability learns their character; the
        first is the truth."""
        return [(self.name, self.kind in "DM")]

    def safe_from_demon(self, g, p):
        """p can't die to the Demon tonight (the Soldier)."""
        return False

    def redirect(self, g, p):
        """The Demon attacks p: who actually dies (the Mayor: someone else - None, nobody)."""
        return p

    def would_catch_demon(self, g, p, n_before):
        """If the Demon died now (n_before alive), would p (a living Minion) become it?"""
        return False

    def catches_demon(self, g, p, n_before):
        """The Demon just died: does p (a living Minion) become it (the Scarlet Woman)?"""
        return self.would_catch_demon(g, p, n_before)

    def heir_on_death(self, g, p, n_before):
        """(A Demon:) whoever its own rule makes the Demon when it dies (None: nobody) - a Crassus
        that claimed Spartacus today, with 5 or more alive: an evil player."""
        return None

    def prevents_death(self, g, p, cause):
        """(For any character on the script, in play or not) Does a lasting effect of it stop p's death
        now - a dead one's (the next evil executee lives)? (Consumed when it does.)"""
        return False

    nominations = 1             # how many nominations a day it may make
    renominates = False         # it may nominate a player already nominated today

    def obliges_nomination(self, g, p):
        """(For any character on the script, in play or not) Must p nominate today, whatever else -
        a script where a good player not nominating may lose it (Cleopatra)?"""
        return False

    def starpass_heir(self, g, minions):
        """This Demon killed itself: which of the living minions takes over (None: nobody)."""
        return None

    # ----------------------------------------------------------------- deaths (deaths.py)
    seems_to_die = False        # a Demon that can seem to die and live on (the Zombuul)
    delayed_kill = False        # a Demon whose victim dies a night later (the Pukka)
    poisons_nightly = False     # picks a player to poison each night (a Poisoner, a Pukka)
    picks_players = False       # its night ability chooses players - so a Goon chosen first takes its alignment
                                # and leaves it drunk (the Goon reacts only to these: Character.on_chosen)
    drunks_demon_unseen = 0.0   # an unannounced choice of it leaves the Demon drunk this often, a given night (a Courtier)
    wakes_on_night_death = False  # its result comes only from being killed that night (a Ravenkeeper)
    setup_only = False          # its ability is all in the setup - nothing left to use in play (a Baron)
    eats_executees = False      # has the ability of the latest executee - poisoned if they were evil (the Cannibal)
    pings = False               # its one poisoning comes with a ping a good player says (the Widow)
    may_turn_evil = False       # its holder can turn evil mid-game - then lie about what it was (a Goon)
    heir_first = False          # a dying Demon's role goes to it first, by its own rule (a Scarlet Woman)
    new_pick_nightly = False    # can't choose the same player two nights running (a Devil's Advocate)
    changes_characters = False  # chooses a player's new character at night (a Pit-Hag, an Engineer)
    kills_once = False          # its night kill (grim_night_deaths) is once a game (an Assassin)
    drunk_self = 0.0            # how often its own nightly choice leaves itself drunk (a Sailor), unannounced
    drunks_nightly = False      # picks a player to make drunk each night - said only if it's claimed (a Sailor)
    kills_through = 0.0         # the chance, any given night, it's killed someone nothing could save (an Assassin)
    poisons_once = False        # poisons one player on the first night, for as long as it lives (the Widow)
    acts_dead = False           # its ability can still kill the night after it dies (the Moonchild's pick)
    drunks_all_on_minion_execution = False  # a Minion executed: everyone else drunk until dusk tomorrow (the Minstrel)
    revives = False             # it can bring the dead back: one seen dead and back needs it (a Professor, a Shabaloth)
    by_day = False              # its results are learned by day (an Artist's, a Savant's, a Slayer's)
    believes_good = False       # an evil player who believes they're a good character, and plays it (the Marionette)
    drunk_on_death = False      # its death leaves some player drunk for good (the Sweetheart)
    drunks_one = False          # one player (the Storyteller's pick, almost always a Townsfolk) is drunk all
                                # game from the start, even after it dies (the Puzzlemaster's)
    wants_execution = False     # its team gains if it's executed - its teammates vote it through (a Boomdandy)
    extra_day = False           # the game can go on a day after the Demon's execution (the Mastermind)
    falsifies_info = False      # while it's alive, Townsfolk information is false (the Vortox)
    loses_without_execution = False  # in play, a day with no execution loses for good (the Vortox)
    preys_on = None             # a Demon that gains from killing this type (the Fang Gu: "O") - they hide
    lives_through_execution = False  # a true one survives every execution while something holds (a Lleech's host)
    saves_executed = False      # can keep an executed player alive (a Devil's Advocate, a Tea Lady, a Fool...)
    acts_from_grave = False     # its ability works only once it's dead (a Plague Doctor's: the Storyteller's)
    chooses_minions = False     # a Demon that makes the Minions itself - none are dealt (a Kazali)
    poison_plausible = 0.0      # how often its poisoned victim's information is true anyway (a Lleech's host:
                                # the Storyteller keeps it believable)
    exclusive_with = ()         # characters that can't be in play with it - another of its kind dealt instead
                                # (jinxes: "only 1 jinxed character can be in play" - a Heretic's)
    brings = None               # a character it puts in play, for a good Townsfolk, if the deal hasn't
                                # ([+the Damsel]: the Huntsman; [+the King]: the Choirboy) - setup.deal
    world_shape = None          # its evil team isn't the usual Demon and Minions (worlds.py): a line around
                                # it, one Minion more ("line": a Lord of Typhon); no Demon ("no demon": a Summoner)
    copies = (0,)               # how many extra copies of it the setup may hold (a Legionary: 0 to 2) - so claims
                                # of it repeated, up to that, can all be true
    extra_copies = 0            # (a Demon:) of its extra evil seats (extra_minions), how many hold another of
                                # itself instead of a Minion [+1 Hannibal]
    extra_minions = 0           # Minions dealt besides the setup's ([+1 Minion]: a Lord of Typhon, Lil' Monsta)
    seated = True               # a player holds it (not Lil' Monsta: its babysitter "is the Demon")

    def seat_team(self, g, chars, holder, rng):
        """(Setup.deal) The dealt characters (seated; `holder`: this Demon's seat), its team moved
        where it must sit (a Lord of Typhon's line)."""
        return chars

    def preferred_bluff(self, g, p, pool, taken=()):
        """(Held by an evil player p:) a bluff from `pool` (safe ones) its character favours now -
        None: as usual (a Scarlet Woman's Saint)."""
        return None

    def free_bluffs(self, g):
        """Good characters evil learn aren't in play, besides the Demon's three (a Storm Catcher's
        favoured one, if not in play)."""
        return []

    def grim_deaths_ok(self, G, ctx):
        """K: can the deaths seen (logic.DeathContext) happen in each Grimoire by this character's
        rules - None: it says nothing (a Storm Catcher's favoured character never dies at night)."""
        return None

    def held_by(self, g, p):
        """(A Demon no player holds - Lil' Monsta:) is p holding it now?"""
        return False

    def night_actors(self, g):
        """Who wakes as this character tonight: whoever believes they're it - not a Lunatic, who
        wakes as the Demon it believes it is (deluded_as)."""
        if self.deluded_as:
            return [p for p in range(g.n) if p in g.deluded and g.char[p] == self.name]
        return [p for p in range(g.n) if g.thinks[p] == self.name and p not in g.deluded]

    def grim_kill_bonus(self, G, executed):
        """K: kills this character adds tonight if `executed` (a seat) is executed today, in each
        Grimoire (a Godfather, for an Outsider) - None: none."""
        return None

    def grim_wake_chance(self, G, x, night):
        """K: how likely seat x, acting as this character, woke on `night` in each Grimoire - by
        default wake_chance; exact where what woke it is public (a Zombuul: nobody died that day)."""
        return np.full(G.K, self.wake_chance(night))

    @staticmethod
    def day_deaths(G, day):
        """The seats seen to die by day on `day` (public)."""
        rec = getattr(G, "rec", None)
        if rec is None or G.death_window is None:
            return []
        return [x for x in range(G.n) if G.death_window[x] == day + 0.5 and x not in rec.night_killed]

    def slot(self, night):
        """Its place in that night's order (None: it doesn't wake then)."""
        return self.first_night if night <= 1 else self.other_nights

    def wake_chance(self, night):
        """How likely someone acting as this character wakes on `night` for their ability (what a
        Chambermaid counts): it has a place in that night's order, and acts every such night - or
        only sometimes (once a game; when something happened that day)."""
        slot = self.slot(night)
        if slot is None:
            return 0.0
        if self.timing == "once":
            return 0.5
        if self.timing == "on_death":
            return 0.0
        return 1.0

    def grim_night_deaths(self, G, k, holder, night, ctx):
        """Night `night`'s deaths in Grimoire row k, as this character (held by `holder`, alive and
        sober then) accounts for them: (seats that must die by its rules; seats that may have died
        by it - a Gambler that says it guessed wrong, or whose guess nobody heard; how many others
        it may kill; how many it must - a true Gossip statement's one). `ctx` (logic.DeathContext):
        what was said (public results, a Gossip's statements), who died each night and day,
        whether everything was reported (a puzzle). Default: nothing."""
        return set(), set(), 0, 0

    def own_report(self, ctx, holder, night=None):
        """The result `holder` said this character's ability gave them (that night), if any."""
        return next((st for st in ctx.said if st.kind == self.name and st.speaker == holder
                     and (night is None or st.window == night)), None)

    def self_kill(self, ctx, holder, st, dies):
        """grim_night_deaths for an ability that can kill its own holder (a Gambler's wrong
        guess): from its report `st`, whether it `dies` by it - then it may have died of it (if it
        lived, its result says why: protected, or drunk or poisoned); a choice nobody heard may
        have killed it, unless everything was reported (a puzzle)."""
        if st is None:
            return set(), (set() if ctx.complete else {holder}), 0, 0
        return set(), ({holder} if dies else set()), 0, 0

    def grim_setup_ok(self, seats, holder, demon):
        """Can this character sit in seat `holder` with the Demon in seat `demon` (of `seats`)?
        (The Marionette: only next to the Demon.)"""
        return True

    def storyteller_night(self, g, holder):
        """End of each night, for every character in play (holder: who is it): the Storyteller's
        own moves - a Tinker dying, a Gossip's or a Moonchild's death, a Barber's swap."""

    def own_vote(self, g, v, nominee, beliefs):
        """A good player's vote their character decides, whatever their read says (sparing the Demon while
        most good players live) - True / False, or None to vote as usual."""
        return None

    def on_chosen(self, g, holder, chooser):
        """`chooser`'s ability just picked holder (this character, the Goon). True if the
        chooser's ability still works."""
        return True

    # ------------------------------------------- hidden changes (history.py)
    def grim_night(self, run, holder, night):
        """Changes nobody announces that this character (held by `holder`) may make on `night`,
        in a hypothetical Grimoire being run forward (history.Run; what the table saw that night
        is run.seen): [(chance, apply)] - at most one happens (a Pit-Hag making the Demon a
        Vortox; a Barber's swap)."""
        return []

    def grim_successors(self, run, holder, demon, night, by_night):
        """The Demon (`demon`) died - at night or not (`by_night`) - and the game went on: how this
        character (held by `holder`) may have carried it on, [(weight, apply)]; one of every
        character's happens, by weight (a Scarlet Woman's is the rule; a starpass, a Fang Gu's jump,
        a Pit-Hag's new Demon)."""
        return []

    def grim_extra_deaths(self, G, night, pairs):
        """K: the chance this character's ability adds a death to night `night`'s count beyond the
        Demon's, in each hypothetical Grimoire (the Gossip's true statement) - `pairs`, what was
        said the day before that could cause one ((speaker, about)). None: it never does."""
        return None

    def extra_deaths(self, g, holder):
        """Deaths this character's ability (held by `holder`) will add tonight beyond the Demon's,
        as the evil team expects (the Gossip named the Demon; the Godfather's kill)."""
        return 0

    broken_value = None         # the result a drunk or poisoned one always gives - its own doing, not the
                                # Storyteller's choice (a poisoned Slayer's shot: False, nobody dies)

    def broken_odds(self, st):
        """P(this result | the ability didn't work), if that's the ability's own doing rather than
        the Storyteller's choice (broken_value) - None: whatever the Storyteller gives."""
        if self.broken_value is not None:
            return 1.0 if st.value == self.broken_value else 0.0
        return None

    def grim_lie(self, G, st):
        """K: P(this result) in each Grimoire when it must be false (a Vortox) - if the character
        knows better than "any false result, as often as by chance" (a Savant: both false)."""
        return None

    def is_binary(self, st):
        """Is this result a yes/no (its only lie the other answer)?"""
        return self.binary

    def grim_poisons(self, G, window):
        """K x n: players this character's passive ability keeps poisoned that night, in each
        hypothetical Grimoire (a No Dashii's neighbours) - None if it has none."""
        return None

    def death_odds(self, k, day_death, quiet_before=False):
        """(A Demon:) P(k players dead in the morning | it's this Demon) - for reading the Demon's
        type from the deaths. `day_death`: somebody died the day before; `quiet_before`: nobody
        died the night before (a Po's charge)."""
        return {0: 0.12, 1: 0.73, 2: 0.11}.get(k, 0.04)

    def poisons(self, g, holder):
        """Players holder's passive ability keeps poisoned right now (the No Dashii's neighbours)."""
        return ()

    def protects(self, g, holder, p, cause):
        """Does `holder` (alive, ability working, really this character) stop p's death now?
        `cause`: "execution", "demon" or "ability" (a Tea Lady, an Innkeeper, a Devil's Advocate)."""
        return False

    def survives(self, g, p, cause):
        """Does p (really this character) survive this death themselves? By default only a
        Demon's attack they're safe from (the Soldier); a Fool, a Sailor..."""
        return cause == "demon" and self.safe_from_demon(g, p)

    def sober_survives(self, g, p, cause):
        """Would p (this character) survive this death if their ability worked - without using it
        up (a drunk Soldier dying to the Demon is abnormal: the Mathematician counts it)?"""
        return cause == "demon" and self.demon_kill_chance == 0.0

    def fakes_death(self, g, p):
        """p (this character) is dying: do they only register as dead, living on (a Zombuul's
        first death)?"""
        return False

    def on_death(self, g, p, cause):
        """p (really this character) just died (a Saint executed; a Klutz; a Sweetheart)."""

    def after_death(self, g, holder, p, cause):
        """Someone else, p, just died; `holder` is this character (a Grandmother's grandchild;
        a Minstrel's executed Minion)."""

    def after_change(self, g, holder, p):
        """Someone, p, just changed character or alignment; `holder` is this character (an Evil
        Twin whose good twin turned evil)."""

    def after_execution(self, g, holder, p):
        """p was executed today (even if they survived); `holder` is this character."""

    def grim_protects(self, G, x, cause, night=None):
        """K: in each hypothetical Grimoire, the chance this character (whoever holds it, x
        included) stops x's death from `cause` - for reading a death that didn't happen (an
        executed player who survived) - as of `night` (who was alive then: a Tea Lady's living
        neighbours). None: it never does."""
        return None

    def flips_result(self, g, holder):
        """Does `holder` (this character) make whoever wins lose, and the losers win (a Heretic)?"""
        return False

    def blocks_good_win(self, g, holder):
        """Does `holder` (this character) keep good from winning yet (an Evil Twin pair alive)?"""
        return False

    def type_hints(self, st):
        """{seat: character} this character's public statement `st` points at, for drawing
        hypothetical Grimoires (grimoire.Dealer): the twins claim's pair, the Evil Twin."""
        return {}

    def goes_on_chance(self, g, p, in_play):
        """Public: p just died and the game went on - had p been the Demon, the chance this
        character kept it going (it blocks good's win): that it's in play (`in_play`, by the
        setup alone), unless what's been said tells more."""
        return in_play

    def decides(self, g, holder):
        """A winner this character's rules declare in the game's current state (the twins as the
        final two: evil), or None."""
        return None

    # -------------------------------------------------------------------- day
    def day_start(self, g):
        """Start of each day, after results are shared (the Slayer). May return a winner."""

    def puppet_pick(self, g, holder, p, t):
        """If holder (this character) controls whom p's ability chooses tonight, the player
        it chooses instead of t; None otherwise."""
        return None

    def registers_good(self, g, holder, x):
        """Does holder's ability make evil player x register as good to alignment readings (itself,
        say)? (grim_registers_good: the same in the Grimoires.)"""
        return False

    def grim_registers_good(self, G):
        """K x n: evil players this character (if in play) makes register as good to alignment readings."""
        return None

    def intercepts(self, g, holder, target, demon):
        """The Demon attacks target tonight: does holder (this character) take the attack instead? The
        player attacked instead, or None (a guard taking a ward's attack)."""
        return None

    def frame_kill(self, g, demon):
        """A player the Demon could kill tonight to make the town misread the death by this
        character's rules (a suspect nominated today and spared, dead that night: a Demon
        passing itself to whoever nominated it). None by default."""
        return None

    toll_good_only = False      # (execution_toll's players die only if good: they cost the town, never evil)
    toll_one = False            # (...and only one of them dies: the Storyteller's pick)
    false_odd_nights = False    # (false_info only on odd nights; true on even ones )

    def execution_toll(self, g, x):
        """Players who'd die too if x were executed today, as the town knows it (an ability aimed at x:
        x's neighbours). By default nobody."""
        return []

    def may_nominate(self, g, p):
        """May p, acting as this character, nominate now? (A Golem: once a game.)"""
        return True

    def execution_caution(self, g):
        """(A Demon everyone knows is in play:) how sure good must be that a nominee is evil to vote
        for them - a Leviathan, where a second good execution loses. None: as usual."""
        return None

    def executes_now(self, g, nominee, cast):
        """A vote just ended (`cast`: [(voter, nominee, yes)]): does this character's holder execute the
        nominee at once (a Vizier, if a good player voted)? The day's nominations then end."""
        return False

    def wields(self, g, p):
        """Does p have this character's ability - its own (or gained: a Philosopher's), or a good
        player's gift of it (an Alchemist's: g.state[("gift", p)])?"""
        return g.ability(p).name == self.name or g.state.get(("gift", p)) == self.name

    def forces_nomination(self, g, p, cands):
        """(For any character on the script, in play or not) Whom p must nominate now - None: as they
        like (a Harpy's mad player; a good player who knows a Heretic's in play)."""
        return None

    def insists_on_nominating(self, g, p, cands, block):
        """Whom p, acting as this character, nominates now whatever else they'd do (a Princess on
        day 1; a Fearmonger once its pick would be executed) - None: as usual."""
        return None

    def on_nominated(self, g, nominator, nominee):
        """A nomination was just made. True if the nominator was executed on the spot (the Virgin)."""
        return False

    def filter_votes(self, g, cast):
        """Votes that don't count are turned to no (the Butler). `cast` is [(voter, nominee, yes)]."""
        return cast

    def dusk(self, g, executed):
        """End of the day; `executed` is who died, or None. May return a winner (the Mayor)."""

    # ---------------------------------------- how players treat someone claiming it
    def blocks_execution(self, g, x, p_evil):
        """At the final three: does x's claim mean good should not execute anyone?"""
        return False

    def invites_test(self, g, x):
        """Would the town test x's claim of this by nominating them (an unspent Virgin)?"""
        return False

    def swap_partner(self, g, p):
        """(Held by good player p:) a good player p knows the character of, who can know p's - to swap
        claims with on day 1, each claiming the other's, so the Demon goes for the wrong one (a
        Grandmother and her grandchild). None: no one."""
        return None

    def test_volunteers(self, g, x):
        """Who would volunteer to be executed to test x's claim of this (Claims.execution_test): x
        itself, if a true one survives it (a Fool, a Sailor) and x believes it is one, playing good - a
        bluffer won't (evil, or good hiding behind the claim)."""
        return [x] if self.tested_by_execution and not g.plays_evil(x) and g.thinks[x] == self.name else []

    def avoid_nominating(self, g, p, x, p_evil):
        """Should p avoid nominating x, who claims this character (the Virgin)?"""
        return False

    # --------------------------------------------------------------- statements
    def true_latent(self, g):
        """The true value of this character's hidden fact (the red herring), for judging results."""
        return None

    def is_true(self, g, st):
        """Is this result true, judged from the full truth (for calibration and the log)? By
        default: a working ability would say it in the true world (registration counts as
        untrue: that's what calibration measures)."""
        return self.sober(st, g.demon, g.evil, g.n, g.cfg.minions, g.record.claims, self.true_latent(g)) > 0.5

    def is_fact(self, st):
        """Is this result something everyone saw happen (so nobody could have made it up)? By
        default all of a `fact` character's results are; override when only some are (a Slayer's
        target dying is seen by all; "nothing happened" is only as good as the shooter)."""
        return self.fact

    def sober(self, st, demon, evil, n, m, claims, latent=None):
        """For a result about alignment alone: P(a working ability reports st.value) in the
        world with this demon and evil team (given the character's hidden fact `latent`, if it
        has one; None: averaged over it). Results about characters don't define it: their
        alignment-level reading comes from the hypothetical Grimoires (statements.sober_vector)."""
        return None

    def sober_vector(self, ws, st, claims, latent=None):
        """`sober` for every world at once (override with a fast version); None if `sober` isn't defined."""
        if type(self).sober is Character.sober:
            return None
        return np.array([self.sober(st, d, e, ws.n, m, claims, latent) for d, e, m in zip(ws.demon, ws.evil_sets, ws.mcount)])

    # ------------------------------------------- on hypothetical Grimoires (grimoire.py)
    def grim_sober(self, G, st, latent=None):
        """K: P(a working ability reports st) in each hypothetical Grimoire G - checked against
        who is what there, Spy and Recluse registration included. By default, from the
        alignment-only semantics (sober_vector)."""
        S = self.sober_vector(G.ws, st, G.claims, latent)
        if S is None:
            raise NotImplementedError(f"{self.name}: a result about characters needs grim_sober")
        out = S[G.w]
        for k in np.flatnonzero(G.moved()):  # who's evil changed since the deal (a Fang Gu's jump): one by one
            out[k] = self.sober(st, int(G.demon[k]), set(np.flatnonzero(G.evil[k]).tolist()), G.n, int(G.ws.mcount[G.w[k]]),
                                G.claims, latent)
        return out

    def grim_latents(self, G, speaker):
        """A hidden fact this character's results share: (K x L log priors, its L values), or None."""
        return None

    def judged_at(self, st):
        """Which night's Grimoire a result is judged against: its own - or, for something that
        happened the day before (a Flowergirl's vote, a Juggler's guesses), that day's."""
        return st.window

    def grim_sober_matrix(self, G, st, values):
        """K x L: grim_sober for each value of the hidden fact (by default, one at a time)."""
        # (a Leviathan's, a Riot's pick wakes one alive - jinxes)
        if not self.could_wake(getattr(G, "rec", None), st) and "Riot" not in G.names and "Leviathan" not in G.names:
            return np.zeros((G.K, len(values)))
        return np.stack([self.grim_sober(G, st, v) for v in values], axis=1)

    def could_wake(self, rec, st):
        """Public: could a working ability have given st at all? One that fires on a night death
        (a Ravenkeeper) only if its speaker was killed that night."""
        if not self.wakes_on_night_death or rec is None or st.speaker is None:
            return True
        if any(f.kind == "Leviathan" for f in getattr(rec, "_facts", {}).values()):
            return True  # (jinx: a Leviathan's pick uses it, alive)
        x = st.speaker
        return x in rec.night_killed and int(rec.death_window[x]) == st.window

    def latents(self, ws, speaker):
        """A hidden fact this character's results all share (the Fortune Teller's red herring):
        [(per-world log prior, value)], or None. The evidence model sums it out per world."""
        return None

    liar_says = None            # (a result about its speaker's own fate - lived or died:) the outcome a liar
                                # always reports - the safe one; a real one runs the risk (a Gambler lives)

    def base_of(self, st):
        """Chance a made-up result happens to match any given world - for a result about its
        speaker's own fate, a liar reports the safe outcome all but always (liar_says): a real one
        that keeps surviving its risk grows suspicious (a Gambler alive all game)."""
        if self.liar_says is not None:
            return 0.95 if st.value == self.liar_says else 0.05
        return self.base

    def describe(self, st):
        return f"{self.name}: {st.args} -> {st.value}"


def P(x):
    return f"P{x + 1}"


def knows_heretic(g, p):
    """Does p know a Heretic's in play (whoever wins, loses)? The Heretic itself; anyone shown it (an
    Undertaker's result); evil seeing every character (a Spy); everyone, once it's outed itself."""
    if "Heretic" not in g.char:
        return False
    return (g.char[p] == "Heretic" or p in g.state.get("heretic_knowers", ()) or g.state.get("heretic_public")
            or (g.plays_evil(p) and g.evil_knows_roles))


class _Unknown(Character):
    """Someone who hasn't said what they are: judged as a plain Townsfolk."""
    kind = "T"


UNKNOWN = _Unknown()
