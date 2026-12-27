"""What Jarvis says, and how it recognizes the few phrases that control it."""

import re
from difflib import SequenceMatcher

NAME = "Sina"

# {you} is your name, or whatever you asked Jarvis to call you. See what_to_call() in memory.py.
GREETINGS = ("Hey {you}.", "Hey {you}, what's up?", "Hey {you}, I'm listening.")
CHECK_IN = "Hey {you}, is that all?"
GOODBYE = "Anytime, {you}."
KEEP_GOING = "Okay, take your time."
SWITCHED = {
    "light": "Okay, I'm on the light model.",
    "smart": "Okay, I'm on a smarter model now.",
    "smartest": "Okay, I'm on my smartest model now.",
}
FIXED = (*GREETINGS, GOODBYE, CHECK_IN, KEEP_GOING, *SWITCHED.values())  # everything above

# Small words that may come before or after a control phrase
_FILLER = (
    r"(?:ok|okay|alright|all right|yes|yeah|yep|no|nope|and|well|so|hey|jarvis|thanks|thank you|bye"
    r"|for now|for today|i think|i guess|so much|very much|please|um|umm|uh|uhm|hmm|oh|actually|sorry"
    r"|awesome|perfect|great|good|cool|nice|amazing|wonderful|sounds good|got it|i'm good|i'm done|man)"
)
_ENDINGS = (
    r"(?:(?:that's|thats|that is|that'll be|that will be|that would be) all(?: i (?:need|needed|want|wanted|have|had))?"
    r"|that's it|can't all|that all|that's al|that's old"  # the last four are how "that's all" can be misheard
    r"|(?:stop listening|go to sleep|mute yourself)(?: to me)?(?: now)?"
    r"|thanks jarvis|thank you jarvis|bye jarvis|goodbye jarvis|goodbye|bye bye"
    r"|(?:talk to|see) you(?: later| soon| tomorrow| then)?)"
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
    """True for "Hey Jarvis", and for the ways it gets misheard, such as "Hey Javis" or "A Jarvis"."""
    words = _clean(text).split()
    for place, word in enumerate(words):
        if not _sounds_like_jarvis(word, alone=len(words) <= 2):
            continue
        before = words[place - 1] if place else None
        if before in ("hey", "hi", "hello", "ok", "okay") or len(words) == 1:
            return True
        # The start of "hey" is easily lost, but only trust that at the very beginning.
        if place == 1 and before in ("a", "eh", "he", "hay", "k", "kay", "day", "they", "tay"):
            return True
    return False


def _sounds_like_jarvis(word, alone):
    if re.fullmatch(r"(?:j|ch|g)[aeo]+h?r?[vb]+[eiou]+r?[sz]?", word):  # javis, jervis, jobbers
        return True
    # Rougher guesses, such as "Hey Jaws", only count when nothing else was said.
    close = word[0] == "j" and SequenceMatcher(None, word, "jarvis").ratio() >= 0.6
    return alone and (close or word in ("jobs", "johns"))


def is_goodbye(text):
    return _is_only(_ENDINGS, text)


# While Jarvis is talking: small sounds that only show you're following, and ways to make it stop.
# A single letter is a mumbled "okay" or "mhm".
_FOLLOWING = (
    r"(?:mhm|\b[a-z]\b|mm|mmm|hm|hmm|mm hmm|mmhmm|uh huh|um|uh|ah|oh|aha|ha|haha|huh|wow|yeah|yep|yes|yup|ok|okay|right"
    r"|sure|true|cool|nice|good|great|awesome|amazing|perfect|wonderful|interesting|really|i see|got it)"
)
_STOPS = (
    r"(?:stop(?: it| that| talking| there| now)?|(?:wait|hold on|hang on)(?: a (?:second|minute|sec|moment))?|pause"
    r"|excuse me|sorry|pardon|enough|that's enough|quiet|be quiet|shush|shh|never mind|nevermind|cancel"
    r"|one (?:second|sec|moment|minute)|hey|hello|listen|jarvis|javis)"
)
# Your first words can get garbled while Jarvis is still talking, as in "John is stop" or "Java Scott"
_ENDS_WITH_STOP = r"(?!.*(?:n't|not|never) )(?:\S+ ){0,2}(?:stop|wait|hold on|hang on|excuse me)"
_JARVIS_STOP = r"(?:jarvis|javis|java) s[tc]\S*(?: her)?"
_REAL_WORDS = "bye|what|why|how|who|where|when|no|continue|again|repeat|next|louder|quieter|faster|slower"


def is_only_following(text):
    """True for "mhm" and "oh wow", which don't mean Jarvis should stop."""
    return bool(re.fullmatch(rf"(?:{_FOLLOWING} ?)+", _clean(text)))


def is_only_a_stop(text):
    """True for "stop" and "oh sorry, excuse me", when nothing else was asked."""
    stops = rf"(?:(?:{_FILLER}|can you|could you|just) )*(?:{_STOPS}(?: {_FILLER})* ?)+"
    return is_wake_phrase(text) or bool(re.fullmatch(f"{stops}|{_ENDS_WITH_STOP}|{_JARVIS_STOP}", _clean(text)))


def is_lone_word(text):
    """True for a single unexpected word, which is most likely a garbled "stop", like "Starbucks"."""
    return bool(re.fullmatch(rf"(?!(?:{_REAL_WORDS})$)\S+", _clean(text))) and not is_goodbye(text)


def is_echo(text, saying):
    """True if this is just what Jarvis was saying, picked up by the microphone."""
    heard, spoken = _clean(text), _clean(saying)
    words = heard.split()
    match = SequenceMatcher(None, words, spoken.split(), autojunk=False).find_longest_match()
    if words and (match.size == len(words) or match.size >= max(3, 0.6 * len(words))):
        return True
    # Some words may be garbled, such as "plate for copies off" for "place four copies of"
    pieces = SequenceMatcher(None, heard, spoken, autojunk=False).get_matching_blocks()
    same = [piece for piece in pieces if piece.size >= 3]
    close = same and same[-1].b + same[-1].size - same[0].b <= 1.3 * len(heard)
    return len(words) >= 3 and bool(close) and sum(piece.size for piece in same) >= 0.7 * len(heard)


def is_only_a_pause(text):
    """True for sounds people make before they start, such as "So, um"."""
    return bool(re.fullmatch(r"(?:(?:um|umm|uh|uhm|hmm|so|and|well|like) ?)+", _clean(text)))


def trails_off(text):
    """True if you seem to be in the middle of a sentence, such as "Can you look for, uh"."""
    words = _clean(text).split()
    if not words or words[-1] in ("um", "umm", "uh", "uhm", "hmm"):
        return bool(words)
    unfinished = ("and", "but", "or", "because", "the", "a", "an", "my", "to", "for", "of", "with", "from")
    return words[-1] in unfinished and not text.rstrip().endswith(("?", "!"))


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
