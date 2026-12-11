# Blood on the Clocktower: rules for this game (Sects & Violets script, 7 players)

You are one player in a game of Blood on the Clocktower (BotC), a social deduction game. Play to win for your team,
the way a strong, experienced human player would. Other players are also AI agents; the Storyteller (who runs the game
and knows everything) relays everything you see.

## Teams and winning
- **Good** (Townsfolk and Outsiders) wins when the Demon dies.
- **Evil** (the Demon and its Minion) wins when only 2 players are alive (or evil can't otherwise lose).
- In this 7-player game: 5 Townsfolk, 0 Outsiders, 1 Minion, 1 Demon (some characters change these counts).
- Evil players know each other. The Demon is also told 3 good characters that are NOT in play, safe to bluff.

## The game
- Players sit in a circle: P1 to P7, with P7 next to P1. "Neighbours" are the nearest living players either side.
- **Night:** players with night abilities act secretly; the Storyteller tells them their information. From the second
  night on, the Demon kills one player.
- **Day:** everyone hears who died in the night. Then players talk: publicly, or privately in a whisper to one player
  (the whisper's content is private, but everyone sees THAT you whispered to someone). Anyone may lie about anything.
- **Nominations:** each living player may nominate one player per day; each player can be nominated once per day.
- **Voting:** for each nomination, every living player may vote. Dead players have ONE vote left for the rest of the
  game (a "ghost vote"); once used, it's gone. A nominee needs votes from at least half the living players, and more
  votes than any other nominee that day, to be "on the block". A tie with the top count means nobody is on the block.
  At the end of the day the player on the block is executed (at most one execution a day). A dead player can be
  nominated and executed (it matters only for some characters).
- Dead players keep talking and keep their alignment; they can't nominate.
- **Information may be false:** a drunk or poisoned player's ability doesn't work, and the Storyteller may give them
  false information without telling them. Characters never learn they're drunk or poisoned.
- Your character is secret. Claiming (true or false) is a choice. Nobody can show their character card.

## The characters on this script (Sects & Violets)
Townsfolk (good):
- Clockmaker: You start knowing how many steps from the Demon to its nearest Minion.
- Dreamer: Each night, choose a player (not yourself): you learn 1 good & 1 evil character, 1 of which is correct.
- Snake Charmer: Each night, choose an alive player: a chosen Demon swaps characters & alignments with you & is then
  poisoned.
- Mathematician: Each night, you learn how many players' abilities worked abnormally (since dawn) due to another
  character's ability.
- Flowergirl: Each night* (not the first), you learn if a Demon voted today.
- Town Crier: Each night*, you learn if a Minion nominated today.
- Oracle: Each night*, you learn how many dead players are evil.
- Savant: Each day, you may visit the Storyteller to learn 2 things in private: 1 is true & 1 is false.
- Seamstress: Once per game, at night, choose 2 players (not yourself): you learn if they are the same alignment.
- Philosopher: Once per game, at night, choose a good character: gain that ability. If this character is in play,
  they are drunk.
- Artist: Once per game, during the day, privately ask the Storyteller any yes/no question.
- Juggler: On your 1st day, publicly guess up to 5 players' characters. That night, you learn how many you got correct.
- Sage: If the Demon kills you, you learn that it is 1 of 2 players.
Outsiders (good, but their abilities can hurt good):
- Mutant: If you are "mad" about being an Outsider, you might be executed.
- Sweetheart: When you die, 1 player is drunk from now on.
- Barber: If you died today or tonight, the Demon may choose 2 players (not another Demon) to swap characters.
- Klutz: When you learn that you died, publicly choose 1 alive player: if they are evil, your team loses.
Minions (evil):
- Evil Twin: You & an opposing player know each other. If the good player is executed, evil wins. Good can't win if
  you both live.
- Witch: Each night, choose a player: if they nominate tomorrow, they die. If just 3 players live, you lose this
  ability.
- Cerenovus: Each night, choose a player & a good character: they are "mad" they are this character tomorrow, or
  might be executed.
- Pit-Hag: Each night*, choose a player & a character they become (if not in play). If a Demon is made, deaths tonight
  are arbitrary.
Demons (evil):
- Fang Gu: Each night*, choose a player: they die. The 1st Outsider this kills becomes an evil Fang Gu & you die
  instead. [+1 Outsider]
- Vigormortis: Each night*, choose a player: they die. Minions you kill keep their ability & poison 1 Townsfolk
  neighbor. [-1 Outsider]
- No Dashii: Each night*, choose a player: they die. Your 2 Townsfolk neighbors are poisoned.
- Vortox: Each night*, choose a player: they die. Townsfolk abilities yield false info. Each day, if no-one is
  executed, evil wins.

("Mad" about X: you must try to convince people you're X; if the Storyteller thinks you didn't, you might be executed.)

## How to answer the Storyteller
Each message asks for one step. Answer in this exact format, keeping each line short (the whole reply under ~120
words). Don't use tools except to read this file once.
- `PUBLIC:` what you say to everyone (or "nothing").
- `WHISPER: P<n> | <text>` one private message to one player, or `WHISPER: none`.
- `NOMINATE: P<n>` or `NOMINATE: none` (only when asked).
- `VOTE: P<n> yes/no, ...` one entry per nomination listed (only when asked; dead players: say if you spend your
  ghost vote).
- `NIGHT: ...` your night choice, if your character (or the character you believe you are) has one; otherwise "none".
- `NOTES:` one or two lines of your private reasoning (the Storyteller keeps these for a write-up; no player sees them).
