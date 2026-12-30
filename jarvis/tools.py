"""The menu of actions Claude can choose from. They're in actions.py, music.py and memory.py."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

from jarvis import actions, memory, music
from jarvis.problems import report

SERVER = "jarvis"
END = "end_conversation"
SLOW = ("play_music", "show_music")  # these take several seconds


def _text(description):
    return {"type": "string", "description": description}


def _choice(*options):
    return {"type": "string", "enum": list(options)}


_MUSIC = {
    "kind": _choice(*music.LIBRARY),
}
_WHICH_MUSIC = {
    "name": _text("The name of the song, album, artist or playlist, spelled the way it really is: when "
                  "you hear 'the weekend', they may mean the artist The Weeknd"),
    "artist": _text("Who made the song or album. Always fill it in if you know, to get the right version"),
    "in_library": {
        "type": "boolean",
        "description": "Only look in their own library. Use it when they say 'my songs', 'my music' or "
                       "'downloaded', and leave it out otherwise.",
    },
}


def _end_conversation():
    return "It will end after your reply. Say one short goodbye, or nothing more if you already did."


# name, what Claude is told about it, what it needs, optional extras, and the function to run
MENU = [
    (
        "open_app",
        "Open an app that's installed on this computer. If several match, ask which one.",
        {"name": _text("The app's name, such as Google Chrome")}, {}, actions.open_app,
    ),
    (
        "open_website",
        "Open a web page in the browser.",
        {"address": _text("The web address, such as youtube.com")}, {}, actions.open_website,
    ),
    (
        "search_in_browser",
        "Show search results in the browser, for requests like 'google this', 'find it on YouTube' "
        "or 'show me on the map'. To find something out and say the answer, use WebSearch instead.",
        {"site": _choice(*actions.SEARCH_PAGES), "words": _text("What to search for")}, {},
        actions.search_in_browser,
    ),
    (
        "show_calendar",
        "Put the user's Google Calendar on the screen at a date, for requests like 'show me Friday' or "
        "'go to next week', and along with your answer to 'what do I have today?'. It only shows it, so "
        "look the events up to know what's on.",
        {
            "view": _choice(*actions.CALENDAR_VIEWS),
            "day": _text("The date to show, such as 2027-01-31. For a week or month, any day in it"),
        },
        {}, actions.show_calendar,
    ),
    (
        "close_tab",
        "Close one tab in Chrome, when the user asks. 'This tab' always means the one showing. 'Close "
        "it' or 'close the calendar' after you opened a page means the one opened by you.",
        {"which": _choice(*actions.TABS)},
        {"name": _text("Only for by_name: words from the tab's title, such as YouTube")}, actions.close_tab,
    ),
    (
        "change_window",
        "Minimize, maximize or bring back the window of an app that's already open.",
        {"change": _choice(*actions.WINDOW_CHANGES)},
        {"app": _text("The app's name, such as Google Chrome. Leave it out for 'this', the one in front")},
        actions.change_window,
    ),
    (
        "change_volume",
        "Change the computer's volume. Up and down move it by 10; set needs a level.",
        {"change": _choice("set", "up", "down", "mute", "unmute")},
        {"level": {"type": "integer", "minimum": 0, "maximum": 100}}, actions.change_volume,
    ),
    (
        "play_music",
        "Play a song, album, artist or playlist in Apple Music, or put it in the queue. It can play "
        "anything Apple Music has, and the user's own playlists. It takes about ten seconds, so before "
        "you call it, always say what you're doing, like 'Putting on some Drake.'",
        _MUSIC,
        {
            **_WHICH_MUSIC,
            "when": {
                **_choice(*music.WHEN),
                "description": "now, which is what 'play' means, next for right after this song, or last "
                               "for the end of the queue",
            },
            "shuffle": {"type": "boolean", "description": "Only if they ask to shuffle an album or playlist"},
        },
        music.play_music,
    ),
    (
        "show_music",
        "Put an artist, album, song or playlist on the screen in Apple Music without playing it. It also "
        "tells you what they have: use in_library with an artist to see their songs by that artist, or "
        "leave out the name to see all their playlists.",
        _MUSIC, _WHICH_MUSIC, music.show_music,
    ),
    (
        "whats_playing",
        "Find out which song Apple Music is playing, and which page is open there, such as when they say "
        "'this song' or 'this album'.",
        {}, {}, music.whats_playing,
    ),
    (
        "press_media_key",
        "Pause, resume or skip music or video that's already open. Play and pause are the same key.",
        {"key": _choice(*actions.MEDIA_KEYS)}, {}, actions.press_media_key,
    ),
    (
        "find_files",
        "Find files and folders by name in the user's own folders. Returns a numbered list.",
        {"name": _text("One or more words from the name. Fewer words find more.")}, {}, actions.find_files,
    ),
    (
        "open_file",
        "Open a file or folder that find_files found.",
        {"number": {"type": "integer", "description": "Its number in the find_files list"}}, {}, actions.open_file,
    ),
    (
        "remember",
        "Save a lasting fact about the user for future conversations.",
        {"fact": _text("One short sentence that makes sense on its own, with any date written in full")},
        {
            "replaces": {"type": "integer", "description": "The number of an old fact that this one updates"},
            "call_them": _text("Only if the fact is what to call the user: just that word, such as Sir"),
        },
        memory.remember,
    ),
    (
        "forget",
        "Delete facts you remember about the user, when they ask you to.",
        {"numbers": {"type": "array", "items": {"type": "integer"}, "minItems": 1}}, {}, memory.forget,
    ),
    (
        END,
        "End the conversation and turn the microphone off until the user calls you again. Use it every "
        "time they say goodbye or are finished talking to you, even if it's a bit misheard, and call it "
        "before you write your goodbye. A simple 'thanks' isn't a goodbye.",
        {}, {}, _end_conversation,
    ),
]

BUILT_IN = ["WebSearch"]  # Claude's own web search, for answers it says out loud
ALLOWED = BUILT_IN + [f"mcp__{SERVER}__{name}" for name, *_ in MENU]


def _ends_conversation(name, details):
    """Saying goodbye does. So does starting music, or Jarvis would hear the singing as you talking."""
    return name == END or (name == "play_music" and details.get("when", "now") == "now")


def make_server(get_question, is_cancelled, on_slow, on_done):
    """Package the menu for Claude.

    get_question() is the number of the question being answered. is_cancelled(number) is checked right
    before acting, so a click can still stop an action, even if you've asked something else since.
    on_slow() is called before an action that takes several seconds.
    on_done(name, ends) is called after each action that worked. ends means the conversation is over.
    """
    from claude_agent_sdk import create_sdk_mcp_server, tool

    worker = ThreadPoolExecutor(max_workers=1)  # one action at a time, away from the conversation

    def run(action, details, question):
        if is_cancelled(question):
            return "Cancelled by the user.", False
        music.stop_when(lambda: is_cancelled(question))  # finding music takes a while, so it checks again
        try:
            return action(**details), True
        except actions.ActionError as problem:
            return str(problem), False
        except Exception as error:
            # Only what kind of error it was, because the rest could include your file names
            report(f"{action.__name__} failed: {type(error).__name__}")
            return "That didn't work.", False

    def make_tool(name, description, needs, extras, action):
        schema = {
            "type": "object",
            "properties": {**needs, **extras},
            "required": list(needs),
            "additionalProperties": False,
        }

        @tool(name, description, schema)
        async def handler(details):
            print(f"Action: {name} {details}", flush=True)
            question = get_question()
            if name in SLOW:
                on_slow()
            result, worked = await asyncio.get_running_loop().run_in_executor(worker, run, action, details, question)
            if worked and not is_cancelled(question):
                on_done(name, _ends_conversation(name, details))
            return {"content": [{"type": "text", "text": result}], "is_error": not worked}

        return handler

    return create_sdk_mcp_server(SERVER, tools=[make_tool(*item) for item in MENU])
