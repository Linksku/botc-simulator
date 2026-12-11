# How Blood on the Clocktower characters are balanced (index)

Also in this folder: `user_rulings.md` (rulings and observations of real play from the project's author: they
take precedence over assumptions made here).

Read this before designing or judging any character. Each principle links to the character notes
(`characters/<name>.md`) it comes from. Those notes are summaries of the official wiki's
strategy pages (studied 2026-11-01). Find more with `grep -l "tags:.*<tag>" characters/*.md`.

Tags in use: `in-play-info`, `player-info`, `first-night`, `count`, `repeated`, `once`, `gated`,
`on-death`, `exposure`, `cost-death`, `ambiguity`, `public-behaviour`, `demon-check`,
`alignment-check`, `character-info`, `confirm-good`, `ability-gain`, `protection`, `good-kill`,
`harmful-outsider`, `hidden-outsider`, `loss-condition`, `outsider-count`, `misregistration`,
`madness`, `evil-disruption`, `evil-kill`, `evil-protection`, `demon`.

## What good is trying to do
- Good wins by confirming who is good, or who isn't the Demon, as much as by finding evil. A
  confirmed player's information then counts too, and the final day comes down to elimination among
  the trusted. ([Washerwoman](characters/washerwoman.md), [Gambler](characters/gambler.md),
  [Slayer](characters/slayer.md))

## Information is always limited
Every information ability has at least one of these limits:
- **once**: [Seamstress](characters/seamstress.md), [Artist](characters/artist.md),
  [Courtier](characters/courtier.md)
- **only at the start**: [Washerwoman](characters/washerwoman.md),
  [Investigator](characters/investigator.md), [Chef](characters/chef.md),
  [Noble](characters/noble.md), [Pixie](characters/pixie.md)
- **ambiguity**:
  - 1 of 2 players: [Investigator](characters/investigator.md)
  - a count: [Empath](characters/empath.md), [Oracle](characters/oracle.md)
  - a red herring: [Fortune Teller](characters/fortune_teller.md)
  - 1 true and 1 false: [Savant](characters/savant.md)
  - 1 of 2 characters: [Dreamer](characters/dreamer.md)
- **a gated trigger**:
  - only if the Demon kills you: [Sage](characters/sage.md)
  - only a night death: [Ravenkeeper](characters/ravenkeeper.md)
  - only executees: [Undertaker](characters/undertaker.md)
  - only once the dead equal the living: [King](characters/king.md)
- **exposure**: the Demon learns who you are ([Exorcist](characters/exorcist.md)), or knows you
  from the start ([King](characters/king.md))
- **a cost**:
  - death: [Gambler](characters/gambler.md), [Acrobat](characters/acrobat.md)
  - turning evil: [Snake Charmer](characters/snake_charmer.md)
  - an extra drunk copy in the setup: [Village Idiot](characters/village_idiot.md)

## Information about which characters are in play
Only two good characters get it, and both are heavily gated:
- **[Pixie](characters/pixie.md):** one character, serving its madness mini-game.
- **[King](characters/king.md):** late in the game only, and the Demon knows who he is.

Late knowledge of which characters are alive "can be very powerful".

## Every good character must be fakeable
Evil's bluff playbook, found in every note:
- results that confirm teammates or frame good players;
- results that are hard to disprove ([Noble](characters/noble.md));
- plausible numbers ([Chef](characters/chef.md), [Clockmaker](characters/clockmaker.md));
- a backup excuse: "I was drunk or poisoned".

A design has to leave the fake possible.

## Reading public behaviour
- [Town Crier](characters/town_crier.md): whether a Minion nominated today.
- [Flowergirl](characters/flowergirl.md): whether the Demon voted today.

These make evil change what it does in public. That's what "evil can legibly play around the
information" looks like.

## The Outsider count
- The count is a core check. These move it:
  - [Baron](characters/baron.md), [Godfather](characters/godfather.md),
    [Fang Gu](characters/fang_gu.md), [Vigormortis](characters/vigormortis.md);
  - the hidden [Drunk](characters/drunk.md), which leaves too few Outsider claims.
- Evil bluffs Outsiders to suggest hidden effects.
- The Drunk is the one claim that is never double-claimed.

## Harmful Outsiders, and the shape of their harm
- **A loss condition:** [Saint](characters/saint.md), [Damsel](characters/damsel.md),
  [Klutz](characters/klutz.md)
- **Lost information:** [Sweetheart](characters/sweetheart.md),
  [Plague Doctor](characters/plague_doctor.md)
- **Lost nominations and good lives:** [Golem](characters/golem.md)
- **Misregistration:** [Recluse](characters/recluse.md)
- **Hidden false information:** [Drunk](characters/drunk.md)
- **Alignment change:** [Goon](characters/goon.md)

Several are also evil's best bluffs: a Saint claim shields its holder.

## Good kills are restricted
- [Slayer](characters/slayer.md): public, once, Demon only. A miss clears the target, and the ability
  is free for evil to fake.
- [Gossip](characters/gossip.md): needs a public statement, and the Storyteller picks who dies.
- [Lycanthrope](characters/lycanthrope.md): kills only good players. The Demon doesn't kill that
  night, and one good player registers as evil.
- [Golem](characters/golem.md): an Outsider; kills its nominee unless that's the Demon.

