"""Run Blood on the Clocktower (Sects & Violets, 11 players) with LLM agents as players and as Storyteller.

Each player and the Storyteller is a headless Claude Code session (`claude -p`, no tools, no settings, no CLAUDE.md),
resumed turn after turn, so its own conversation is its memory. Players get the rules sheet (player_rules.md) and
only what their seat would see or hear. The Storyteller (storyteller_rules.md) keeps the Grimoire and decides
everything the rules leave to it; or, with --st-queue, the Storyteller is outside this program and answers
through files (QueueStoryteller). This program only relays messages and runs the mechanics of the day: talk rounds,
whispers, nominations, voting and vote counts.

    python llm_games/run_games.py --games 10 --out llm_games/sonnet11 --workdir /some/scratch/dir
"""
import argparse
import asyncio
import json
import pathlib
import random
import re
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parent
PLAYER_RULES = (ROOT / "player_rules.md").read_text()
ST_RULES = (ROOT / "storyteller_rules.md").read_text().replace("{PLAYER_RULES}", PLAYER_RULES)
PLAYER_SYSTEM = ("You are a player in a game of Blood on the Clocktower. These are the rules you were given.\n\n"
                 + PLAYER_RULES)

TOWNSFOLK = ["Clockmaker", "Dreamer", "Snake Charmer", "Mathematician", "Flowergirl", "Town Crier", "Oracle",
             "Savant", "Seamstress", "Philosopher", "Artist", "Juggler", "Sage"]
OUTSIDERS = ["Mutant", "Sweetheart", "Barber", "Klutz"]
MINIONS = ["Evil Twin", "Witch", "Cerenovus", "Pit-Hag"]
DEMONS = ["Fang Gu", "Vigormortis", "No Dashii", "Vortox"]
N = 11
LABELS = ["PUBLIC", "WHISPER", "ABILITY", "NOMINATE", "DEFENSE", "VOTE", "CHOICE", "NOTES"]


class Agent:
    """One headless Claude Code conversation."""

    def __init__(self, game, name, model, system):
        self.game, self.name, self.model, self.system = game, name, model, system
        self.sid, self.started = str(uuid.uuid4()), False

    async def send(self, text, kind):
        for attempt in range(8):
            args = ["claude", "-p", "--model", self.model, "--tools", "", "--strict-mcp-config",
                    "--setting-sources", "", "--system-prompt", self.system, "--output-format", "json"]
            args += ["--resume", self.sid] if self.started else ["--session-id", self.sid]
            async with self.game.runner.sem:
                t0 = time.time()
                proc = await asyncio.create_subprocess_exec(
                    *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE, cwd=self.game.runner.workdir)
                try:
                    out, err = await asyncio.wait_for(proc.communicate(text.encode()), timeout=1200)
                except asyncio.TimeoutError:
                    proc.kill()
                    out, err = b"", b"timeout"
            try:
                d = json.loads(out)
            except ValueError:
                d = None
            if d and not d.get("is_error") and isinstance(d.get("result"), str):
                self.started = True
                cost = d.get("total_cost_usd") or 0
                self.game.cost += cost
                self.game.runner.cost += cost
                self.game.log({"agent": self.name, "kind": kind, "sent": text, "reply": d["result"],
                               "cost": cost, "secs": round(time.time() - t0, 1)})
                return d["result"]
            msg = (d or {}).get("result") or err.decode(errors="replace")[-500:] or out.decode(errors="replace")[-500:]
            self.game.log({"agent": self.name, "kind": "error", "attempt": attempt, "error": msg})
            if not self.started:          # a failed first call may still have created the session
                self.sid = str(uuid.uuid4())
            await asyncio.sleep(min(600, 30 * 2 ** attempt))
        raise RuntimeError(f"{self.name}: no reply after retries")


class QueueStoryteller:
    """The Storyteller is a person (or another agent) outside this program: each request is written to
    <queue>/gNN_SSS.md, and the answer is read from gNN_SSS.json (write it to a .tmp file and rename it)."""

    def __init__(self, game):
        self.game, self.seq = game, 0

    async def send(self, text, kind):
        self.seq += 1
        base = self.game.runner.queue / f"g{self.game.gid:02d}_{self.seq:03d}"
        base.with_suffix(".md").write_text(text)
        ans = base.with_suffix(".json")
        while not ans.exists():
            await asyncio.sleep(3)
        reply = ans.read_text()
        self.game.log({"agent": "ST", "kind": kind, "sent": text, "reply": reply, "cost": 0, "secs": 0})
        return reply


