# Rulings and observations of real play

From the project's author, an experienced player: how the rules are applied and how real tables play. They take
precedence over assumptions made elsewhere in the code and notes; check here before implementing a rule or a strategy.
Official texts: `botc/data/roles.json` (from https://release.botc.app/resources/data/roles.json). Some scripts and
puzzles use older character versions.

## Rules
- **Death and roles:** who dies is public; their character isn't. Dead players can still talk, and their
  abilities stop unless the text says otherwise. Players can't share information at night.
- **Multiple Demons:**
  - A dead Imp is still a Demon.
  - Two living Imps are possible under the rules, but the Storyteller never allows two living Demons
    (except Legion and the like).
  - A Recluse catching the starpass doesn't create two Demons. When the Scarlet Woman becomes the Imp, the
    other Minion doesn't.
  - The Imp can starpass at 4 alive. It can pass to a non-Minion only with no Minions alive; that never
    makes sense in Trouble Brewing.
- **What players are told:** a player is told when their character changes, except "you think you are"
  characters. A player is always told when their alignment changes, except with the Ogre. Players know their
  alignment by default.
- **The Pit-Hag never changes alignment.**
- **Minor rulings:**
  - The Washerwoman can see herself.
  - Dreamer and Seamstress can choose dead players.
  - No Dashii poisons its nearest Townsfolk neighbours, dead ones included.
  - A Widow can poison herself, and then there's no ping.
  - The Barber can swap two Minions, or not swap at all.
  - The Zombuul can kill itself.
  - A Fang Gu that can't die (because of the Monk) kills an Outsider without jumping.
  - The Gossip's death can land on a dead player, for example when a real kill would end the game.
  - With no Demon and no Mastermind alive, evil loses.
  - On the Mastermind's extra day with no execution, good wins.
  - A game that can never end goes to the Fiddler: one good and one evil player are put up, and everyone, living and
    dead, votes at once on which of them wins. Good wins ties.
  - If the player holding Lil' Monsta is executed, evil loses.
  - The Gambler's guess is private, and a surviving Gambler may just be poisoned.
  - The Storyteller doesn't announce a death followed by a revival.
  - The Marionette works like the Drunk and Lunatic.
  - The Alchemist doesn't usually change the number of evil players.
  - A newly created Lleech chooses a host.
  - In Fall of Rome:
    - Cleopatra is one good player.
    - The Glykon doesn't say anything until dusk.
    - The Haruspex sees Spartacus as a Townsfolk.
- **Puzzles:** all information is out. Causes of death are never revealed; good players must work them
  out, as in real games.

## The Storyteller
- Always leans evil, and balances the game:
  - false information to drunk or poisoned players should be the **most harmful** to good;
  - the Storyteller softens that when good is losing badly.
- Chooses the Drunk:
  - to fix instant losses for evil, for example a sober Empath next to the Demon;
  - otherwise usually a powerful character, never certainly not a boring one.
- Misregistration, poison and the Drunk all serve evil. The Spy frames good players.
- Target: about 50% good wins. Trouble Brewing should be close to 50%.

## How good plays
- Trust is never absolute without hard information. About 50% of players hide on day 1, and caginess fades as
  the game goes on. Every good player reveals everything by the final 3.
- When good players bluff on day 1, they're truthful 50-80% of the time. Their lies have motives:
  - baiting the Demon, e.g. a Ravenkeeper claiming Fortune Teller;
  - role swaps, e.g. a Grandmother and her grandchild, or a Fortune Teller claiming Investigator.
- A contested good bluffer backs down; only a Goon might not.
- A Snake Charmer or Goon claims another good role and acts like a Minion.
- The town reasons from a few assumption-based worlds (2-3 at most) and rounds about 90% trust up to certainty.
  It keeps track of earlier days, and rebuilds its picture after each death, or after a missing death when a
  Gossip, Gambler, Fool or Tea Lady is in play.
- Trust signals:
  - willingness to die, e.g. a real Recluse votes for itself;
  - a last-moment nominator is more trusted;
  - an accuser who gets killed gains trust.
- Final 3 and 4:
  - the town re-evaluates;
  - a Demon trusted above about 90% at the final 3 wins;
  - Mayor, Saint, Ravenkeeper and Soldier are rarely trusted unless something clears them;
  - vote arithmetic and ties decide it, and evil coordinates ties toward checkmate.
- Trouble Brewing is about finding evil. Bad Moon Rising is about finding good, by explaining deaths and
  non-deaths and by elimination:
  - Gambler, Gossip, Tea Lady, Innkeeper, Professor and Shabaloth revivals clear players;
  - the Exorcist is roughly the only Demon finder;
  - Gossip, Chambermaid and Gambler catch evil;
  - after a quiet night, the previous executee is often executed again;
  - an executee who doesn't die is executed again, in case of a Devil's Advocate.
- Players often fixate on the Zombuul.
- Trouble Brewing reads:
  - an Investigator or Empath "1" means 1 of 3 players is evil, or the player is poisoned or drunk;
  - anyone can be poisoned or drunk unless the Poisoner is ruled out;
  - a Poisoner hitting a night-1 information role is about 5%, so it's treated as 0 until questioned.
- Strategy by character:
  - The Virgin's nominator dies before the final 3.
  - A Fortune Teller picks itself to isolate the red herring.
  - An Innkeeper never protects itself, since it would always be poisoned; it picks players without
    abilities.
  - Innkeeper and Sailor tell their targets they might be poisoned.
  - The Courtier waits to learn the Demon type, or picks a Minion with 10+ players.
  - A Gambler who stays alive all game is suspicious; Gamblers pick suspicious players.
  - A Professor who announces its pick in advance is strongly cleared. A surviving Fool or a Pacifist
    save is weaker evidence, since a Devil's Advocate explains both.
  - The Goon plays like an evil player in the first half, then reveals once good.
  - The Moonchild picks a suspicious player.
  - The Mayor is trusted because they come out early, so two Demon kills on a trusted Mayor is certain death.
- Real-world win rates: Tea Lady and Professor are among the strongest in Bad Moon Rising. The Baron is the
  strongest Minion in Trouble Brewing. Good's win rate rises with the Outsider count in Trouble Brewing, and
  13 players is among the worst counts for good.

## How evil plays
- **Bluffs:**
  - About 20% of Minions claim at random instead of using the three bluffs.
  - Evil can double-claim, including the Demon's bluff (especially the Scarlet Woman), as long as whoever
    dies acts suspicious.
  - The Scarlet Woman often claims Saint, since Slayers shoot Saints.
  - The Spy claims a role that uses its information (Washerwoman, Undertaker, Librarian).
  - Evil builds trust chains: a fake Washerwoman confirms a fake role, a fake Undertaker confirms the fake
    Washerwoman.
  - Fake information has to stay possible:
    - a fake Fortune Teller needs some yeses, and a fake Empath can't read 0 every night;
    - a fake Chef reports a number different from the real one;
    - a fake Undertaker says "Drunk" when it doesn't know the executee's role.
  - Evil sometimes counterclaims on purpose; the counterclaim fight is roughly 50/50.
  - Evil avoids Outsider bluffs that the town executes early (Goon, Fool), but must sometimes claim
    Outsiders; otherwise every Outsider claim is confirmed good.
  - Claiming evil is rare: a Goon, a Poppy Grower.
- **The Demon's kills and passes:**
  - Kill priority, roughly: Fortune Teller, Monk, Undertaker, Empath first; then Slayer, Mayor, a spent
    Virgin; then Chef, Washerwoman, Librarian; then Investigator and Outsiders; then Soldier; Ravenkeeper last.
  - Avoids killing Outsiders, day-1 information roles and a spent Slayer.
  - Can't know hidden roles. Sometimes spares a Fortune Teller or Monk to frame them.
  - Starpasses under suspicion, but not often. Even when more suspected than the Minion, an extra evil
    player alive is useful.
- **Minions and votes:**
  - Minions rarely vote for their Demon, and the Demon avoids voting for its own team.
  - Minions accuse or nominate the Demon to make it look trusted. In Bad Moon Rising, a Minion often
    nominates the Demon early.
  - Minions track votes.
- **Character-specific:**
  - The Poisoner never poisons its own team. With a Spy, it can poison and kill the Ravenkeeper the same night.
  - The Devil's Advocate often protects good players, to waste an execution or back a Tea Lady claim.
  - The Shabaloth revives an evil player only when evil is badly behind and it wouldn't cause checkmate;
    otherwise about once per game. The Shabaloth is weaker than the Po.
  - The Po charges whenever possible, at about 1.5 kills a night.
  - The Mastermind should be weak; only the Assassin causes Mastermind wins reliably.
  - The Zombuul just makes long games.
  - The Barber swaps evil players; swapping good players confirms them to each other.
  - The Pit-Hag's default is turning good players into Outsiders. Switching the Demon type, to or from the
    Vortox, is strong.
  - In Bad Moon Rising, Demons sink kills to hide a Gossip's.
- **Checkmate:** evil wins with 3 of 5 alive if a tie is enough. Devil's Advocate plus Shabaloth at 5 alive
  isn't checkmate, and a Devil's Advocate with no Demon alive isn't either.
- **Fall of Rome:**
  - Hannibal follows the almanac.
  - Minions tell good players they're Hannibal; players track who voted for the good Hannibal.
  - The Temptress picks one player to turn evil and teams up with them.
