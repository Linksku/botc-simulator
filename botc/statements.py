"""What players say their abilities told them, and how likely each statement is in each world.

Worlds are (demon, evil team) assignments; characters themselves are only claims. What a
statement means is defined by its character: the chance a real, working ability would report
it in that world. Some results are about alignment alone (a Chef's count, an Empath's
neighbours) and their character says so exactly (`sober`, `sober_vector`); the rest are about
characters (a Washerwoman's pair, an Undertaker's look, a Virgin's nominator), and what they
say about alignments is read off the hypothetical Grimoires (grimoire.alignment_sober) - no
separate rules. This module holds the part
every character shares. A good speaker's information is right unless it was corrupted
(drunk, poisoned, or a Spy/Recluse registering), which happens at the measured rate q.
Corrupted or evil-fabricated statements are treated as noise with probability `base` of
matching any given world.

  public (as everyone hears it):  P = base if the speaker is evil in w
                                      else (1 - q) * sober + q * base
  private (the speaker's own):    P = (1 - q) * sober + q * base   (they know they're good)

Facts (a Slayer's shot, a Virgin's nomination) have no speaker who could lie. What the claims
themselves say (duplicates, the Outsider count) is the Dealer's counting (grimoire.Dealer.claims_ll).
"""
import math

import numpy as np

from .characters import REGISTRY


class Statement:
    """`kind` is the character whose ability produced it; `args` what it was about; `value`
    what it said."""
    __slots__ = ("id", "kind", "speaker", "day", "args", "value", "window")

    def __init__(self, sid, kind, speaker, day, args, value, window=None):
        self.id, self.kind, self.speaker, self.day, self.args, self.value = sid, kind, speaker, day, args, value
        # which poisoning could have spoiled it: night N's poison lasts night N and day N
        self.window = day if window is None else window

    def describe(self):
        return handler(self.kind).describe(self)


def handler(kind):
    """What gives a statement kind its meaning: its character."""
    return REGISTRY[kind]


def sober_vector(ws, st, claims, G=None, latent=None):
    """P(a working ability reports st) in every world: the character's own alignment-only
    meaning if it has one, else what the hypothetical Grimoires G make of it - or, with
    neither, nothing (the same in every world)."""
    h = handler(st.kind)
    if G is not None and not h.could_wake(getattr(G, "rec", None), st):
        return np.zeros(ws.size)
    S = h.sober_vector(ws, st, claims, latent)
    if S is not None:
        return S
    if G is not None:
        from .grimoire import alignment_sober
        return alignment_sober(G, st)
    return np.full(ws.size, h.base_of(st))


FLOOR = 1e-6  # nothing is ever quite impossible (a rule we didn't model, a Storyteller's quirk)


def registration_q(rates, st, claims):
    """The chance a sober result is off anyway (registration): higher if it involves a player
    who claims a character that might register as something else (a claimed Recluse) - or,
    for a count over everyone (the Chef), if anyone claims one."""
    from .whispers import players_in
    involved = players_in(st.args) if st.args is not None else set(claims)
    odd = any(c in REGISTRY and REGISTRY[c].registers_otherwise for x, c in claims.items() if x in involved)
    table = rates.info_q_odd if odd else rates.info_q
    return table.get(st.kind, rates.info_q.get(st.kind, 0.1))


def statement_vector(ws, st, q, private, claims, G=None):
    """Per-world log-likelihood of one statement on its own (facts; quick what-ifs)."""
    h = handler(st.kind)
    base = h.base_of(st)
    speaker = None if h.is_fact(st) else st.speaker
    out = np.log(np.maximum((1 - q) * sober_vector(ws, st, claims, G) + q * base, FLOOR))
    if speaker is not None and not private:
        out[ws.is_evil[speaker]] = math.log(base)  # an evil speaker's statement is noise
    return out


def speaker_ll(ws, speaker, sts, private, claims, rates, G=None):
    """Per-world log-likelihood of everything one speaker has said, taken together.

    A good speaker's results are right unless something broke them - and what breaks them is
    shared between results, so they're judged together, summing out the hidden causes:
      d        they're the Drunk: every result is the Storyteller's choice
      pi       they were poisoned that night: every result that night is
      latent   their character's own hidden fact, the same for all of its results (the
               Fortune Teller's red herring)
      q        each result's own small chance of being off (a Spy or Recluse registering)

      good:  (1 - d) * sum_latent P(latent) * prod_nights [(1 - pi) prod R(st) + pi prod base]  +  d prod base
      evil:  prod base      (they say whatever suits them)
      R(st) = (1 - q) P(a working ability says st | world, latent) + q base

    So a Fortune Teller's "yes" on two pairs that are both dead (with no Recluse) can't share
    one red herring: they're evil, the Drunk, or were poisoned one of those nights - each
    weighted by how likely that is. `private`: the speaker's own view (they know they're good).
    G: the hypothetical Grimoires, for results about characters."""
    d, pi = rates.drunk_rate, rates.poison_rate
    nights = {}
    for st in sts:
        nights.setdefault(st.window, []).append(st)
    log_base = {st.id: math.log(handler(st.kind).base_of(st)) for st in sts}
    all_base = sum(log_base.values())
    latents = [(0.0, None)]
    for st in sts:  # a speaker plays one character: the first that has a hidden fact
        lat = handler(st.kind).latents(ws, speaker)
        if lat is not None:
            latents = lat
            break
    q_b = {st.id: (registration_q(rates, st, claims), math.exp(log_base[st.id])) for st in sts}

    def term(st, latent):  # (log R(st) per world)
        q, b = q_b[st.id]
        return np.log(np.maximum((1 - q) * sober_vector(ws, st, claims, G, latent) + q * b, FLOOR))
    # (results that don't read the hidden fact: the same for every value of it - once)
    fixed = {st.id: term(st, None) for st in sts if len(latents) > 1 and handler(st.kind).latents(ws, speaker) is None}
    terms = []
    for log_prior, latent in latents:
        total = log_prior
        for night in nights.values():
            sober = 0.0
            for st in night:
                sober = sober + (fixed[st.id] if st.id in fixed else term(st, latent))
            broken = sum(log_base[st.id] for st in night)
            total = total + np.logaddexp(math.log(1 - pi) + sober, math.log(pi) + broken)
        terms.append(np.broadcast_to(total, (ws.size,)))
    mix = terms[0] if len(terms) == 1 else np.logaddexp.reduce(np.array(terms), axis=0)
    good = np.logaddexp(math.log(1 - d) + mix, math.log(d) + all_base)
    if private or speaker is None:
        return good
    return np.where(ws.is_evil[speaker], all_base, good)