def parse(text):
    out = {k: [] for k in LABELS}
    cur = None
    for line in text.splitlines():
        m = re.match(r"\s*[*_`#>\-\s]*(" + "|".join(LABELS) + r")[*_`\s]*:\s*(.*)$", line, re.I)
        if m:
            cur = m.group(1).upper()
            out[cur].append(m.group(2).strip().strip("*`").strip())
        elif cur and line.strip() and out[cur]:
            out[cur][-1] += "\n" + line.strip()
    return out


def first(vals):
    return vals[0].strip() if vals else ""


def is_none(s):
    return not s or s.strip().lower().rstrip(".") in ("none", "nothing", "no", "n/a", "-", "pass")


def seat_of(s):
    m = re.search(r"\bP\s*(\d{1,2})\b", s or "", re.I)
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= N else None


def parse_json(text):
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j < i:
        return None
    try:
        return json.loads(text[i:j + 1])
    except ValueError:
        return None


class Game:
    def __init__(self, runner, gid, seed, evil=None):
        self.runner, self.gid = runner, gid
        self.rng = random.Random(seed)
        self.dir = runner.out / f"game{gid:02d}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cost = 0.0
        demon, minions = evil if evil else (self.rng.choice(DEMONS), self.rng.sample(MINIONS, 2))
        n_out = 1 + (demon == "Fang Gu") - (demon == "Vigormortis")
        chars = (self.rng.sample(TOWNSFOLK, N - 3 - n_out) + self.rng.sample(OUTSIDERS, n_out)
                 + list(minions) + [demon])
        self.rng.shuffle(chars)
        self.char = {i + 1: c for i, c in enumerate(chars)}
        self.bluffs = self.rng.sample([c for c in TOWNSFOLK if c not in chars], 3)
        self.alive = set(range(1, N + 1))
        self.ghost = set()                     # dead players who still have their vote
        self.pending = {s: [] for s in self.alive}
        self.public_log = []
        self.winner = None
        self.witch_cursed = None
        self.players = {s: Agent(self, f"P{s}", runner.player_model, PLAYER_SYSTEM) for s in self.alive}
        self.st = (QueueStoryteller(self) if runner.queue else Agent(self, "ST", runner.st_model, ST_RULES))
        self.state, self.notes = None, ""      # the Storyteller's structured Grimoire and notes
        self.today = {"voters": set(), "nominators": set()}
        self.log({"setup": self.char, "bluffs": self.bluffs, "seed": seed})
        for s, c in self.char.items():
            self.pending[s].append(self.intro(s, c))

    # ---- bookkeeping -------------------------------------------------------------------------------------
    def log(self, rec):
        rec["t"] = round(time.time(), 1)
        with open(self.dir / "events.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")

    def say(self, text, to=None):
        """Queue a line for players (all by default); public lines also go to the readable log."""
        for s in (to if to is not None else range(1, N + 1)):
            self.pending[s].append(text)
        if to is None:
            self.public_log.append(text)
            with open(self.dir / "public.md", "a") as f:
                f.write(text + "\n")

    def kind(self, c):
        return ("Townsfolk" if c in TOWNSFOLK else "Outsider" if c in OUTSIDERS
                else "Minion" if c in MINIONS else "Demon")

    def intro(self, s, c):
        k = self.kind(c)
        evil = [x for x, y in self.char.items() if self.kind(y) in ("Minion", "Demon")]
        lines = [f"[Storyteller, privately] You are P{s}. Your character is the {c} ({k}).",
                 f"You are {'evil' if k in ('Minion', 'Demon') else 'good'}."]
        dem = next(x for x in evil if self.kind(self.char[x]) == "Demon")
        mins = [x for x in evil if x != dem]
        if k == "Demon":
            lines.append(f"Your Minions are {' and '.join(f'P{x}' for x in mins)}. "
                         f"These good characters are not in play: {', '.join(self.bluffs)}.")
        elif k == "Minion":
            other = [x for x in mins if x != s]
            lines.append(f"The Demon is P{dem}. The other Minion is P{other[0]}.")
        return " ".join(lines)

    def status(self):
        dead = sorted(set(range(1, N + 1)) - self.alive)
        alive = ", ".join(f"P{s}" for s in sorted(self.alive))
        d = ", ".join(f"P{s}" + ("" if s in self.ghost else " (vote used)") for s in dead) or "none"
        return f"Alive ({len(self.alive)}): {alive}. Dead: {d}."

    async def ask(self, s, request, kind):
        text = "\n".join(self.pending[s] + ["", request])
        self.pending[s] = []
        reply = await self.players[s].send(text, kind)
        return parse(reply), reply

    # ---- the Storyteller -----------------------------------------------------------------------------------
    def st_context(self, kind):
        """Everything the Storyteller needs to answer without relying on memory."""
        lines = [f"GAME {self.gid:02d} - step {kind}",
                 "Starting characters: " + ", ".join(f"P{s} {c}" for s, c in self.char.items()),
                 f"Demon bluffs: {', '.join(self.bluffs)}", self.status()]
        if self.state:
            lines.append("Your Grimoire state (from your last answer): " + json.dumps(self.state))
        if self.notes:
            lines.append("Your notes: " + self.notes)
        lines += self.facts()
        return "\n".join(lines)

    def facts(self):
        """Values computed from the Grimoire state, so the Storyteller can check its own counting."""
        st = self.state or {str(s): {"char": c, "align": "evil" if self.kind(c) in ("Minion", "Demon") else "good"}
                            for s, c in self.char.items()}
        char = {int(k): v.get("char") for k, v in st.items()}
        evil = {int(k) for k, v in st.items() if v.get("align") == "evil"}
        demons = sorted(s for s, c in char.items() if c in DEMONS)
        minions = sorted(s for s, c in char.items() if c in MINIONS)
        dead = set(range(1, N + 1)) - self.alive

        def steps(a, b):
            return min((a - b) % N, (b - a) % N)

        def tf_neighbors(s):
            out = []
            for d in (-1, 1):
                x = s
                for _ in range(N - 1):
                    x = (x - 1 + d) % N + 1
                    if char.get(x) in TOWNSFOLK:
                        out.append(x)
                        break
            return out
        f = ["Facts computed from that state (check them):",
             f"- Demon: {', '.join(f'P{d}' for d in demons) or 'none'}; Minions: "
             f"{', '.join(f'P{m}' for m in minions) or 'none'}; evil: {', '.join(f'P{e}' for e in sorted(evil))}",
             f"- Dead evil players (Oracle's true count): {len(dead & evil)}"]
        if demons and minions:
            f.append(f"- Steps from the Demon to its nearest Minion (Clockmaker's true count): "
                     f"{min(steps(d, m) for d in demons for m in minions)}")
        for d in demons:
            if char[d] == "No Dashii":
                f.append(f"- No Dashii P{d}'s Townsfolk neighbors (poisoned): "
                         + ", ".join(f"P{x}" for x in tf_neighbors(d)))
        if self.today["voters"] or self.today["nominators"]:
            f.append(f"- Today a Demon voted (Flowergirl's truth): {'yes' if set(demons) & self.today['voters'] else 'no'}"
                     f"; a Minion nominated (Town Crier's truth): "
                     f"{'yes' if set(minions) & self.today['nominators'] else 'no'}")
        return f

    async def storyteller(self, msg, allow_ask, kind):
        tail = "\n\nYou may use `ask` now." if allow_ask else "\n\nDon't use `ask` now."
        text = self.st_context(kind) + "\n\n" + msg + tail
        for _round in range(12):
            for _try in range(3):
                j = parse_json(await self.st.send(text, kind))
                if j is not None:
                    break
                text = "That wasn't one valid JSON object. Answer again with exactly one JSON object."
            else:
                raise RuntimeError("Storyteller sent no valid JSON")
            self.apply(j, kind)
            asks = [a for a in (j.get("ask") or []) if isinstance(a, dict) and a.get("seat") in self.players]
            if asks and allow_ask and not self.winner:
                async def one(a):
                    p, _ = await self.ask(a["seat"], "[Storyteller, privately] " + str(a.get("message", "")) +
                                          "\n\nReply with CHOICE: and, if you like, NOTES:.", kind + ":ask")
                    return f"P{a['seat']}: {first(p['CHOICE']) or 'no answer'}"
                answers = await asyncio.gather(*(one(a) for a in asks))
                text = (self.st_context(kind) + "\n\nAnswers to your asks:\n" + "\n".join(answers)
                        + "\n\nContinue where you left off (" + msg.split(".")[0] + ")." + tail)
                continue
            return j
        raise RuntimeError("Storyteller kept asking")

    def apply(self, j, kind=""):
        for p in j.get("private") or []:
            if isinstance(p, dict) and p.get("seat") in self.players:
                self.say("[Storyteller, privately] " + str(p.get("message", "")), to=[p["seat"]])
        if j.get("public"):
            self.say("[Storyteller, to everyone] " + str(j["public"]))
        for s in j.get("deaths") or []:
            if s in self.alive:
                self.alive.discard(s)
                self.ghost.add(s)
        if "witch_cursed" in j and (kind.startswith("night") or kind.endswith(":end")):
            self.witch_cursed = j["witch_cursed"]       # set when a night is resolved
        if isinstance(j.get("state"), dict):
            self.state = j["state"]
        if j.get("notes"):
            self.notes = str(j["notes"])
        if j.get("game_over"):
            self.winner = j["game_over"]
        if j.get("grimoire"):
            self.log({"grimoire": j["grimoire"]})

    # ---- phases --------------------------------------------------------------------------------------------
    async def night(self, n):
        self.witch_cursed = None
        if n == 1:
            setup = "\n".join(f"P{s}: {c} ({self.kind(c)})" for s, c in self.char.items())
            msg = (f"The game starts. Seating and characters:\n{setup}\n\nDemon bluffs given to the Demon: "
                   f"{', '.join(self.bluffs)}. The program has told every player their character, the Demon who its "
                   "Minions are, and each Minion who the Demon and the other Minion are.\n\nNight 1. Wake the players "
                   "who make a choice tonight (use `ask`), then resolve the night: everyone's first-night "
                   "information in `private`, `witch_cursed` and `state`.")
        else:
            msg = (f"Night {n}. {self.status()} Wake the players who make a choice tonight (use `ask`; ask again "
                   "in later rounds if a choice depends on an earlier one), then resolve the night: information in "
                   "`private`, the dawn announcement of who died in `public`, the deaths in `deaths`, "
                   "`witch_cursed`, `game_over` and the Grimoire.")
        await self.storyteller(msg, True, f"night{n}")

    async def talk(self, n, rnd, day_record):
        req = (f"Day {n}, discussion round {rnd} of 2. {self.status()}\n\nReply with PUBLIC:, WHISPER:, ABILITY:"
               + (", NOMINATE:" if rnd == 2 else "") + " and, if you like, NOTES:."
               + (" (Only alive players can nominate; nominations are processed after this round.)" if rnd == 2
                  else ""))
        seats = sorted(self.players)
        res = dict(zip(seats, await asyncio.gather(*(self.ask(s, req, f"day{n}r{rnd}") for s in seats))))
        pubs, meta, abil, noms = [], [], [], []
        for s in seats:
            p, _ = res[s]
            pub = first(p["PUBLIC"])
            if not is_none(pub):
                pubs.append(f"P{s}{'' if s in self.alive else ' (dead)'}: {pub}")
            for w in p["WHISPER"][:2]:
                m = re.match(r"\s*\(?P\s*(\d{1,2})\)?\s*[|:\-\u2013\u2014]\s*(.+)", w, re.S | re.I)
                if is_none(w) or not m:
                    continue
                t, body = int(m.group(1)), m.group(2).strip()
                if 1 <= t <= N and t != s:
                    meta.append(f"P{s} whispered to P{t}.")
                    self.say(f"[Whisper from P{s}] {body}", to=[t])
                    day_record.append(f"Whisper P{s} -> P{t}: {body}")
            a = first(p["ABILITY"])
            if not is_none(a):
                abil.append(f"P{s}: {a}")
            if rnd == 2 and s in self.alive:
                t = seat_of(first(p["NOMINATE"]))
                if t and not is_none(first(p["NOMINATE"])):
                    noms.append((s, t))
        self.say(f"--- Day {n}, round {rnd}: public statements ---\n" + ("\n".join(pubs) or "(nobody spoke)")
                 + ("\n" + " ".join(meta) if meta else ""))
        day_record += [f"Public {x}" for x in pubs]
        if abil:
            day_record += [f"Ability {x}" for x in abil]
            await self.storyteller(
                f"Day {n}, round {rnd}. What was said publicly:\n" + "\n".join(pubs) + "\n\nWhispers so far today:\n"
                + "\n".join(x for x in day_record if x.startswith("Whisper")) + "\n\nDay abilities used now:\n"
                + "\n".join(abil) + "\n\nResolve them: answers in `private`, anything public (such as a Juggler's "
                "guesses) in `public`. If a claimed use isn't a real ability (wrong character, dead, drunk or "
                "poisoned), respond as the rules say for that case.", True, f"day{n}r{rnd}:ability")
        return noms

    async def nominations(self, n, noms, day_record):
        nominated, nominators = set(), set()
        block, top = None, 0
        queue = noms[:]
        self.rng.shuffle(queue)
        late_windows = 0
        while True:
            while queue:
                a, b = queue.pop(0)
                if a not in self.alive or a in nominators or b in nominated or self.winner:
                    continue
                nominators.add(a)
                nominated.add(b)
                self.today["nominators"].add(a)
                self.say(f"[Nomination] P{a} nominates P{b}.")
                day_record.append(f"Nomination: P{a} nominates P{b}.")
                if self.witch_cursed == a:
                    self.alive.discard(a)
                    self.ghost.add(a)
                    self.say(f"[Storyteller, to everyone] P{a} dies.")
                    day_record.append(f"P{a} died on nominating (Witch).")
                    self.witch_cursed = None
                    await self.storyteller(f"Day {n}: P{a} nominated while cursed by the Witch and died. Check win "
                                           "conditions; answer with `deaths` [] (already applied) and `game_over`.",
                                           False, f"day{n}:witch")
                    if self.winner:
                        return None
                p, _ = await self.ask(b, f"P{a} has nominated you. Reply with DEFENSE: and, if you like, NOTES:.",
                                      f"day{n}:defense")
                d = first(p["DEFENSE"]) or "(no defense)"
                self.say(f"[Defense] P{b}: {d}")
                day_record.append(f"Defense P{b}: {d}")
                need = (len(self.alive) + 1) // 2
                state = (f"P{block} is about to die with {top} votes." if block else
                         f"Nobody is about to die (the highest count today, {top}, was tied)." if top else
                         "Nobody is about to die yet.")
                voters = sorted(self.alive | self.ghost)
                req = (f"Vote: P{a} nominated P{b}. {state} P{b} needs at least {max(need, top + 1)} votes to be "
                       f"about to die{f' (exactly {top} would tie, and then nobody is about to die)' if top >= need else ''}."
                       f" {self.status()}")

                async def vote(s):
                    extra = (" You are dead: voting yes uses your one remaining vote." if s not in self.alive
                             else "")
                    p, _ = await self.ask(s, req + extra + "\n\nReply with VOTE: yes or VOTE: no and, if you like, "
                                          "NOTES:.", f"day{n}:vote")
                    return s, first(p["VOTE"]).lower().startswith("y")
                yes = [s for s, v in await asyncio.gather(*(vote(s) for s in voters)) if v]
                self.today["voters"] |= set(yes)
                for s in yes:
                    if s not in self.alive:
                        self.ghost.discard(s)
                c = len(yes)
                if c >= need and c > top:
                    block, top, res = b, c, f"P{b} is about to die."
                elif c >= need and c == top:
                    block, res = None, f"That ties the highest count: nobody is about to die."
                else:
                    res = (f"Not enough. P{block} is still about to die." if block else "Not enough.")
                line = f"[Vote] P{b}: {c} votes ({', '.join(f'P{s}' for s in yes) or 'none'}). {res}"
                self.say(line)
                day_record.append(line)
            if late_windows >= 4 or self.winner:
                break
            late_windows += 1
            cand = [s for s in sorted(self.alive) if s not in nominators]
            if not cand or all(s in nominated for s in range(1, N + 1)):
                break
            req = (f"Nominations are still open today. {self.status()} Already nominated today: "
                   f"{', '.join(f'P{x}' for x in sorted(nominated)) or 'nobody'}. "
                   + (f"P{block} is about to die with {top} votes." if block else "Nobody is about to die.")
                   + "\n\nReply with NOMINATE: P<n> or NOMINATE: none, PUBLIC: (optional, short) and, if you like, "
                     "NOTES:.")
            res = await asyncio.gather(*(self.ask(s, req, f"day{n}:late") for s in cand))
            for s, (p, _) in zip(cand, res):
                pub = first(p["PUBLIC"])
                if not is_none(pub):
                    self.say(f"P{s}: {pub}")
                    day_record.append(f"Public P{s}: {pub}")
                t = seat_of(first(p["NOMINATE"]))
                if t and not is_none(first(p["NOMINATE"])):
                    queue.append((s, t))
            if not queue:
                break
            self.rng.shuffle(queue)
        return block

    async def day(self, n):
        record = []
        self.today = {"voters": set(), "nominators": set()}
        noms = await self.talk(n, 1, record)
        if self.winner:
            return
        noms = await self.talk(n, 2, record)
        if self.winner:
            return
        block = await self.nominations(n, noms, record)
        if self.winner:
            return
        ex = f"P{block} is executed." if block else "Nobody is executed."
        if block in self.alive:
            self.alive.discard(block)
            self.ghost.add(block)
        self.say(f"[Storyteller, to everyone] {ex}")
        self.witch_cursed = None
        await self.storyteller(
            f"Day {n} has ended, then night {n + 1}. Everything that happened today, including whisper contents:\n"
            + "\n".join(record)
            + f"\n\nResult: {ex} (already announced and marked dead; list them in `deaths` anyway). Resolve the "
            "execution and the end of the day (madness, the Vortox, the Evil Twin, a Klutz, a Sweetheart, ...) and "
            f"check every win condition. Then run night {n + 1}: wake the players who choose (`ask`, in rounds if a "
            "choice depends on an earlier one), and resolve it: information in `private`, the dawn announcement in "
            "`public`, `deaths`, `witch_cursed`, `game_over`, `state`.", True, f"day{n}:end")

    async def play(self, max_days):
        try:
            await self.night(1)                         # later nights run inside each day's end step
            for n in range(1, max_days + 1):
                if self.winner:
                    break
                await self.day(n)
                if self.winner:
                    break
                if len(self.alive) <= 2:
                    self.winner = {"winner": "evil", "reason": "2 players alive (program check)"}
                    break
        except Exception as e:                          # keep the other games running
            self.log({"crash": repr(e)})
            self.winner = self.winner or {"winner": None, "reason": f"crashed: {e!r}"}
        self.log({"result": self.winner, "cost": round(self.cost, 2)})
        with open(self.dir / "public.md", "a") as f:
            f.write(f"\nRESULT: {json.dumps(self.winner)}  cost ${self.cost:.2f}\n")
        return self.winner


