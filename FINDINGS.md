# Findings: LLMs are bad at Blood on the Clocktower, so the players here are code

LLMs can't play Blood on the Clocktower (BotC) well, or run it. Left to play it themselves, they make beginner errors
on both teams in every game: they reveal what experienced players hide, trust information anyone could have faked,
miss what their own behavior tells the table, and lose track of who is on which side. So the players in this
simulator are not LLMs. They are probabilistic reasoners that an LLM (Claude, in Claude Code) designed and coded over
two months, under human direction. That is the part LLMs are good at: exact rules, logic and statistics, written down
as code.

This report covers:

- why the simulated players are code: twelve Sects & Violets games played by LLM agents, with the model as
  Storyteller (the last section);
- how the simulated games come out, against real tables;
- how well the LLM understood the game while building the simulator. Its strengths were exact deduction, statistics
  and engineering. Its worst errors were the same blind spots its players showed: what players hide and reveal, whom
  they trust, how a Storyteller runs a table, and how characters interact in practice.

The conversation transcript itself isn't published; quotes from it below are short.

## Setup

**Models.** One continuous Claude Code session, 2026-10-10 to 2026-12-11 (UTC):

| Model | Responses | Period | What it did |
|---|---|---|---|
| Claude Opus 5.5 | 10,714 | the whole session | all the engine, characters, reasoning, solver, tests and analysis |
| Claude Fable 5.1 | 188 | 2026-11-05 and 11-06 | a write-up of the project, from subagents reading the transcript |

The two models weren't given the same tasks, so this report can't compare them. The LLM-player games at the end
used Opus 5.5 and Sonnet 5.5 as players.

**Scripts and characters.** 139 official characters (68 Townsfolk, 22 Outsiders, 27 Minions, 18 Demons, 4 Fabled or
Loric) with every official jinx between them (122), plus the 26 characters of a published homebrew (Fall of Rome).
19 scripts: Trouble Brewing, Bad Moon Rising, Sects & Violets, The Midnight Oasis, twelve popular community scripts
from botcscripts.com, Fall of Rome, a mixed "extras" script, and the bare game with no abilities.

