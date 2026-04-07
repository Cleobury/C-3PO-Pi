import os
import sys
import queue
import threading
import json
import logging
import io
import random
import time
import struct
import requests
import sounddevice as sd
import soundfile as sf
import discord
import asyncio
from collections import deque
from dotenv import load_dotenv
from vosk import Model, KaldiRecognizer

# -----------------------
# Mocks & RMS
# -----------------------
try:
    import RPi.GPIO as GPIO
    GPIO.setmode(GPIO.BCM)
    HAS_GPIO = True
except (ImportError, RuntimeError):
    HAS_GPIO = False
    class GPIO:
        BCM, OUT, LOW, HIGH = 1, 2, 0, 1
        @staticmethod
        def setmode(*args): pass
        @staticmethod
        def setup(*args): pass
        @staticmethod
        def output(*args): pass
        @staticmethod
        def cleanup(): pass

def get_rms(audio_bytes):
    count = len(audio_bytes) // 2
    if count == 0: return 0
    shorts = struct.unpack(f"<{count}h", audio_bytes)
    sum_squares = sum(s**2 for s in shorts)
    return (sum_squares / count)**0.5

load_dotenv()

# -----------------------
# Configuration
# -----------------------
VOSK_MODEL_PATH = "model" 
WAKE_KEYWORD = "three"
SAMPLE_RATE = 16000
FRAME_DURATION_MS = 30 

# Adaptive Settings
SILENCE_TIMEOUT = 0.8     
PRE_ROLL_MS = 800        
MAX_WAIT_FOR_SPEECH = 4.0 
AMBIENT_ADJUSTMENT = 1.6  

VOICES_DIR = "voices"
REPLY_DIR = os.path.join(VOICES_DIR, "confirm")
MASTER_SOUND_PATH = os.path.join(VOICES_DIR, "ding.mp3")
WAKE_SOUND_PATH = os.path.join(VOICES_DIR, "wake.mp3")
SCANNING_SOUND_PATH = os.path.join(VOICES_DIR, "searching.mp3")

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
BOT_USER_ID = os.getenv("BOT_USER_ID")
CHANNEL_ID = os.getenv("CHANNEL_ID")
VOICE_API_URL = os.getenv("VOICE_API_URL")

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
MODEL = Model(VOSK_MODEL_PATH)

audio_q = queue.Queue()
discord_send_q = queue.Queue()
discord_reply_q = queue.Queue()
stop_event = threading.Event()
playback_active = threading.Lock() 

# Rolling buffer for room tone (last 2 seconds)
room_tone_buffer = deque(maxlen=int(2000 / FRAME_DURATION_MS))

if HAS_GPIO:
    for pin in [17, 27]:
        GPIO.setup(pin, GPIO.OUT); GPIO.output(pin, GPIO.LOW)

def leds(state):
    if HAS_GPIO:
        for pin in [17, 27]: GPIO.output(pin, GPIO.HIGH if state else GPIO.LOW)

# -----------------------
# Audio Helpers
# -----------------------

def safe_playback(path_or_bytes, input_stream=None):
    with playback_active:
        if input_stream and input_stream.active:
            input_stream.stop()
        try:
            if isinstance(path_or_bytes, str):
                data, fs = sf.read(path_or_bytes, dtype='float32')
            else:
                data, fs = sf.read(io.BytesIO(path_or_bytes), dtype='float32')
            sd.play(data, fs)
            while sd.get_stream().active:
                if stop_event.is_set():
                    sd.stop(); break
                time.sleep(0.05)
            sd.wait()
        finally:
            if input_stream:
                while not audio_q.empty():
                    try: audio_q.get_nowait()
                    except: break
                input_stream.start()

def play_scanning_loop(stop_scanning_event):
    if not os.path.exists(SCANNING_SOUND_PATH): return
    try:
        data, fs = sf.read(SCANNING_SOUND_PATH, dtype='float32')
        data = data * 0.4 
        while not stop_scanning_event.is_set() and not stop_event.is_set():
            sd.play(data, fs)
            dur, start = len(data)/fs, time.time()
            while time.time() - start < dur:
                if stop_scanning_event.is_set() or stop_event.is_set():
                    sd.stop(); return
                time.sleep(0.1)
    except: pass

# -----------------------
# Discord Bridge
# -----------------------

class DiscordBridge(discord.Client):
    async def on_ready(self):
        logging.info("Discord connected.")
        self.loop.create_task(self.sender())
    async def sender(self):
        while not self.is_closed():
            if not discord_send_q.empty():
                text = discord_send_q.get()
                channel = self.get_channel(int(CHANNEL_ID))
                if channel: await channel.send(text)
            await asyncio.sleep(0.1)
    async def on_message(self, message):
        if str(message.author.id) == str(BOT_USER_ID).strip():
            discord_reply_q.put(message.content)

