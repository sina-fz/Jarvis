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
- Say **"That's all"** to end it. Clicking while Jarvis talks cuts it off.

Ask it anything. Every conversation starts on Claude's lightest model to save usage:

- **"Use a smarter model"** or **"think hard about..."** moves up to Sonnet.
- **"Use the smartest model"** or **"use Opus"** picks the strongest one.
- **"Go back to the light model"** switches back.

This uses your Claude Code login, so questions count toward your Claude plan. Run `claude` in a
terminal and sign in if you haven't. What you say is sent to Claude as text, never as sound.

If you can see the orb, the microphone is on. If you can't, it's off.

The first run downloads the speech, voice and wake word models. After that, hearing and
talking happen on your own computer. Right-click the tray icon to change the look or quit.

## Roadmap

- [x] 1. Orb and tray icon
- [x] 2. Turn speech into text
- [x] 3. "Hey Jarvis", a voice, and conversations
- [x] 4. Connect Claude for real answers
- [ ] 5. Open apps and websites, and search the web
- [ ] 6. Start with Windows, and use less power
