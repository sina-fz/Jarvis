# Jarvis

A voice assistant for Windows that lives as a small glowing orb on the side of the screen.

## Setup

In PowerShell, from this folder:

```powershell
python -m venv "$env:LOCALAPPDATA\Jarvis\venv"
& "$env:LOCALAPPDATA\Jarvis\venv\Scripts\python.exe" -m pip install -r requirements.txt
```

The Python environment lives outside this folder so OneDrive doesn't sync thousands of library files.

## Run

```powershell
& "$env:LOCALAPPDATA\Jarvis\venv\Scripts\python.exe" main.py
```

- **Ctrl+Alt+J** brings Jarvis up, and pressing it again sends it away.
- Say **"Hey Jarvis"** or click the orb to start a conversation.
- Say **"That's all"** or **"stop listening"**, or click the orb again, to end it. After that Jarvis
  ignores everything until the next "Hey Jarvis" or click.
- **Talk over it** to interrupt. It goes quiet as soon as you speak, then works out what you said:
  - "Stop", "wait" or "oh sorry, excuse me": it drops the answer and listens.
  - A new question: it answers that instead.
  - "Mhm", "okay" or a cough: it carries on where it left off.
  - "Go on" after stopping it: it picks the answer up again.

To hear you while it's talking, Jarvis takes its own voice out of what the microphone picks up. It
works out by itself how your room, speakers or headphones sound, so there's nothing to set up. While
it does that, only a click interrupts it: about the first 4 seconds of talking after you bring it up,
and the first second or two of every answer. If its voice is louder than yours, it can miss a short
word: say it again, click, or turn the volume down. All of this happens on your computer.

Ask it anything. Every conversation starts on Claude's lightest model to save usage:

- **"Use a smarter model"** or **"think hard about..."** moves up to Sonnet.
- **"Use the smartest model"** or **"use Opus"** picks the strongest one.
- **"Go back to the light model"** switches back.

Jarvis can also do things for you:

- **"Open Chrome"**, **"open YouTube"**, or any other app or website.
- **"Google flights to Toronto"**, or search YouTube or Maps the same way.
- **"Look up who won the last World Cup"** searches the web and says the answer.
- **"Set the volume to 30"**, **"mute"**, **"pause the music"**, **"next song"**.
- **"Find my resume and open it"** searches your folders by file name.

Jarvis has two memories:

- **Overall:** lasting things you tell it, like "call me Sir" or "my sister is visiting in January".
  It saves these by itself, or when you say **"remember that..."**. Ask **"what do you remember about
  me?"**, or say **"forget that"**. They're kept in `%LOCALAPPDATA%\Jarvis\memory.txt`, which you can
  open and edit.
- **Session:** what you talked about since you brought Jarvis up with Ctrl+Alt+J. It lasts through
  "that's all", is never saved, and is gone when you send Jarvis away.

Both are sent to Claude at the start of each conversation, so don't store passwords in there.

It can only use the fixed list of actions in `jarvis/tools.py`. It can't run commands, or delete,
send or buy anything. Programs and scripts it finds are shown in their folder, never opened.

This uses your Claude Code login, so questions count toward your Claude plan. Run `claude` in a
terminal and sign in if you haven't. Jarvis tells you when half of your 5-hour session is used, and
stops at 75% until it resets. Everything you do with Claude counts, not just Jarvis. To change those
numbers, edit `TELL_AT` and `STOP_AT` in `jarvis/brain.py`. What you say is sent to Claude as text, never as sound.
When you search for files, the names and dates of the matches are sent too, but not what's inside them.

If you can see the orb, the microphone is on. If you can't, it's off.

The first run downloads the speech, voice and wake word models (about 1 GB). After that, hearing and
talking happen on your own computer. Right-click the tray icon to change the look or quit.
To change the voice or how fast it talks, edit `MIX` and `SPEED` in `jarvis/voice.py`. If it stops
too easily, raise `YOUR_SHARE` (how loud you have to be next to Jarvis) in `jarvis/listener.py`.

## Roadmap

- [x] 1. Orb and tray icon
- [x] 2. Turn speech into text
- [x] 3. "Hey Jarvis", a voice, and conversations
- [x] 4. Connect Claude for real answers
- [x] 5. Open apps and websites, and search the web
- [ ] 6. Start with Windows, and use less power