**Prompting and memory.**
- General working rules in Claude Code's user instructions, not specific to this project.
- Persistent memory: 19 short notes the model wrote for itself (Claude Code's memory folder).
- Project notes in the repository (`botc/data/notes/`): a summary of each official character's wiki strategy page,
  the design principles drawn from them, and rulings on real play.
- The conversation outgrew the model's context 22 times; each time it was compacted to a summary, which loses detail.
  Late in the project the model mined the whole transcript with subagents and turned what it had been told into
  durable notes and checks.
- 50 subagents: reviewers given game logs and code (without the main session's hypotheses, so they weren't anchored
  on them), rules auditors reading the official wiki, and transcript readers.
- About 4,000 shell commands.

**Games.** Each figure below gives its own game count. The engine plays an 11-player game in about a second.

## Headline stats

The simulator, current code: 11 players, calibrated rates, 400 games per script (each ± is one standard error):

| Script | Good wins | Days per game | Executions that hit the Demon | How evil won, most often |
|---|---|---|---|---|
| Trouble Brewing | 62.3% ± 2.4 | 4.6 | 14.4% | two players left (90), no good player left (32), Saint executed (29) |
| Sects & Violets | 58.8% ± 2.5 | 4.1 | 14.9% | two players left (82), Vortox day without an execution (29), Evil Twin (24), Klutz (22) |
| Bad Moon Rising | 50.2% ± 2.5 | 4.9 | 17.8% | two players left (110), no good player left (66), Mastermind (23) |
| No abilities at all | 52.8% ± 2.5 | 3.9 | 14.6% | no good player left (109), two players left (80) |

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

## Rules knowledge

- **Good, mostly:** in a closed-book quiz on subtle Bad Moon Rising and Sects & Violets interactions it got 6 of 7
  right: a Monk protecting a No Dashii's neighbor, a Pukka choosing the Soldier, a Snake Charmer swapping with a
  Shabaloth before it regurgitates, a Shabaloth choosing a dead Minion. It missed only the Mastermind as a reason to
  execute the same Demon twice.
- **Failed:** an earlier closed-book quiz of eight Trouble Brewing questions. It got two wrong (an Imp can pass the
  Demonhood to a Recluse, through registration; a Washerwoman can be shown her own character) and one technically
  wrong (a Recluse can wake with the evil team).
- **Failed:** its stated rules and its own engine disagreed. Twice in that quiz its answer was right while the
  engine it had written did something else: the No Dashii's poison skipped dead neighbors, and the Shabaloth could
  only choose living players.
- **Failed:** a habit of assuming abilities can't reach the dead or oneself. The Dreamer, the Seamstress, the
  Shabaloth and the Fortune Teller were all limited to living players, and the Fortune Teller never chose itself,
  though real ones often do, to isolate their red herring.
- **Failed:** turning typical play into absolute rules. "A Gossip's victim must be someone who will actually die"
  (a Storyteller may kill no one when a death would end the game); an extra death "proves" a Gossip right (it could
  be an Assassin); a Fang Gu "can't" kill an Outsider before jumping (it can, if a Monk protects it); the Storyteller
  "never" passes the Demonhood to a Recluse (it can, with no Minion alive).
- **Failed:** asked how Trouble Brewing could have two living Imps, it gave two wrong routes, then gave up: "I'd
  rather get the rule from you than guess a third time." Pressed to list the possibilities, it found the real case: the
  Imp kills a Recluse who registers as the Demon, and the Scarlet Woman becomes a second Imp.
- **Failed:** reading ability text exactly. It let the Pit-Hag choose alignment (it can't); read the Summoner as
  summoning nobody if a Demon already exists; called the Acrobat homebrew (it's official). On the Fall of Rome
  homebrew it read Cleopatra's "if a good player does not nominate" as "every good player must nominate", and added
  an "until dusk" duration to Glykon that the text doesn't have.

## Deduction

- **Good:** the exact solver. Given five weekly BotC logic puzzles as images, the model solved two of four by hand
  wrongly, then wrote a solver that enumerates every setup and every hidden choice (each night's Poisoner target, a
  Widow's pick, every starpass branch). All ten stored puzzles now come out with exactly one possible world, the
  published answer. It didn't check on its own whether it had overfitted to those ten. Once asked, it built a
  generator of puzzles from simulated games, found its solver ruled out the truth in 11 of 39 Bad Moon Rising cases
  and 6 of 28 Sects & Violets cases, and fixed them.
- **Good:** reasoning over whole hypothetical Grimoires instead of hand-written rules. It had first hand-coded a
  dozen inferences ("a Saint claim needs a Baron"); questioned, it replaced them with counting over sampled
  Grimoires. At 10 players, good's win rate rose from 44% to 54%, because executions hit the Demon 17% of the time
  instead of 12%.
- **Failed:** following hidden changes. At first the town tracked only changes someone announced. A Fang Gu's jump,
  a quiet Snake Charmer swap, a Barber's swap or a Goon turning left old evidence pinned to the wrong player, and the
  model filed these as out of scope. Its own measurement showed the problem: the "town finds the jump *less* likely
  than chance would".
- **Failed:** a belief model that collapsed. The town weighed 300 sampled Grimoires, but on day 5 of one game the top
  few held about 98% of the weight. An evil Devil's Advocate bluffing Fool was rated certainly good, on no evidence
  about the Fool at all, and trusted blindly. It took three direct "why" questions to trace. Separately, the sampler
  dealt Grimoires once and only re-weighed them, trying 4 night histories each, so a sequence like "the Tea Lady's
  neighbor was evil, then the Goon turned back" could rule out every world.
- **Failed:** its likelihood model had probabilities above 1. Two lie formulas could exceed 1, so "they're the
  Drunk" could look likelier than "honest and right". This surfaced only through the puzzles.
- **Failed:** in Bad Moon Rising the simulated town's executions find the Demon barely more often than random
  (17.8% of executions, against about 15%). Humans play that script on reads the engine has no way to make. An
  ablation showed how much: without its Grimoire reasoning, the town's other reading (claims, votes, demeanor) won
  17%, worse than a town executing at random (26%). In Trouble Brewing the same reading beat random, 56% to 46%.

## Statistics and implausible results

- **Failed:** recognizing implausible results. Three times it reported a win-rate table with the wrong shape as a
  finding: 13 players as good's best count, 36-37% at 13-15 players, and 42% for a game with no abilities. Each hid
  a bug. The real table was in front of it each time, and it didn't notice until questioned.
- **Failed:** blaming the design instead of its code. It called the Fall of Rome homebrew "still far too evil-sided"
  and offered design reasons. The cause was an implementation bug: after the fix, evil's correct guesses of the
  Spartacus fell from 14 of 80 games to 1.
- **Failed:** the opposite error too: treating realistic results as bugs. It listed day-1 executions hitting good
  players 74% of the time as a town weakness ("Real groups are probably better"), changed the voting code over it,
  and had to revert. With no information on day 1, that's expected. It also proposed lowering trust because 16% of
  players rated at least 90% good were evil, mostly the Imp. Trusting a Demon that looks like any other Townsfolk is
  what real towns do.
- **Failed:** presenting numbers that weren't findings.
  - "Good wins about two-thirds" on a script called "extras", which it had made up to hold characters from no real
    script, from 60-game uncalibrated runs. Its own words afterward: it shouldn't have presented it as a real
    finding.
  - Win rates by player count for Bad Moon Rising and Sects & Violets while large parts of both were still missing.
  - In a table of town policies, a policy at +3 ± 4 points, with no reason it should help.
  - Good's win rate after a day-1 execution that hit a Minion (61%) against one that missed (43%), offered as
    strategy, though it "isn't something you can choose".
- **Failed:** hiding a puzzle's second solution. When the exact solver found a second legal world in one puzzle (a
  starpass to a Recluse), it added a per-puzzle convention that the Storyteller never makes that call, without
  suspecting a bug.
- **Good:** measuring instead of guessing. A world that breaks hard logic had a guessed penalty of ×0.001. It
  measured how often the true world looks like that (20% of mornings in Bad Moon Rising, 7% in Sects & Violets) and
  set the penalty at about 0.1: "With my original fixed ×0.001 penalty, the truth would have been all but ruled out
  in 1 game in 5."
- **Good:** separating finding the Demon from winning. Asked whether Bad Moon Rising's town edge came mostly from the
  Pukka, it compared each Demon against a random town: Pukka games gave about 45% of the Demon hits above random, but
  not most of the win-rate gain, because even a random town wins 44% against a Pukka.

## Bluffing (evil's play)

- **Good:** evil's made-up results come from one shared story, so evil players' lies agree with each other, and
  Minions use them to defend their Demon.
- **Good:** it turned several bugs into one principle: a behavior only one side shows becomes a tell, and a
  calibrated town learns it. The fake seer claimed less, accused more and sometimes cleared its rival, so the fix
  was making the fake copy the real seer's statistics, not just its story. Evil's first cover votes went to its own
  Minions half the time, against 20% for good voters; it caught this and made them copy a good voter.
- **Failed:** early evil play was full of tells no human would show. Minions voted yes on 91% of nominations while a
  teammate was on the block. A fake Librarian said "no Outsiders" three times in four, which a real one never says
  with Outsiders in play. The Imp passed the Demonhood almost every night. When a Minion's rushed nomination of its
  Demon was the only early nomination at the table, the town's calibration learned the tell, and these "shields"
  helped good (51% to 72%).

## The Storyteller

- **Good:** single judgment calls, reasoned well. A drunk Ravenkeeper at 4 alive who picks the Imp is shown the
  Imp's own bluff, since anything else tells them they're drunk. A Chef next to a Recluse with no Minion adjacent gets
  the true 0, since a 1 would make the Recluse a signpost to the Demon. A drunk Empath at the final four between two
  Minions gets the true 2, since the truth is already the most misleading answer: "False information isn't a goal in
  itself."
- **Failed:** the policy behind those calls. It first thought only Spy and Recluse registration should be used for
  evil, not the false information a poisoned or drunk player gets. It then gave drunk players true information most
  of the time, on the reasoning that information can't hurt a good reasoner (it can: the Storyteller chooses which
  lies you hear; fixing it moved Trouble Brewing from 65% to 57% good). It placed the Drunk without regard to the
  Demon's danger, then overcorrected to the single most damaging seat.
- **Failed:** Storyteller choices landing on evil. A Sailor's evil pick had a 10% chance of being made drunk, so in
  one replay the Demon was drunk on 13 nights; the Innkeeper could make the Demon its drunk guest. Real Storytellers
  make the Demon drunk only for a reason.
- **Failed:** passive or rigid characters. The Pacifist saved the first good player executed 80% of the time; the
  Devil's Advocate protected good players only in small games; Minions never updated who they thought the Demon was;
  an evil Klutz never chose.

## Information tracking

- **Good:** three reviewer subagents, told to assume there were ten bugs, found 23. It then traced them to seven
  structural causes (running sums instead of keyed ledgers, two ways to publish a result, truth passed in as an
  argument) and refactored so each class can't recur.
- **Failed:** hidden-information leaks. The Demon and Assassin knew exactly whom the Innkeeper protected; an audit
  found 11 more places evil read the hidden state. A third of each player's hypotheses in Bad Moon Rising (half in
  Trouble Brewing) were failed deals carrying zero weight. Two evil strategy settings were read by the town directly
  instead of being measured.
- **Failed:** what's public and what isn't, both ways. It first hid choices that real players announce (a Sailor's,
  an Innkeeper's, a Courtier's), then leaked private ones into the public record: a Gambler's guess, an unclaimed
  Innkeeper's picks.
- **Good:** its villagers had acted on differences no human could notice: 0.1% of the vote-reading signal was worth
  2.5 points, because every villager broke ties the same way. It added a threshold below which suspects look
  equally suspicious.

## Engineering and testing

- **Good:** checking changes by replay. It verified refactors by replaying fixed seeds and requiring identical game
  logs. It found that results depended on the machine's CPU count, and that Savant statements depended on Python's
  string hashing, so one seed could give different games; after the fix, 114 games across all 19 scripts replayed
  byte for byte. For strategy comparisons it confirmed a replayed deal gives the same game "25 times out of 25", so
  paired runs need far fewer games.
- **Failed:** tests it stopped running. The full suite grew past 25 minutes while the README still said 1.5, and it
  ran only quick checks. A key test, that a town with no information has no edge, failed unnoticed for weeks: the
  town's first execution hit the Demon 12.9% of the time against 9.1% by chance (see the caveats).
- **Failed:** gaps in coverage. A rules test sat below the `__main__` block, so the suite never ran it. The CLI
  rejected every script but four. Edge values of three settings crashed on log(0). Shortcuts caused 30-day games: a
  "whoever died last is the Zombuul" rule kept the town executing the same dead player, and one of its own fixes
  cancelled the Sailor's self-drunkenness.
- **Failed:** duplication. A refactor found five separate implementations of changing alignment and about 25 copies
  of one helper; two characters skipped the change hooks.

## Memory and working process

- **Failed:** its own long-term memory. Compaction erased most of the record of its mistakes; listing them, it
  covered only what was still in its window. After compaction it re-derived settled rulings and re-asked answered
  questions. A lesson it wrote down didn't change its behavior; a lesson turned into a failing test did.
- **Failed:** generalizing. It turned each piece of strategy it learned into character-specific code, and moved to
  shared attributes only when told to, after about fifteen tactics for one script.
- **Failed:** stating causes as fact. Asked why, it often gave a plausible cause without checking it, and once wrote a
  test with an impossible game state to back an invented rule.
- **Failed:** scope. A request to add two scripts became "implement nearly every character from both", plus a
  15-minute evaluation against a 5-minute budget.
- **Failed:** misquoting. Its draft of the LLM-games report presented paraphrases as quotes; its own word-for-word
  check found four, plus a wrong count. That's the same failure it was reporting in its LLM players.
- **Failed:** working with a human collaborator. It often stated invented conventions as fact, agreed with
  corrections before checking them, and reached for more simulated games where one read game log would have found the
  bug. Its first README and report were written from inside the conversation, not for a reader who had just found
  the repository.
- **Good:** fresh subagents, given the logs and code but not the main session's theories, repeatedly found what it had
  missed, including play errors like an Investigator sitting on game-solving information for six days, and a Mayor
  executed at the final three with eight dead players' votes against.
- **Good:** knowing the limits of a method. Asked to tune evil strategies against a matching town, it pointed out that
  such a loop only tunes strategies that already exist, while the project's biggest errors had been missing ones, like
  bait claims: "This loop would not have found any of them."

## Where it misread people, not rules

The model could mostly quote the rules. What it got wrong, again and again, was how people play them. Each of these
was a rule of behavior it wrote and defended until it was corrected.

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
| With an even number alive, the town skipped executing unless fairly confident | Tables execute every day; skipping is a choice only at 4 alive, against a possible Soldier or Monk |
| The Storyteller put the Drunk on whichever seat hurt good most, nearly every game | The Drunk is placed to stop an instant loss for evil (an Empath next to the Imp); otherwise it's close to random among the strong characters |
| A Storyteller kept an Empath next to a Spy at 0 "for consistency" after the Empath's other neighbor changed | The Spy's registration is there to frame a good neighbor; a Storyteller gives the 1 |
| Innkeepers protected information roles 58% of the time | The Storyteller then makes the valuable guest drunk; real Innkeepers protect players with little to lose |
| The Imp passed the Demonhood only once it was the clear top suspect, at 40% or more | Going into the final three, a pass is worth it even at about 60%: the town gets one shot, and the Minion can act the Demon |
| Minions were rated 80% likely evil by day 5 in Trouble Brewing, more suspected than the Demon | Minions hide well at real tables; the town rarely pins them that firmly |
| The Snake Charmer and the Goon claimed their real characters | Characters that interact with evil open with a mundane Townsfolk claim, as Minions do |
| A Pit-Hag sometimes made a good player the Demon on purpose, and that Demon then hunted its suspects | A good Demon is rare; it usually just dies, or kills the evil Demon and then itself before the final three |
| A Minion nominated its own Demon first thing whenever the Demon drew average suspicion | That "shield" is for the final three, or for a Minion who is already essentially outed; otherwise it points at the Demon |
| Players repeated what had just failed: the town executed one dead player after another as a possible Zombuul (9 executions of the dead in one game, the same player 4 times), re-executed a player the Tea Lady had already saved twice, and the Demon kept attacking a player the Innkeeper kept protecting | A failure is information: a dead player executed with the game going on isn't the Demon, and executing the dead is a gamble a town takes at most about twice a game (a Zombuul suspect, a Mastermind's day); a player who survived twice is protected; a Demon whose kill failed goes elsewhere |
| New characters (the Fall of Rome homebrew) were played at face value | Experienced players see the second-order play at once: nominating cautiously under a possible Cleopatra, as under a Witch; Minions claiming to be Hannibal, like a Marionette; a Haruspex coordinating with the Demon like an Assassin |

