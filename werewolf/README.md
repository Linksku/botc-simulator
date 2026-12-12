# The Werewolf simulator

`werewolf/` is the simpler simulator the BotC one grew from: hidden roles, night kills, day votes, claims, whispers
and counter-claims, with only a seer, a doctor and a hunter. It has no dependencies.

```bash
python -m werewolf                                  # 2000 games at default settings
python -m werewolf --players 12 --wolves 3 --hunter 1 --logic 0.6
python -m werewolf --sweep forget=0,0.5 --sweep read_skill=0.2,0.6   # grid sweep
python -m werewolf --verbose --seed 7               # play-by-play of one game
python -m werewolf --json --sweep trust=0,1 > out.json
python -m werewolf --help                           # every parameter, grouped
python experiments.py                               # experiment battery (~4.5 min) -> results/RESULTS.md
python -m tests.test_sanity                         # leak and sanity checks (~15 s)
```

## Information flow

The engine (`game.py`) is the only code that sees the truth. Everything a player says goes
through it, and it delivers:

- **Public events** go to every listener's notebook: claims, claimed results, repeated
  whispers and the answers to them, votes, shared reads.
  - Each listener independently **forgets** each vote, result and shared read with chance
    `forget`.
  - Deaths, revealed roles, and *who* claimed *what* are always remembered.
- **Private events** go to one notebook only:
  - the seer's results;
  - the doctor's "I saved X, so X is good";
  - a whisper;
  - your own demeanor reads of others;
  - grudges against whoever voted for you.

Each good player's beliefs are computed **only from their own notebook**
(`knowledge.py`). For every possible wolf team (a "world"), they add up the log-likelihood
of everything they hold, then marginalise to get P(each player is a wolf). Decisions
(`village.py`, `wolves.py`) read only the deciding player's notebook, their own role's
private state, and what's happening in public right now. Wolves also know their partners,
and read the room through the **public observer**: a notebook holding only public talk.

**Nobody is believed outright.** The only certainties are the rules: revealed roles, your
own role, and a revealed seer's results. Everything else is weighed by how reliable that
kind of statement turns out to be:
- **Seer claims** are scored by averaging over *who the real seer is*. Each claimant is a
  wolf, a lying villager, or the real seer, each with its own claim rates and result habits.
  Not having claimed is evidence too.
- **A repeated whisper** ("P4 privately claimed seer to me") is the repeater's statement.
  The named player confirms or denies it. A denial means either the repeater invented it,
  or the named player whispered and is now lying: one of them is a wolf.
- **Votes** are scored *in context*. Voting for your accuser, or for the room's top suspect,
  is what anyone would do. A vote only counts as evidence as far as wolves and villagers vote
  differently in that context.
  - `vote_reading` is how much of that difference players perceive.
  - Smart wolves (`wolf_vote_style=mimic`) vote like a villager reading the room. They only
    join a wagon on a partner once the partner is doomed, so the main thing left to read is
    that partner protection.
- **Shared reads** are weighted by how likely the sharer is good, times `trust`.
- **Night kills of whisperers.** Someone who privately told you they're the seer also tells you
  who else they told. If they're killed at night, the wolves may have learned it from one of
  those others, so the others become suspects. How strongly is measured, like every rate.

**The village's model of the meta is measured, not guessed** (`calibrate.py`). Before
running a config, the simulator plays 120 sample games of it, counts what each type of
player actually did, and builds the village's rate table from those counts. It runs two passes:
a quick one with guessed beliefs, then a full one with the first pass's beliefs, since
behavior that depends on beliefs shifts once beliefs change. Examples:
- how often a wolf counter-claims seer;
- how often a fake seer's result calls a villager a wolf;
- how often two wolves vote together;
- how often a repeated whisper gets denied.

The table is cached in `.calibration_cache.json`. `meta_knowledge` blends it toward
"type-blind" rates (no idea how the sides differ). `village_assumes=defaults` makes the
village use the rate table from *default* play, so a strategy can be tested as a surprise.

**Social cues.** Every player has a persistent *demeanor*. For villagers it is
N(0, `demeanor_noise`), so some people just look shady, to everyone, all game.
- **Experienced players' lies are undetectable** by default (`wolf_tell=0`). Research puts human
  lie detection at about chance.
- **New players** (`new_players`, default 20%, and everyone knows who they are) are transparent.
  A new wolf's demeanor shifts toward evil by `new_tell`, and a new villager's toward trustworthy.
  They also reason less (`new_logic`).

