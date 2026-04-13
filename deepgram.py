"""
services/deepgram.py
STT  → Deepgram Nova-2        (Gujarati speech recognition)
TTS  → Google Cloud TTS       (gu-IN-Wavenet-A female voice)

All text passed here must already be pure Gujarati script.
gpt.py handles the conversion before calling TTS.
"""

import logging
import time
import os
import base64
import httpx

logger = logging.getLogger(__name__)

DEEPGRAM_BASE  = "https://api.deepgram.com/v1"
GOOGLE_TTS_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
MAX_RETRIES    = 3
RETRY_DELAY    = 1.0

VOICE_NAME     = "gu-IN-Wavenet-A"
VOICE_LANGUAGE = "gu-IN"
SPEAKING_RATE  = 0.90
PITCH          = 1.5


# ── STT ───────────────────────────────────────────────────────────────────────

def transcribe_audio(audio_url=None, audio_bytes=None, language="gu"):
    from config import DEEPGRAM_API_KEY
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if audio_url:   return _stt_url(audio_url, language, DEEPGRAM_API_KEY)
            if audio_bytes: return _stt_bytes(audio_bytes, language, DEEPGRAM_API_KEY)
            return ""
        except Exception as e:
            logger.warning(f"STT attempt {attempt}: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)
    return ""


def _stt_url(url, lang, key):
    h = {"Authorization": f"Token {key}", "Content-Type": "application/json"}
    p = {"language": lang, "model": "nova-2", "smart_format": True, "punctuate": True}
    with httpx.Client(timeout=30) as c:
        r = c.post(f"{DEEPGRAM_BASE}/listen", headers=h, params=p, json={"url": url})
        r.raise_for_status()
    return _extract(r.json())


def _stt_bytes(data, lang, key):
    h = {"Authorization": f"Token {key}", "Content-Type": "audio/mulaw"}
    p = {"language": lang, "model": "nova-2", "smart_format": True,
         "punctuate": True, "encoding": "mulaw", "sample_rate": 8000}
    with httpx.Client(timeout=30) as c:
        r = c.post(f"{DEEPGRAM_BASE}/listen", headers=h, params=p, content=data)
        r.raise_for_status()
    return _extract(r.json())


def _extract(data):
    try:
        t = data["results"]["channels"][0]["alternatives"][0]["transcript"]
        logger.info(f"STT: {t!r}")
        return t.strip()
    except (KeyError, IndexError):
        return ""


# ── TTS ───────────────────────────────────────────────────────────────────────

def synthesize_speech(text: str) -> bytes:
    """Convert pure Gujarati text to MP3 bytes."""
    from config import GOOGLE_TTS_API_KEY
    if not GOOGLE_TTS_API_KEY:
        logger.error("GOOGLE_TTS_API_KEY not set in .env")
        return None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return _tts(text, GOOGLE_TTS_API_KEY)
        except Exception as e:
            logger.warning(f"TTS attempt {attempt}: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)
    logger.error("TTS failed all retries")
    return None


def _tts(text: str, key: str) -> bytes:
    payload = {
        "input": {"text": text},
        "voice": {
            "languageCode": VOICE_LANGUAGE,
            "name": VOICE_NAME,
        },
        "audioConfig": {
            "audioEncoding":    "MP3",
            "speakingRate":     SPEAKING_RATE,
            "pitch":            PITCH,
            "effectsProfileId": ["telephony-class-application"],
            "sampleRateHertz":  8000,
        }
    }
    with httpx.Client(timeout=30) as c:
        r = c.post(GOOGLE_TTS_URL, params={"key": key}, json=payload)
        r.raise_for_status()
    audio = base64.b64decode(r.json()["audioContent"])
    logger.info(f"TTS OK: {len(audio)}B | {text[:55]!r}")
    return audio


def get_tts_url_for_twilio(text: str, call_sid: str) -> str:
    from config import BASE_URL
    audio = synthesize_speech(text)
    if not audio:
        return None
    os.makedirs("static/audio", exist_ok=True)
    fname = f"static/audio/{call_sid}_{int(time.time())}.mp3"
    with open(fname, "wb") as f:
        f.write(audio)
    url = f"{BASE_URL}/{fname}"
    logger.info(f"TTS URL: {url}")
    return url