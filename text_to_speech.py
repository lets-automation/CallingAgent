"""
Run this FIRST to verify Google TTS Gujarati voice is working.
Creates test_gujarati.mp3 — open it and listen.
"""
import os, sys, base64
from dotenv import load_dotenv
load_dotenv()

KEY = os.getenv("GOOGLE_TTS_API_KEY")
if not KEY:
    print("ERROR: GOOGLE_TTS_API_KEY not found in .env")
    sys.exit(1)

import httpx

tests = [
    ("gu-IN-Wavenet-A",  "Female natural", "નમસ્તે! હું Shree Bag Store માંથી બોલું છું. શું તમારી પાસે એક-બે મિનિટ છે?"),
    ("gu-IN-Wavenet-B",  "Male natural",   "નમસ્તે! હું Shree Bag Store માંથી બોલું છું. અમારી પાસે સ્કૂલ, કૉલેજ અને ટ્રાવેલ બેગ ઉપલબ્ધ છે."),
]

print("Testing Google Cloud TTS - Gujarati voices\n")

for voice, label, text in tests:
    payload = {
        "input":       {"text": text},
        "voice":       {"languageCode": "gu-IN", "name": voice},
        "audioConfig": {"audioEncoding": "MP3", "speakingRate": 0.90,
                        "effectsProfileId": ["telephony-class-application"]}
    }
    try:
        r = httpx.post(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            params={"key": KEY}, json=payload, timeout=15
        )
        r.raise_for_status()
        audio = base64.b64decode(r.json()["audioContent"])
        fname = f"test_{voice}.mp3"
        with open(fname, "wb") as f:
            f.write(audio)
        print(f"  OK  {voice} ({label}) -> {fname}  [{len(audio)} bytes]")
    except httpx.HTTPStatusError as e:
        print(f"  FAIL {voice}: {e.response.status_code} {e.response.text}")
        if e.response.status_code == 403:
            print("       -> Go to console.cloud.google.com and ENABLE 'Cloud Text-to-Speech API'")
        elif e.response.status_code == 400:
            print("       -> API key may be wrong or restricted")
    except Exception as e:
        print(f"  FAIL {voice}: {e}")

print()
print("Open the .mp3 files and listen — pick which voice you prefer.")
print("Then set VOICE_NAME in services/deepgram.py accordingly.")
print()
print("Available voices:")
print("  gu-IN-Wavenet-A   Female natural  (RECOMMENDED)")
print("  gu-IN-Wavenet-B   Male   natural")
print("  gu-IN-Standard-A  Female basic")
print("  gu-IN-Standard-B  Male   basic")