# -----------------------
# Main Assistant Loop
# -----------------------

def assistant_main_loop():
    def mic_callback(indata, frames, time, status):
        raw_data = bytes(indata)
        audio_q.put(raw_data)
        if not playback_active.locked():
            room_tone_buffer.append(get_rms(raw_data))

    stream = sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=int(SAMPLE_RATE * FRAME_DURATION_MS / 1000), 
                               dtype='int16', channels=1, callback=mic_callback)
    stream.start()

    wake_rec = KaldiRecognizer(MODEL, SAMPLE_RATE, json.dumps([WAKE_KEYWORD]))
    main_rec = KaldiRecognizer(MODEL, SAMPLE_RATE)

    logging.info("C-3PO Online. Monitoring room tone...")
    
    # --- BOOT SEQUENCE ---
    leds(True)
    safe_playback(WAKE_SOUND_PATH, stream)
    leds(False)

    try:
        while True:
            if stop_event.is_set():
                leds(False); stop_event.clear()

            try:
                data = audio_q.get(timeout=1.0)
            except queue.Empty: continue

            if wake_rec.AcceptWaveform(data):
                res = json.loads(wake_rec.Result())
                if WAKE_KEYWORD in res.get("text", "").lower().split():
                    avg_ambient = sum(room_tone_buffer) / len(room_tone_buffer) if room_tone_buffer else 100
                    dynamic_threshold = max(avg_ambient * AMBIENT_ADJUSTMENT, 180)
                    
                    logging.info(f"Wake detected! Ambient: {int(avg_ambient)} | Threshold: {int(dynamic_threshold)}")
                    
                    leds(True)
                    safe_playback(MASTER_SOUND_PATH, stream)
                    time.sleep(0.2)

                    # --- STREAMING TRANSCRIPTION ---
                    main_rec.Reset()
                    pre_roll = deque(maxlen=int(PRE_ROLL_MS / FRAME_DURATION_MS))
                    has_started_speech = False
                    silence_frames = 0
                    max_silence = int(SILENCE_TIMEOUT * 1000 / FRAME_DURATION_MS)
                    start_wait = time.time()
                    
                    while True:
                        if stop_event.is_set(): break
                        try:
                            chunk = audio_q.get(timeout=0.2)
                            rms = get_rms(chunk)
                            
                            if rms > dynamic_threshold:
                                if not has_started_speech:
                                    has_started_speech = True
                                    for p in list(pre_roll): main_rec.AcceptWaveform(p)
                                main_rec.AcceptWaveform(chunk)
                                silence_frames = 0
                            else:
                                if has_started_speech:
                                    main_rec.AcceptWaveform(chunk)
                                    silence_frames += 1
                                else:
                                    pre_roll.append(chunk)
                                    if time.time() - start_wait > MAX_WAIT_FOR_SPEECH:
                                        logging.info("No speech detected.")
                                        break
                            
                            if has_started_speech and silence_frames >= max_silence:
                                logging.info("End of speech detected.")
                                break
                        except queue.Empty: continue

                    transcript = json.loads(main_rec.FinalResult()).get("text", "").strip()

                    if transcript and "stop" not in transcript.lower():
                        logging.info(f"Command: {transcript}")
                        while not discord_reply_q.empty(): discord_reply_q.get()
                        discord_send_q.put(transcript)

                        replies = [f for f in os.listdir(REPLY_DIR) if f.endswith('.mp3')] if os.path.exists(REPLY_DIR) else []
                        if replies: safe_playback(os.path.join(REPLY_DIR, random.choice(replies)), stream)

                        stop_scanning = threading.Event()
                        scan_thread = threading.Thread(target=play_scanning_loop, args=(stop_scanning,), daemon=True)
                        scan_thread.start()

                        try:
                            reply_text = discord_reply_q.get(timeout=30)
                            while True:
                                try:
                                    nxt = discord_reply_q.get(timeout=1.0)
                                    if nxt.startswith(reply_text): reply_text = nxt
                                    elif nxt not in reply_text: reply_text += " " + nxt
                                except queue.Empty: break

                            logging.info("Requesting Voice API...")
                            resp = requests.post(VOICE_API_URL, json={"prompt": reply_text, "speaker": "C3PO"})
                            
                            stop_scanning.set()
                            scan_thread.join()

                            if resp.status_code == 200:
                                safe_playback(resp.content, stream)
                        except queue.Empty:
                            stop_scanning.set(); logging.error("Discord timeout.")

                    leds(False)
                    logging.info("Ready.")

    except KeyboardInterrupt:
        GPIO.cleanup(); stream.stop()

if __name__ == "__main__":
    threading.Thread(target=lambda: DiscordBridge().run(DISCORD_TOKEN), daemon=True).start()
    assistant_main_loop()