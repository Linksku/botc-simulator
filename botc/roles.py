"""The official characters (data/roles.json, from release.botc.app/resources/data/roles.json):
each one's type, edition and ability text, as the game currently has them. Characters change
over time (the Acrobat was an Outsider, now a Townsfolk with a different ability), so a script or
puzzle may use an older version: version_notes says where one disagrees with the current data."""
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "roles.json")
TEAM = {"townsfolk": "T", "outsider": "O", "minion": "M", "demon": "D"}
_cache = None


def official():
    """name -> the official record ({"team", "ability", "edition", ...})."""
    global _cache
    if _cache is None:
        with open(_PATH) as f:
            _cache = {r["name"]: r for r in json.load(f)}
    return _cache


def kind(name):
    """The official type ("T", "O", "M", "D"), or None (a Traveller, a Fabled, unknown)."""
    r = official().get(name)
    return TEAM.get(r["team"]) if r else None


def version_notes(types):
    """Where a script's or puzzle's character types ({name: "T"/"O"/"M"/"D"}) differ from the
    current official ones - most likely an older version of the character: [message]."""
    out = []
    for name, k in sorted(types.items()):
        o = kind(name)
        if o is None:
            out.append(f"{name}: not an official character (homebrew, or renamed)")
        elif o != k:
            out.append(f"{name}: used as {k}, officially {o} now - an older version?")
    return out