Each day a player sees demeanor + noise (`read_skill`). Observations of one target are pooled,
and the shared demeanor is integrated out.

**Acting.** With probability `logic` a villager uses full deduction. Otherwise they go on
gut: cues, hard facts and grudges, ignoring claims and votes.
- `herding`: chance they just join the leading wagon.
- `coordination`: when torn between near-equal suspects, they join the biggest wagon
  rather than split the vote.
- `resolution` (default 0.05): the smallest difference in suspicion a person notices. Closer
  suspects look equally suspicious, and ties break at random. Without this, imperceptibly weak
  evidence, acted on identically by every villager, decided votes.
- `grudge`: adds suspicion against each player who votes for them, doubled for whoever
  starts the wagon.

## Parameters

`python -m werewolf --help` lists them all with defaults:

- **Setup:** `players`, `wolves`, `seer`, `doctor`, `hunter`
- **Rules:** `reveal_roles`, `first_night_kill`, `start`, `tie_rule`, `majority`, `doctor_no_repeat`
- **Social cues:** `wolf_tell`, `wolf_tell_spread`, `demeanor_noise`, `read_skill`,
  `new_players`, `new_tell`, `new_logic`
- **Village reasoning:**
  - `logic`, `trust`, `vote_reading`, `meta_knowledge`, `village_assumes`
  - `herding`, `coordination`, `resolution`, `skill_spread`, `forget`, `grudge`
- **Claims & sharing:**
  - `seer_strategy`, `seer_share_rate`, `seer_whisper`, `villager_bait_claim`, `villager_fake_seer`
  - `seer_check` (most suspicious / a neighbor / anyone) and `seer_whisper_to` (one cleared
    player / both neighbors): the table's seer habits, which a wolf fake seer copies
  - `threat_claim`, `role_counterclaim`, `doctor_strategy`
  - `share_reads`, `share_info`, `last_words`
- **Wolves.** The whole evil strategy space is covered by variables:
  - **what to claim:** villager (do nothing), seer, doctor/hunter
  - **when:** day 1 (`wolf_preempt_claim`, `wolf_role_preempt`), as a counter-claim
    (`wolf_fake_claim`), or when about to be lynched (`wolf_role_claim`)
  - **how:** publicly or privately (`wolf_private_claim`, `wolf_whisper_role`); one wolf
    or all of them (`wolf_team_claim`)
  - **true vs false info:**
    - name a partner as a wolf (`wolf_seer_bus`);
    - lie (`wolf_fake_lie`), by accusing a villager or clearing a partner (`wolf_lie_accuse`);
    - otherwise clear a real villager.
  - **invented whispers** (`wolf_fake_relay`); denying their own repeated whispers
    (`wolf_deny_relay`)
  - **kills:** `wolf_kill` (outed roles / dangerous / trusted / random); `wolf_spare_seer`
    protects the fake seer's story (never kill anyone it called a wolf, nor a real seer whose
    reveal would expose it)
  - **votes:** `wolf_vote_style` (mimic a villager / vote as a pack); for packs: `bus_rate`,
    `wolf_blend`, `wolf_vote_split`. An accused wolf always votes for their accuser, as anyone would.
  - `wolf_logic`: execution noise; the chance each kill/vote decision is strategic rather
    than random

## Layout

```
werewolf/config.py     every parameter, its default and help text
werewolf/roles.py      role names
werewolf/worlds.py     the hypothesis space: every possible wolf set
werewolf/meta.py       the village's rate table (and a first guess at it)
werewolf/calibrate.py  measures the rate table from sample games; disk cache
werewolf/claims.py     records of what was said: claims and repeated whispers
werewolf/knowledge.py  public record, each player's notebook, the likelihood math
werewolf/game.py       engine: truth, night/day loop, who hears what, behavior counts
werewolf/village.py    good players' decisions
werewolf/wolves.py     wolves' decisions
werewolf/sim.py        parallel runner + stats aggregation
werewolf/__main__.py   CLI (flags generated from Config)
experiments.py         experiment battery -> results/RESULTS.md, results/results.json
tests/test_sanity.py   leak and sanity checks
```

## Highlights (defaults, 500 games per cell, ±4%)

Full tables are in [results/RESULTS.md](../results/RESULTS.md). Read the caveats below first.

