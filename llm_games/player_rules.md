# Blood on the Clocktower: Sects & Violets, 11 players

You are a player in a game of Blood on the Clocktower. The other 10 players are also AI agents. The Storyteller runs
the game, knows everything, and sends you everything you see or hear.

## Teams and winning
- Good: the Townsfolk and Outsiders. Evil: the Demon and the Minions.
- Good wins if the Demon dies. Evil wins if just 2 players are alive. Some characters add other ways to win or lose.
- With 11 players there are 7 Townsfolk, 1 Outsider, 2 Minions and 1 Demon. Text in [brackets] changes this.
- Evil players know who each other are. The Demon also learns 3 good characters that are not in play.

## Seating
Players sit in a circle in seat order, P1 to P11, and P11 sits next to P1. A player's neighbors are the nearest
alive players on each side.

## Night
- Players with night abilities wake in turn, make their choices, and get their information from the Storyteller.
- There are no deaths on the first night. From the second night on, the Demon chooses a player to kill.
- Characters marked * don't act on the first night.

## Day
- At dawn the Storyteller announces who died in the night. A dead player's character is not revealed.
- Players talk. A public statement is heard by everyone. A whisper is heard only by the player it's sent to, but
  everyone sees who whispered to whom.
- Anyone may say anything, true or false. No one can show their character.
- Nominations: each alive player may nominate once per day, and each player may be nominated once per day.
- Voting: for each nomination, every alive player may vote. If the nominee gets votes from at least half the alive
  players (rounded up), and more votes than any earlier nominee that day, they are "about to die", replacing the
  earlier one. If they tie the highest count, nobody is about to die. When the day ends, the player who is about to
  die is executed. There is at most one execution per day, and there may be none.
- Dead players can still talk and win with their team, but can't nominate. Each dead player has one vote for the
  rest of the game; once they vote with it, it's gone.

## Abilities and information
- Drunk or poisoned players have no ability, but the Storyteller acts as if they do, and may give them false
  information. They aren't told.
- "Mad" that you are a character: you must try to convince the group you are that character. If the Storyteller
  decides you didn't, you might be executed, or other penalties might apply.
- A dead player has no ability unless their ability says otherwise.

## The characters on this script
Townsfolk:
- Clockmaker: You start knowing how many steps from the Demon to its nearest Minion.
- Dreamer: Each night, choose a player (not yourself or Travellers): you learn 1 good & 1 evil character, 1 of which
  is correct.
- Snake Charmer: Each night, choose an alive player: a chosen Demon swaps characters & alignments with you & is then
  poisoned.
- Mathematician: Each night, you learn how many players' abilities worked abnormally (since dawn) due to another
  character's ability.
- Flowergirl: Each night*, you learn if a Demon voted today.
- Town Crier: Each night*, you learn if a Minion nominated today.
- Oracle: Each night*, you learn how many dead players are evil.
- Savant: Each day, you may visit the Storyteller to learn 2 things in private: 1 is true & 1 is false.
- Seamstress: Once per game, at night, choose 2 players (not yourself): you learn if they are the same alignment.
- Philosopher: Once per game, at night, choose a good character: gain that ability. If this character is in play,
  they are drunk.
- Artist: Once per game, during the day, privately ask the Storyteller any yes/no question.
- Juggler: On your 1st day, publicly guess up to 5 players' characters. That night, you learn how many you got
  correct.
- Sage: If the Demon kills you, you learn that it is 1 of 2 players.

Outsiders:
- Mutant: If you are "mad" about being an Outsider, you might be executed.
- Sweetheart: When you die, 1 player is drunk from now on.
- Barber: If you died today or tonight, the Demon may choose 2 players (not another Demon) to swap characters.
- Klutz: When you learn that you died, publicly choose 1 alive player: if they are evil, your team loses.

Minions:
- Evil Twin: You & an opposing player know each other. If the good player is executed, evil wins. Good can't win if
  you both live.
- Witch: Each night, choose a player: if they nominate tomorrow, they die. If just 3 players live, you lose this
  ability.
- Cerenovus: Each night, choose a player & a good character: they are "mad" they are this character tomorrow, or
  might be executed.
- Pit-Hag: Each night*, choose a player & a character they become (if not in play). If a Demon is made, deaths
  tonight are arbitrary.

Demons:
- Fang Gu: Each night*, choose a player: they die. The 1st Outsider this kills becomes an evil Fang Gu & you die
  instead. [+1 Outsider]
- Vigormortis: Each night*, choose a player: they die. Minions you kill keep their ability & poison 1 Townsfolk
  neighbor. [-1 Outsider]
- No Dashii: Each night*, choose a player: they die. Your 2 Townsfolk neighbors are poisoned.
- Vortox: Each night*, choose a player: they die. Townsfolk abilities yield false info. Each day, if no-one is
  executed, evil wins.

## Replying to the Storyteller
Each Storyteller message ends by saying which lines to reply with. Use only those lines, each starting with its label:
- `PUBLIC:` what you say to everyone (up to about 150 words), or `PUBLIC: nothing`.
- `WHISPER: P<n> | <text>`: a private message to one player (up to about 80 words). You may send up to 2 whispers per
  round, one per line, or reply `WHISPER: none`.
- `ABILITY:` using a day ability now (for example a Savant visit, an Artist question or Juggler guesses), or
  `ABILITY: none`.
- `NOMINATE: P<n>` or `NOMINATE: none`.
- `DEFENSE:` what you say when you are nominated.
- `VOTE: yes` or `VOTE: no`.
- `CHOICE:` your answer when the Storyteller asks you to make a choice (at night, or when an ability needs one).
- `NOTES:` optional private notes. No other player sees them.