class Runner:
    def __init__(self, a):
        self.out = pathlib.Path(a.out).resolve()
        self.workdir = str(pathlib.Path(a.workdir).resolve())
        pathlib.Path(self.workdir).mkdir(parents=True, exist_ok=True)
        self.sem = asyncio.Semaphore(a.parallel)
        self.player_model, self.st_model = a.player_model, a.st_model
        self.queue = pathlib.Path(a.st_queue).resolve() if a.st_queue else None
        if self.queue:
            self.queue.mkdir(parents=True, exist_ok=True)
        self.cost = 0.0


async def main(a):
    r = Runner(a)
    evil = [None] * a.games
    if a.evil:                       # "Demon/Minion+Minion;..." one per game
        evil = [(d.strip(), [m.strip() for m in ms.split("+")])
                for d, ms in (x.split("/") for x in a.evil.split(";"))]
        assert len(evil) == a.games and all(d in DEMONS and len(ms) == 2 and set(ms) <= set(MINIONS)
                                            and ms[0] != ms[1] for d, ms in evil), "bad --evil"
    games = [Game(r, a.first + i, a.seed + a.first + i, evil[i]) for i in range(a.games)]
    results = await asyncio.gather(*(g.play(a.max_days) for g in games))
    for g, res in zip(games, results):
        print(f"game{g.gid:02d}: {res}  ${g.cost:.2f}")
    print(f"total ${r.cost:.2f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=10)
    ap.add_argument("--first", type=int, default=1, help="number of the first game (output folder gameNN)")
    ap.add_argument("--seed", type=int, default=1000)
    ap.add_argument("--max-days", type=int, default=12)
    ap.add_argument("--evil", default="", help='fix each game\'s evil team: "Demon/Minion+Minion;..." (one per game; '
                                             'the other characters and the seating stay random)')
    ap.add_argument("--parallel", type=int, default=16, help="claude processes at once")
    ap.add_argument("--player-model", default="sonnet")
    ap.add_argument("--st-model", default="opus")
    ap.add_argument("--st-queue", default="", help="folder for Storyteller requests and answers: the Storyteller is "
                                                   "outside this program (see QueueStoryteller) instead of --st-model")
    ap.add_argument("--out", default=str(ROOT / "sonnet11"))
    ap.add_argument("--workdir", required=True, help="cwd for the claude processes (their sessions are stored "
                                                     "under it in ~/.claude/projects)")
    asyncio.run(main(ap.parse_args()))
