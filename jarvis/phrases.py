"""What Jarvis says, and how it recognizes the few phrases that control it."""

import re

NAME = "Sina"

GREETINGS = (f"Hey {NAME}.", f"Hey {NAME}, what's up?", f"Hey {NAME}, I'm listening.")
CHECK_IN = f"Hey {NAME}, is that all?"
GOODBYE = f"Anytime, {NAME}."
KEEP_GOING = "Okay, take your time."
SWITCHED = {
    "light": "Okay, I'm on the light model.",
    "smart": "Okay, I'm on a smarter model now.",
    "smartest": "Okay, I'm on my smartest model now.",
}
FIXED = (*GREETINGS, GOODBYE, CHECK_IN, KEEP_GOING, *SWITCHED.values())  # everything above

# Small words that may come before or after a control phrase
_FILLER = r"(?:ok|okay|alright|all right|yes|yeah|yep|no|nope|and|well|so|hey|jarvis|thanks|thank you|bye|for now|for today|i think|i guess|so much|very much|please)"
_ENDINGS = (
    r"(?:(?:that's|thats|that is|that'll be|that will be|that would be) all(?: i (?:need|needed|want|wanted|have|had))?"
    r"|that's it|(?:stop listening|go to sleep|mute yourself)(?: to me)?(?: now)?"
    r"|thanks jarvis|thank you jarvis|bye jarvis|goodbye jarvis|goodbye|bye bye)"
)
_YES = r"(?:yes|yeah|yep|yup|sure|i'm done|i am done|i'm good|that's right)"
_NO = r"(?:no|nope|nah|not yet|wait|hold on|one second|give me a minute|i'm still thinking|i'm thinking)"


def _clean(text):
    text = text.lower().replace("\u2019", "'")
    return " ".join(re.sub(r"[^a-z' ]", " ", text).split())


def _is_only(phrase, text):
    """True if the text is just this phrase, give or take some filler words."""
    return bool(re.fullmatch(rf"(?:{_FILLER} )*{phrase}(?: {_FILLER})*", _clean(text)))


def is_wake_phrase(text):
    text = _clean(text)
    return text == "jarvis" or bool(re.search(r"\b(?:hey|hi|hello|ok|okay) jarvis\b", text))


def is_goodbye(text):
    return _is_only(_ENDINGS, text)


def is_yes(text):
    return _is_only(_YES, text)


def is_no(text):
    return _is_only(_NO, text)


# Asking for another model, such as "use a smarter model" or "use Opus and explain gravity"
_MODEL_WORDS = {
    "light": r"light|lighter|lightest|small|smaller|normal|regular|default|basic|fast|faster|lower|cheaper|haiku",
    "up": r"smart|smarter|better|higher|stronger|bigger|more powerful",
    "smart": r"sonnet",
    "smartest": r"smartest|best|highest|strongest|biggest|most powerful|opus",
}
_NAMES = r"haiku|sonnet|opus"
_ASK = r"(?:(?:can|could) you |please |i want you to |i want to |let's |jarvis |hey |okay |ok |now )*"
_SWITCH = r"(?:use|try|switch(?: back)? to|change(?: back)? to|go(?: back)? to|move(?: up| back)? to)"


def model_request(text, level):
    """Spot a request to change models.

    Returns the level to use and the question that came with it ("" if there was none),
    or (None, text) if this isn't about models.
    """
    cleaned = _clean(text)
    if re.match(rf"{_ASK}(?:think|think really|think very) (?:hard|harder|deep|deeper|deeply|carefully)\b", cleaned):
        return (level if level == "smartest" else "smart"), text

    for new_level, words in _MODEL_WORDS.items():
        match = re.match(
            rf"{_ASK}{_SWITCH} (?:the |a |an |your )?"
            rf"(?:(?:{words}) (?:model|brain|version|mode)|(?:claude )?(?={_NAMES})(?:{words})(?: model)?)\b"
            rf"(?: please)?(?: (?:and|to|for|then)\b)?",
            cleaned,
        )
        if match:
            if new_level == "up":
                new_level = "smart" if level == "light" else "smartest"
            rest = cleaned[match.end() :].strip()
            only_filler = re.fullmatch(rf"(?:{_FILLER}|please|this|this one|that|me|now| )*", rest)
            return new_level, "" if only_filler else rest
    return None, text
