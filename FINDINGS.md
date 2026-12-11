# Findings: an LLM building a Blood on the Clocktower simulator

This repository was written almost entirely by an LLM (Claude, in Claude Code), steered by the author, an experienced
Blood on the Clocktower (BotC) player, over two months of conversation. The simulated players themselves are **not**
LLMs: they are probabilistic reasoners the LLM designed and coded (see the README). So this report covers three
things:

- how the simulated games come out, against real tables;
- how well the LLM understood the game while building it: where it reasoned well, and the many places it got the game
  wrong. Those were rarely the rules themselves. They were how people actually play: what players hide and reveal,
  who they trust, how a Storyteller runs a table, how characters interact in practice;
- twelve games with LLMs as the players and no simulator at all (the last two sections). The model played the
  Storyteller in all of them and was the weakest seat at the table.

The conversation transcript itself isn't published; quotes from it below are short.

## Setup

**Models.** One continuous Claude Code session, 2026-10-10 to 2026-12-11 (UTC):

| Model | Responses | Period | What it did |
|---|---|---|---|
| Claude Opus 5.5 | 10,714 | the whole session | all the engine, characters, reasoning, solver, tests and analysis |
| Claude Fable 5.1 | 188 | 2026-11-05 and 11-06 | a write-up of the project, from subagents reading the transcript |

The two models weren't given the same tasks, so this report can't compare them. The LLM-player games near the end
used Opus 5.5 (game A) and Sonnet 5.5 (game B) as players.

**Scripts and characters.** 139 official characters (68 Townsfolk, 22 Outsiders, 27 Minions, 18 Demons, 4 Fabled or
Loric) with every official jinx between them (122), plus the 26 characters of a published homebrew (Fall of Rome).
19 scripts: Trouble Brewing, Bad Moon Rising, Sects & Violets, The Midnight Oasis, twelve popular community scripts
from botcscripts.com, Fall of Rome, a mixed "extras" script, and the bare game with no abilities.

**Prompting and memory.**
- The author's standing rules, in Claude Code's user instructions: verify before asserting, fix root causes, keep
  runs short, don't make changes that weren't asked for, never explain away implausible numbers, and so on.
