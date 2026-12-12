# Blood on the Clocktower simulator

[Blood on the Clocktower](https://bloodontheclocktower.com/) (BotC) is a social deduction game, like Werewolf or
Mafia: a hidden evil team (a Demon and its Minions) kills at night, and the good town executes a suspect each day.
Unlike Werewolf, every player has a character with an ability (most of them give the town information), the dead
keep talking and get one last vote, and a Storyteller runs the game, deciding, for example, what false information a
poisoned or drunk player sees.

This repository simulates it: it plays thousands of games of any script (set of characters) and reports who wins and
why. Every official character is implemented with its rules and jinxes. Each simulated player keeps its own notebook of
what it saw and heard, and reasons over every possible evil team and over hypothetical Grimoires (the Storyteller's
record of who is what) consistent with it; players claim, bluff, whisper and vote. The Storyteller makes its
judgment calls to keep the game close. An exact solver handles BotC logic puzzles.

The simulated players are code, not LLMs, because LLMs play BotC badly: [llm_games/](llm_games/) has twelve Sects &
Violets games played by LLM agents, and both teams made beginner errors in every one. The code itself was written
almost entirely by an LLM (Claude, in Claude Code). [FINDINGS.md](FINDINGS.md) reports how the simulated games compare
with real tables, how the LLM agents played, and what the LLM got right and wrong while building the simulator.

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

## What it finds

Good's win rate, 11 players, 400 games per script (± one standard error):

| Script | Good wins | Executions that hit the Demon |
|---|---|---|
| Trouble Brewing | 61.5% ± 2.4 | 14.4% |
| Sects & Violets | 58.2% ± 2.5 | 15.5% |
| Bad Moon Rising | 54.2% ± 2.5 | 18.5% |
| No abilities at all | 52.8% ± 2.5 | 14.6% |

Real tables run close to 50%. [FINDINGS.md](FINDINGS.md) has how each script's games end, policy experiments (what
happens if the town never executes a dead player, or spends ghost votes freely), replayable game moments, and what the
LLM that wrote this got right and wrong.

A `--verbose` game reads like this (Trouble Brewing, 8 players, `--seed 1008 --uncalibrated`):

```
Day 3  (alive: 4, evil alive: 2)
  Room's demon suspects: P8 63%, P4 28%, P6 6%
  No execution.
Night 4
  The Imp attacks P8(Imp, new).
  P8 dies (killed in the night).
  P4(Imp) becomes the Imp.
Day 4  (alive: 3, evil alive: 1)
  Room's demon suspects: P4 65%, P2 28%, P6 7%
  P4(Imp) nominates P2(Recluse): 1 votes (need 2) - fails
  P2(Recluse) nominates P4(Imp): 6 votes (need 2) - on the block
  P4 dies (execution).
  good wins (demon dead).
```

## How it works

- **One engine sees the truth.** Everything a player says goes through it, and it delivers each thing only to the
  players who would hear it at a real table: public claims and votes to everyone, a whisper to one player, night
  information to its owner.
- **Each player keeps a notebook** of what it saw and heard, and its beliefs come only from that notebook.
- **Players reason over whole hypothetical Grimoires** (the Storyteller's record of who is what): every possible evil
  team, and sampled deals of characters, drunks and hidden night events consistent with the setup rules. Each claim,
  result, death and vote is checked against each Grimoire by the characters' own rules.
- **Nobody's word is taken as true.** How much a claim, a result or a vote counts is measured: the simulator plays
  sample games of the same setup, counts how often each kind of player does each thing, and uses those rates.
- **Both teams play strategies drawn from real play:** good players hide valuable characters early and bait the
  Demon; evil shares one story of fake results, frames good players and protects its Demon; the town saves ghost votes
  and plays parity in the endgame.
- **The Storyteller** makes every discretionary call (who's the Drunk, what a poisoned player sees, registrations), to
  keep the game close.
- **An exact solver** (`botc/solver.py`) enumerates every deal and every hidden choice to solve BotC logic puzzles; it
  solves all ten stored puzzles to their published answers.

The full design, simplifications, and measurements are in [docs/botc.md](docs/botc.md).

**Scripts** (`--script`): `trouble_brewing` (the default), `bad_moon_rising`, `sects_and_violets`, `midnight_oasis`,
twelve popular community scripts from botcscripts.com, `fall_of_rome` (a published homebrew), `extras` (official
characters on no other script here), and `none` (no abilities at all). All 139 official characters and every jinx
between them are implemented; [docs/botc.md](docs/botc.md) lists what's simplified for each.

## What's here

| path | what it is |
|---|---|
| `botc/` | the simulator: engine, characters (one class each), players' reasoning, Storyteller, exact solver |
| `botc/data/` | official character data and jinxes; design notes (`notes/principles.md`, one note per character, `notes/user_rulings.md`: rulings and observations of real play) |
| `docs/botc.md` | how the simulator works, in detail |
| `tests/` | rules, reasoning, leak and regression tests; `tests/puzzles/`: ten logic puzzles with their published answers |
| `equilibrium.py` | which evil strategy settings the town can detect, and which pay off |
| `llm_games/` | twelve Sects & Violets games played by LLM agents with no simulator: harness, rules sheets, full logs |
| `werewolf/`, `experiments.py`, `results/` | the simpler Werewolf simulator this grew from ([werewolf/README.md](werewolf/README.md)) |
| `FINDINGS.md` | results, how the LLM agents played, and what the LLM that wrote this did well and badly |

## LLM players (`llm_games/`)

`run_games.py` runs 11-player Sects & Violets games with one headless Claude Code session per seat (`claude -p`, no
tools). Each player gets the neutral rules sheet `player_rules.md` and only what its seat would see or hear; the
program relays messages and runs talk rounds, whispers, nominations and votes. The Storyteller is either another
session (`--st-model`, prompted with `storyteller_rules.md`) or someone outside the program answering through a
folder of request files (`--st-queue`). `sonnet11/` has ten games' full logs; `gameA.md` and `gameB.md` are two
earlier 7-player games (their rules sheet is `rules.md`). How they played is in [FINDINGS.md](FINDINGS.md).

```bash
python llm_games/run_games.py --games 1 --out llm_games/new --workdir /tmp/llm_games   # needs the claude CLI
```

## Limitations

- The simulated players are probabilistic reasoners: far better than people at tracking information, far worse at
  reading people. Bad Moon Rising, which real tables play largely on social reads, is where they do worst.
- Win rates are a model, not a forecast; compare settings within the simulator rather than against real tables.
- Some rare situations are outside the players' hypotheses, and some characters are simplified; see
  [docs/botc.md](docs/botc.md).
