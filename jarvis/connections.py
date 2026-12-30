"""Your Google Calendar and Notion, through the connections on your Claude account.

You connect and disconnect them yourself on claude.ai, so Jarvis never sees a password. Claude
uses them directly. This file picks the few tools it gets, and checks each one before it runs.
"""

import json

from jarvis.phrases import NAME

CALENDAR = "mcp__claude_ai_Google_Calendar__"
NOTION = "mcp__claude_ai_Notion__notion-"

# Everything else that's connected to your Claude account stays shut out.
ADDRESSES = ["https://calendarmcp.googleapis.com/mcp/v1", "https://mcp.notion.com/mcp"]
SETTINGS = json.dumps({"allowedMcpServers": [{"serverUrl": address} for address in ADDRESSES]})

READ = [CALENDAR + name for name in ("list_events", "search_events", "list_calendars")]
READ += [NOTION + name for name in ("search", "fetch", "query-data-sources")]
CHANGE = [CALENDAR + "create_event", CALENDAR + "update_event"]
CHANGE += [NOTION + "create-pages", NOTION + "update-page"]
ALLOWED = READ + CHANGE

# Claude can't use any tool that isn't in ALLOWED. These are the ones there are today. Hiding them
# as well means Claude doesn't have to read about them, which saves a lot of your usage.
HIDDEN = [CALENDAR + name for name in ("delete_event", "respond_to_event", "suggest_time", "get_event")]
HIDDEN += [NOTION + name for name in (
    "complete-*", "convert-*", "delete-*", "download-*", "duplicate-*", "get-*", "link-*", "list-*",
    "memory-*", "move-*", "resolve-*", "restore-*", "set-*", "upload-*", "view-*", "query-meeting-notes",
    "create-attachment", "create-comment", "create-database", "create-file-upload", "create-folder",
    "create-meeting-note", "create-suggested-edit", "create-view", "update-comment", "update-data-source",
    "update-folder", "update-page-favorites", "update-sidebar-tabs", "update-skill-settings", "update-view",
)]

GUESTS = ("attendees", "attendeeEmails", "addedAttendees", "addedAttendeeEmails", "removedAttendeeEmails")
SMALL_CHANGES = ("insert_content", "update_content", "update_properties")
# These send words to the internet: the first two to a website, the others to Apple's music search
SENDS_WORDS = tuple("mcp__jarvis__" + name for name in (
    "open_website", "search_in_browser", "play_music", "show_music",
))


class Guard:
    """Checks what Claude wants to do. There's a new one for every conversation."""

    def __init__(self, get_question, get_last_answer, is_cancelled, on_change):
        self._get_question = get_question  # the number of the question being answered
        self._get_last_answer = get_last_answer  # what Jarvis said before that question
        self._is_cancelled = is_cancelled
        self._on_change = on_change  # called with the tool's name after a change that worked
        self._read_during = None  # the last question that needed your calendar or Notion
        self._has_guests = {}  # event: whether other people are in it

    def hooks(self):
        """The checks, in the form Claude's library wants them."""
        from claude_agent_sdk import HookMatcher

        return {
            # If a check itself breaks, the tool doesn't run.
            "PreToolUse": [HookMatcher(hooks=[self._before], on_failure="block")],
            "PostToolUse": [HookMatcher(hooks=[self._after])],
        }

    async def _before(self, call, _id, _context):
        tool, details = call["tool_name"], call["tool_input"]
        if tool in SENDS_WORDS and self._read_during == self._get_question():
            # Someone else may have written the event or page, and it could try to make Claude
            # send what it just read to their website.
            return _answer("deny", "You just read something private, so don't open or play anything yet. "
                                   f"Say what you found, and do it if {NAME} then asks you to.")
        if tool not in ALLOWED:
            return {}  # tools.py checks its own actions
        print(f"Action: {tool.rsplit('__', 1)[-1]}", flush=True)
        problem = "Cancelled by the user." if self._is_cancelled() else self._find_problem(tool, details)
        if problem:
            return _answer("deny", problem)
        if tool in CHANGE and tool.startswith(NOTION):
            # Wait until Notion has really saved it, so Jarvis doesn't say "done" too early.
            return _answer("allow", details={**details, "allow_async": False})
        return {}

    def _find_problem(self, tool, details):
        """Why Claude can't do this, or None if it can."""
        if tool.startswith(CALENDAR):
            if any(details.get(field) for field in GUESTS):
                return "You can't invite or remove people, because Google emails them. Offer to do the rest."
            if tool == CALENDAR + "update_event":
                return self._find_guests(details.get("eventId"))
        elif tool == NOTION + "update-page":
            if details.get("command") not in SMALL_CHANGES or details.get("allow_deleting_content"):
                return "You can only add to a page or change parts of it, not replace or delete it."
        elif tool == NOTION + "fetch" and str(details.get("id")).startswith("notion://"):
            return "You don't need that. Write simple text, with - for bullets and - [ ] for to-dos."
        return None

    def _find_guests(self, event):
        if event not in self._has_guests:
            return "Look the event up first, with list_events or search_events."
        if not self._has_guests[event]:
            return None
        # Did Jarvis just warn you and ask? Then what you said now is your answer.
        last_answer = self._get_last_answer().lower()
        if all(word in last_answer for word in ("google", "email", "?")):
            return None
        return (f"Other people are in this event. Tell {NAME} that Google will email them, in those words, "
                "and ask if that's okay. Only if the answer is yes, do this again.")

    async def _after(self, call, _id, _context):
        tool = call["tool_name"]
        if tool in ALLOWED:
            self._read_during = self._get_question()
            if tool.startswith(CALENDAR):
                self._note_guests(call["tool_response"])
        if tool in CHANGE:
            self._on_change(tool)
        return {}

    def _note_guests(self, response):
        for event in _find_events(response):
            guests = any(not guest.get("self") for guest in event.get("attendees") or [])
            # The second one is for changing all the times of an event that repeats
            for number in (event["id"], event.get("recurringEventId")):
                if number:
                    self._has_guests[number] = guests or self._has_guests.get(number, False)


def _find_events(answer):
    """Every event in an answer from Google Calendar, however it's packed."""
    if isinstance(answer, str) and answer.lstrip()[:1] in ("{", "["):
        try:
            answer = json.loads(answer)
        except ValueError:
            return
    if isinstance(answer, dict):
        if "id" in answer and "start" in answer:
            yield answer
            return
        answer = list(answer.values())
    if isinstance(answer, list):
        for part in answer:
            yield from _find_events(part)


def _answer(decision, reason=None, details=None):
    answer = {"hookEventName": "PreToolUse", "permissionDecision": decision}
    if reason:
        answer["permissionDecisionReason"] = reason
    if details:
        answer["updatedInput"] = details
    return {"hookSpecificOutput": answer}