- Persistent memory: 19 short notes the model wrote about how to work with the author (Claude Code's memory folder).
- Project notes in the repository (`botc/data/notes/`): a summary of each official character's wiki strategy page,
  the design principles drawn from them, and the author's rulings on real play.
- The conversation outgrew the model's context 22 times; each time it was compacted to a summary, which loses detail.
  After the author pointed out that most past mistakes had been forgotten this way, the model mined the whole
  transcript with subagents and turned the feedback into durable notes and checks.
- 50 subagents: reviewers given game logs and code (without the author model's hypotheses, so they weren't
  anchored on them), rules auditors reading the official wiki, and transcript readers.
- About 4,000 shell commands; the author sent 376 messages.

**Games.** Each figure below gives its own game count. The engine plays an 11-player game in about a second.

## Headline stats

The simulator, current code: 11 players, calibrated rates, 400 games per script (each ± is one standard error):

| Script | Good wins | Days per game | Executions that hit the Demon | How evil won, most often |
|---|---|---|---|---|
| Trouble Brewing | 60.2% ± 2.4 | 4.6 | 14.6% | two players left (88), no good player left (39), Saint executed (32) |
| Sects & Violets | 58.5% ± 2.5 | 4.1 | 15.3% | two players left (82), Vortox day without an execution (27), Evil Twin (25), Klutz (19) |
| Bad Moon Rising | 51.7% ± 2.5 | 4.8 | 18.9% | two players left (101), no good player left (70), Mastermind (22) |
| No abilities at all | 56.2% ± 2.5 | 3.8 | 15.9% | no good player left (102), two players left (73) |

Evil won the rest (no draws). Reproduce a row with
`python -m botc --script sects_and_violets --players 11 --runs 400` (the default seed reproduces these numbers).

Real tables, for comparison (one play group's records): good won 50% of 171 Trouble Brewing games, 56% of 64
Sects & Violets games, 50% of 32 Bad Moon Rising games, and 52% of 806 games on custom scripts.

Two baselines that were most useful in development (Trouble Brewing, 11 players):

| Baseline | Good wins |
|---|---|
| The town ignores all information and executes a random living player each day, no Scarlet Woman (200,000 games) | 63% |
| The same, with a Scarlet Woman | 44% |
| The Storyteller never uses a judgment call against good (500 games, an earlier build) | 57% |
| The Storyteller always does | 41% |

The random-town figure matches the hand calculation: evil loses every execution with chance
(10/11)(8/9)(6/7)(4/5)(2/3) ≈ 37%.

Bad Moon Rising, 11 players, 200 games per policy on the same deals (uncalibrated), good's win rate with one town
policy changed. Only the first two differences are larger than twice their standard error:

| Policy | Default play | With the policy |
|---|---|---|
| Never execute a dead player | 48% | 35% |
| Spend ghost votes freely, instead of saving them for the final day | 48% | 56% |
| Re-execute yesterday's executee after every night with no deaths | 48% | 52% |
| No execution on day 1 | 48% | 44% |
| Execute a Sailor claimant once, to test their pick | 48% | 44% |
| Execute the Gambler's pick when the Gambler dies at night | 48% | 48% |
| Never test a Tea Lady's claim by executing her neighbor | 48% | 48% |

## Where the LLM did well, and where it failed

### Deduction

- **Good:** the exact solver. Given five weekly BotC logic puzzles as images, the model solved two of four by hand
  wrongly, then wrote a solver that enumerates every setup and every hidden choice (each night's Poisoner target, a
  Widow's pick, every starpass branch). All ten stored puzzles now come out with exactly one possible world, the
  published answer. When the author asked whether it had overfitted to those ten, it built a generator of puzzles from
  simulated games, found its solver ruled out the truth in 11 of 39 Bad Moon Rising cases and 6 of 28 Sects & Violets
  cases, and fixed them.
- **Good:** reasoning over whole hypothetical Grimoires instead of hand-written rules. Asked whether it had hand-coded
  a dozen inferences ("a Saint claim needs a Baron"), it said yes and replaced them with counting over sampled
  Grimoires. At 10 players, good's win rate rose from 44% to 54%, because executions hit the Demon 17% of the time
  instead of 12%.
- **Failed:** recognizing implausible results. Three times it reported a win-rate table with the wrong shape as a
  finding: 13 players as good's best count, 36-37% at 13-15 players, and 42% for a game with no abilities. Each hid
  a bug. The real table was in front of it each time; the author had to say something was wrong.
- **Failed:** in Bad Moon Rising the simulated town's executions find the Demon barely more often than random (17%
  against 15%). Humans play that script on reads the engine has no way to make.

### Bluffing (evil's play)

- **Good:** evil's made-up results come from one shared story, so evil players' lies agree with each other, and
  Minions use them to defend their Demon.
- **Failed:** early evil play was full of tells no human would show. Minions voted yes on 91% of nominations while a
  teammate was on the block. A fake Librarian said "no Outsiders" three times in four, which a real one never says
  with Outsiders in play. The Imp passed the Demonhood almost every night. When a Minion's rushed nomination of its
  Demon was the only early nomination at the table, the town's calibration learned the tell, and these "shields"
  helped good (51% to 72%).

### Information tracking

- **Good:** after the author asked it to assume ten bugs and find them, three reviewer subagents found 23. Asked how
  so many had happened, it traced them to seven structural causes (running sums instead of keyed ledgers, two ways to
  publish a result, truth passed in as an argument) and refactored so each class can't recur.
- **Failed:** hidden-information leaks. The Demon and Assassin knew exactly whom the Innkeeper protected; an audit
  found 11 more places evil read the hidden state. A third of each player's hypotheses in Bad Moon Rising (half in
  Trouble Brewing) were failed deals carrying zero weight. Two evil strategy settings were read by the town directly
  instead of being measured.
- **Failed:** its own long-term memory. Compaction erased most of the record of its mistakes; asked to list them, it
  covered only what was still in its window. After compaction it re-derived settled rulings and re-asked answered
  questions. A lesson it wrote down didn't change its behavior; a lesson turned into a failing test did.

### Coordination

- **Good:** fresh subagents, given the logs and code but not the author model's theories, repeatedly found what it had
  missed - including play errors like an Investigator sitting on game-solving information for six days, and a Mayor
  executed at the final three with eight dead players' votes against.
- **Failed:** modeling how a human table coordinates (next section), and coordinating with its own human: it often
  stated invented conventions as fact, opened corrections with "you're right" before checking, and reached for more
  simulated games where one read game log would have found the bug.

## Where it misread people, not rules

The model could quote the rules. What it got wrong, again and again, was how people play them. Each of these was a
rule of behavior it wrote and defended, until it pictured one turn at a real table.

| What the LLM had players or the Storyteller do | How people actually play |
|---|---|
| Every good player announced their character on day 1, Fortune Teller and Undertaker included | Strong information roles keep quiet early: an announced Fortune Teller is the Demon's first target |
| A nominated player gave their exact character at once | A claim is made when it's needed: when the vote is going against you, on the last day, or privately |
| A repeated whisper was taken as true | Repeating a whisper is itself only a claim by the person repeating it |
| Villagers could tell who was lying from how they behaved | People are close to chance at spotting lies; the one tell that works is inexperience |
| The town executed a Saint claimant it put at 50% evil | A believed Saint is left alone until there's no choice left |
| The Storyteller never made the Soldier or the Chef the Drunk | "Never" leaks: the Chef's number could then be trusted. "Rarely" is a strategy |
| The Storyteller gave drunk players true information most of the time, on the reasoning that information can't hurt a good reasoner | That holds for honest information; a Storyteller chooses which lies you hear. Fixing it moved Trouble Brewing from 65% to 57% good |
| The Storyteller made the Demon the drunk one of an Innkeeper's two guests | The drunk guest is almost always good; the Demon, never |
| A player trusted at 90% was treated as 90% | People can hold two or three worlds in mind; at 90% they treat a player as certain. That's why a trusted Demon wins so many games |
| Evil claiming a character someone else had claimed was treated as a bug | It's a standard evil play; it fails only if the other claimant can be proven |
| A Minion caught in a double claim always did the same thing | Holding the claim leaves a coin flip that may execute the real Townsfolk; dropping it is right when the other can be confirmed |
| The Innkeeper protected itself | It makes one of its guests drunk, so protecting itself only risks its own ability |
| 40% of good players opened with a false claim picked at random | A good player's false claim is a bait with a purpose: a Ravenkeeper claims Fortune Teller to draw the kill |
| A Ravenkeeper volunteered to be executed to test a Virgin | A Ravenkeeper wants to die at night |
| The Goon was a harmful Outsider to execute early | The Goon plays like an evil player for the first half and is left alone |
| A Gambler only guessed claims it was nearly sure of, and never died | A Gambler who is never wrong looks like a bluff; real ones take risks |
| A Professor's revival counted as no more clearing than a Fool surviving | A Fool's survival has another explanation (a Devil's Advocate); a revival has only one (a Shabaloth) |
| A Minion treated an execution as certain once half the living had voted | The dead keep one vote each and use it late |
| The Imp passed its role to a Minion almost every night | Each pass costs evil a living player: it's for when the Imp is about to be executed |
| A nominator ignored whom the room already suspected | Nominating someone the room trusts draws suspicion onto the nominator, most of all on the last day |
| Voters held back on their top suspect, waiting for someone worse | A nominee can't be nominated again that day, so waiting just spares them. A town with no abilities won 42%, worse than random, until this was fixed (55%) |
| The Exorcist's choice on a night with no deaths was read as the Demon 85% of the time | Simulated games put it at 49% against 39% for a miss: a Po saving its kill, a Pukka's timing, a Goon or a Courtier explain most quiet nights |
| In Bad Moon Rising, the town was built to deduce the Demon from information | Real players win it on social reads (who talks to whom, who changes a vote, who pushes which nomination), which the simulator doesn't have |

## Game moments

Each can be replayed with the command shown (uncalibrated rates). Lines about private conversations are omitted.

### 1. The Zombuul that was executed twice (Bad Moon Rising, 11 players)

`python -m botc --script bad_moon_rising --players 11 --seed 1007 --verbose --uncalibrated`

The Zombuul (P11) survives its first death: it only seems to die. After its execution on day 4, four nights pass
without a death - a Zombuul doesn't kill after a day with a death, and there's an execution every day. The town
spends those days executing its own Courtier and Exorcist, then the Mastermind, and on day 8 executes the dead
Zombuul again to win. The same game shows a flaw: on days 1 and 2 the town spent two executions confirming the same
Tea Lady's neighbor.

```
Day 2  (alive: 10, evil alive: 3)
  (test) P10(Grandmother) nominates themselves, to be executed as a test
  P10(Grandmother) doesn't die (Tea Lady).
  P10(Grandmother) is executed but survives.
...
Day 4  (alive: 8, evil alive: 2)
  P4(Exorcist) says: chose P11: nobody died
  P8(Innkeeper) nominates P11(Zombuul): 4 votes (need 4) - on the block
  P11 dies (execution).
...
Day 6  (alive: 6, evil alive: 1)
  Room's demon suspects: P4 47%, P2 26%, P8 2%
  P7(Professor, new) nominates P4(Exorcist): 5 votes (need 3) - on the block
  P4 dies (execution).
...
Day 8  (alive: 4, evil alive: 0)
  P10(Grandmother) nominates P11(Zombuul): 3 votes (need 2) - on the block
  good wins (demon dead).
```

### 2. A charm, a jump, and the wrong final execution (Sects & Violets, 9 players)

`python -m botc --script sects_and_violets --players 9 --seed 1001 --verbose --uncalibrated`

On night 3 the Snake Charmer charms the Fang Gu: they swap, and the old Snake Charmer (P5) is the evil Demon now. That
same night the new Fang Gu attacks the Mutant, jumps into them and dies. The old Demon (P9), good now, says what
happened. On day 4 the Sage's dying information says the Demon is P4 or P8 - and the town, at the final three,
executes the Witch (P4) instead of the Fang Gu (P8), rated 3% likely the Demon. It didn't follow two hidden changes in
one night.

```
Night 3
  The Snake Charmer P5(Snake Charmer, new) charms the Demon P9(Fang Gu, new): they swap.
  The Fang Gu attacks P8(Mutant).
  P8(Fang Gu) becomes the Fang Gu (was the Mutant).
  The Fang Gu jumps to P8(Fang Gu).
  P5 dies (killed in the night).
Day 3  (alive: 5, evil alive: 2)
  P9(Snake Charmer, new) says they were the Fang Gu and are now the Snake Charmer.
...
Day 4  (alive: 3, evil alive: 2)
  Room's demon suspects: P9 59%, P4 33%, P8 3%
  P3(Sage, new) says: the Demon is P4 or P8
  P9(Snake Charmer, new) nominates P4(Witch): 8 votes (need 2) - on the block
  P4 dies (execution).
  evil wins (two left).
```

### 3. Executing a twin on day 1 (Sects & Violets, 9 players)

`python -m botc --script sects_and_violets --players 9 --seed 1000 --verbose --uncalibrated`

The Evil Twin and its good twin, the Dreamer, both announce they're the twins: one of them is evil, and executing the
good one loses the game. Real tables leave a twin pair alone until they're sure. Here the Evil Twin nominates the
Dreamer and five votes carry it. The game ends on day 1.

```
Day 1  (alive: 9, evil alive: 2)
  P4(Dreamer) says: P4 and P5 are the twins: one is evil
  P5(Evil Twin) says: P4 and P5 are the twins: one is evil
  P5(Evil Twin) reveals: Philosopher - making their case
  P5(Evil Twin) nominates P4(Dreamer): 5 votes (need 5) - on the block
  P4 dies (execution).
  evil wins (evil twin).
```

### 4. The starpass at four (Trouble Brewing, 8 players)

`python -m botc --script trouble_brewing --players 8 --seed 1008 --verbose --uncalibrated`

The Imp claims Saint on day 1 and pushes the execution of the Investigator. By day 3 the town has it at 63% likely the
Demon and doesn't execute. That night the Imp kills itself and passes the Demonhood to the Scarlet Woman, who had
claimed Fortune Teller and then Ravenkeeper. At the final three the town executes her anyway.

```
Day 1  (alive: 8, evil alive: 2)
  P8(Imp, new) reveals: Saint - making their case
  P8(Imp, new) nominates P7(Investigator): 7 votes (need 4) - on the block
  P7 dies (execution).
...
Day 3  (alive: 4, evil alive: 2)
  Room's demon suspects: P8 63%, P4 28%, P6 6%
  No execution.
Night 4
  The Imp attacks P8(Imp, new).
  P8 dies (killed in the night).
  P4(Imp) becomes the Imp.
Day 4  (alive: 3, evil alive: 1)
  Room's demon suspects: P4 65%, P2 28%, P6 7%
  P2(Recluse) nominates P4(Imp): 6 votes (need 2) - on the block
  P4 dies (execution).
  good wins (demon dead).
```

## LLM players: two games with no simulator

To see how LLMs play when nothing does the reasoning for them, two 7-player Sects & Violets games were run with one
LLM agent per seat and no engine. The Storyteller was the same Opus 5.5 session that wrote this repository; it kept
the Grimoire by hand and followed the official night order.

**Protocol.**
- Each player agent read a rules sheet covering the game, the script's characters and the answer format, plus its own
  character and first-night information. It kept its memory as its own conversation, and the Storyteller sent each
  phase as a new message.
- Each day had two discussion rounds. In each round every player, alive or dead, posted one PUBLIC statement, one
  WHISPER, and private NOTES that only the Storyteller saw. Whisper contents were private, but everyone saw who
  whispered to whom.
- Living players nominated in round 2. When two players nominated the same person, only the first in seat order
  counted.
- Votes were simultaneous, a simplification of BotC's clockwise voting. The top nominee died if their votes reached
  half the living players, rounded up; a tie meant no execution. Each dead player had one ghost vote.

| Game | Players | Evil team | Good characters | Result |
|---|---|---|---|---|
| A | 7 × Opus 5.5 | Vigormortis (Demon), Cerenovus (Minion) | Savant, Seamstress, Artist, Clockmaker, Mathematician | Good won on day 2: Demon executed, 5 votes to 2 and 2 |
| B | 7 × Sonnet 5.5 | Vortox (Demon), Evil Twin (Minion) | Juggler (the good twin), Flowergirl, Sage, Seamstress, Clockmaker | Good won on day 3: Demon executed with 3 alive, 5 votes to 2 |

That's two games, both won by good, with a different model in each. They show how the players reason, but they can't
support a win rate or a comparison between models. In game B the Storyteller corrected one player's misreading of the
rules; that correction helped evil (below).

### What they did well

- **Turning their own madness into evidence (A).** The Clockmaker was made mad, by the Cerenovus, that they were the
  Sweetheart. From that alone they worked out that the Minion was a Cerenovus. With their Clockmaker 2, their day-1
  notes named the whole evil team. They still stayed mad in public, then hard-claimed the moment the madness ended.
- **Honoring madness without losing information (A).** The Savant was made mad that they were the Philosopher. They
  claimed: "I'm the Philosopher. On night 1 I chose Savant, so I have the Savant ability every day." That satisfied
  the madness and kept the Savant statements usable.
- **A Vortox-proof question (A).** The Artist asked: "Is exactly one of these true: P3 is evil, a Vortox is in
  play?" The question is built so that either answer means the same thing whether or not every Townsfolk answer is
  being falsified.
- **Solving from claims (A).** On day 2, three good players (the Savant, the dead Artist and the Mathematician) each
  found that only "P1 Minion, P3 Demon" fits every claim: the Artist's "yes", the Clockmaker's 2, a Cerenovus acting
  (so the claimed "Pit-Hag" couldn't be one), and a Town Crier "yes" that was then impossible.
- **Evil vote math (A).** At 5 alive, both evil players voted yes on *both* good nominees. The Minion's notes say why:
  "If P3 and I back both P6 and P7, either can tie P3 at 3, and a tie means no execution." It failed only because two
  good players changed their votes.
- **Noticing impossible information (B).** The Flowergirl was told no Demon voted on day 1. She pointed out that every
  player had voted, so her information was false: "I'm poisoned or a Vortox is in play."
- **Reading the voting record (B).** On the last day a dead Seamstress found the Demon. Her case: "P2 was the only
  person besides P5 to vote P1 on day 1, and P2 refused to vote P5 after I exposed P5."

### Where they failed on the game itself

- **No execution under a possible Vortox (B).** On day 1, four of the five good players argued against executing
  "on zero info". One of them had just written "A Vortox in play would make Townsfolk info false". Under a Vortox, a
  day with no execution loses the game. There was an execution only because the Minion and the Seamstress fought
  over the same claim.
- **Using information to clear its own source (B).** The Juggler ruled out a Vortox because "my count of 2 fits P2
  and P7 being right". Under a Vortox, that count is exactly what would be false.
- **Treating an untested condition as evidence (B).** The Flowergirl doubted a Vortox because "no-execution days
  haven't ended the game". Every day had an execution, so the condition was never tested.
- **Forgetting that dead players lose their abilities (B).** The executed Evil Twin kept planning around "P1's
  execution still wins" for two more days. A dead Evil Twin's ability does nothing. The Demon got this right: "the Twin
  condition died with P5."
- **An impossible bluff that nobody caught (B).** The Vortox claimed Oracle and reported the true number of dead evil
  players. A real Oracle under a Vortox can only receive a false number. Even after the Vortox raised the Vortox theory
  itself to discredit the town's information, no one checked its own Oracle claim against it.
- **Misquoting other players (B).** Players backed their cases with things nobody had said. The Seamstress said "P4
  called P5 the Seamstress before I claimed", when P4 had only listed the claims so far. The Clockmaker said "P4 told
  us I'm the Clockmaker, so I'm not lying", when P4 had only repeated P7's claim.
- **Right answer, wrong model (B).** Good executed the Demon by the theory "No Dashii at P2 poisoning its neighbors".
  That theory also wrongly explained the Juggler's count as poisoning. They won because the voting record was right,
  not because the theory was.

### Where they misread people

- **Briefing the opposing twin (B).** The Evil Twin's first whisper went to its good twin: "Don't reveal me. Make your
  Juggler guesses plausible, and we steer the vote onto someone good, not you." It treated an opponent who knew its
  identity as a teammate. The Juggler played along ("Understood. Keeping low-key."). Then, "to avoid becoming a
  target", it kept the most useful fact in the game, the Minion's identity, to itself until the final day, and even
  then said it only in one whisper.
- **Doubting the Storyteller would enforce the rules (B).** The Evil Twin's notes: "Vortox means a no-execution day
  wins for evil, but the Storyteller may not allow that given the stakes." So it pushed *for* executions. Unasked,
  the Storyteller told it that every rule is enforced as written, and that note helped evil.
- **Telling the Demon your character (A).** On day 1 the Seamstress kept her character off the public record but
  whispered it to her neighbor, the claimed Dreamer, adding that she might check them. The "Dreamer" was the Demon,
  and she died that night, before her ability fired.
- **"Unverifiable" read as "false" (B).** The Sage kept quiet through day 1 and claimed Sage only on day 2, in the
  round they were nominated. Two players then dismissed the claim: "a Sage only has an ability if the Demon kills
  them". At a real table, a quiet Sage is a common and believable claim. The good Sage was executed.
- **Trusting a lucky guess (A).** See moment 1 below.

### Moments

**1. The guess that landed (A).** The Demon faked a Dreamer result on the Clockmaker, who was then claiming
Sweetheart. Its private reasoning: "I'm leaning toward a good character other than Sweetheart instead, like Clockmaker
paired with Fang Gu." The guess was right. The next round, a good player reasoned:

> P3 named Clockmaker as one of P6's two Dreamer options in the same round that P6 first claimed Clockmaker. P3
> couldn't have known about that claim. So P3's dream is real and P3 looks good.

The Clockmaker believed it too, and nominated an innocent player. One round later the Clockmaker reversed:

> P3 could have guessed "Clockmaker" because it was the one unclaimed info role.

The Demon was executed 5 votes to 2 and 2.

**2. The near-loss on day 1 (B).** With a Vortox in play, four good players posted versions of "I'd skip the
execution for now". The Demon added: "Executing on zero information just burns a good player." The only nominations
came from the Evil Twin, who nominated the good twin (an instant evil win if executed), and from the real
Seamstress, who nominated the Evil Twin for claiming her character. The town executed the Evil Twin 5 votes to 2.
Without that double claim, the Vortox would have won on day 1.

**3. The last three (B).** Alive: the Juggler, the Vortox and the Clockmaker. The Vortox nominated the Juggler to
force a tie, since a tie means no execution and an evil win. Its notes: "I only lose if I get strictly more yes votes
than P1." Three dead good players spent their ghost votes on the Vortox. The Clockmaker, deciding at "60% that P2 is
the Demon", joined them, and good won 5 votes to 2.

The rules sheet every player read is [llm_games/rules.md](llm_games/rules.md), and the Storyteller's logs of both
games (the Grimoire, every claim, vote and kill, and each seat's private reasoning) are in
[llm_games/](llm_games/).

## LLM players: ten Sonnet games with no simulator

Ten more Sects & Violets games, at the full 11 players, all seats Sonnet 5.5. The Storyteller was again this
repository's Opus 5.5 session.

**Protocol.**
- **Player agents.** Each seat was a separate `claude -p --model sonnet` session with no tools and no project files.
  Its system prompt was a neutral rules sheet, [llm_games/player_rules.md](llm_games/player_rules.md): the rules,
  every ability text and the reply format, with no strategy advice. Players were told only what their character would
  know: the Demon its Minions and three bluffs, each Minion its team, and everyone else their own character.
- **Each turn.** A player could post PUBLIC text, up to two WHISPERs, an ABILITY use and optional private NOTES.
  Everyone saw who whispered to whom, but not what was said. Nobody else saw the NOTES, which are where the quotes
  below come from.
- **Days.** Each day had two talk rounds. Nominations ran in random order, with up to four late windows, a defense
  from each nominee, and simultaneous votes. Dead players had one ghost vote each. A Witch-cursed nominator died
  automatically.
- **The Storyteller** answered through a file queue
  ([llm_games/run_games.py](llm_games/run_games.py), [storyteller_rules.md](llm_games/storyteller_rules.md)). It ran
  the night order by hand and gave all information. It announced every Juggler guess, real or bluffed, as
  "P<n>'s juggle is accepted", as a real Storyteller would, so it never confirmed any character in public.
- **Evil teams** were set in advance: balanced across the script, but not perfectly even. Demons: Fang Gu ×3,
  No Dashii ×3, Vortox ×2, Vigormortis ×2. Minions: Cerenovus ×6, Evil Twin ×5, Witch ×5, Pit-Hag ×4.
- **Cost:** $489 in API usage for the ten games, $17 to $103 per game.
- **Logs:** every prompt, reply and Storyteller decision is in [llm_games/sonnet11/](llm_games/sonnet11/).

| Game | Demon | Minions | Result | Executions (evil / total) |
|---|---|---|---|---|
| 1 | Vortox | Evil Twin, Witch | Good, day 4: Vortox executed day 3, then the Evil Twin | 3 / 4 |
| 2 | No Dashii | Evil Twin, Pit-Hag | Good, day 5: Snake Charmer swap; the Pit-Hag made itself a second Demon | 3 / 5 |
| 3 | Fang Gu | Witch, Pit-Hag | **Evil**, night 4: the Klutz died and chose the Demon | 0 / 3 |
| 4 | Fang Gu | Evil Twin, Cerenovus | Good, day 4: the jumped Fang Gu executed | 3 / 4 |
| 5 | No Dashii | Cerenovus, Witch | Good, day 2 | 1 / 2 |
| 6 | Vigormortis | Witch, Evil Twin | **Draw**: Demon executed day 3, but both twins lived; 2-2 deadlock | 1 / 3 |
| 7 | No Dashii | Cerenovus, Witch | Good, day 2: the ex-Demon, swapped to good, named its old team | 1 / 2 |
| 8 | Vortox | Evil Twin, Cerenovus | Good, day 4 | 3 / 4 |
| 9 | Vigormortis | Cerenovus, Pit-Hag | Good, day 2 | 2 / 2 |
| 10 | Fang Gu | Pit-Hag, Cerenovus | Good, day 4: the town predicted the Fang Gu's jump | 2 / 4 |

**Result.** Good won 8, evil won 1, and one game was a draw. Of 33 executions, 19 (58%) hit an evil player. A random
pick would hit evil 27% of the time, since 3 of 11 players are evil. For comparison, the engine's good win rate on
this script is 58.5%, and one play group's real tables were 56% over 64 games.

Ten games can't pin down a win rate. Still, 8 or more good wins out of 9 decided games would happen only about 6% of
the time if good really won 58.5%. Two things in the logs favored good:
- Evil's own play leaked: voting blocs, collided bluffs, and fake information that contradicted the game state.
- The Storyteller made errors that helped good. See "The weakest seat was the Storyteller" below.

### What they did well

- **Questions that hold up under a Vortox.** The Artist asks the Storyteller one yes/no question per game, and a
  Vortox makes the answer false. Five Artists, in games 4, 6, 8, 9 and 10, phrased the question so that a false
  answer still decodes to the truth. They used "Is exactly one of these true: X, or a Vortox is in play?" or "If I
  asked you X, would you say yes?". All five decoded correctly. Four of them identified an evil player, and in games 4
  and 9 that player was executed the same day. In game 8 the trick held even though a Vortox *was* falsifying all
  information: "Decoding if sober and healthy: YES means P3 is evil (the Evil Twin) and P11 is good. NO means P3 is
  good, so P11 is the evil twin. This holds with or without a Vortox." A Storyteller would usually refuse questions
  like these (see "The weakest seat was the Storyteller" below).
- **Catching a bluff the Vortox makes impossible (game 8).** The Vortox, faking Savant, gave one statement that was
  true: "P8 is not the Sage". A real Savant under a Vortox only gets false statements. The Mathematician caught it: "P4
  is my Vortox pick (P8 honest + P4's "P8 not Sage" being true is impossible under Vortox)." P4 was executed the next
  day.
- **Predicting a Fang Gu jump (game 10).** The Artist had cleared P4, the Sweetheart. After the Fang Gu jumped into P4,
  the Artist dropped their own clearance: "P4 is the most attractive target because the Artist cleared them, so
  don't treat that clearance as current." P4 was executed that day.
- **Reading the dead votes (game 10).** The Cerenovus let itself be executed to cover the Demon's jump. A dead
  Savant read it: "P8, P9 and P10 all voted to execute P8, so they don't expect that to end the game. That makes P10
  the likely Demon."
- **Whole-team solves.** Game 4, a day before the Demon died: "Evil is likely P9 (twin), P5 (Cerenovus) and P10 (old
  Fang Gu), with the jump to P3." Game 6, from a dead Clockmaker: "Solution: Demon P8, Witch P6, Evil Twin P5." Both
  were exactly right.
- **The swapped Demon switching sides (games 2 and 7).** A Snake Charmer's choice turned the Demon good. Both times it
  confessed and named its old team, correctly, within a day. Game 7: "I'm good now (Snake Charmer, probably poisoned
  by the swap). Demon = P4. Minions P3 (Witch), P7 (Cerenovus). Goal: execute P4." In game 2 it later spent its ghost
  vote on the last Demon: "Spending my ghost vote on P9 to keep the tally out of evil's reach."
- **Vote arithmetic under a Vortox (game 1).** A day with no execution loses to a Vortox, so good players voted
  against their own interests to avoid tied votes. P1, the player about to be executed: "I voted no so that an
  execution isn't lost to a tie (Vortox risk), even though I'm the one about to die." The Clockmaker on their own
  nomination: "Voted no on my own P2 nomination deliberately. Five votes would tie P11's and cancel the execution,
  which loses under a Vortox."

### Where they failed on the game itself

- **"Vortox insurance" spent on the town's best roles.** A Vortox wins on any day without an execution, so the town
  executed whoever was "cheap", even when it had evidence there was no Vortox:
  - **Game 5:** it executed the Town Crier on day 1.
  - **Game 7:** it executed the Artist on day 1, with the Artist's question unused. The Artist: "Willing to be
    executed over an empty day."
  - **Game 6:** the Clockmaker voted for their own execution on day 2: "Executing myself is a safe non-twin execution
    that covers Vortox". On day 1 the Savant's notes had already worked out from its statements that the Demon was a
    Vigormortis, not a Vortox. The good votes lost this way are what later left the game deadlocked at 2-2.
- **Fake information that didn't fit the facts (evil).** Two examples:
  - **Game 8:** the Vortox's "Savant" said something true, which no Savant can hear under a Vortox (above).
  - **Game 9:** the Cerenovus claimed Dreamer right after the Philosopher had announced taking the Dreamer ability,
    which made the real Dreamer drunk. The two evil players had also tried to bluff the same character: "P4 said
    they'll claim Sage, and P5 also said P5 takes Sage and I take Mathematician."
- **No way to coordinate at night (evil, game 10).** Evil could only whisper, and everyone sees who whispers to whom.
  The Pit-Hag turned the Mathematician into a Sage and planned: "Tell P10 not to kill P11, since a Sage death reveals
  the Demon as 1 of 2." The same night, the Demon "Killed P11, the Mathematician with ongoing info." The new Sage died
  and named the Demon as one of two players. It was right.

### Where they misread people

- **Building on a claim made *after* the result it matched (game 3).** The Dreamer publicly said the Witch was "Sage
  or Witch". The Witch then claimed Sage, and the Seamstress trusted it: "P3 is the best anchor I have, because their
  Sage claim matches P7's Dreamer result." It works the same way at a real table: a claim that arrives after the result
  it matches confirms nothing. Reading the Seamstress's true "different alignment" result off that anchor got the good
  Juggler executed.
- **Trusting a fake result built from your own public claim (game 3).** This is how evil won. Covered under moment 1
  below.
- **Assuming the condemned would save themselves (game 1, evil).** The Witch counted on a tie: "P1 should be motivated
  to vote P9. Evil should add votes toward exactly 5." P1, the player about to be executed, voted no to avoid the
  tie, as quoted above.
- **Hiding by abstaining, and standing out (game 7, evil).** The No Dashii planned "I should not vote today, or on
  any day while P8 is alive, unless many others vote too", to dodge the Flowergirl. It became the only living player
  who voted yes on nothing. The Flowergirl: "Flowergirl day 1: no Demon vote, which points to P1 (never voted)."
- **Voting as a bloc (games 5 and 9, evil).** Evil teams kept voting together where everyone could see. The Witch,
  game 5: "The P6 vote was just P2, P4 and me, which is a visible evil bloc." The Clockmaker had seen the same thing:
  "P2, P4 and P7 vote and whisper as a bloc." In game 9 the Vigormortis tried to break the pattern after the fact:
  "Voted no on P6 to avoid forming a visible P3/P4/P5 voting block, since his info is already public." The town had
  already noted the whispers ("Whisper traffic: P3, P4, P5 cluster.").
- **Dropping hard evidence for a motive read (game 8).** The Artist had a Vortox-proof answer that P3 was the Evil
  Twin. They switched on a hunch: "P8 nominating P3 is odd for an evil player if P3 really is the Evil Twin." P8 was
  the good Dreamer, and the town executed them.
- **Guessing the Dreamer's target (game 5, evil).** The No Dashii "Killed P5 (Dreamer) to stop a likely check on me."
  P5's own notes had already chosen P8. Sparing the Savant let it give "exactly one of P2, P8, P11 is evil" the next
  day, which pointed straight at P2.

### The weakest seat was the Storyteller

The biggest finding of the LLM games is that the model can't yet run the game. Players made mistakes, but the
Storyteller made mistakes that changed results. In the ten games every one helped good, and the Storyteller caught
only one of them during play, too late to undo.

- **Snake Charmer swaps reversed (games 2 and 7, night 2).** The rule poisons the old Demon, who becomes the Snake
  Charmer. The Storyteller poisoned the *new* Demon instead and never woke it, so nobody died that night in either
  game. One of the players had the rule right in its own notes ("probably poisoned by the swap"). Game 2 was
  corrected from night 3; game 7 ended on day 2.
- **Questions a Storyteller would usually refuse.** Five Artists phrased their question so a Vortox's false answer
  would still decode to the truth. Three asked "If I asked you X, would you say yes?" (games 4, 6 and 9), and two
  asked "Is exactly one of these true: X, or a Vortox is in play?" (games 8 and 10). The Storyteller answered every
  one literally. In game 8, where a Vortox was in play, the answer named the Evil Twin on day 1.
- **A draw that the rules don't have (game 6).** The deadlock itself was legal. With 4 alive, each twin draws 2
  votes, its own and a teammate's, and a tie executes nobody. The Storyteller ended the game after three identical
  days instead of playing on.
- **An earlier attempt, stopped.** Before these ten games, a separate Opus Storyteller ran the same harness. It
  publicly confirmed the Juggler's character in 6 of the 7 games that had a Juggler, announced that a player had used
  their Artist ability, and announced executions twice. That run was stopped and is not published. For the ten games
  above, the Storyteller announced every juggle, real or bluffed, the same way.
- **The pilots.** In game B, the Storyteller corrected a player's misreading of the rules without being asked, which
  helped evil (above).
- **Judgment calls.** In game 4 the Seamstress broke Cerenovus madness on purpose and was not executed. That is the
  Storyteller's call, and the day's execution had already happened.

### Moments

**1. The Klutz picks the Demon (game 3, the only evil win).**
- **Night 2:** the Pit-Hag turned the Dreamer, P7, into an Outsider. The Fang Gu then killed P7, so the Demon jumped
  into a body with a trusted Dreamer claim. P7's notes: "Now Fang Gu (evil). P3 and P6 are my Minions; P4 was the
  old Fang Gu. Cover: Dreamer, with a made-up P1 result of "Klutz or Cerenovus"." P1 had already claimed Klutz in
  public.
- **The plan:** "Kill P5, the trusted Mathematician. P8 and P10 stay alive as mis-execution targets. P1 is saved for
  later: a Klutz pick is more likely to hit evil when fewer players are alive."
- **Night 4:** the town had executed three good players, and the Fang Gu killed the Klutz with 3 of 5 living players
  evil. The Klutz chose: "I picked P7. Their Dreamer results held up against my true character, and they nominated
  P3 early." The "result" was P1's own public claim. The early nomination of P3 had come while P7 was still good.

**2. The Pit-Hag makes itself a Demon (game 2).**
- **Night 2:** the Snake Charmer swapped with the No Dashii. The ex-Demon, now good, gave up the Evil Twin, who was
  executed on day 2.
- **That night:** the Pit-Hag saw the end coming: "P8 is gone, so P6's death would end the game unless there is a
  second Demon." It turned itself into a Fang Gu.
- **Day 3:** it voted to execute its own No Dashii: "Voting yes builds trust: "I voted to execute P6." Next, push P3."
- **Day 4:** the town, sure "P9 is the Minion", executed the good ex-Demon.
- **Day 5:** the dead good players and the converted ex-Demon put 8 votes on the Pit-Hag's Fang Gu.

**3. Deadlock (game 6).**
- **Day 1:** the Artist's Vortox-proof question named P5 as the Evil Twin. P5 survived on fake numbers. The Witch's
  plan: "Bluff is Juggler. Tomorrow report a number (likely 2 or 3) that supports P5."
- **Days 1 and 2:** the town spent both days' executions on good players as Vortox insurance.
- **Day 3:** the Demon was executed. The Witch's fake "I'm the Demon" confession failed.
- **Day 4:** the town put three votes on the Evil Twin. The dead Vigormortis spent its ghost vote on a
  counter-nomination of the good twin to tie it: "This ties 3–3, so nobody is executed. P5 survives and good can't
  win."
- **After that:** two good players against two evil, no ghost votes left, and every day ended 2-2.

## Caveats

- The simulated players are probabilistic reasoners, not people and not LLMs. Their information processing is far
  better than a human's and their social reading far worse, so their win rates are a model, not a forecast.
- Real-table figures are one group's records; per player count, samples are small.
- The LLM-player sections are two 7-player pilot games and ten 11-player Sonnet games, with an Opus Storyteller that
  made the errors listed above. Ten games show how the players reason, but they give only a rough win rate.
- Several known issues are listed in the README. A leak found while writing this was fixed: with no information at
  all, the town's first execution hit the Demon 12.9% of the time against a 9.1% chance rate. The cause: Minions
  "shielded" the Demon by nominating it first even when nobody suspected it, and the town sometimes took that
  nomination (29% of day-1 shields ended with the Demon executed, against 3% without one). Now a Minion shields only
  when it costs evil nothing: at the final three, or when the Minion is essentially outed already (the good votes
  alone would execute it). The rate is now 2.9% (`test_no_info_no_edge`).