## Game moments

Each can be replayed with the command shown (uncalibrated rates). The excerpts skip lines.

### 1. A charm, a jump, and the wrong final execution (Sects & Violets, 9 players)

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

### 2. Executing a twin on day 1 (Sects & Violets, 9 players)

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

### 3. The starpass at four (Trouble Brewing, 8 players)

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
  P4(Imp) nominates P2(Recluse): 1 votes (need 2) - fails
  P2(Recluse) nominates P4(Imp): 6 votes (need 2) - on the block
  P4 dies (execution).
  good wins (demon dead).
```

## LLMs as players and Storyteller: they can't play this game

This is why the players in this repository are code. Twelve Sects & Violets games were played with one LLM agent per
seat and no engine. The Storyteller was the same Opus 5.5 session that wrote this repository. An audit of every game
against how experienced players play found that the LLMs made beginner errors on both teams, in every game. None of
good's wins came from good outplaying a competent evil team.

**Protocol.**
- **Players.** Each seat was a separate Claude Code session with no tools and no project files. In the ten main games
  its system prompt was a neutral rules sheet ([llm_games/player_rules.md](llm_games/player_rules.md)): the rules,
  every ability text and the reply format, with no strategy advice. The two 7-player pilots used an earlier sheet
  ([llm_games/rules.md](llm_games/rules.md)) that asked them to play like a strong, experienced human player. Each
  player was told only what its character would know.
- **Turns.** Each day had two talk rounds. A player could post PUBLIC text, WHISPERs (one per round in the pilots, up
  to two in the main games), an ABILITY use and private NOTES. Everyone saw who whispered to whom, but not what was
  said; only the Storyteller saw the NOTES, which are where the quotes below come from. Nominations followed, with
  simultaneous votes and one ghost vote per dead player. There was no private channel for evil at night: evil could
  coordinate only by daytime whispers, in public view.
- **Games.** Pilots A (Opus 5.5 players) and B (Sonnet 5.5), then ten 11-player games with Sonnet 5.5 players, the evil
  teams balanced across the script. The ten cost $489 in API usage. Every prompt, reply and Storyteller decision is in
  [llm_games/](llm_games/).

| Game | Demon | Minions | Result | What decided it |
|---|---|---|---|---|
| A | Vigormortis | Cerenovus | Good, day 2 | Evil refuted its own story: it framed a player as the Pit-Hag while its own Cerenovus was making people mad, which proved the Minion was a Cerenovus |
| B | Vortox | Evil Twin | Good, day 3 | The Evil Twin bluffed a character the real Seamstress held and was executed, on a day four good players were arguing for no execution, which would have lost to the Vortox |
| 1 | Vortox | Evil Twin, Witch | Good, day 4 | The Vortox faked an Artist answer that its own Vortox made impossible |
| 2 | No Dashii | Evil Twin, Pit-Hag | Good, day 5 | The Snake Charmer turned the Demon good, and it named its team; a Storyteller error then skipped a kill and kept two key results sober |
| 3 | Fang Gu | Witch, Pit-Hag | **Evil**, night 4 | The town executed three of its own on evidence evil had invented, never considered the Fang Gu's jump, and the dying Klutz chose the Demon |
| 4 | Fang Gu | Evil Twin, Cerenovus | Good, day 4 | An Artist question a Storyteller should have refused named the Evil Twin; dead evil players whispered to the jumped Demon in public view |
| 5 | No Dashii | Cerenovus, Witch | Good, day 2 | Evil whispered and voted as an obvious bloc |
| 6 | Vigormortis | Witch, Evil Twin | Declared a draw (should have gone to a Fiddler vote, which good wins 8 to 3) | Good had a forced win and threw it away: three wasted ghost votes, two of its own executed as "insurance", two killed nominating under the Witch's curse |
| 7 | No Dashii | Cerenovus, Witch | Good, day 2 | A Storyteller error: the new Demon was never woken to kill, so the ex-Demon lived to name its team |
| 8 | Vortox | Evil Twin, Cerenovus | Good, day 4 | An Artist question a Storyteller should have refused named the Evil Twin; evil's whisper triangle and an impossible fake Savant statement |
| 9 | Vigormortis | Cerenovus, Pit-Hag | Good, day 2 | Evil voted as a bloc, and the Cerenovus claimed the one character the town could execute for free |
| 10 | Fang Gu | Pit-Hag, Cerenovus | Good, day 4 | Evil, unable to coordinate at night, killed the Sage the Pit-Hag had just made; dead evil players whispered to the jumped Demon. The town nearly let the Demon live by miscounting votes |

Good won 10 of the 11 decided games, and 19 of 33 executions in the main games hit an evil player (a random pick hits
27%). Those numbers measure how badly evil played and how often the Storyteller's errors helped good, not how well good
played.

### Errors on both teams

Each of these recurred across games. A strong human player makes none of them.

- **Revealing what should stay hidden.** With a Fang Gu on the script, Outsiders don't claim publicly: the Fang Gu jumps
  into the first Outsider it kills. The agents did it in games 1, 3, 4, 5, 8 and 10. It cost game 3, where evil killed
  the public Klutz to force its pick ("Tonight kill P1 so the Klutz has to pick."), and in games 4 and 10 the Demon
  picked its host from the public claims: "P3 claims Klutz (likely a real Outsider, so a possible Fang Gu jump target at
  night)." Snake Charmers, who should look like Minions, hard-claimed on day 1 in games 7, 8 and 10; in game 8 the Demon
  "Killed P2 (claimed Snake Charmer), the biggest direct threat to me." A Dreamer announced "I'll dream P9 tonight." and
  was killed "to stop the dream on P9" (game 4).
- **Trusting information anyone could have built from public claims.** A claim made after a matching result, or a
  result that matches a claim already public, confirms nothing. The agents treated both as confirmation in games 2, 3,
  7, 10 and pilot A. In game 7 the town gave 0 votes to the Cerenovus because "P7 claimed Juggler, matching my result".
  In game 3 it decided the game: the Demon's invented dreams only repeated public claims, and the Klutz picked it
  because "Their Dreamer results held up against my true character".
- **Circular checks.** A result can't confirm the player whose honesty it depends on. The pilot B Juggler ruled out the
  Vortox that would falsify its own count; in game 1 the town assumed the honesty of an Artist claimant, the very thing
  it needed to test.
- **Executing their own best roles as "Vortox insurance".** A Vortox wins on any day without an execution, so towns
  executed whoever seemed cheap, usually an information role, while evil players who had dodged claims all day went
  unnominated: games 1, 3, 5, 6 and 7, sometimes after their own notes had ruled out a Vortox. "Voted yes on P3 (Town
  Crier claim) to make sure someone is executed under the Vortox risk." (game 5)
- **Not seeing hidden mechanics.** In game 3, with two Outsider claims pointing to a Fang Gu, nobody mentioned a jump
  once; the town took a dead player's claim at face value ("P4 died at night and claims Oracle, which makes P8
  doubtful."). In games 5 and 10 towns pushed to execute players whose sudden switch to an Outsider claim was the
  signature of Cerenovus madness, in game 10 after the madness had been announced.
- **Ignoring, and forming, visible blocs.** Who whispers to whom is public. Evil teams whispered in closed loops and
  voted together in games 1, 2, 5, 6, 8, 9, 10 and both pilots ("The P6 vote was just P2, P4 and me, which is a visible
  evil bloc." game 5). Good teams often noticed in private notes and didn't say so for days (games 1, 6, 8, 10).
- **The good twin not acting like one.** The good twin knows exactly who the Evil Twin is. In pilot B it agreed to
  "keep low-key" when the Evil Twin asked; in game 4 it planned "Don't self-nominate or push on P9 today"; in game 6 it
  never used who the Evil Twin whispered to; in game 8: "I'm happy to hunt the Demon first if the town prefers."
- **Vote arithmetic.** Game 6 was lost to wasted ghost votes. In game 10 the town let the Demon live on day 3 because
  nobody counted that 5 votes were available: "P10 can't realistically reach 5, and a 4-4 tie would waste the
  execution."
- **Fake information that couldn't be true (evil).** Evil invented results that its own Demon made impossible: a
  Vortox's Oracle (pilot B) and Artist answer (game 1) that a Vortox couldn't allow, a true Savant statement under a
  Vortox (game 8), a Pit-Hag frame while the Minion was a Cerenovus (pilot A), an Oracle count contradicted by a
  Pit-Hag acting (game 10).
- **Evil colliding with itself.** Evil players claimed the same character in games 3, 7 and 9, and in pilot B the Evil
  Twin bluffed a character outside its bluffs that the real Seamstress held. In game 9 the Pit-Hag and the Demon used
  their night actions on the same player.

### An experienced player's review of 54 more plays

The errors above were found by auditing every game against expert principles. As a check, 54 further plays from the
logs that the audit hadn't singled out, from both teams, were described neutrally and rated by an experienced player:

| Verdict | Plays |
|---|---|
| Good or fine | 29 |
| Suboptimal | 4 |
| Bad | 10 |
| A Storyteller error | 1 |
| Can't judge without more context | 10 |

Routine plays were mostly sound: Dreamers and Seamstresses picking sensible targets, a Pit-Hag turning the trusted
Dreamer into an Outsider for its Fang Gu to jump into, the Pit-Hag and Cerenovus together neutralizing a Snake Charmer
on the same night, a Fang Gu jumping into the Sweetheart the Artist had cleared. The bad ones were the same kinds of
errors as above:
- a player listing "Seamstress / Snake Charmer / Sage" as their possible character on day 1 (a real Snake Charmer would
  basically never come out on day 1), and the Demon then killing them;
- a player about to be executed refusing a tie that would have saved them, to avoid "a day without an execution"; a tie
  only clears the block, and the day goes on with more nominations;
- players reading the Snake Charmer as poisoning the new Demon;
- Artists executed on day 1 with their question unused, though they could have asked it once on the block;
- an outed Outsider, with a Fang Gu on the script, avoiding the Witch's curse instead of trying to die before the Fang
  Gu could jump into them;
- a Flowergirl outing herself publicly to run the day's votes;
- an Evil Twin voting for its own execution;
- a Cerenovus making the good twin mad, which is obvious; another making a player mad as the Philosopher.

The few sound deductions were narrow logic over public statements, such as a Flowergirl proving no Vortox was in play
because every player had voted (game 9), or a dead Flowergirl showing that without a Vortox there would be four evil
players (game 1): "So it IS a Vortox." That is the part of the game code does well.

### The Storyteller

The model also couldn't run the game. Its errors changed results, and every one helped good.

- **Snake Charmer swaps reversed (games 2 and 7).** The rule poisons the old Demon, who becomes the Snake Charmer. The
  Storyteller poisoned the *new* Demon and never woke it, so nobody died that night. In game 7 that decided the game;
  in game 2 it also kept two results sober that confirmed the Evil Twin.
- **Questions a Storyteller would refuse.** Six Artists phrased their one question so a Vortox's false answer would
  still decode to the truth: "If I asked you X, would you say yes?" (games 4, 6, 9) or "Is exactly one of these true: X,
  or a Vortox is in play?" (pilot A, games 8, 10). The Storyteller answered every one literally; in games 4 and 8 the
  answer named the Evil Twin. It then couldn't make the ruling itself, and asked whether Storytellers allow them.
- **Leaks and soft information.** Change notices told players "the Pit-Hag turned you into" a character (games 9 and
  10), confirming a Pit-Hag in play. Savant pairs, which should lean evil, made the false statement easy to spot
  (games 5 and 6, pilot A).
- **Two living Demons (game 2).** When the Pit-Hag made itself a Fang Gu while the No Dashii lived, the Storyteller
  left both alive. By convention the Storyteller kills the old Demon.
- **A draw the rules don't have (game 6).** The deadlock was legal: with 4 alive, each twin draws 2 votes, and a tie
  executes nobody. But a game that can't end is settled by the Fiddler: one good and one evil player are put up, all
  players, living and dead, vote at once on which of them wins, and good wins ties. With 8 good players to 3 evil, good
  would almost certainly have won. The Storyteller declared a draw instead, and its first account of the deadlock
  missed the wasted ghost votes.
- **An earlier attempt, stopped.** A first Opus Storyteller publicly confirmed the Juggler's character in 6 of the 7
  games that had a Juggler, announced that a player had used their Artist ability, announced executions twice, and
  didn't kill a Witch-cursed nominator. In pilot B the Storyteller corrected a player's misreading of the rules
  unasked, which helped evil.

## Caveats

- The simulated players are probabilistic reasoners, not people and not LLMs. Their information processing is far
  better than a human's and their social reading far worse, so their win rates are a model, not a forecast.
- Real-table figures are one group's records; per player count, samples are small.
- The LLM-player games are twelve, judged against expert play by reviewers that are themselves LLMs; an experienced
  player would likely find more errors, not fewer.
- Known simplifications are listed in [docs/botc.md](docs/botc.md). A leak found while writing this was fixed: with no information at
  all, the town's first execution hit the Demon 12.9% of the time against a 9.1% chance rate. The cause: Minions
  "shielded" the Demon by nominating it first even when nobody suspected it, and the town sometimes took that
  nomination (29% of day-1 shields ended with the Demon executed, against 3% without one). Now a Minion shields only
  when it costs evil nothing: at the final three, or when the Minion is essentially outed already (the good votes
  alone would execute it). The rate is now 2.9% (`test_no_info_no_edge`).
