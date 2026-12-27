"""What Jarvis remembers. There are two kinds:

Overall  lasting facts, kept in a text file on this computer until you ask Jarvis to forget them
Session  what was said since you brought Jarvis up, never saved, and gone once you send it away
"""

import re
import threading
from datetime import date

from jarvis.actions import ActionError
from jarvis.models import MODEL_FOLDER
from jarvis.phrases import NAME

FILE = MODEL_FOLDER.parent / "memory.txt"  # one fact per line, so you can read and edit it
MOST_FACTS = 100  # Claude reads all of them in every conversation, so keep the list short
LONGEST_FACT = 300  # letters
LONGEST_SESSION = 6000  # letters; the oldest parts are dropped after that
LONGEST_NAME = 30  # letters

# At the end of the fact about what to call you, for the phrases Jarvis says without asking Claude
_CALL_THEM = re.compile(r" ?\[call them: ([^\[\]]+)\]")

_lock = threading.Lock()
_numbered = {}  # the facts by the numbers Claude knows them by
_session = []  # [who, what they said]


# Overall memory: remember() and forget() are on Claude's menu in tools.py

def remember(fact, replaces=None, call_them=None):
    fact = " ".join(fact.split())
    call_them = " ".join(re.sub(r"[\[\]{}]", " ", call_them or "").split())[:LONGEST_NAME].strip()
    if not fact:
        raise ActionError("There's nothing to remember.")
    if len(fact) > LONGEST_FACT:
        raise ActionError(f"That's too long. Say it in under {LONGEST_FACT} letters.")
    if call_them:
        fact = f"{_CALL_THEM.sub('', fact)} [call them: {call_them}]"
    with _lock:
        lines = _read()
        if any(_without_date(line).lower() == fact.lower() for line in lines):
            return "You already remember that."
        line = f"{date.today()}: {fact}"
        old = _numbered.get(replaces)
        if replaces is not None and old not in lines:
            raise ActionError(f"There's no fact number {replaces}.")
        if old:
            lines[lines.index(old)] = line
            number = replaces
        elif len(lines) >= MOST_FACTS:
            raise ActionError("Your memory is full. Ask which facts to forget first.")
        else:
            lines.append(line)
            number = max(_numbered, default=0) + 1
        _write(lines)
        _numbered[number] = line
    return f"Saved as number {number}."


def forget(numbers):
    with _lock:
        lines = _read()
        gone = [_numbered[number] for number in dict.fromkeys(numbers) if _numbered.get(number) in lines]
        if not gone:
            raise ActionError("There's no fact with that number.")
        _write([line for line in lines if line not in gone])
    return "Forgotten: " + "; ".join(_without_date(line) for line in gone)


def what_to_call():
    """Your name, or what you asked Jarvis to call you, such as Sir."""
    try:
        with _lock:
            lines = _read()
    except OSError:  # another program is using the file right now
        return NAME
    names = [match[1].strip() for line in lines if (match := _CALL_THEM.search(line))]
    return names[-1] if names else NAME  # the last one is the newest


def _read():
    if not FILE.exists():
        return []
    # utf-8-sig, because Notepad may add an invisible mark at the start
    lines = FILE.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    return [line.strip() for line in lines if line.strip()]


def _write(lines):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    # Write another file first, so a crash halfway can't lose your memories.
    partial = FILE.with_name(FILE.name + ".part")
    partial.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    partial.replace(FILE)


def _without_date(line):
    start, colon, fact = line.partition(": ")
    return fact if colon and start.count("-") == 2 and len(start) == 10 else line


# Session memory

def note(who, text):
    """Add something that was just said."""
    if _session and _session[-1][0] == who:
        _session[-1][1] += " " + text
    else:
        _session.append([who, text])
    while len(_session) > 1 and sum(len(said) for _, said in _session) > LONGEST_SESSION:
        _session.pop(0)


def end_session():
    _session.clear()


def for_claude():
    """Both memories as text, for the start of a conversation."""
    with _lock:
        lines = _read()[-MOST_FACTS:]
        _numbered.clear()
        _numbered.update(enumerate(lines, 1))
    facts = "\n".join(f"{number}. {line}" for number, line in _numbered.items())
    parts = [f"What you remember about {NAME}, with the date you learned it:\n{facts or 'Nothing yet.'}"]
    if _session:
        said = "\n".join(f"{who}: {text}" for who, text in _session)
        parts.append(f"What you and {NAME} already talked about in this session:\n{said}")
    return "\n\n".join(parts)
