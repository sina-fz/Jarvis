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

Opening Jarvis yourself shows the orb and turns the microphone on right away.

After that you don't need the terminal. Right-click the Jarvis icon near the clock (it may be behind
the **^** arrow) and tick what you want:

- **Show in the Start menu**: open Jarvis like any other app.
- **Start with Windows**: Jarvis starts by itself when you sign in. It stays hidden with the microphone
  off until you press Ctrl+Alt+J.

### Turning it off

- **Send it away:** Ctrl+Alt+J. The microphone is off, but Jarvis is ready for the next time.
- **Turn it off completely:** right-click the icon and choose **Quit Jarvis**.
- **Stop it from starting with Windows:** untick the box, or switch it off in Task Manager under
  Startup apps, where it may be called Python.
- **If it's stuck:** in Task Manager, open Details and end `pythonw.exe`.

## Use

- **Ctrl+Alt+J** brings Jarvis up, and pressing it again sends it away.
- Say **"Hey Jarvis"** or click the orb to start a conversation.
- Say **"That's all"** or **"stop listening"**, or click the orb again, to end it. Any other goodbye,
  like "good night" or "talk to you tomorrow", works too, but takes a few seconds longer. After that
  Jarvis ignores everything until the next "Hey Jarvis" or click.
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

Ask it anything. Answers are short, like in a conversation. Say **"tell me more"** or **"explain it"**
for a longer one. Every conversation starts on Claude's lightest model to save usage:

- **"Use a smarter model"** or **"think hard about..."** moves up to Sonnet.
- **"Use the smartest model"** or **"use Opus"** picks the strongest one.
- **"Go back to the light model"** switches back.

Jarvis can also do things for you. Web pages open in Chrome, or in your usual browser if you don't
have it:

- **"Open Chrome"**, **"open YouTube"**, or any other app or website.
- **"Google flights to Toronto"**, or search YouTube or Maps the same way.
- **"Look up who won the last World Cup"** searches the web and says the answer.
- **"Set the volume to 30"**, **"mute"**, **"pause the music"**, **"next song"**.
- **"Find my resume and open it"** searches your folders by file name.
- **"What's on my calendar tomorrow?"**, **"add a dentist appointment on Friday at 3"**, or **"move it to 4"**.
- **"Show me Friday on my calendar"** or **"go to next week"** puts Google Calendar on the screen. It
  shows it when you ask **"what do I have today?"** too. Say **"close it"** when you're done.
- **"Minimize Chrome"**, **"maximize this"**, **"bring up Apple Music"**, or **"minimize everything"**.
- **"Close this tab"** or **"close the YouTube tab"**, in Chrome.
- **"Add milk to my groceries list in Notion"**, **"mark eggs as done"**, or **"make a page called..."**.

### Google Calendar and Notion

Jarvis uses the connections on your Claude account, so there's no extra password or cost. Connect or
disconnect them at [claude.ai/customize/connectors](https://claude.ai/customize/connectors). Anything
else you've connected there, such as Gmail or Google Drive, stays shut out.

To see your calendar on the screen, sign in to Google in Chrome with that same account.

It can look things up, add, and change. It can't delete events or pages, replace a whole page, or
invite people. If an event has other people in it, Jarvis asks you before changing it, because Google
emails them. The rules are in `jarvis/connections.py`.

### Memory

Jarvis has two memories:

- **Overall:** lasting things you tell it, like "call me Sir" or "my sister is visiting in January".
  It saves these by itself, or when you say **"remember that..."**. Ask **"what do you remember about
  me?"**, or say **"forget that"**. They're kept in `%LOCALAPPDATA%\Jarvis\memory.txt`, which you can
  open and edit. The part in brackets, like `[call them: Sir]`, is the name it uses to say hello and
  goodbye.
- **Session:** what you talked about since you brought Jarvis up with Ctrl+Alt+J. It lasts through
  "that's all", is never saved, and is gone when you send Jarvis away.

Both are sent to Claude at the start of each conversation, so don't store passwords in there.

### Limits, usage and privacy

It can only use the fixed lists of actions in `jarvis/tools.py` and `jarvis/connections.py`. It can't
run commands, read what's on your screen, close apps, or delete, send or buy anything. Programs and
scripts it finds are shown in their folder, never opened.

This uses your Claude Code login, so questions count toward your Claude plan. Run `claude` in a
terminal and sign in if you haven't. Jarvis tells you when half of your 5-hour session is used, and
stops at 75% until it resets. Everything you do with Claude counts, not just Jarvis. To change those
numbers, edit `TELL_AT` and `STOP_AT` in `jarvis/brain.py`. What you say is sent to Claude as text, never as sound.
When you search for files, the names and dates of the matches are sent too, but not what's inside them.
When you ask about your calendar or Notion, the events and pages it looks at are sent as well.
When you ask it to change a window or close a tab, the name of that window or tab is sent too, or the
names of the tabs that match.

If you can see the orb, the microphone is on. If you can't, it's off.

The first time you bring Jarvis up, it downloads the speech, voice and wake word models (about 1 GB).
After that, hearing and talking happen on your own computer. Right-click the tray icon to change the
look or quit.
To change the voice or how fast it talks, edit `MIX` and `SPEED` in `jarvis/voice.py`. If it stops
too easily, raise `YOUR_SHARE` (how loud you have to be next to Jarvis) in `jarvis/listener.py`.

While Jarvis is up, it uses about 1.5 GB of memory. Ten minutes after you send it away it gives most
of that back, and then needs a few seconds to get ready when you call it again.

## If something goes wrong

- Without a terminal, errors go in `%LOCALAPPDATA%\Jarvis\problems.txt`. What you say is never in there.
- Only one Jarvis runs at a time. Opening it again brings up the one that's running.
- If you move this folder, untick and tick both boxes again, because they point to the old place.
- To remove Jarvis, untick both boxes, quit it, then delete this folder and `%LOCALAPPDATA%\Jarvis`.

## Roadmap

- [x] 1. Orb and tray icon
- [x] 2. Turn speech into text
- [x] 3. "Hey Jarvis", a voice, and conversations
- [x] 4. Connect Claude for real answers
- [x] 5. Open apps and websites, and search the web
- [x] 6. Start with Windows, and use less memory
- [x] 7. Read and change Google Calendar and Notion
