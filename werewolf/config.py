"""Game setup and player-behaviour parameters."""
from dataclasses import dataclass, field, fields, asdict


def _f(default, help, choices=None, group="other"):
    return field(default=default, metadata={"help": help, "choices": choices, "group": group})


@dataclass
class Config:
    # ---- setup -------------------------------------------------------------
    players: int = _f(10, "total number of players", group="setup")
    wolves: int = _f(3, "number of werewolves", group="setup")
    seer: int = _f(1, "number of seers (0 or 1); checks one player's alignment each night", group="setup")
    doctor: int = _f(1, "number of doctors (0 or 1); protects one player from the night kill", group="setup")
    hunter: int = _f(0, "number of hunters; on death, shoots the player they suspect most", group="setup")

    # ---- rules -------------------------------------------------------------
    reveal_roles: bool = _f(True, "dead players' roles are revealed publicly", group="rules")
    first_night_kill: bool = _f(True, "wolves kill on the first night", group="rules")
    start: str = _f("night", "first phase of the game", ["night", "day"], group="rules")
    tie_rule: str = _f("none", "what happens on a tied vote", ["none", "random"], group="rules")
    majority: bool = _f(False, "lynch needs a strict majority of living players", group="rules")
    doctor_no_repeat: bool = _f(True, "doctor may not protect the same player two nights running",
                                group="rules")

    # ---- social cues ---------------------------------------------------------
    wolf_tell: float = _f(0.0, "how evil experienced wolves look: mean shift of a wolf's demeanor (villagers' "
                               "demeanor has sd = demeanor_noise). Research says people spot lies at "
                               "about chance, so 0", group="cues")
    wolf_tell_spread: float = _f(0.0, "variation between wolves (some are great liars, some terrible)",
                                 group="cues")
    demeanor_noise: float = _f(1.0, "how much innocent players' demeanor varies - some villagers just "
                                    "look shady, to everyone, all game", group="cues")
    new_players: float = _f(0.2, "chance each player is new to the game (and everyone knows it)",
                            group="cues")
    new_tell: float = _f(1.0, "how transparent new players are: a new wolf's demeanor shifts this far toward "
                              "evil, a new villager's this far toward trustworthy", group="cues")
    new_logic: float = _f(0.4, "a new villager's chance of acting on full deduction (replaces logic)",
                          group="cues")
    read_skill: float = _f(0.3, "how clearly players perceive demeanor each day (0 = blind, 1 = perfect); "
                                "daily observation noise sd = (1 - r) / r", group="cues")

    # ---- village reasoning ---------------------------------------------------
    logic: float = _f(0.8, "chance a villager acts on full deduction; otherwise they go on gut "
                           "(cues and hard facts only, ignoring claims and votes)", group="village")
    trust: float = _f(0.7, "believed reliability of the info in claims and shared reads (0 = ignore, 1 = gospel); "
                           "role uniqueness is a rule, not a matter of trust",
                      group="village")
    vote_reading: float = _f(0.2, "how much of the real difference between how wolves and villagers vote the "
                                  "players perceive (0 = votes say nothing, 1 = they read it perfectly)",
                             group="village")
    meta_knowledge: float = _f(1.0, "how well villagers know how each side plays - claim rates, fake-result "
                                    "and voting habits, all measured from sample games (0 = assume nothing)",
                               group="village")
    village_assumes: str = _f("actual", "what play the village's reasoning expects: the actual claim/wolf "
                                       "settings, or the defaults (so a new strategy comes as a surprise)",
                              ["actual", "defaults"], group="village")
    resolution: float = _f(0.05, "smallest difference in suspicion a player notices: suspects closer than "
                                 "this look equally suspicious and ties break at random", group="village")
    herding: float = _f(0.2, "chance a villager just joins the current leading vote", group="village")
    coordination: float = _f(1.0, "chance a voter torn between near-equal suspects (within 5 points) joins "
                                  "whichever already has the most votes, instead of splitting the vote",
                             group="village")
    skill_spread: float = _f(0.0, "per-player random variation (sd) in logic, trust and read_skill",
                             group="village")
    forget: float = _f(0.2, "chance a player doesn't retain each piece of public info (a vote, a claimed "
                            "result, a shared read); deaths, reveals and who claims what are always "
                            "remembered", group="village")
    grudge: float = _f(0.2, "irrational suspicion (log-odds) a player adds against each person who votes "
                            "for them, doubled for whoever started the wagon", group="village")

    # ---- claims & information sharing -----------------------------------------
    seer_strategy: str = _f("on_wolf", "when the seer publicly claims (on_wolf = once ~certain of a wolf, "
                            "or when about to be lynched)", ["never", "day1", "on_wolf", "threatened"],
                            group="claims")
    seer_share_rate: float = _f(1.0, "chance per day a claimed seer publishes their unpublished results",
                                group="claims")
    seer_check: str = _f("suspicious", "who the seer checks each night: their most suspicious player, an "
                                       "unchecked neighbour, or anyone at random",
                         ["suspicious", "neighbour", "random"], group="claims")
    seer_whisper_to: str = _f("cleared", "who an unclaimed seer whispers to: one player they checked good "
                                         "(else a neighbour), or both neighbours. The wolves' fake seer copies "
                                         "this habit, and seer_check's", ["cleared", "neighbours"], group="claims")
    seer_whisper: float = _f(0.0, "chance per day an unclaimed seer privately tells a confidant their "
                                  "results (a cleared player if any, else a neighbour - who may be a wolf)",
                             group="claims")
    villager_fake_seer: float = _f(0.0, "chance per game each good non-seer fake-claims seer on day 1 with "
                                        "made-up results, and keeps it up", group="claims")
    villager_bait_claim: float = _f(0.0, "chance per game a plain villager fake-claims seer on day 1 to "
                                         "bait the night kill (retracts once the real seer claims)",
                                    group="claims")
    threat_claim: float = _f(0.8, "chance a doctor/hunter who is the top lynch suspect reveals their role",
                             group="claims")
    role_counterclaim: float = _f(0.9, "chance the real doctor/hunter outs a wolf claiming their role",
                                  group="claims")
    doctor_strategy: str = _f("smart", "who the doctor protects", ["smart", "random", "self"],
                              group="claims")
    share_reads: float = _f(0.5, "chance per day each player publicly shares their reads "
                                 "(wolves share fake ones)", group="claims")
    share_info: float = _f(0.3, "chance per day a player publicly repeats a claim whispered to them "
                                "(the claimant then confirms or denies it)", group="claims")
    last_words: float = _f(0.5, "chance a dying good player publicly dumps their private info",
                           group="claims")

    # ---- wolf behaviour -----------------------------------------------------
    wolf_logic: float = _f(0.8, "chance wolves pick the strategic kill/vote (else random)", group="wolves")
    wolf_fake_claim: float = _f(0.5, "chance a wolf counter-claims a newly claimed seer", group="wolves")
    wolf_preempt_claim: float = _f(0.0, "chance a wolf fake-claims seer on day 1 before anyone else",
                                   group="wolves")
    wolf_team_claim: str = _f("one", "whether one designated wolf does the seer-claiming (publicly or by "
                                     "whisper), or every wolf does", ["one", "all"], group="wolves")
    wolf_seer_bus: float = _f(0.0, "chance each result a fake-seer wolf reports names a fellow wolf as a WOLF "
                                    "(true info, sacrificing a partner to look credible)", group="wolves")
    wolf_fake_lie: float = _f(0.7, "chance each other fake-seer result is a lie rather than true info "
                                   "(truth = clearing a real villager)", group="wolves")
    wolf_lie_accuse: float = _f(0.6, "when a fake seer lies, chance it accuses a villager rather than "
                                     "clearing a partner", group="wolves")
    wolf_role_claim: float = _f(0.3, "chance a wolf who is the top lynch suspect claims doctor/hunter",
                                group="wolves")
    wolf_role_preempt: float = _f(0.0, "chance a wolf publicly claims doctor/hunter on day 1, unprompted",
                                  group="wolves")
    wolf_private_claim: float = _f(0.0, "chance per day the wolves' designated fake claimer privately "
                                        "claims a role to a good neighbour", group="wolves")
    wolf_whisper_role: str = _f("seer", "which role whispered wolf claims are for (a seer whisper accuses "
                                        "someone)", ["seer", "doctor", "hunter"], group="wolves")
    wolf_fake_relay: float = _f(0.0, "chance per day a wolf publicly says a villager privately claimed seer "
                                     "to them (the villager will deny it)", group="wolves")
    wolf_deny_relay: float = _f(0.7, "chance a wolf whose real whisper gets repeated publicly denies it",
                                group="wolves")
    wolf_spare_seer: float = _f(0.0, "chance per night the wolves protect their fake seer's story: no killing "
                                     "anyone it called a wolf, nor (if roles are revealed) the real seer",
                                group="wolves")
    wolf_kill: str = _f("outed_roles", "night-kill priority: outed seer/doctor first, the players most onto "
                                       "the wolves, the most trusted players, or random",
                        ["outed_roles", "dangerous", "trusted", "random"], group="wolves")
    wolf_vote_style: str = _f("mimic", "how wolves vote: 'mimic' = like a villager reading the room would "
                                       "(even onto a doomed partner), backing their own fake seer; 'pack' = "
                                       "push a villager together (with blend / split / bus below)",
                              ["mimic", "pack"], group="wolves")
    bus_rate: float = _f(0.1, "chance a wolf votes for a fellow wolf who is the town's top suspect",
                         group="wolves")
    wolf_blend: float = _f(0.5, "chance a wolf joins the village's leading wagon (if it's on a good player) "
                                "instead of the pack's target", group="wolves")
    wolf_vote_split: float = _f(0.2, "chance each wolf votes a different target from the pack to avoid "
                                     "looking coordinated", group="wolves")

    def validate(self):
        special = self.wolves + self.seer + self.doctor + self.hunter
        if self.wolves < 1:
            raise ValueError("need at least one wolf")
        if special > self.players:
            raise ValueError(f"{special} special roles but only {self.players} players")
        if self.wolves * 2 >= self.players:
            raise ValueError("wolves would win immediately (wolves >= half the players)")
        if self.seer > 1 or self.doctor > 1:
            raise ValueError("seer and doctor counts must be 0 or 1")
        for f in fields(self):
            choices = f.metadata.get("choices")
            if choices and getattr(self, f.name) not in choices:
                raise ValueError(f"{f.name} must be one of {choices}")
        return self

    def replace(self, **kw):
        d = asdict(self)
        d.update(kw)
        return Config(**d).validate()

    def assumed(self):
        """The config the village reasons with: claim & wolf behaviour taken from the defaults
        when village_assumes == "defaults"."""
        if self.village_assumes == "actual":
            return self
        d = asdict(self)
        for f in fields(self):
            if f.metadata.get("group") in ("claims", "wolves"):
                d[f.name] = f.default
        return Config(**d)

    def setup_str(self):
        parts = [f"{self.wolves} wolves"]
        for role in ("seer", "doctor", "hunter"):
            if getattr(self, role):
                parts.append(f"{getattr(self, role)} {role}")
        villagers = self.players - self.wolves - self.seer - self.doctor - self.hunter
        parts.append(f"{villagers} villagers")
        return f"{self.players} players: " + ", ".join(parts)