## Protection always has a limit
- [Monk](characters/monk.md): not yourself.
- [Soldier](characters/soldier.md): only yourself.
- [Tea Lady](characters/tea_lady.md): only while both neighbours are good.
- [Innkeeper](characters/innkeeper.md): one of the two players is drunk.
- [Exorcist](characters/exorcist.md): a different player each night, and the Demon learns who you are.
- [Fool](characters/fool.md): once.

A quiet night is ambiguous: it could be any of these.

## Gaining abilities is limited to good ones
- [Cannibal](characters/cannibal.md): poisoned after eating an evil executee.
- [Philosopher](characters/philosopher.md): a good character, and its in-play holder is drunk.
- [Pixie](characters/pixie.md): a Townsfolk, and only while mad.

A town with an evil ability is too strong.

## Evil's tools
- **Disruption:**
  - [Poisoner](characters/poisoner.md): one player a night, hidden.
  - [Witch](characters/witch.md): curses a nominator; the deaths are visible; ends at 3 alive.
  - [Cerenovus](characters/cerenovus.md): madness, public.
  - [Pit-Hag](characters/pit_hag.md): character changes.
  - [Spy](characters/spy.md): sees everything, registers as good.
  - [Evil Twin](characters/evil_twin.md): good can't win while both twins live.
- **Execution protection:** [Devil's Advocate](characters/devil_s_advocate.md), not the same player
  two days running.
- **Extra kills:**
  - [Assassin](characters/assassin.md): one kill that can't be stopped.
  - [Godfather](characters/godfather.md): only after an Outsider's execution; its ±1 Outsider leaks it.
- **A backup Demon:** [Scarlet Woman](characters/scarlet_woman.md), only with 5 or more alive.

## Demons: a kill each night, plus a twist with its own cost, limit or tell
- [Imp](characters/imp.md): starpass to a Minion.
- [Zombuul](characters/zombuul.md): kills only after a day with no death.
- [Pukka](characters/pukka.md): its kill is a delayed poisoning.
- [Po](characters/po.md): skips a night, then kills three.
- [Fang Gu](characters/fang_gu.md): +1 Outsider; jumps once.
- [No Dashii](characters/no_dashii.md): its Townsfolk neighbours are poisoned, a positional tell.
- [Vigormortis](characters/vigormortis.md): −1 Outsider; dead Minions keep their abilities.
- [Vortox](characters/vortox.md): all Townsfolk information is false, and a day without an execution
  loses.
- [Lleech](characters/lleech.md): survives execution while its host lives.

## Checking a new ability
1. Compare it with the official characters that share its tags, quoting their wording. If it's an
   official ability plus an extra with no real cost, it's too strong.
2. Go through every legal choice, the degenerate ones too: yourself, a trusted partner, the same
   player twice.
3. Go through every outcome from the holder's side, and what each tells the town. Turning evil is a
   gain to the holder, not a cost.
4. Look for public byproducts that confirm the holder, and failures their victim notices.
5. Write out evil's play: how a fake claims it, and how evil plays around it.
6. Count the one-on-one claim fights, and the extra deaths.
7. Check that its interactions resolve from the wording alone, with no jinx.
8. Misregistration that hides part of the evil team points every evil reading at the rest: hiding the Minions
   exposes the Demon. The Spy and the Recluse each hide one player.
9. A setup change must still leave good ahead at the smallest player counts: [+1 Minion] at 5 or 6 players
   leaves evil level with good. (And never more than +1 evil on a script: +1 Minion is no fix for a weak Demon.)
10. If a good player can hold a Demon's ability, every Demon's ability must be safe in good hands:
    information on a Demon (a Grimoire peek) would solve the game for them.
11. Apply the basic rules before judging an outcome:
    - An ability ends when its holder dies, unless it says "even if dead". So a ward, a curse or a protection ends
      with its holder, and the town can end one by executing the holder: "they can't die" is not a lock.
    - With no "choose", the Storyteller picks ("an alive neighbour"; "a player might die").
    - An ability that executes someone is the day's execution (the Virgin's).
    - A character gained mid-game acts on its "start knowing" / first-night part when gained (the Philosopher, the
      Cannibal). So a player who becomes a copy of a character gets that character's setup too, and copies can chain:
      bound them explicitly.
    - "In play" names characters, not players: "You start knowing an in-play Minion" learns a Minion character, as the
      Godfather's "which Outsiders are in play" does - not who holds it.
    - Read each wording word by word, as a Storyteller would, before judging it. Judging a paraphrase of the wording, not
      the wording itself, is what leads to these mistakes.
    - Work the case from the character's side (and, for a homebrew, its source material) before calling an ability's
      incentive wrong.
12. Count the ways the Demon can die other than by execution, across the whole script: at most 2.
    Wording counts, not the Storyteller's habits: an ability that could kill the Demon needs "(not the Demon)" to be
    ruled out.

## Playing the vote (lessons for the simulated town)
- A nominee can't be nominated again that day. So holding back a vote waits only for a worse suspect still to be
  nominated: when the nominee is your top remaining suspect, waiting just spares them for the day. With no
  information, a town that executes at random wins about 55-70% (it gets a shot each day); one that wastes its top
  suspect's nomination does worse than random, as the engine did (42%) before this was fixed.
