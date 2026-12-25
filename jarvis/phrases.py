"""What Jarvis says, and how it recognizes the few phrases that control it."""

import re

NAME = "Sina"

GREETINGS = (f"Hey {NAME}.", f"Hey {NAME}, what's up?", f"Hey {NAME}, I'm listening.")
CHECK_IN = f"Hey {NAME}, is that all?"
GOODBYE = f"Anytime, {NAME}."
KEEP_GOING = "Okay, take your time."

# Small words that may come before or after a control phrase
_FILLER = r"(?:ok|okay|alright|all right|yes|yeah|yep|no|nope|and|well|so|hey|jarvis|thanks|thank you|bye|for now|for today)"
_ENDINGS = (
    r"(?:that's all|that is all|that'll be all|that will be all|that's it"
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
