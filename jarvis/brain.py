"""Jarvis's brain: sends what you said to Claude and hands back the answer.

It uses your Claude Code login, so questions count toward your Claude plan. Each
conversation starts fresh, which keeps usage low because old chats aren't sent again.
"""

import asyncio
import re
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from jarvis.models import LOADING, MODEL_FOLDER
from jarvis.phrases import NAME

# From lightest to strongest. Every conversation starts on the first one.
LEVELS = {
    "light": "claude-haiku-5-5",
    "smart": "claude-sonnet-5-6",
    "smartest": "claude-opus-5-6",
}
EFFORT = "medium"  # how much Claude thinks before answering: low, medium or high
MAX_SECONDS = 180

PERSONALITY = f"""You are Jarvis, {NAME}'s personal voice assistant on their Windows laptop. \
You are warm, quick and a little witty.

Everything you write is read aloud, so write the way people talk: plain sentences, with no \
lists, headings, symbols, links or code. Answer in one to three short sentences unless \
{NAME} asks for more detail. For hard questions, lead with your answer and then the main reason.

{NAME}'s words come from speech recognition, so some may be misheard. Go with the likeliest \
meaning, and ask if you really can't tell.

You can only talk for now. You can't open apps, browse the web or see the screen yet, so if \
{NAME} asks for that, say you can't do it yet. Never claim to have done something you didn't."""

ERRORS = {
    "rate_limit": "You've reached your Claude limit for now, so I can't think until it resets.",
    "authentication_failed": "I'm not signed in to Claude. Open a terminal, run claude, and sign in.",
    "billing_error": "Claude says there's a problem with your plan.",
}
PAID_USAGE = "You've used up your Claude plan for now, so I'm stopping before it costs you extra."
NEAR_LIMIT = "By the way, you're getting close to your Claude limit."


