"""The conductor: decides what Jarvis does when, and keeps the orb in step.

away       the orb is hidden and the microphone is off
waiting    the orb is up, listening only for "Hey Jarvis"
checking   something sounded like "Hey Jarvis"; making sure
listening  in a conversation, and it's your turn
thinking   working out what you said, or waiting for Claude
speaking   Jarvis is talking
interrupted  you talked over Jarvis, so it's quiet while it checks what you said
"""

import random

from PySide6.QtCore import QObject, QTimer

from jarvis import memory, music_volume, phrases
from jarvis.listener import OVER, PAUSE, TALK, WAKE
from jarvis.problems import report

QUIET_MINUTES = 5  # after this long without a word, ask "is that all?"
ANSWER_SECONDS = 60  # and if nobody answers that, go back to waiting
MUSIC_SECONDS = 15  # Apple Music is silent while you talk, so after this long without a word, bring it back
FINISH_SECONDS = 4  # if you stop in the middle of a sentence, wait this long for the rest
LEVEL_MS = 33  # how often the orb reacts to a voice
REST_MINUTES = 10  # after being away this long, give back the memory for hearing and talking

ORB_STATES = {
    "listening": "listening", "thinking": "thinking", "speaking": "speaking", "interrupted": "listening",
}


class Assistant(QObject):
    def __init__(self, orb, caption, listener, transcriber, speaker, brain):
        super().__init__()
        self.mode = "away"
        self._orb = orb
        self._caption = caption
        self._listener = listener
        self._transcriber = transcriber
        self._speaker = speaker
        self._brain = brain
        self._question = None  # number of the question Claude is answering
        self._after_answer = self._listen  # what to do once Claude's answer has been spoken
        self._after_speaking = None  # what to do once Jarvis stops talking
        self._asked_if_done = False
        self._checked_music = False  # whether we know that no music is playing
        self._unfinished = ""  # the first part of a sentence you haven't finished yet
        self._cut_off = ""  # what Jarvis was saying when you interrupted it
        self._from_claude = False  # whether Claude wrote what Jarvis is saying
        self._unclear = 0  # how many times you talked over this answer without it being clear
        self._done_speaking = False  # whether Jarvis had just finished when you interrupted it

        listener.woke.connect(self._on_woke)
        listener.heard.connect(self._on_heard)
        listener.interrupted.connect(self._on_interrupted)
        transcriber.finished.connect(self._on_text)
        speaker.started.connect(self._on_talking)
        speaker.finished.connect(self._on_spoken)
        brain.sentence.connect(self._on_sentence)
        brain.finished.connect(self._on_answered)
        brain.ending.connect(self._on_ending)
        brain.failed.connect(self._on_no_answer)
        for part in (listener, transcriber, speaker):
            part.failed.connect(self._on_error)

        self._quiet_timer = QTimer(self)
        self._quiet_timer.setSingleShot(True)
        self._quiet_timer.timeout.connect(self._on_quiet)

        self._rest_timer = QTimer(self)
        self._rest_timer.setSingleShot(True)
        self._rest_timer.timeout.connect(self._rest)

        self._level_timer = QTimer(self)
        self._level_timer.timeout.connect(self._update_level)

    # What you can do

    def toggle(self):
        """The hotkey: bring Jarvis up, or send it away."""
        if self.mode == "away":
            self.come_up()
        else:
            self._go_away()

    def come_up(self):
        """Show the orb and turn the microphone on, unless Jarvis is up already."""
        if self.mode != "away":
            return
        self._orb.show()
        self._rest_timer.stop()
        self._transcriber.wake_up()  # first, because "Hey Jarvis" needs it
        self._speaker.wake_up()
        self._prepare_phrases()
        try:
            self._speaker.find_devices()
            self._listener.start()
        except Exception as error:
            self._set_mode("no microphone")
            self._show_error(f"I can't use the microphone: {error}")
            return
        self._level_timer.start(LEVEL_MS)
        self._wait()

    def on_click(self):
        """Click to start talking, and click again to end it, whatever Jarvis is doing."""
        if self.mode in ("waiting", "checking"):
            self._greet()
        elif self.mode in ("listening", "thinking", "speaking", "interrupted"):
            self._speaker.stop()
            self._wait()

    # Moving between modes

    def _set_mode(self, mode):
        self.mode = mode
        self._orb.set_state(ORB_STATES.get(mode, "idle"))

    def _go_away(self):
        music_volume.bring_back()
        self._listener.stop()
        self._speaker.stop()
        self._question = None
        self._brain.leave()
        self._quiet_timer.stop()
        self._level_timer.stop()
        self._orb.set_level(None)
        self._set_mode("away")
        self._caption.hide()
        self._orb.hide()
        self._rest_timer.start(REST_MINUTES * 60_000)

    def _rest(self):
        self._transcriber.rest()
        self._speaker.rest()

    def _wait(self):
        self._quiet_timer.stop()
        self._asked_if_done = False
        self._unfinished = self._cut_off = ""
        self._question = None
        self._brain.end()
        music_volume.bring_back()
        self._set_mode("waiting")
        self._listener.set_mode(WAKE)

    def _greet(self):
        music_volume.silence()
        self._checked_music = False
        self._brain.begin()
        self._say(random.choice(phrases.GREETINGS), then=self._listen)

    def _prepare_phrases(self):
        """Have the short phrases ready to play, with the name you want in them."""
        you = memory.what_to_call()
        self._speaker.prepare([phrase.format(you=you) for phrase in phrases.FIXED])

    def _listen(self):
        self._set_mode("listening")
        self._listener.set_mode(TALK)
        seconds = ANSWER_SECONDS if self._asked_if_done else QUIET_MINUTES * 60
        if self._unfinished:
            seconds = FINISH_SECONDS
        elif music_volume.is_silenced() and not (self._asked_if_done or self._checked_music):
            seconds = MUSIC_SECONDS
        self._quiet_timer.start(int(seconds * 1000))

    def _say(self, text, then):
        if text in phrases.FIXED:
            text = text.format(you=memory.what_to_call())
        self._quiet_timer.stop()
        # You can talk over Jarvis, except when it's saying goodbye.
        self._listener.set_mode(PAUSE if then == self._wait else OVER)
        self._after_speaking = then
        self._from_claude = False
        self._unclear = 0
        self._set_mode("speaking")
        print(f"Jarvis: {text}", flush=True)
        self._speaker.say(text)

    # What happens along the way

    def _on_woke(self, audio):
        if self.mode == "waiting":
            self._set_mode("checking")
            self._transcriber.transcribe("wake", audio)

    def _on_heard(self, audio):
        if self.mode == "listening":
            self._set_mode("thinking")
            self._transcriber.transcribe("speech", audio)
        elif self.mode == "interrupted":
            self._transcriber.transcribe("interruption", audio)

    def _on_text(self, purpose, text):
        if purpose == "wake" and self.mode == "checking":
            if phrases.is_wake_phrase(text):
                self._greet()
            else:
                print(f"That didn't sound like \"Hey Jarvis\": {text}", flush=True)
                self._wait()
        elif purpose == "speech" and self.mode == "thinking":
            self._take_in(text)
        elif purpose == "interruption" and self.mode == "interrupted":
            self._judge_interruption(text)

    def _take_in(self, text):
        """Answer what you said, unless you seem to be in the middle of a sentence."""
        text = f"{self._unfinished} {text}".strip()
        if text != self._unfinished and phrases.trails_off(text):
            self._unfinished = text
            self._listen()
        else:
            self._respond(text)

    # Talking over Jarvis

    def _on_interrupted(self):
        if self.mode == "speaking":
            self._speaker.pause()
            self._quiet_timer.stop()
            self._done_speaking = False
            self._set_mode("interrupted")

    def _judge_interruption(self, text):
        """Stop for real if you said something, and carry on if it was only a cough or "mhm"."""
        saying = self._speaker.saying
        # A word like "yes" or "London" is an answer if Jarvis was asking something.
        asking = saying.endswith("?")
        just_said = f"{self._speaker.said_before} {saying}"
        ignore = not asking and (phrases.is_only_following(text) or phrases.is_echo(text, just_said))
        goodbye = phrases.is_goodbye(text)
        stop = phrases.is_only_a_stop(text) and not goodbye
        if not text:
            self._unclear += 1
            stop = self._unclear > 1  # you're trying to get a word in
        if not (stop or goodbye) and (ignore or not text):
            print(f"(Heard \"{text}\", so I'm carrying on.)", flush=True)
            if self._done_speaking:
                self._after_speaking()
                return
            self._set_mode("speaking")
            self._listener.set_mode(OVER)
            self._speaker.resume()
            return

        self._speaker.stop()
        self._brain.stop()
        self._question = None
        self._cut_off = saying if self._from_claude else ""
        if stop or (phrases.is_lone_word(text) and not asking):
            print(f"You: {text}", flush=True)
            self._asked_if_done = False
            self._listen()
        else:
            self._set_mode("thinking")
            self._take_in(text)

    def _respond(self, text):
        self._unfinished = ""
        if not text or phrases.is_only_a_pause(text):
            # Just a noise, so carry on without restarting the quiet timer
            time_left = self._quiet_timer.remainingTime()
            self._listen()
            if time_left > 0:
                self._quiet_timer.start(time_left)
            return

        print(f"You: {text}", flush=True)
        was_asked, self._asked_if_done = self._asked_if_done, False
        if phrases.is_goodbye(text) or (was_asked and phrases.is_yes(text)):
            self._say(phrases.GOODBYE, then=self._wait)
        elif was_asked and phrases.is_no(text):
            self._say(phrases.KEEP_GOING, then=self._listen)
        else:
            self._ask(text)

    def _ask(self, text):
        level, question = phrases.model_request(text, self._brain.level)
        if level:
            self._brain.level = level
            if not question:
                self._say(phrases.SWITCHED[level], then=self._listen)
                return
        self._after_answer = self._listen
        self._checked_music = False  # you may be asking for some
        self._question = self._brain.ask(question, self._cut_off)
        self._cut_off = ""

    # Claude's answer arrives one sentence at a time, and is spoken as it comes in

    def _on_sentence(self, number, sentence):
        if number != self._question:
            return
        if self.mode == "thinking":
            self._after_speaking = self._after_answer
            self._from_claude = True
            self._unclear = 0
            self.mode = "speaking"  # the orb keeps thinking until the sound starts
            self._listener.set_mode(OVER)
            self._speaker.start()
        print(f"Jarvis ({self._brain.level}): {sentence}", flush=True)
        self._speaker.add(sentence)

    def _on_answered(self, number):
        if number == self._question:
            self._question = None
            self._speaker.finish()
            self._prepare_phrases()  # you may have just said what to call you

    def _on_ending(self, number):
        if number == self._question:
            self._after_answer = self._wait
            if self.mode in ("speaking", "interrupted"):
                self._after_speaking = self._wait

    def _on_no_answer(self, number, reason):
        if number == self._question:
            self._question = None
            self._say(reason, then=self._listen)

    def _on_talking(self):
        if self.mode == "speaking":
            self._set_mode("speaking")

    def _on_spoken(self):
        if self.mode == "speaking":
            self._after_speaking()
        elif self.mode == "interrupted":
            self._done_speaking = True

    def _on_quiet(self):
        if self.mode != "listening":
            return
        if self._listener.hearing_speech:  # you just started talking, so don't interrupt
            self._quiet_timer.start(5000)
        elif self._unfinished:  # the rest never came, so work with what there is
            self._set_mode("thinking")
            self._listener.set_mode(PAUSE)
            self._respond(self._unfinished)
        elif self._asked_if_done:
            self._wait()
        elif music_volume.is_silenced() and not self._checked_music:
            if music_volume.is_playing():
                self._wait()
            else:
                self._checked_music = True
                self._quiet_timer.start((QUIET_MINUTES * 60 - MUSIC_SECONDS) * 1000)
        else:
            self._asked_if_done = True
            self._say(phrases.CHECK_IN, then=self._listen)

    def _update_level(self):
        voices = {"listening": self._listener, "interrupted": self._listener, "speaking": self._speaker}
        voice = voices.get(self.mode)
        self._orb.set_level(voice.level if voice else None)

    def _on_error(self, message):
        self._show_error(message)
        if self.mode in ("checking", "listening", "thinking", "speaking", "interrupted"):
            self._wait()

    def _show_error(self, message):
        report(message)
        if self._orb.isVisible():
            self._caption.show_text(message)
