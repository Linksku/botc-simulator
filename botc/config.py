"""Game setup and player-behaviour parameters for the Blood on the Clocktower simulator."""
from dataclasses import dataclass, field, fields, asdict

# Trouble Brewing character-type counts: players -> (townsfolk, outsiders, minions, demons)
SETUPS = {
    5: (3, 0, 1, 1), 6: (3, 1, 1, 1), 7: (5, 0, 1, 1), 8: (5, 1, 1, 1), 9: (5, 2, 1, 1),
    10: (7, 0, 2, 1), 11: (7, 1, 2, 1), 12: (7, 2, 2, 1), 13: (9, 0, 3, 1), 14: (9, 1, 3, 1),
    15: (9, 2, 3, 1),
}


def _f(default, help, choices=None, group="other"):
    return field(default=default, metadata={"help": help, "choices": choices, "group": group})


@dataclass
class Config:
    # ---- setup -------------------------------------------------------------
    players: int = _f(11, "total number of players (5-15); character types follow the standard table",
                      group="setup")
    script: str = _f("trouble_brewing", "which characters are in play: a script in characters.SCRIPTS (Trouble "
                                         "Brewing, Bad Moon Rising, Sects & Violets, the custom ones...), or none "
                                         "(game structure only: a Demon that kills each night, everyone else plain)",
                     group="setup")

    # ---- storyteller ---------------------------------------------------------
    st_evil_lean: float = _f(0.9, "how often the Storyteller uses a discretionary call (drunk/poisoned info, "
                                  "Spy/Recluse registration, decoys...) for evil when the game is even",
                             group="storyteller")
    st_balance: float = _f(2.0, "how much the Storyteller adjusts for the state of the game: leans evil more "
                                "when good is ahead, less when good is behind, and helps good once they're "
                                "far enough behind (0 = never adjusts)",
                           group="storyteller")

    # ---- social cues ---------------------------------------------------------
    evil_tell: float = _f(0.0, "how evil experienced evil players look: mean demeanor shift (villagers' demeanor "
                               "has sd = demeanor_noise). People spot lies at about chance, so 0", group="cues")
    demeanor_noise: float = _f(1.0, "how much innocent players' demeanor varies - some just look shady",
                               group="cues")
    new_players: float = _f(0.2, "chance each player is new to the game (and everyone knows it)", group="cues")
    new_tell: float = _f(1.0, "how transparent new players are: a new evil player's demeanor shifts this far "
                              "toward evil, a new good player's this far toward trustworthy", group="cues")
    new_logic: float = _f(0.4, "a new good player's chance of acting on full deduction (replaces logic)",
                          group="cues")
    read_skill: float = _f(0.3, "how clearly players perceive demeanor each day (0 = blind, 1 = perfect)",
                           group="cues")

    # ---- good players ----------------------------------------------------------
    logic: float = _f(0.8, "chance a good player acts on full deduction; otherwise they go on gut (demeanor "
                           "and hard facts only)", group="good")
    trust: float = _f(0.7, "believed reliability of other players' stated reads", group="good")
    share_reads: float = _f(0.5, "chance per day each player (alive or dead) states their reads; evil players "
                                 "make theirs up", group="good")
    vote_reading: float = _f(0.2, "how much of the real difference between how evil and good players nominate "
                                  "and vote the players perceive (0 = nothing, 1 = all of it)", group="good")
    vote_weight: float = _f(0.2, "how much the remembered nominations and votes count as evidence, over reading "
                                 "each hand as an independent sign: a day's hands follow the shared mood, so "
                                 "they're far fewer signs (measured: 0.1-0.25 reads the Demon best, 40 games each "
                                 "of Trouble Brewing and Bad Moon Rising; 1 overconfident)", group="good")
    meta_knowledge: float = _f(1.0, "how well good players know how each side plays (rates measured from "
                                    "sample games; 0 = assume both sides behave alike)", group="good")
    forget: float = _f(0.2, "chance a player doesn't retain each nomination, vote and stated read; deaths "
                            "and executions are always remembered", group="good")
    attention: int = _f(0, "how many of other players' claimed results a player can keep track of; past "
                            "that, a random one they hold is forgotten (their own results and public "
                            "facts are always kept; 0 = all)", group="good")
    resolution: float = _f(0.05, "smallest difference in suspicion a player notices; closer suspects look "
                                 "equally suspicious and ties break at random", group="good")
    herding: float = _f(0.2, "chance a good player votes with the current majority on a nomination instead "
                             "of their own judgement", group="good")
    vote_patience: float = _f(1.0, "how long good players hold their votes: early in the day a nominee must look "
                                   "this much more suspicious than average (1 = twice as suspicious) to get a "
                                   "vote; the bar falls to 'above average' as the day's nominations run out",
                              group="good")
    desperation: float = _f(0.5, "on a day good needs an execution, how far below average suspicion the bar "
                                 "drops by the end of the day (0.5 = half as suspicious as average)",
                            group="good")
    parity_play: bool = _f(False, "good knows that with an even number alive (one kill a night, nothing that "
                                 "stops or adds deaths) a day off costs nothing, so they only execute then when "
                                 "fairly sure; with an odd number they must execute or lose a shot",
                           group="good")
    early_nominations: float = _f(1.0, "how many players a day nominate their top suspect first thing, though "
                                       "it won't get votes yet (to hear reactions) - why obvious suspects get "
                                       "nominated early and survive, and what gives a minion's shield cover",
                                  group="good")
    vote_noise: float = _f(0.5, "randomness in votes: how convincing each nomination sounds varies (shared by "
                                "everyone, in units of 'times average suspicion'), plus half that per voter - "
                                "so even with no information some nominations go through", group="good")
    bandwagon: float = _f(0.5, "how much good voters follow the hands already up: a wagon that's building "
                               "pulls votes, one that isn't loses them (in units of 'times average "
                               "suspicion')", group="good")
    vote_hesitancy: float = _f(0.5, "chance a voter holds back once the nominee already has enough votes",
                               group="good")
    tie_break: float = _f(0.5, "chance each remaining voter votes to break a tie with the block (which would "
                               "otherwise mean no execution) on a day good wants one", group="good")
    explain_nomination: float = _f(0.5, "chance a nominator says why (states their reads); otherwise voters judge "
                                        "the nominee on their own beliefs alone", group="good")
    minion_value: float = _f(0.8, "how much good players value executing a minion, relative to the demon, at "
                                  "the start - falling to nothing by the final three, as the shots run out",
                             group="good")
    execution_caution: float = _f(5.0, "how much the town fears executing a claimant whose execution loses the "
                                       "game (a Saint): their execution wish shrinks by caution x P(they're "
                                       "good), so with caution 5 only a claimant over 80% likely evil is "
                                       "executed (until the final 3/4)", group="good")
    self_vote: float = _f(0.6, "how readily a nominee votes for their own execution, scaled by how little "
                               "their character is worth alive (a Recluse gladly, a Saint never); evil "
                               "claiming such a character pretends to, when it's safe", group="good")
    grim_particles: int = _f(300, "how many hypothetical Grimoires players reason over (0: alignments only)",
                             group="good")
    grim_build: bool = _f(True, "players list every Grimoire the claims allow when there are few enough "
                                "(grim_build_cap), instead of drawing some at random (grimoire.build)", group="good")
    grim_build_cap: int = _f(1500, "the most Grimoires players will list in full (more: they draw grim_particles)",
                             group="good")
    grim_histories: int = _f(4, "how many histories of hidden changes (a starpass, a Pit-Hag's change...) "
                             "players weigh for each hypothetical Grimoire, keeping the one that best fits "
                             "what's been said", group="good")
    grim_temper: float = _f(0.5, "how hard the evidence weighs on the hypothetical Grimoires (1: fully; less keeps "
                                 "more of them in play - a picture that bets on one story is confidently wrong)",
                            group="good")
    grim_min_support: float = _f(5.0, "how many hypothetical Grimoires must carry a player's picture for them to "
                                      "lean on it half-way (more: more; the rest comes from alignments only)",
                                 group="good")
    partial_claim: float = _f(0.5, "chance a player keeping their character quiet on day 1 still says its type "
                                   "('I'm a Townsfolk' / 'I'm an Outsider'); evil says its bluff's",
                              group="good")
    fake_plausible: float = _f(0.5, "how much of an evil player's made-up result players expect to be built to "
                                    "fit what's public (the rest is arbitrary: true only as often as evil's "
                                    "inventions measurably are)", group="good")
    trust_threshold: float = _f(0.95, "how sure a player must be that everyone they take as certain (blind trust) "
                                      "is good and sober - all of them together - until nothing fits", group="good")
    trust_doubt: float = _f(0.0, "how much of their weight the hypothetical Grimoires keep in which a trusted "
                                 "player is evil or drunk after all (0: ruled out; 1: trust changes nothing - measured, 40 games "
                                 "each of Trouble Brewing and Bad Moon Rising: 1 reads the Demon best, 0.1 worst; "
                                 "trust is how people play, not a gain)", group="good")
    trust_keep: float = _f(0.7, "how sure, without the trust, the evidence must still leave a player that "
                                "someone is good and sober to keep trusting them (less: the trust is dropped)",
                           group="good")
    claim_weight: float = _f(0.5, "how much what someone claims sways early executions: characters worth "
                                  "little alive (or that corrupt information, like a Recluse) go before "
                                  "valuable ones", group="good")
    good_hide: float = _f(1.0, "chance a good player keeps their character to themselves at first, when it has "
                               "no reason to be shared (no information that found evil, nothing others "
                               "need to know); they still tell people privately, and claim if nominated",
                          group="good")
    whisper_partners: int = _f(2, "how many players each player talks to privately each day", group="good")
    role_swap: float = _f(0.3, "chance two good players who know each other's characters (a Grandmother and "
                                "her grandchild) swap claims on day 1, each claiming the other's, to send the "
                                "Demon after the wrong one - and own up later", group="good")
    good_bait: float = _f(0.25, "chance a good player who gains from being attacked (Ravenkeeper, Soldier) "
                               "claims a valuable character instead, to draw the Demon", group="good")
    good_shield_bluff: float = _f(0.5, "chance a valuable good player opens by claiming an unclaimed protective "
                                       "character (a Fool, a Sailor, a Tea Lady, an Innkeeper) to steer the Demon's "
                                       "kills elsewhere (rough: common in BMR)", group="good")
    reveal_rate: float = _f(0.25, "chance per day a hidden player comes out (everyone has by 4 alive, or "
                                  "once there's a confirmed-good player to tell)", group="good")
    hub_trust: float = _f(0.03, "how sure the room must be someone's good (e.g. a Virgin who executed their "
                                "nominator) for everyone to tell them everything", group="good")
    execution_test: float = _f(0.6, "chance per early day (1-2), with no strong suspect, the town tests a claim "
                                    "by executing a willing player: a Fool or Sailor claimant, or a Tea Lady "
                                    "claimant's neighbour (surviving, they're all trusted)", group="good")
    virgin_test: float = _f(0.75, "chance per day a low-value Townsfolk tests an unspent Virgin claim by "
                                 "nominating them (dying, if it's real, to confirm both)", group="good")
    slayer_confidence: float = _f(0.4, "how sure a Slayer must be someone's the Demon before shooting "
                                       "(they shoot anyway once 5 or fewer are alive)", group="good")
    ghost_confidence: float = _f(0.9, "P(nominee is the demon) a dead player needs to spend their one ghost "
                                      "vote before the final three (or when the living good can't carry an "
                                      "execution without the dead)", group="good")

    # ---- evil players -----------------------------------------------------------
    evil_logic: float = _f(0.8, "chance each evil decision is the strategic one rather than the obvious read "
                                "(Game.rough_pick: someone the room trusts, to kill; one it suspects, to push)",
                           group="evil")
    demon_kill: str = _f("dangerous", "who the demon kills: the good player most onto the demon, the most "
                                      "trusted, or random", ["dangerous", "trusted", "random"], group="evil")
    minion_shield: float = _f(0.25, "chance per day a minion nominates the demon first thing, while nobody's "
                                   "voting yet, so the demon can't be nominated again that day (only at the final "
                                   "three, or by a minion the town would execute anyway)", group="evil")
    evil_info_bluff: float = _f(0.6, "chance an evil player bluffs an information character (and invents "
                                     "results) rather than a quiet one", group="evil")
    evil_defend: float = _f(0.5, "chance a minion's fake result defends the Demon (a Fortune Teller 'no' on it, "
                                 "a Washerwoman confirming its claim) rather than framing a scapegoat, when "
                                 "it can", group="evil")
    starpass_threat: float = _f(0.4, "how sure the town (its top suspect) must seem that the Demon is it before "
                                     "the Demon considers passing the Demonhood on (an Imp's starpass): passing "
                                     "costs evil a living player", group="evil")
    minion_random_claim: float = _f(0.15, "chance a Minion counter-claims, on purpose, a valuable character someone "
                                         "outside its team has claimed before it (to get them executed), rather than "
                                         "play one of the Demon's bluffs - and how often players expect an evil claim "
                                         "to be any Townsfolk, not a safe bluff", group="evil")
    st_recluse_starpass: float = _f(0.2, "with no Minion alive, chance a Storyteller helping evil passes a "
                                         "starpass to a Recluse (who stays good: a good Imp)", group="evil")
    follow_lunatic: float = _f(0.5, "chance the Demon kills the Lunatic's pick (so the Lunatic keeps believing)",
                               group="evil")
    fake_twins: float = _f(0.15, "chance (no Evil Twin in play) two evil players claim to be twins on day 1",
                           group="evil")
    pithag_good_demon: float = _f(0.0, "chance a Pit-Hag, on a night it isn't hiding the Demon, makes a good player a "
                                       "Demon (usually they just die: a worse Demon kill)", group="evil")
    fake_charm: float = _f(0.08, "chance a day a Minion pretends to have been the Demon, charmed away by the Snake "
                                 "Charmer claimant (once a game)", group="evil")
    widow_hides: float = _f(0.25, "chance a Widow poisons itself (no good player is told it's in play) - a guess",
                            group="evil")
    poison_own_demon: float = _f(0.05, "chance, each night, players reckon a Poisoner poisoned its own Demon (to make "
                                       "a Vortox's night of information true) - a guess", group="good")
    charmed_reveal: float = _f(0.75, "chance a Demon charmed into the Snake Charmer publicly explains it and outs "
                                     "its old Minions (else it quietly steers them against the new Demon)",
                               group="good")
    po_charge: float = _f(0.85, "chance a Po chooses nobody on a night it could (to kill 3 the next)", group="evil")
    tinker_death: float = _f(0.05, "chance a night the Storyteller (helping evil) kills the Tinker with nothing to "
                                   "cover", group="storyteller")
    lunatic_insight: float = _f(0.5, "chance a Lunatic whose 'kill' failed works out what they are, each morning",
                                group="good")
    vortox_insurance: float = _f(0.85, "chance a good player votes to execute a dead player at the end of a day "
                                       "with no execution, when a Vortox could be in play", group="good")
    imp_frame: float = _f(0.2, "chance the Imp spares its top target to frame them (surviving looks evil)",
                          group="evil")
    evil_fake_slay: float = _f(0.5, "chance an evil player bluffing Slayer 'shoots' their own Demon to clear it",
                               group="evil")
    evil_vote_style: str = _f("mimic", "how evil votes: 'mimic' = like a good player reading the room; on a "
                                       "teammate (even the demon) only where the town's mood says it'll fail "
                                       "anyway, or on a minion once doomed; 'pack' = yes on every good "
                                       "nominee, no on every evil one", ["mimic", "pack"], group="evil")

    def validate(self):
        if self.players not in SETUPS:
            raise ValueError(f"players must be between {min(SETUPS)} and {max(SETUPS)}")
        from .characters import SCRIPTS  # (here: characters import the config)
        if self.script not in SCRIPTS:
            raise ValueError(f"script must be one of {sorted(SCRIPTS)}")
        for f in fields(self):
            choices = f.metadata.get("choices")
            if choices and getattr(self, f.name) not in choices:
                raise ValueError(f"{f.name} must be one of {choices}")
        return self

    @property
    def minions(self):
        return SETUPS[self.players][2]

    def replace(self, **kw):
        d = asdict(self)
        d.update(kw)
        return Config(**d).validate()

    def setup_str(self):
        t, o, m, d = SETUPS[self.players]
        return f"{self.players} players: {t} townsfolk, {o} outsiders, {m} minion{'s' * (m > 1)}, {d} demon"
