import os
from dotenv import load_dotenv

load_dotenv()

# Twilio
TWILIO_ACCOUNT_SID  = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN   = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")

# Deepgram (STT only now)
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")

# OpenAI
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Google Cloud TTS (for Gujarati voice)
GOOGLE_TTS_API_KEY = os.getenv("GOOGLE_TTS_API_KEY")

# App
SHOP_NAME    = os.getenv("SHOP_NAME", "Shree Bag Store")
OWNER_PHONE  = os.getenv("OWNER_PHONE")
BASE_URL     = os.getenv("BASE_URL", "https://your-ngrok-url.ngrok.io")

# Rate limiting
MAX_CALLS_PER_DAY      = int(os.getenv("MAX_CALLS_PER_DAY", 100))
CALL_INTERVAL_SECONDS  = int(os.getenv("CALL_INTERVAL_SECONDS", 30))

# Products catalog
PRODUCTS = {
    "school_bag": {
        "name": "સ્કૂલ બેગ",
        "brands": {
            "Wildcraft": 700,
            "Skybags": 650,
            "Safari": 600
        }
    },
    "college_bag": {
        "name": "કૉલેજ બેગ",
        "brands": {
            "Wildcraft": 1200,
            "American Tourister": 1400,
            "Safari": 1100
        }
    },
    "travel_bag": {
        "name": "ટ્રાવેલ બેગ",
        "brands": {
            "Safari": 2500,
            "VIP": 2700,
            "Skybags": 2300
        }
    },
    "laptop_bag": {
        "name": "લેપટૉપ બેગ",
        "brands": {
            "HP": 1500,
            "Dell": 1700,
            "Skybags": 1400
        }
    },
    "handbag": {
        "name": "હૅન્ડ બેગ",
        "brands": {
            "Lavie": 900,
            "Baggit": 850,
            "Caprese": 1200
        }
    },
    "backpack": {
        "name": "બૅકપૅક",
        "brands": {
            "Wildcraft": 1000,
            "Skybags": 950,
            "Puma": 1300
        }
    }
}

CURRENT_OFFERS = [
    "તમામ સ્કૂલ બેગ પર 10% ડિસ્કાઉન્ટ",
    "₹1000 થી વધુ ખરીદી પર મફત ડિલિવરી",
    "કૉલેજ બેગ ખરીદો અને વૉટર બૉટલ મફત મેળવો",
]
# Gujarati phonetic version of shop name for TTS
# This is what gets spoken aloud — no English words
SHOP_NAME_GUJARATI = os.getenv("SHOP_NAME_GUJARATI", "શ્રી બૅગ સ્ટોર")