- **Default game** (10p: 3 wolves, seer, doctor, 5 villagers): village wins **~50%**.
- **Seer > doctor.**
  - No seer: 28%.
  - No doctor: 41%.
  - A hunter adds a little (55%).
- **Lie detection.** Experienced liars are undetectable, so reading people only pays off
  through new players.
  - With no new players, read skill does nothing (43/44/44%).
  - With half the table new, good readers win 62%.
- **Votes carry little information against smart wolves.**
  - Against wolves voting like villagers, reading votes is worth +8–12 points, almost all of
    it from wolves protecting partners until they're doomed.
  - Against pack-voting wolves (push a villager together, almost never vote a partner), the
    same skill is worth +17–21.
- **Memory matters.** Village wins fall from 53% (perfect recall) to 43% at `forget=0.5`
  and 30% at 0.8.
- **Herding hurts** (56% -> 33%).
- **The seer should claim on day 1** (60%), not wait for a wolf (49%), wait until threatened
  (42%), or never claim (34%).
- **A fake seer works only if it claims first, and only as a surprise.**
  - **Counter-claiming** never shakes the real seer: the room's doubt stays ~0%.
  - **Claiming first on day 1** splits the room (~45–55% doubt).
    - Against a village that expects it, the village wins 59%.
    - As a surprise, 34%.
    - Naming a partner as a wolf makes the surprise version 24%.
- **The "two whispering seers" story** (both whisper to neighbors, listeners sometimes
  repeat them, the fake copies the seer's habits and stands by its story; normal table: role
  reveals and vote reading on). It's close to a coin flip which "seer" dies first:
  - **Default (20% new players):** the real seer dies first 52% of the time (38% lynched,
    14% night-killed).
  - **No new players:** the real seer dies first 56% of the time.
  - The wolf bloc backing the fake pushes toward the real seer dying. Reveals proving the
    real seer's results right push the other way.
- **Mass claims are suicide against a village that expects them:**
  - all wolves claiming seer: 84%;
  - wolves inventing whispers: 83%.

  As a surprise, all wolves claiming seer is roughly even (47%).

## Known issues & caveats

Read the results as **relative comparisons inside this model**, not predictions about real
tables.

- **No adaptation.** Each side plays fixed strategies (variables); nobody best-responds.
  "Known" (the village's meta is measured from the same strategy) and "surprise" are the two
  extremes, not an equilibrium.
- **Calibration is one pass.**
  - Behavior is measured with guessed beliefs, then used as beliefs. Behavior that depends
    on beliefs (who villagers vote for) shifts a little once beliefs change.
  - `tests/test_sanity.py` checks the drift stays small.
  - Each config gets 120 sample games, smoothed toward the guess (`PRIOR` in calibrate.py).
- **Evidence treated as independent when it isn't.** Claims, votes and cues are multiplied
  as if independent, but votes are *caused* by beliefs built from the same claims and cues.
- **The likelihood models are deliberately simple.**
  - A fake result's chance of saying "wolf" depends on whether its target is a wolf, but not
    on *who* fake seers pick.
  - Votes are scored per vote plus wolf pairs.
- **Some decision thresholds are hand-set:** `KNOWS_WOLF`, `COORDINATION_WINDOW`,
  `TIE_DECIMALS`. They only shape how players *act* on beliefs, not the beliefs themselves.
- **Defaults are tuned only to land near 50/50**, not calibrated to real games, and effects
  interact with them.
- **Statistics.**
  - 500 games per cell gives ±4%. With ~150 cells, a few "findings" will be noise.
  - Every cell uses the same seed, so cells aren't independent samples.
- **Scaling.** Enumerating every wolf team grows combinatorially (20 players with 5 wolves is
  15,504 teams). BotC's (demon, minions, drunk/poisoned) assignments would explode further,
  so the BotC simulator uses numpy and samples Grimoires instead of listing them.

## Not modeled yet

Roughly in order of how much they'd matter:

- **Discussion dynamics:**
  - nominations and defense speeches;
  - persuasion, where some players are more influential (herding follows the wagon, not
    specific people);
  - wolves pushing a case over several days.
- **Demeanor reacting to pressure**: accused villagers getting defensive and looking guilty.
- **Personal trust graphs**: trusting a seer-cleared player more beyond "how likely are they good".
- **Tunnelling**: players locking onto one suspect.
- **Endgame awareness** (LYLO/MYLO): when one mislynch loses, real players get more careful.
- **More roles**: witch, bodyguard, little girl, cupid/lovers, alpha wolf, minion.
