# Blood on the Clocktower simulator

[Blood on the Clocktower](https://bloodontheclocktower.com/) (BotC) is a social deduction game, like Werewolf or
Mafia: a hidden evil team (a Demon and its Minions) kills at night, and the good town executes a suspect each day.
Unlike Werewolf, every player has a character with an ability (most of them give the town information), the dead
keep talking and get one last vote, and a Storyteller runs the game, deciding, for example, what false information a
poisoned or drunk player sees.

This repository simulates it. It plays thousands of games of any script (set of characters) and reports who wins and
why. Every official character is implemented with its rules and jinxes. Each simulated player keeps its own notebook of
what it saw and heard, and reasons over every possible evil team and over hypothetical Grimoires (the Storyteller's
record of who is what) consistent with it; players claim, bluff, whisper and vote. The Storyteller makes its
judgment calls to keep the game close. An exact solver handles BotC logic puzzles.

The code was written almost entirely by an LLM (Claude, in Claude Code). [FINDINGS.md](FINDINGS.md) reports how the
simulated games compare with real tables, and what the LLM got right and wrong about the game while building it.
[llm_games/](llm_games/) has twelve Sects & Violets games played by LLM agents with no simulator.

## Quick start

Python 3.10+ and numpy (`pip install numpy`).

```bash
python -m botc                                       # 2000 games of Trouble Brewing, 11 players
python -m botc --script sects_and_violets --runs 400 # another script, fewer games
python -m botc --players 7 --verbose --seed 3        # play-by-play of one game
python -m botc --sweep players=5,7,9,11,13,15        # good's win rate by player count
python -m botc --help                                # every setting, grouped
python -m tests.test_botc                            # rules, reasoning and leak checks (slow: well over 25 min)
```

Before a run, the simulator plays sample games of the same setup to measure how each kind of player behaves, and
caches the result (`.botc_calibration_cache.json`); `--uncalibrated` skips that.

## What's here

| path | what it is |
|---|---|
| `botc/` | the BotC simulator: engine, characters, players' reasoning, Storyteller, exact solver ([how it works](#how-the-simulator-works)) |
| `botc/data/` | official character data, jinxes, and design notes (`notes/principles.md`: how official characters are balanced; one note per character, summarizing its wiki strategy page) |
| `tests/` | rules, reasoning, leak and regression tests; `tests/puzzles/`: ten logic puzzles with their published answers |
| `equilibrium.py` | which evil strategy settings the town can detect, and which pay off |
| `llm_games/` | LLM agents playing Sects & Violets as players, with the Storyteller run by an LLM: rules sheets, harness, logs |
| `werewolf/`, `experiments.py`, `results/` | the simpler Werewolf simulator this grew from, its experiments and results ([below](#the-werewolf-simulator)) |
| `FINDINGS.md` | results, and what the LLM that wrote this did well and badly |

## How the simulator works

The design in brief:
- **One engine sees the truth.** Everything a player says goes through it, and it delivers each thing only to the
  players who would hear it at a real table.
- **Each player keeps a notebook** of what it saw and heard, and its beliefs come only from that notebook.
- **Beliefs cover every possible evil team** (at 10 players, 360 "worlds": a Demon and its Minions) and a sample of
  whole hypothetical Grimoires, checked against each character's rules.
- **Nobody's word is taken as true.** How much a claim, a result or a vote counts is measured: the simulator plays
  sample games of the same setup, counts how often each kind of player does each thing, and uses those rates.

**Scripts.** `--script` picks the characters in play (`SCRIPTS` in `botc/characters/__init__.py`):

`--script trouble_brewing` (the default) plays with Trouble Brewing's characters,
`--script bad_moon_rising` and `--script sects_and_violets` with those scripts' (madness simplified:
a Mutant keeps up a quiet Townsfolk's claim, never "Outsider", so it looks like a Minion's double
claim; a Cerenovus's mad player claims the character it gave them - unnoticed if they hadn't
claimed, read as madness if they had); `--script none` plays
the bare structure (a Demon that kills each night, nobody else has an ability).

`--script midnight_oasis` plays the experimental-character script, with its Fabled (Sentinel,
Spirit of Ivory, Djinn) and its jinx (`data/jinxes.json`: a Pit-Hag-made Damsel - the Storyteller
picks who). Simplified:
- the Atheist is left out (never in play);
- the Mezepheles's word is said by a random good player on day 1 or 2 (they turn evil that night);
- an Amnesiac guesses its ability with a 10% chance each day it's alive, then learns one Minion
  and one good player;
- the Al-Hadikhia's three each decide alone, with no discussion: one that thinks the Demon is among
  them lives (if all do, all die); else a dead one mostly comes back, and a living one dies the
  readier the less useful it believes it is. Evil plays on it: the Demon names
  itself and a Minion (the Minion dies), or a dead Minion chooses to live;
- the Damsel hides 90% of the time; good players with little to lose often claim Damsel to waste a
  Minion's guess.

Top-favorited custom scripts from botcscripts.com (Travellers left off; The Minotaur's Labyrinth
skipped - it uses the Knaves): `catfishing`, `pies_baking`, `everyone_can_play`, `uncertain_death`,
`hide_and_seek`, `trust`, `boozling`, `extension_cord`, `harold_holts_revenge`; and the most-favorited
full ones with a Summoner, a Lord of Typhon, Lil' Monsta: `a_grimm_chorus`, `china_shop`,
`whose_cult_is_it_anyway` (the Storm Catcher names a random Townsfolk on the script).
Their newer characters, played as:
- the Pixie is shown a valuable in-play Townsfolk and mostly claims it ("mad"); it gains the
  ability when that player dies if it's still claiming it - it drops the act only once it's on
  the block, or to save that Townsfolk when it's nominated with 5 or fewer alive;
- the Magician: the Demon counts it as a Minion; each Minion guesses which of two is its Demon,
  and the team corrects itself from the votes (a real Demon doesn't vote on its Minions);
- the Politician plays as any good Outsider (its own win changes no team's result);
- the General learns whether good wins from here over 60% of the time (good), under 40% (evil);
  the High Priestess is pointed at an evil player now and then while good is behind, else at a
  good player with unheard information - and talks with them the next day. Neither result says
  anything about who's who;
- the Boomdandy's team votes it through; exploding, it leaves the three the town thinks likeliest
  the Demon (the real one among them);
  the good point at whom they think the Demon, evil all at one good player;
- the Puzzlemaster's drunk is a good player whose ability could show it (information, or
  something everyone sees fail: a Golem, a Virgin); it guesses on day 2 or 3, among the
  information claims;
- the Goblin claims when the town looks set to execute it, or thinks it's the Demon; the Demon
  now and then claims Goblin to live; the town votes for a claimant only if it's sure that's the
  Demon;
- the Leviathan: the town only votes for a nominee it thinks at least 60% likely evil before day 5
  (80% once a good player's been executed).

- the Bounty Hunter's evil Townsfolk knows it's evil - not who the rest of the team is - and the
  team doesn't know it; it claims its own character and shares its real results;
- the Alchemist is given a Poisoner's, an Assassin's, a Devil's Advocate's or a Fearmonger's
  ability (a not-in-play one from the script if it can), used for good: it poisons its top
  suspect; once, kills the player it's sure is the Demon; saves its most trusted player from
  execution; fears its top suspect and nominates them when the town would execute them.

Every official jinx between two implemented characters is implemented - `JINXES` in
`characters/__init__.py` says how each is honored (test_characters_official fails on a missing one).

More characters, on none of these scripts yet (each played as noted):
- Heretic: whoever wins, loses. It - and anyone shown it in play, and evil seeing every character
  - plays for it: the good get good players executed, a Demon kills itself; at the final three it
  outs itself;
- Alsaahir: guesses the whole evil team every day; Banshee: killed by the Demon, it's announced,
  and dead it votes twice (and nominates once a day); Wraith: like a Spy (evil knows every
  character; the Demon kills the strongest first - a Widow too);
- Lycanthrope: its top evil suspect - or, with nobody suspected much, a spent good player; its
  faux paw registers as evil only to it (it can't kill them) - simplified;
- Ogre: the player to its right (to follow their vote) or anyone; turned evil, it plays as good;
- Vizier: public; executes a good nominee half the time when good voted; its Demon kills it
  before the final three;
- Organ Grinder: votes secret (no running tally, no vote evidence); drunk now and then after a
  good player's execution, so the town takes the executee for it;
- Yaggababble: usually one death a night, sometimes two, now and then one by day;
- Plague Doctor: dead, the Storyteller poisons a random Townsfolk each night - or, once, kills one
  (never so the game ends);
- Cult Leader: takes a neighbor's alignment each night; the good join only when it's confirmed;
- Hatter: evil mostly switch characters (not to a Fearmonger; the Demon as often stays with a
  Vortox on the script) - the reasoning tracks only the Demon's switch;
- Kazali: picks its Minions at random (spread out when seating tells); Riot: on day 3 everyone
  nominates by suspicion;
- Goblin claims: other evil players claim it when they'd be on the block; a good one now and then.

Implemented but on none of these scripts: the Harpy (makes a trusted good player mad about a valued
one - mostly they nominate them; if not, they may die at dusk); the Boffin (gives the Demon a
Virgin's or a Fool's ability, one on the script and not in play, and the Demon claims it); the
Wizard (simplified: its wish poisons one player from the first night). The Village Idiot comes
alone (the Storyteller adds none).

Three characters change the evil team's shape - the reasoning's worlds come in families
(`worlds.py`); on `a_grimm_chorus`, `china_shop`, `whose_cult_is_it_anyway` below:
- Lord of Typhon: its Minions (one more) in a line through it, split either side at random; the
  usual Outsiders or one more;
- Lil' Monsta: no player holds it; the Minions hand it each dusk to the living evil player the town
  least suspects (never a good player); its babysitter registers as the Demon and, dying, loses
  the game for evil; the Storyteller kills to keep the game close,
  and going into the final three with two Minions alive, kills the one not babysitting;
- Summoner: no Demon until the third night (a Pukka on the second); it makes the good player the
  town trusts most one of the script's Demons at random, which kills that night not knowing its
  team (the Summoner tells it by day); dead, drunk or poisoned by then, good wins; with a Demon
  already in play (a Pit-Hag's), it summons anyway and the Storyteller kills the spare.

`--script extras` isn't an official script: it plays the simpler characters from elsewhere
(Shugenja, Nightwatchman, Princess, Preacher, King and Choirboy; Zealot, Snitch; Xaan, Fearmonger;
Ojo, Lleech) alongside familiar ones. Played as:
- the Princess nominates her top suspect first thing on day 1;
- the Preacher preaches to its likeliest Minion each night (a new one each time);
- the Nightwatchman shows itself, once, to the player it trusts most;
- the King is known to the Demon, who spares it when a Choirboy may be in play;
- the Xaan's X is 1 to 3;
- the Fearmonger fears the good player the town suspects most, and nominates them once the town
  would execute them;
- the Ojo names what it believes its victim is (not in play: the Storyteller kills that player);
- the Lleech hosts in a random good player on the first night (one made later, its first night),
  and dies when its host does; the
  host's poisoned information is mostly true anyway (the Storyteller keeps it believable). The town
  stops re-executing a player who lived through an execution - when nothing else on the script
  explains it (a Devil's Advocate, a Fool, a Pit-Hag);
- the Fearmonger's announcements change nothing for the town.

**Layout:** an engine, shared mechanics, each team's play, and one class per character. A script is just a
list of characters (`SCRIPTS` in `characters/__init__.py`).

| file | what's in it |
|---|---|
| `engine.py` | the game: state, nights, days, deaths, observing and sharing reads |
| `setup.py` | dealing the script (incl. setup changes like the Baron's), who believes what (the Drunk), Demon bluffs, evil's claims and shared story |
| `abilities.py` | what abilities have in common: "might register as", info results via the Storyteller (false under a Vortox), the night order, day and nomination hooks |
| `deaths.py` | every death (execution, the Demon's attack, other abilities) through one path: protection (others' and one's own), surviving execution, fake deaths (the Zombuul), death triggers, who becomes the Demon; winning; drunk/poisoned statuses; characters and alignments changing |
| `claims.py` | claiming, hiding, baiting, revealing; the evidence in the claims; how players use claims |
| `voting.py` | nominations and votes: the day's clock, the voting bar, the town's mood, ghost votes |
| `good.py`, `evil.py` | each team's decisions |
| `whispers.py` | private conversations: who tells whom what, and what each listener works out |
| `sim.py` | running many games in parallel and aggregating the results |
| `grimoire.py` | reasoning over hypothetical Grimoires: dealing them from the setup rules given the claims, and checking evidence against them by the characters' own rules |
| `history.py` | hidden changes in a hypothetical Grimoire, night by night (a starpass, a Fang Gu's jump, a Pit-Hag's new Demon): the characters' own hooks run it forward |
| `logic.py` | hard logic over hypothetical Grimoires: each night's deaths add up, each public result can be explained - shared by the solver and the town |
| `solver.py` | the exact puzzle solver: every deal and history, a verdict (certain / several / unknown) |
| `roles.py`, `data/roles.json` | the official character data and version notes (characters changed over time) |
| `outlook.py` | P(good wins) from any point of view (truth / public / a player), now or after a what-if |
| `util.py` | small shared helpers |
| `characters/` | one class per character: its ability (hooks into the mechanics), how players use it, what evil invents when bluffing it, and what its results mean in each world. `base.py` lists every hook; `info.py` (information Townsfolk), `townsfolk.py` (the rest), `outsiders.py`, `minions.py`, `demons.py`; `events.py` gives public events (a Demon charmed out, an executed player surviving) meaning like a result; `plain.py` has the no-ability characters |
| `storyteller.py` | the Storyteller's judgment of the game and its discretionary calls |
| `statements.py` | the likelihood of a player's stated result, shared by every character |
| `knowledge.py`, `worlds.py`, `meta.py`, `calibrate.py` | notebooks, worlds (numpy arrays: a world is a demon and its minions, so evidence turns into per-world scores and back into beliefs by index lookups), the measured meta |

**Reasoning over hypothetical Grimoires** (`grimoire.py`). Players don't just weigh who's
evil. They consider whole Grimoires: who is what, which Townsfolk and Outsiders are in play
(the Baron's two extra included), who the Drunk is, and what quiet players are.
- **Dealing:** Grimoires are dealt by the setup rules, conditioned on the claims, by exact
  counting over who could be the Drunk and which characters are in play. So the Outsider
  count, "a Saint claim needs a Baron" and "two good players can't both be the Chef" come
  from the rules, not from special cases. The same counting, summed per alignment, is the
  claims' evidence everywhere else (`Dealer.claims_ll`): there's no separate Outsider-count
  or duplicate-claim rule.
- **Checking evidence:** each piece of evidence is checked by its character against each
  Grimoire's actual seats, with Spy and Recluse registration. A speaker who's evil, drunk or
  poisoned (only on a night with a living Poisoner) is summed out, and so is the Fortune
  Teller's red herring. Night deaths are evidence too: a dead Soldier claimant was poisoned,
  the Drunk, or no Soldier (`demon_kill_chance`). The Poisoner picks one player a night, so
  two speakers (or a speaker and a dead Soldier) who both need poisoning the same night can't
  both have it - the Drunk or a liar must explain one. The Storyteller's results for a drunk or
  poisoned player are false as often as measured (its evil lean), not as often as chance. An
  Undertaker seeing a dead evil player as the Imp allows for a starpass or a Scarlet Woman as
  often as measured. Evil's made-up results are half built to
  fit what's public (holding as often as the truth would), half arbitrary (holding as often as
  evil's inventions measurably do), so a result that contradicts the claims implicates its
  speaker, and one that confirms a claim is weak evidence for them.
- **Sharing the work:** 300 Grimoires are dealt per game and shared. Each player re-weighs
  them with what only they know (`grimoire.personal`): their own seat (they're good, and they
  are what they believe), and what others told them privately (true if the teller is good, a
  bluff if evil, weighed the way the Dealer weighs public claims). So "two players both told
  me they're the Empath", "my Washerwoman result named this player as what they told me" and
  "their Washerwoman result named my real, unclaimed character" need no rules of their own.
- **Bounded reasoning:** players take some others as certainly good and sober (blind trust),
  ruling out every Grimoire where they aren't. The bar (95%, `trust_threshold`) is for everyone
  trusted together, most trusted first: with two Minions found, each of eight others is 7 in 8
  good, but one is the Demon, and trusting them all would rule it out. Trust is re-checked
  against the evidence each time and dropped below 70% (`trust_keep`), when nothing fits, or in
  the final 3/4. Measured (40 games, 11 players): trusted players are evil 5% of the time in Bad
  Moon Rising, 10% in Trouble Brewing.
- **Votes count for less than one sign per hand** (`vote_weight` 0.2): hands on a nomination
  mostly follow the same public read. Scored per hand, the votes made the room confidently
  wrong. 0.1-0.25 read the Demon best (40 games each of Trouble Brewing and Bad Moon Rising).
- **Falling back:** where few Grimoires carry a player's picture, it's blended with the
  alignment-only view. That view reads results about alignment (a Chef's count, an Empath's
  neighbors) exactly. It reads results about characters (a Washerwoman's pair, an
  Undertaker's look, a Virgin's nominator) through the Grimoires, averaged within each
  alignment of the players involved (`alignment_sober`).

Good's win rate with this reasoning, when it was added (Trouble Brewing, 200 games per count, ±7%; current
numbers are in [FINDINGS.md](FINDINGS.md#headline-stats)):

| players | 8 | 9 | 10 | 11 | 12 | 13 | 14 |
|---|---|---|---|---|---|---|---|
| sim | 63% | 69% | 44% | 56% | 56% | 50% | 48% |
| real TB | 35% | 63% | 42% | 48% | 58% | 55% | 50% |

The real Trouble Brewing data covers 10–33 games per count. Good rises with the Outsider
count, as in the real data (8 → 9, 10 → 11 → 12).

**Design rules** (each one closes off a class of bug found during development):
- **Evidence is a keyed ledger, never a running sum.** The public record and each notebook
  store entries by key, and beliefs are recomputed from them. Hearing the same thing twice
  counts once. Evidence that depends on the claims is recomputed when the claims change.
- **One way to make a result public:** `announce`. The speaker always knows their own
  result, every listener hears it (deduplicated), and facts go on the record. What a listener
  can check privately, they check in their own Grimoires.
- **One set of rules for both levels of reasoning.** A character defines what its result
  means in a Grimoire (`grim_sober`), plus an alignment-only meaning only if it has an exact
  one. Everything else is derived, so there are no hand-tuned "if they claim X" constants to
  drift out of step with the rules.
- **Truth is judged by the character** (`is_true`), not passed in by callers. Calibration
  can't silently miss errors.
- **Statements carry their poison window** (night N's poison covers night N and day N).
- **Decisions put the rules first, strategy second.** End-of-day triggers run before the
  poison wears off.
- **What evil knows goes through named helpers**, such as `known_safe_claims` (the Demon's
  bluffs, or the Grimoire for a Spy), never the truth directly.
- **Random per-day choices are sampled once a day**, not inside loops.
- `tests/test_botc.py` has a regression test for each of these.

Adding a character means writing one class: e.g. a Sailor would set `drunk` on the
Storyteller's choice, a Tea Lady would override `safe_from_demon`.

**Mechanics shared by every script** (`deaths.py`, hooks in `characters/base.py`), so a new
character is one class:
- **Dying.** Every death goes through `kill`: protection by others (`protects`: a Tea Lady, an
  Innkeeper, a Devil's Advocate; a Monk), by oneself (`survives`: a Soldier, a Fool, a Sailor),
  or nothing (an Assassin's kill); then the dying character's trigger (`on_death`: a Saint, a
  Klutz, a Sweetheart, a Barber) and everyone else's (`after_death`: a Grandmother, a Minstrel, a
  Godfather, a Mastermind, an Evil Twin). Executions can be survived and still count. Several
  players can die a night (a Shabaloth, a Po, a Godfather, a Gossip). A Zombuul's first death
  only registers.
- **Winning** is decided in one place: good once no Demon lives, unless something holds it off
  (an Evil Twin pair, a Mastermind's extra day); evil at two alive, or no good left; or an ability
  says so (a Saint, a Klutz, a Vortox day, an Evil Twin).
- **Statuses**: drunk or poisoned by any ability, until a dusk or a night, and (mostly) only
  while the source keeps its ability; passive ones too (a No Dashii's neighbors - the nearest
  Townsfolk each way, dead ones included: dead players are still neighbors).
- **Changing**: a player becomes another character (a Pit-Hag, a Barber, a starpass) - a
  Philosopher only gains an ability, still being (and registering as) the Philosopher - and some abilities change alignment too (a Snake Charmer, a Fang Gu, a Goon) - only
  those: a Pit-Hag never does. Making a good player a Demon is a Pit-Hag play of its own
  (`pithag_good_demon`): deaths that night are the Storyteller's - by convention just the new good
  Demon (unless plenty are alive and they won't change much), and the real Demon doesn't kill - a
  worse Demon kill, which also tells the town the living Demon is some other one. A good Demon
  that lives hunts the evil Demon, then kills itself before the final 3 (good needs every Demon
  dead). Whoever turns good starts
  reasoning as a good player, from what the public knows plus the team they knew. Good players
  who changed say so the next day; a Demon charmed into the Snake Charmer outs its old team (its
  Minions rarely contest it - they hope the new Demon stays hidden).
- **Believing you're evil**: the Lunatic plays as the Demon it thinks it is (fake Minions, fake
  kills the real Demon learns, and sometimes copies to keep the illusion), until its failed kills
  give it away.
- **Several Demons**: the engine allows them, but the Storyteller never chooses to leave two
  alive unless the Demon comes as several (`many_demons`, e.g. Legion).
- **Believed teams** (`team_view`): who a player thinks their team and Demon are can differ from
  the truth - a Lunatic's fake Minions; Minions whose Demon was charmed away (nobody tells them,
  so they still follow the old Demon, and a Pit-Hag may even un-make the new one, ending the game);
  the new Demon, who doesn't know its Minions. A charmed Demon usually outs everything at once,
  but sometimes stays quiet and steers its old Minions against the new Demon.
- **Edge cases from the rules, not special code**: "two left" counts a Zombuul that seems dead,
  so its fake death at the final 3 looks like a final 2 - the game going on tells the town one
  of the dead is the Demon; which one, they work out from the evidence, and executing a dead
  player who isn't it rules them out. The twins as the final two (Demon
  dead) is an evil win, because good can't win while both live. An Assassin's kill ignores the
  drunkenness a Goon causes ("even if they couldn't"), so the Goon turns evil and dies. A
  Snake Charmer made by the Pit-Hag can't charm that night (it acts earlier in the night).
- **Claims under threat**: with a Demon that preys on a type on the script (`preys_on`: a Fang
  Gu and Outsiders), good players of that type keep quiet until pressured or the final three,
  and the town executes such claimants the more readily the likelier that Demon is. Two evil
  players sometimes claim to be twins; the town won't execute either of a twin pair lightly.
- **Storyteller conventions** (comments in each class): of two players it's free to pick between
  for drunkenness (a Sailor and its pick, an Innkeeper's guests), never the Demon and rarely a
  Minion; a Sailor's Townsfolk pick is usually the drunk one, another pick usually the Sailor; a
  Pacifist saves about one executed good player a game (0-2), never when it would all but decide
  it; a Shabaloth regurgitates about once a game (not late, not when evil is losing badly), its
  night resolving as one - and when it chose a dead Minion (it can choose the dead), a
  Storyteller helping evil brings that Minion back; a Tinker dies when that covers for evil (a quiet night, a false Gossip);
  a Pit-Hag turning a Minion into the Demon kills the old Demon and one more, and turning the
  Demon into another kills nobody; the Lunatic is shown real evil players as "Minions" about half
  the time each, and bluffs some real, some not; a Godfather adds or removes an Outsider.
- **Strategies** (from how the characters are really played): the Barber's Demon swaps itself
  with a Minion (good players swapped would confirm each other; once-per-game abilities reset);
  the Pit-Hag makes Outsiders of valuable players, changes the Demon's type (to or from a
  Vortox), makes itself the Snake Charmer to charm the Demon over, or sets up an Outsider for a
  Fang Gu to jump into; the Snake Charmer doesn't charm night 1, picks at random, then its top
  suspect near the end; the Artist binary-searches for the Demon or asks "is 1 + 1 = 2?" (a "no"
  means a Vortox); the Juggler juggles trusted claims, one suspect as five evil characters, or
  itself (a Vortox check); the Savant hears two statements a day (one true, one false), modeled
  on Townsfolk abilities and growing stronger the longer it lives - "one of these 3 is evil" by
  day 2 or 3, "X or Y is the Demon" by day 4, never the Demon outright (the false one framing good
  players, helping evil; both false under a Vortox); the Dreamer catches early bluffs (the Storyteller can't show a bluff
  nobody's claimed yet); the Gossip says something likely false but game-winning; the Po charges
  whenever it can, and for checkmates; a Demon sinks its kill (attacks a dead player) when
  another ability's death tonight would make the morning's count point at it (a Gossip who
  named it) - judged by how the town would read each count; a Shabaloth with a Minion dead and
  evil behind chooses that Minion, for the Storyteller to regurgitate; on a day that may be a
  Mastermind's extra one (yesterday's executed player may have been the Demon), executing a good
  player loses, so the town executes the dead Demon again; evil avoids bluffing Outsiders under a Fang Gu and claims
  an execution would test (a Fool, a Sailor). Yes/no results lie only one way, so a single "no"
  to "is 1 + 1 = 2?" is a Vortox in the reasoning too.
- **Reasoning** about them uses the same machinery: night deaths of characters that can't die (a
  Soldier, a Sailor) need poisoning (or a shot nothing stops: an Assassin), coupled with that
  night's other poisonings - only the Poisoner's one pick a night is coupled, not causes each
  speaker has of their own (a No Dashii beside them, a Minstrel); a No Dashii's
  Townsfolk neighbors are poisoned in every Grimoire where it sits there (so contradictory
  results point at it); under a Vortox every Townsfolk result the Storyteller gives is false (not
  a Snake Charmer's "nothing happened", or a Gambler living); a yes/no result's only lie is the
  other answer, so one "no" to "is 1 + 1 = 2?" is a Vortox. Public events are read as facts: how
  many died each night (each Demon's rhythm - a Shabaloth's two, a Po's none-then-three, a
  Zombuul's quiet night after a death - points at its type; one more than the rhythm after a
  Gossip's statement says it was true, or a Godfather's kill after an Outsider's death - unless
  the Demon sank its kill, as often as measured); a curse death (a Witch is in play,
  the nominator likely good); a day with no execution and the game going on (no working Vortox); a death with
  the game going on (not the Demon - unless something on the script could keep the game going
  with it dead: then less likely by how likely that is in play, and in each Grimoire, only if
  its history has it - a Mastermind alive, a Zombuul's first death);
  an executed player surviving or dying (a Fool, a Sailor, a Tea Lady, a Pacifist, a Devil's
  Advocate); a Moonchild's choice living through the night (evil); a Klutz's surviving choice
  (good); a twin pair (exactly one evil - and the town won't execute either until sure); a
  Grandmother claimant living through her grandchild's night death; a Mathematician's count
  (about Poisson around each Grimoire's sources - a Vortox makes it high, a No Dashii a steady
  1-2); "there's a Pit-Hag / Cerenovus" from players it changed or made mad. Who's drunk or
  poisoned for reasons the public can place goes into the hypotheses too: a No Dashii's
  neighbors, a Pukka's poison (and its victim's last night), a dead Sweetheart's drunk, the
  holder of a character a Philosopher claimant uses, and announced choices (a Sailor's, an
  Innkeeper's, a Courtier's, a Minstrel's after an execution, if it was a Minion). Changes
  people announce are followed: a charmed Demon's outing re-reads what both players said before
  (the old Demon's made up, the new Demon's said while good), and results from before a
  character changed are checked against what the player was then.
- Changes nobody announces are deduced (history.py). Each hypothetical Grimoire is dealt as the
  game began and run forward night by night; on each night the characters in it offer the
  hidden changes their rules allow given what the table saw: when the Demon died and the game
  went on, who carried it on (a starpass, a Scarlet Woman, a Fang Gu's jump into an Outsider, a
  Pit-Hag's new Demon); and otherwise a Pit-Hag changing the Demon to or from a Vortox (a night
  nobody dies), a Barber's swap after its death, a Goon turning (chosen first by a player on the
  other side, in night order; a Demon that chose it is drunk - a night nobody dies), a quiet
  Snake Charmer swap.
  Every result is checked against the Grimoire of its own night, and each speaker by what they
  were then (honest before turning evil). So a Clockmaker's night-1 number can be false and an
  Artist's day-3 answer true in one history (a Vortox, changed into a No Dashii on night 2), and
  the other way round in another. Players don't list every combination: for each Grimoire a few
  histories are drawn (grim_histories) and the one that best fits what's been said in public is
  kept - like assuming "the Artist's right" and asking what must have happened - with the weight
  corrected for the choice. On a night quieter than its Demon makes likely, changes that would
  quiet it are drawn at least 35% of the time, each weighed back by its real chance. The
  chances of the hidden changes are guesses, not measured.

**Trouble Brewing.** All 22 characters.
- **Claims.** Everyone claims a character on day 1: good players what they believe they are
  (the Drunk a Townsfolk), evil a bluff. A player keeping quiet often still says their type
  ("I'm a Townsfolk" / "I'm an Outsider"; evil, its bluff's), and the counting uses it from
  day 1. With 7+ players the bluffs come from the Demon's
  three not-in-play characters. Two claims of one character are evidence one claimant lies.
- **Information.** Results are held privately at once, then shared the next day (and
  whispered to trusted players). Everything one speaker says is judged together, per world
  (`statements.speaker_ll`). The hidden causes that tie results together are summed out:
  - the speaker being the Drunk (all their results), or poisoned on a night (that night's);
  - their character's own hidden fact, like the Fortune Teller's red herring (one player
    for every result);
  - a small per-result chance of registration noise.

  Each rate is calibrated from sample games. An evil speaker's results are whatever suits
  them. So results that can't all be true together implicate the speaker in proportion to how
  likely each excuse is. Examples:
  - "yes" on two disjoint pairs, all dead, no Recluse;
  - a Washerwoman naming two players who both claim something else.

  Nobody is believed outright.
- **Evil's fake results** come from one shared story (scapegoats framed as the evil team), so
  their lies agree with each other. Minions also use them to defend the Demon
  (`evil_defend`): a Fortune Teller "no" on it, a Washerwoman confirming its claim. A fake
  Empath next to it says 0.
- **The Drunk** is whoever the Storyteller wants. Helping evil, it picks the good player whose
  sober ability would hurt evil most, e.g. an Empath sitting next to the Demon, who then believes
  they're the Empath but is the Drunk.
- **The Storyteller** (`storyteller.py`) makes every discretionary call:
  - drunk/poisoned results;
  - Spy/Recluse registration;
  - the Investigator's and Washerwoman's decoys;
  - the Mayor's bounce;
  - who catches a starpass: a Minion - or, with none alive, maybe a Recluse, who stays good (a
    good Imp: legal, if of little use);
  - whether a dying Recluse registers as the Demon, so a Scarlet Woman becomes another Imp.
    The engine supports several living Demons (each kills each night, and good wins only when
    all are dead), but the Storyteller never chooses to leave two or more alive unless the
    Demon comes as several (`many_demons`, e.g. Legion; `allows_demons`).

  It judges the game as P(good wins) from what it sees: how sure the room is of the real Demon,
  how exposed the evil team is, how many are left, how many executions good has. That model is
  fitted to sample games, and it's honest out of sample: predicted 20–40% → actual 35%, 80%+ →
  85%. Its stance is `st_evil_lean` (how often it uses a call for evil in an even game),
  adjusted by `st_balance` (more for evil when good is ahead, less when behind, and helping good
  once they're far enough behind). Using a call for evil picks the outcome that most lowers the
  room's suspicion of the real Demon; helping good picks the one that most raises it.
- **Simplifications:**
  - good players never hide their character;
  - the Imp never targets a dead player;
  - the Recluse is never shown to evil;
  - the Storyteller never passes the Demon to a Recluse.

**Good wins by player count** (an earlier build, before the Grimoire reasoning; defaults, 600 games each, ±4%):

| players | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|
| good wins | 51% | 48% | 53% | 44% | 43% | 49% | 41% | 41% | 44% |

Good dips where a minion is added (10, 13) and recovers with the Outsiders that follow. Speed per
game: 4 ms at 7 players, 15 ms at 11, about 85 ms at 15 (5,460 worlds).

**Shared judgment from character attributes.** Each character is tagged, never given
per-character strategy:
- `timing`: night 1 only / nightly / once per game / on death;
- `harmful`, `accuses`, `confirms_good`, `confirmable`;
- `execution_cost`, `kill_factor`, `wins_without_execution`.

Both teams derive the same judgments from these tags (`characters/base.py`):
- **Kill order** (`kill_value`): Fortune Teller/Monk/Empath/Undertaker > Slayer/Mayor/spent
  Virgin > Chef/Washerwoman/Librarian > Investigator/Outsiders > Soldier > Ravenkeeper. A Mayor
  grows more urgent near the final 3. The Imp uses it, sometimes sparing its top target to frame
  them; the Monk uses it too.
- **Poison targets** (`poison_value`): e.g. the Ravenkeeper, or a Mayor at 4 alive, since the
  poison lasts into the day.
- **Early execution** (`execution_priority`): harmful characters (the Recluse) go early, valuable
  ones late. Nobody executes a believed Saint before the final 3, so a Slayer shoots Saint
  claimants instead.
- **The Demon's bluff** (`bluff_risk`): the least-executed claim, so a Saint if it can, and
  nothing checkable.

What emerges in play:
- **Claims:** valuable characters hide at first, and characters that want to be attacked
  (Ravenkeeper, Soldier) bait-claim a valuable character. Everyone reveals by 4 alive, or to a
  player confirmed by hard facts alone (e.g. a Virgin who executed someone). Minions claim at
  random 20% of the time.
- **Claims as evidence:** duplicate claims mean someone lies. Too many Outsider claims for the
  setup means a lie, or a Baron.
- **Surviving the night** as a high-value claim counts against you, calibrated from where the
  Demon actually kills.
- **Slayer and Virgin:** a Slayer's kill is a public fact that confirms the shooter; a miss is
  only as good as the shooter's word.
- **Votes:**
  - executing a minion is worth nearly as much as the Demon early on, and nothing at the final 3;
  - ghost votes are saved for the final 3, or for good's last chance;
  - evil votes to save a teammate on the block only when that teammate is worth the exposure
    (the Imp will let a minion go; with a Scarlet Woman ready, the Imp is let go too).
- **Evil majority:** once evil's living votes carry any execution, it votes as a bloc. It waits
  until good has used its nominations, then executes whoever helps most: a known Saint wins
  outright, and a Soldier or Mayor goes before the Demon has to kill them. That's a checkmate.
  At 13 players, good wins only 0–10% of games from 4/3, 5/4 or 6/4 (alive/evil). From 5/3 it
  wins 21%, when good is confident and nominates first, backed by ghost votes.

**Day 1** (an earlier build): at 11 players the Demon is executed on day 1 in about 4% of games, against 9% for a
blind pick. This was 7% before the Storyteller placed the Drunk and shields checked the mood.

**Trouble Brewing results** (10 players, defaults at the time of measuring):
- **Overall:** good wins 47%.
  - Good's wins: demon executed 44%, Slayer 2.6%, Mayor 0.6%.
  - Evil's wins: two left 49%, Saint 4.3%.
- **Storyteller calls per game:** about 1.3 evil-leaning calls, 1.6 poisonings, 0.3 starpasses.
- **Storyteller discretion is worth ~16 points** (500 games each, balance off). Good wins:

  | Storyteller uses its calls for evil | never | 70% | always |
  |---|---|---|---|
  | good wins | 57% | 47% | 41% |

- **Balancing barely moves outcomes yet.** Good wins from a losing day-2 position about
  25% of the time whatever `st_balance` is (0, 2 or 4). About 80% of the Storyteller's calls
  are made on night 1, before anything is known. The calls that would matter later (a drunk
  Empath or Fortune Teller every night) are rarer.

**Rules implemented:**
- **Setup:** the standard table, 5–15 players. Minions and the demon are evil and learn each other on the first night, but only
  with 7+ players: below that, the Minion info and Demon info steps are skipped.
- **Nights:** abilities in night order; no kill on night 1; from night 2 the demon kills one player.
- **Nominations:** living players only; each nominates at most once a day, and each player
  can be nominated at most once a day.
- **Votes:** go round the circle starting left of the nominee, with a running tally. Living
  players vote freely; dead players get **one ghost vote** for the rest of the game.
- **The block:** a nominee needs at least half the living players' votes **and** more than
  whoever is on the block. A tie clears the block. At most one execution a day.
- **The dead** keep watching and talking (stated reads), but can't nominate.
- **Roles are never revealed.** Anyone who dies while the game goes on wasn't the demon.
- **Winning:** good wins when the demon dies; evil wins at two players alive (or once no good
  player is left).

**How a day plays out.** People hold their votes until the day is running out:
- **The voting bar falls through the day.** Early on a nominee must look clearly suspicious to
  get votes (`vote_patience`). By the end of a day good needs an execution, people get desperate
  and the bar drops below average (`desperation`).
- **Nominations are timed.** Players hold their nomination until it would get votes. Some good
  players still nominate the obvious suspect first thing to hear reactions (`early_nominations`),
  and that suspect usually survives and can't be nominated again that day.
- **Minions shield the demon** (`minion_shield`) by nominating it first thing, while nobody's
  voting, so it can't be nominated again that day. Only when it costs evil nothing: at the final three, or when the
  Minion is already essentially outed.
- **A nominator may explain** (`explain_nomination`), which states their reads. Otherwise voters
  judge the nominee on their own beliefs.
- **Votes are noisy** (`vote_noise`). How convincing each nomination sounds varies, shared by
  the whole room, and each voter adds a little noise of their own. Even with no information,
  the day's first nomination passes about a quarter of the time.
- **The town's mood** on each nomination is its kill sentiment: the room's suspicion of the
  nominee plus how convincing the nomination sounds. Everyone can read it.
  - Good players bandwagon (`bandwagon`): a wagon that's building pulls votes, and one that
    isn't loses them.
  - Evil reads the mood to sneak in cover votes. They vote on a teammate, even the Demon, only
    where the nomination will fail anyway, and then as a good player reading the room would.
    So minions almost never vote for their Demon (5%) but don't stand out for it.
  - A minion's shield nomination of the Demon happens only when the mood says it'll fail.
- **Room dynamics:**
  - once the nominee already has enough votes, later voters often hold back
    (`vote_hesitancy`);
  - if the vote currently ties the top count (meaning no execution), remaining voters who'd
    accept this execution are likely to break the tie (`tie_break`), on days good wants an
    execution.

**Parity** (`parity_play`). With one kill a night and nothing that stops or adds deaths, good
gets a fixed number of shots before the final three.
- With an even number alive, one day off is due anyway, so skipping today costs nothing, and
  later shots have fewer candidates. Good only executes on even days when fairly sure.
- With an odd number alive, skipping loses a shot.
- With 4 alive, a wrong execution loses outright.
- At the final three they must execute their top suspect.

**Other play:**
- Dead players save their ghost vote for when they're confident.
- Evil frames good players and never votes for its demon. It votes out a minion only once
  doomed, ties the block at the final three, and kills the good player most onto the demon.

Notebooks score nominations and votes by the actor's and target's type in each world:
demon, minion or good. The rates are measured, and `vote_reading` limits how much of the
difference players perceive.

**Results for the bare structure** (`--script none`, measured before characters existed; 10
players unless noted, 1,500 games each, ±2.5%):
- **The default game is balanced:** 50% good.
- **Parity play is worth ~9 points:** good wins 62% with it vs 53% without, at the time of
  measuring.
- **Shields work for evil:** good wins 61% with no shields, 50% when minions shield half the
  days, and 49% when they always do. The demon survives 92% of shielded days.
  - Without good players' early nominations, a shield was the *only* early nomination and gave
    the demon away. Calibration learned that, and shields helped *good* (51% -> 72%).
- **The day's first nominee survives 78% of the time.**
- **First nominations pass** 34% of the time, or 26% with no information at all.
- **Ties get broken** 69% of the time when one forms mid-vote, or 79% when everyone breaks
  ties. Unbroken ties usually have only evil, dead, or the nominee left to vote.
- **Hesitancy costs good a few points** (55% with none, 49% when everyone holds back). Thin
  blocks are easier for evil to tie or displace.
- **Explaining a nomination doesn't help yet** (19% executed either way). With no abilities,
  there's no private information to explain, since everyone sees the same demeanor. It should
  matter once characters give private pings.
- **Good wins by player count** (400 games each, ±5%). It climbs with player count, with dips
  where a minion is added (10):

  | players | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 |
  |---|---|---|---|---|---|---|---|---|
  | good wins | 51% | 55% | 47% | 58% | 59% | 52% | 56% | 65% |

  At 5–6 players evil doesn't know each other. Minions can't protect a demon they can't
  identify, and the demon sometimes kills its own minion.

**Not modeled yet:**
- players reasoning about a changed evil team: worlds and Grimoires assume one Demon and the
  setup's Minions, so a Recluse who caught the starpass, or a second Demon, is outside every
  hypothesis (both are rare);
- two good players privately swapping claims;
- which *kind* of minion to execute (worlds know alignment, not characters);
- good players falsely claiming Slayer.

**Possible next steps:**
- make Storyteller balance matter: more of its leverage after night 1;
- the per-player notebooks are now the cost: about 350 belief updates a game, mostly from
  re-weighing every stated read by how much each listener trusts the speaker.

## Exact solving (puzzles)

`botc/solver.py` reasons like the town's hypotheses but exactly: it lists every starting Grimoire
the claims allow (good players' claims true, a Drunk believing theirs, a Marionette believing a
good character, the setup counts with every modifier), every branch of the nights (history.py's
hooks: a starpass, a Scarlet Woman, a charm), and every hidden pick (each night's Poisoner target, a
Widow's one target, a Pukka's - which must die the next night). A world survives when every result
holds - or its speaker was evil, the Drunk, or poisoned then (a poison ends when its source dies), or
it's false under a working Vortox - every night death had a working killer, every ability used
needed a sober holder, good players claim what they are now, and (everything having been reported)
a Widow's ping reached a good player who said so. The answer is certain only when one Demon /
Minion pair is left. `tests/puzzles` holds ten weekly puzzles with their published answers (and
images); `test_puzzles` checks the answer always survives and reports which are pinned down.
Puzzles assume the Storyteller never makes the rarest calls (a Recluse catching a starpass).
All ten are pinned down. The rule that settled "Opening Theory": while a Vortox works, a
Townsfolk's information is false even if they're drunk or poisoned (only the Drunk, no Townsfolk,
is spared) - so poisoning the Vortox itself is what makes a night's information true. And a
Widow's ping: it goes to a good player, who always says so (unless playing for evil), so it's
reported exactly when the Widow didn't poison itself.

The Marionette plays: dealt next to the Demon, shown a Townsfolk not in play (like the Drunk's
disguise), it plays good with a notebook and no working ability; the Demon knows it, the other
Minions don't, and nobody passes it the Demonhood. On a script with one, every good player's
reasoning allows "I might be the Marionette" (a small prior; never any other evil character), the
Grimoires seat it by the Demon, and its results are read like the Drunk's. A puzzle's "good
players claim truthfully" is a record setting (`truthful_claims`) - in games a Snake Charmer may
hide, and a quietly charmed Demon keeps its old claim.

What the puzzles taught the town's own reasoning (run them through a player's notebook to compare:
the exact solver says what's certain, the town's sampled picture should lean the same way):
- a sober good player's result is never impossible in the true Grimoire - measured over hundreds of
  simulated results (`test_hooks_match_truth`), so the residual "unexplained error" is 0.5%, not a
  guessed 2%; the gaps that measurement found are fixed (who a Chambermaid sees wake - each
  character's `wake_chance`; a Gambler living through a wrong guess under protection)
- a good character can change the setup too (a Balloonist's extra Outsider), not just evil ones
- a drunk or poisoned Vortox falsifies nothing, and a drunk or poisoned Demon kills nobody - so a
  Courtier's pick on the Vortox, or a quiet night after one, reads as it should
- a poison ends when its source dies: a result learned by day isn't explained by a Poisoner killed
  in the night before
- a history's forced choices cost what they're worth (a Recluse catching a starpass is rare even
  when nothing else could have carried the game on)
- a Widow's poison is one of the reasons a result can be false; a Marionette sits by the Demon
- a broken player's result is never likelier than a working one's (the Storyteller model is capped)

How the town builds the Grimoires it weighs (grimoire.build): when the claims leave few enough
(grim_build_cap), every one is listed - each "P is the Demon, these the Minions" completed every
way it can be (types, counts, a Drunk or misclaimer), each with its exact chance - and so are each
one's histories (every branch of the nights, each with its chance: a starpass, a Pit-Hag's change,
a Poisoner poisoning its own Demon), so nothing that explains the evidence can be missed and a
world that alone explains everything carries the picture by itself. When there are too many
(early, big tables, many quiet players) they're drawn - a quarter spread evenly over who's the
Demon ("assume P is the Demon"), the weights corrected - since listing a part of a big space would
skew it. Results whose broken outcome is the ability's own (a poisoned Snake Charmer swaps with
nobody) aren't read as the Storyteller's lies; a night the Poisoner poisoned its own Demon is one
fact for every speaker (the Vortox off for all of them, the Poisoner's pick spent).

The exact solver's verdict (solver.verdict) is "certain" (one Demon / Minion pair left), "several",
or "unknown" when no world explains everything - never a forced answer. Inside games the town runs
a cheap version of the same logic over its Grimoires (logic.logic_ok): night by night, the good
players whose results can't hold must be covered by causes the public can place (an announced
Sailor's or Courtier's pick, a dead Sweetheart, a Philosopher's copy, a No Dashii beside them, a
Vigormortis's Minion's poison) plus that night's unseen picks (one per Poisoner; a Pukka's - spent
on whoever died of it the next night, if anyone did and nothing could have kept its pick alive; a Sailor's or
Innkeeper's on any night it didn't announce one; one speaker drunk for good from a Widow's pick, a
Sweetheart's death or a Philosopher's copy; everyone else drunk after a Minion's execution with a
working Minstrel, claimed or not;
a Widow's one target; a Vortox on or off - under a working one, a Townsfolk result fails only if
it's certainly true).

Each night's deaths must add up too (logic.deaths_ok, shared by the solver and the town;
Character.grim_night_deaths). Nobody announces why anyone died, so every character in a world,
alive and sober, says who may have died of it (a Gambler that reports a wrong guess - the guess is
only ever its own report - or whose guess nobody heard; an Acrobat that chose the Drunk; a
Grandmother whose grandchild died; a Tinker) and how many others it can and must kill: the
Demon's rhythm (one; a Po's three only after a night its own pick was nobody - the night's deaths
all someone else's; a Zombuul's none after a day with a death, and its kills going on while it
seems dead; a Shabaloth's two), a Demon who took over by day (a Scarlet Woman) killing as the
Demon that night, a starpass or jump as the Demon's own kill (a Fang Gu's kill can't be an
Outsider before it jumps - unless it couldn't die then, a Monk's pick: then it doesn't jump), a Godfather's extra, an Assassin's one shot a game (kept aside until a
night needs it), a Moonchild's pick the night after it died, a true Gossip statement's death. More deaths than that rule a world out. Fewer than due (the
Gossip's) could be a killer drunk or poisoned that night: in games each costs one of that night's
unseen picks, like a result that can't hold (the solver, with every choice reported, rules it out).
An executed player who survived needs a cause too (a Devil's Advocate - covering a teammate, or a good
player to waste a day or back a Tea Lady bluff, never the same player two nights running - a Fool, a
Tea Lady's neighbor, a Pacifist's mercy). Someone who lived through their own ability's death says so in their result - kept alive (a Tea
Lady), or drunk or poisoned, a pick again. Someone seen dead and then alive again needs a working
Professor (if they're a Townsfolk) or a Shabaloth Demon; a death the Professor undoes the night it
happens is never announced, and the Professor says whom they chose and whether they came back
(nothing happening says that player isn't a Townsfolk). A puzzle reports every choice
(`complete`), so there an unheard choice can't hide a death. A broken ability's own outcome
excuses only that outcome (a poisoned Slayer's shot kills nobody, so a kill wasn't one).

A night death of someone the Demon can't kill (a Sailor, a Soldier) can be them drunk - an
announced pick, or a Sailor's own unannounced one (measured: a quarter of its nights). The Demon
killing nobody can be an unannounced Courtier's pick (measured, roughly). A Pit-Hag's hidden moves
include making itself a Snake Charmer that then takes the Demonhood (rare; considered where the
old Demon's seat is executed later) and making a good player an Outsider for a Fang Gu to jump into.

Rules checked against the almanac (each character's wiki page), and the conventions it gives
the Storyteller: a Sailor's Townsfolk pick is usually the drunk one, any other pick usually leaves
the Sailor drunk; a Demon choosing the Goon among several picks is drunk from then on (the attacks
before it resolve); a Moonchild's or Gossip's drunkenness counts the night its ability resolves; a
revived player has their ability back; a Flowergirl's, Town Crier's or Juggler's answer is about
the day it happened (Character.judged_at), not that night's changes; a Ravenkeeper's or Sage's
result needs its speaker killed that night; the Barber's swap comes right after the Demons. The
Storyteller's calls: a Mayor's bounce balances the game (good winning: the Mayor or a strong
Townsfolk dies; otherwise an Outsider, a Baron, or nobody); a Demon sometimes sinks a kill to back
a teammate's Soldier or Monk bluff; a Devil's Advocate covers its team - a good player only to
back a Tea Lady bluff, or late; a Barber's death lets an unjumped Fang Gu swap the dead Barber
with a trusted player, to jump into them. Further rulings: a Butler keeps to their master as
they believe (they can't know they're poisoned); a Recluse catches a starpass only with no Minion
alive (and stays good); a Fortune Teller often checks itself, to isolate the red herring; an Assassin's kill is a
Zombuul's real death; with the Mastermind dead on its extra day, evil has lost; an Innkeeper
protects two others; a Pacifist saves a good player at even odds, until it has once; executing the
good twin, dead or alive, wins for evil - and a good twin turned evil gets the Evil Twin a new
one; a Juggler made after day 1 guesses on its first day; a Klutz always chooses; a Gossip's true
statement may kill nobody when a death would end the game. A poisoner the Demon kills that night
poisons only who wakes before the Demon. In a puzzle (every good player said everything, as at the
final 3), no Snake Charmer charm goes unsaid.

The Demon can be dead with the game going on and no Demon in play: the Evil Twin and its good
twin alive keep good from winning (EvilTwin.grim_successors). A public twins claim makes that
likely enough to keep "the executed player was the Demon" open (goes_on_chance), and steers the
Grimoire draws: an evil seat in the named pair is drawn as the Evil Twin more often, the weights
corrected (Character.type_hints).

A world that fails these checks isn't removed in games - a cause nobody announced can make the
truth look unexplainable - but is worth less by a measured ratio: how often the true Grimoire
looks unexplainable against another one (the engine checks both each morning; Meta.logic_penalty).
In 8 test games per script the true Grimoire fails 0% of mornings, against 78% (Trouble Brewing),
38% (Bad Moon Rising) and 86% (Sects & Violets) for a shuffled one. (Mornings after a character
change nobody announced aren't measured: the true Grimoire there has no history.)

Ten puzzles are stored (tests/puzzles); the exact solver pins all ten down. It answers who was
dealt the Demon and the Minion (and who's the Demon now, after a starpass). Those were solved while
the solver was written, so they're no test of it: tests/puzzles/simulated.py generates puzzles from
simulated games, where the engine knows the truth (claims as believed - a bluff for whoever plays
evil; every result; every change a good player was told of; drunk-making choices; revivals), and
the solver must never rule out the true Demon and Minions (test_solver_on_simulated_games). What it
took: a Lunatic (any good claimant, playing the Demon it believes it is, its claim a bluff); good
players turned evil later and lying about what they were (a Goon; the Snake Charmer who charmed the
Demon, when the old Demon says it's the Snake Charmer now; a Fang Gu's prey, when it died at night);
announced changes replayed on their night, the deal what each player was at the start; a revived
player's death kept; a result judged on the day it's about (a Flowergirl's vote) but its speaker -
evil, drunk, under a Vortox - as of the night they learned it; the Demon that kills, after a charm,
the new one; the Al-Hadikhia's three, said in public (the night's deaths come only from them); a
change told as the player believed it (a Pit-Hag's secret Drunk, then a Golem: "I was the
Huntsman"); a charmed Demon dealt as any Demon when an Engineer or Pit-Hag could have remade it;
a Pukka's victim that died unseen, brought back the same night by a Professor.
Most generated puzzles end "several": a game says much less than a puzzle.

## LLM players (`llm_games/`)

`run_games.py` runs 11-player Sects & Violets games with one headless Claude Code session per seat (`claude -p`, no
tools). Each player gets the neutral rules sheet `player_rules.md` and only what its seat would see or hear; the
program relays messages and runs talk rounds, whispers, nominations and votes. The Storyteller is either another
session (`--st-model`, prompted with `storyteller_rules.md`) or someone outside the program answering through a
folder of request files (`--st-queue`). `sonnet11/` has ten games' full logs; `gameA.md` and `gameB.md` are two
earlier 7-player games (their rules sheet is `rules.md`). What happened in them is in [FINDINGS.md](FINDINGS.md).

```bash
python llm_games/run_games.py --games 1 --out llm_games/new --workdir /tmp/llm_games   # needs the claude CLI
```

## The Werewolf simulator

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

### Information flow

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

### Parameters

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

### Layout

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

### Highlights (defaults, 500 games per cell, ±4%)

Full tables are in [results/RESULTS.md](results/RESULTS.md). Read the caveats below first.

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

### Known issues & caveats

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

### Not modeled yet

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
