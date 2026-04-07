# C-3PO Pi — Voice Assistant

> *"I am C-3PO, human-cyborg relations."*

A Raspberry Pi–powered voice assistant that listens for a wake word, transcribes your command using offline speech recognition, routes it through a Discord AI bot, and replies back in **C-3PO's voice** via a custom XTTS voice synthesis API — complete with LED eyes and audio feedback cues.

---

## ✨ Features

- 🎙️ **Offline wake-word detection** — powered by [Vosk](https://alphacephei.com/vosk/), no cloud required
- 🧠 **Adaptive VAD** — dynamically calibrates a speech threshold from ambient room noise so it works in any environment
- 🔊 **C-3PO voice synthesis** — replies streamed from a self-hosted XTTS API in the character's voice
- 💬 **Discord bridge** — relays transcribed commands to any Discord AI bot and captures its response
- 💡 **LED feedback** (Raspberry Pi) — eyes light up on wake, flicker while processing
- 🔈 **Audio cues** — boot sound, acknowledgement ding, and looping "searching" audio while thinking
- 🪟 **Windows compatible** — GPIO and webrtcvad mocked automatically for local development

---

## 🗂️ Project Structure

```
C-3PO-Pi/
├── 3po.py              # Main assistant loop
├── setup_model.py      # Helper to download/verify the Vosk model
├── requirements.txt    # Python dependencies
├── .env.example        # Environment variable template (copy → .env)
├── model/              # Vosk speech model (not tracked in git)
└── voices/
    ├── wake.mp3        # Played on boot
    ├── ding.mp3        # Acknowledgement sound after wake word
    ├── searching.mp3   # Looped quietly while waiting for AI response
    └── confirm/        # Random confirmation clips played before processing
        └── *.mp3
```

---

## ⚙️ How It Works

```
Say "Three" → Wake word detected
           → LEDs on + ding.mp3 plays
           → Mic listens with adaptive RMS threshold
           → Speech transcribed offline (Vosk)
           → Transcript sent to Discord AI bot
           → Confirmation clip plays, searching.mp3 loops
           → Bot reply received → XTTS API generates C-3PO audio
           → Reply plays back → LEDs off → Back to listening
```

---

## 🚀 Setup

### 1. Clone & install dependencies

```bash
git clone https://github.com/your-username/C-3PO-Pi.git
cd C-3PO-Pi
pip install -r requirements.txt
```

### 2. Download a Vosk model

```bash
python setup_model.py
```

Or manually download a model from [https://alphacephei.com/vosk/models](https://alphacephei.com/vosk/models) and extract it to a folder called `model/`.

### 3. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` with your values:

| Variable | Description |
|---|---|
| `DISCORD_TOKEN` | Your Discord user token |
| `BOT_USER_ID` | User ID of the AI bot to relay commands to |
| `CHANNEL_ID` | Discord channel ID to send/receive in |
| `VOICE_API_URL` | URL of your XTTS voice API endpoint |

### 4. Add audio files

Place your audio cues in the `voices/` directory as shown in the project structure above. The boot sound, ding, and searching sounds are expected as `.mp3`. Confirmation clips in `voices/confirm/` are picked at random.

### 5. Run

```bash
python 3po.py
```

---

## 🔌 Hardware (Raspberry Pi)

| Component | Detail |
|---|---|
| Board | Raspberry Pi (any model with GPIO) |
| Microphone | USB mic — mono, 16kHz preferred |
| Speaker | Any 3.5mm or USB audio output |
| LEDs | GPIO pins **17** and **27** (with appropriate resistors) |

On Windows or any non-Pi machine, GPIO is silently mocked — the assistant runs fully without hardware.

---

## 🎛️ Tuning

All key behaviour settings are at the top of `3po.py`:

```python
WAKE_KEYWORD        = "three"   # The trigger word
SILENCE_TIMEOUT     = 0.8       # Seconds of silence before end-of-speech
PRE_ROLL_MS         = 800       # ms of audio buffered before speech starts
MAX_WAIT_FOR_SPEECH = 4.0       # Give up listening after this many seconds
AMBIENT_ADJUSTMENT  = 1.6       # Multiplier over room noise to detect speech
```

---

## 🔒 Security Note

This project uses a **Discord self-bot** (a personal user token, not a bot token). Self-botting is against Discord's Terms of Service. Use at your own risk, and never share your `DISCORD_TOKEN`.

Your `.env` file is excluded from git via `.gitignore`. Never commit it.

---

## 📦 Dependencies

| Package | Purpose |
|---|---|
| `vosk` | Offline speech recognition |
| `sounddevice` / `soundfile` | Audio I/O |
| `discord.py-self` | Discord self-bot client |
| `requests` | XTTS API calls |
| `RPi.GPIO` | LED control (Pi only) |
| `python-dotenv` | Environment config |

---

## 📄 License

MIT — do whatever you want, just don't use it to annoy people in public.