class Brain(QObject):
    # Each signal starts with the question's number, so late answers can be ignored.
    sentence = Signal(int, str)
    finished = Signal(int)
    failed = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.level = "light"
        self._question = 0  # number of the latest question
        self._stopped = 0  # questions up to this number were cancelled
        self._client = None
        self._model = None  # the model that conversation is using now
        self._answering = False
        self._blocked_until = 0  # don't ask again before this time
        self._warned = False

        # Claude's library is asynchronous, so it gets its own thread and event loop.
        self._loop = asyncio.new_event_loop()
        self._jobs = asyncio.Queue()
        self._thread = threading.Thread(target=self._loop.run_until_complete, args=(self._work(),))
        self._thread.daemon = True
        self._thread.start()

    def begin(self):
        """Start a new conversation on the light model."""
        self.level = "light"
        self._add_job("begin")

    def ask(self, text):
        """Send a question. Returns its number; the answer arrives through the signals."""
        self._question += 1
        self._add_job("ask", self._question, text, LEVELS[self.level])
        return self._question

    def stop(self):
        """Forget about the answer that's being written."""
        if self._stopped < self._question:
            self._stopped = self._question
            self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._interrupt()))

    def end(self):
        """End the conversation."""
        self.stop()
        self._add_job("end")

    def close(self):
        """Shut down when Jarvis quits."""
        self.stop()
        self._add_job("quit")
        self._thread.join(timeout=5)

    def _add_job(self, *job):
        self._loop.call_soon_threadsafe(self._jobs.put_nowait, job)

    # Everything below runs on the brain's own thread

    async def _work(self):
        with LOADING:
            import claude_agent_sdk  # noqa: F401  (slow the first time, so do it at startup)
        while True:
            job, *details = await self._jobs.get()
            if job in ("begin", "end", "quit"):
                await self._disconnect()
            if job == "quit":
                return
            if job == "begin":
                try:
                    await self._connect()  # early, so your first answer comes sooner
                except Exception:
                    await self._disconnect()  # asking will try again and report the problem
            elif job == "ask":
                await self._answer(*details)

    async def _connect(self):
        from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

        folder = MODEL_FOLDER.parent / "brain"  # an empty folder, so it sees none of your files
        folder.mkdir(parents=True, exist_ok=True)
        options = ClaudeAgentOptions(
            model=LEVELS["light"],
            effort=EFFORT,
            system_prompt=PERSONALITY,
            cwd=folder,
            include_partial_messages=True,  # send the answer while it's being written
            # Only talking: no tools, plugins or Claude Code settings.
            tools=[],
            skills=[],
            setting_sources=[],
            strict_mcp_config=True,
            extra_args={"no-session-persistence": None},  # don't save chats on this computer
            # Always use the Claude Code login, never a pay-per-use key.
            env={"ANTHROPIC_API_KEY": "", "ANTHROPIC_AUTH_TOKEN": ""},
        )
        self._client = ClaudeSDKClient(options)
        await self._client.connect()
        self._model = LEVELS["light"]

    async def _disconnect(self):
        client, self._client = self._client, None
        if client:
            try:
                await client.disconnect()
            except Exception:
                pass  # it's going away anyway

    async def _interrupt(self):
        if self._client and self._answering:
            try:
                await self._client.interrupt()
            except Exception:
                pass  # it had just finished

    async def _answer(self, number, text, model):
        if number <= self._stopped:
            return
        if time.time() < self._blocked_until:
            self.failed.emit(number, PAID_USAGE)
            return
        self._answering = True
        try:
            async with asyncio.timeout(MAX_SECONDS):
                if not self._client:
                    await self._connect()
                if model != self._model:
                    await self._client.set_model(model)
                    self._model = model
                problem = await self._stream_answer(number, text)
        except TimeoutError:
            await self._disconnect()
            problem = "Sorry, that took too long, so I stopped."
        except Exception as error:
            print(f"Claude error: {error}", flush=True)
            await self._disconnect()
            problem = "Sorry, I couldn't reach Claude. Check your internet connection."
        finally:
            self._answering = False

        if number <= self._stopped:
            return
        if problem:
            self.failed.emit(number, problem)
        else:
            self.finished.emit(number)

    async def _stream_answer(self, number, text):
        """Pass the answer on one sentence at a time. Returns what went wrong, if anything."""
        from claude_agent_sdk import AssistantMessage, RateLimitEvent, ResultMessage, StreamEvent

        now = datetime.now().strftime("%A, %B %d, %Y, %I:%M %p")
        await self._client.query(f"[It is {now}]\n{text}")

        unfinished, problem, said_something, near_limit = "", None, False, False
        async for message in self._client.receive_response():
            if isinstance(message, StreamEvent):
                delta = message.event.get("delta", {})
                if delta.get("type") == "text_delta":
                    *sentences, unfinished = split_sentences(unfinished + delta["text"])
                    for sentence in sentences:
                        said_something |= self._say(number, sentence)
            elif isinstance(message, AssistantMessage) and message.error:
                problem = ERRORS.get(message.error, "Sorry, Claude had a problem with that.")
            elif isinstance(message, RateLimitEvent):
                info = message.rate_limit_info
                near_limit = info.status == "allowed_warning"
                if info.raw.get("isUsingOverage"):
                    self._blocked_until = info.resets_at or time.time() + 3600
            elif isinstance(message, ResultMessage) and message.is_error and not problem:
                problem = "Sorry, Claude had a problem with that."

        if problem:
            return problem
        said_something |= self._say(number, unfinished)
        if near_limit and not self._warned:
            self._warned = True
            self._say(number, NEAR_LIMIT)
        return None if said_something else "Sorry, I don't have an answer for that."

    def _say(self, number, sentence):
        sentence = make_speakable(sentence)
        if sentence and number > self._stopped:
            self.sentence.emit(number, sentence)
        return bool(sentence)


def split_sentences(text):
    """Split after sentence endings. The last piece is whatever isn't finished yet."""
    return re.split(r"(?<=[.!?])\s+|\n+", text)


def make_speakable(text):
    """Remove symbols that would sound odd when read aloud."""
    text = re.sub(r"^\s*(?:[-*\u2022]|#+)\s+", "", text)
    return re.sub(r"[*`_#]", "", text).strip()
