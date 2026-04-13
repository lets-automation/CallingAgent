"""
services/gpt.py  —  ZERO GPT ARCHITECTURE
All conversation responses are hardcoded Gujarati text.
Appointment: tracked in session, parsed locally. No GPT at all.
GPT only called once at the very end to confirm booking details.
"""

import re
import json
import logging
from datetime import datetime, timedelta
from openai import OpenAI
from config import OPENAI_API_KEY, SHOP_NAME_GUJARATI

logger  = logging.getLogger(__name__)
_client = None

def get_client():
    global _client
    if _client is None:
        _client = OpenAI(api_key=OPENAI_API_KEY)
    return _client


# ── All responses hardcoded ───────────────────────────────────────────────────

GREETING_TEXT = (
    f"નમસ્તે! હું {SHOP_NAME_GUJARATI} માંથી પ્રિયા વાત કરી રહી છું. "
    f"જો તમને અનુકૂળ હોય, તો શું આપણે બે મિનિટ વાત કરી શકીએ?"
)

# INTRO_TEXT is now dynamically generated from DB
# Use get_intro_text() instead of INTRO_TEXT directly
_INTRO_FALLBACK = (
    f"તમારો મૂલ્યવાન સમય આપવા બદલ ખૂબ ખૂબ આભાર! અમારી દુકાનમાં તમને સ્કૂલ, કૉલેજ, "
    f"ટ્રાવેલ તેમજ લૅપટૉપ માટેની લેટેસ્ટ બૅગ્સ મળી રહેશે. "
    f"શું તમે કોઈ ચોક્કસ પ્રકારની બૅગ શોધી રહ્યા છો?"
)
INTRO_TEXT = _INTRO_FALLBACK  # kept for cache warmup fallback

def get_intro_text() -> str:
    """Build intro from live DB — shows only available categories."""
    try:
        import database as db
        available = db.get_available_categories()
        if not available:
            return _INTRO_FALLBACK

        # Find min price across all available products
        from database import get_db
        with get_db() as conn:
            row = conn.execute(
                "SELECT MIN(price) FROM products WHERE is_available=1 AND stock_qty>0"
            ).fetchone()
        min_price = row[0] if row and row[0] else 600

        names = [_CAT_GUJ.get(c, c) for c in available]
        cats_str = ", ".join(names[:-1]) + " ને " + names[-1] if len(names) > 1 else names[0]
        return (f"તમારો સમય આપવા બદલ આભાર! અમારી પાસે {cats_str}માં નવું કલેક્શન "
                f"ઉપલબ્ધ છે, જે શરૂ થાય છે માત્ર રૂ.{min_price} થી. "
                f"તમે ખાસ કયા પ્રકારની બૅગ શોધી રહ્યા છો?")
    except Exception as e:
        logger.error(f"get_intro_text error: {e}")
        return _INTRO_FALLBACK

FAREWELL    = "અમારી સાથે વાત કરવા બદલ તમારો ખૂબ ખૂબ આભાર. અમને રૂબરૂ મળીને તમારી સેવા કરવામાં ખુશી થશે. તમારો દિવસ શુભ રહે!"
SILENCE_MSG = "માફ કરશો, તમારો અવાજ બરાબર સંભળાતો નથી. કૃપા કરીને ફરીથી જણાવશો?"
ASK_VISIT = "સારું! શું તમે અમારી દુકાન પર આવીને જોવા પધારશો?"
ASK_NAME    = "ચોક્કસ, તો અપોઇન્ટમેન્ટ બુક કરવા માટે શું હું તમારું શુભ નામ જાણી શકું?"
ASK_DATE    = "જી બિલકુલ. તો તમે કયા દિવસે દુકાનની મુલાકાત લેવાનું પસંદ કરશો? અનુકૂળ તારીખ જણાવશો?"
ASK_TIME    = "આભાર. અને તે જ દિવસે, મુલાકાત માટે તમને કયો સમય સૌથી વધુ અનુકૂળ રહેશે?"

# PITCH responses now come from database (see get_pitch() below)
# Fallback used only if DB is empty
_PITCH_FALLBACK = {
    "school":  "ચોક્કસ, સ્કૂલ બૅગ્સમાં અમારી પાસે વાઈલ્ડક્રાફ્ટ રૂ.૭૦૦, સ્કાઈબૅગ્સ રૂ.૬૫૦ અને સફારી રૂ.૬૦૦માં છે, સાથે ૧૦% વિશેષ ડિસ્કાઉન્ટ પણ છે. શું તમે રૂબરૂ જોવા આવવાનું પસંદ કરશો?",
    "college": "અમારી પાસે કૉલેજ બૅગ્સનું ઉત્તમ કલેક્શન છે. જેમાં વાઈલ્ડક્રાફ્ટ રૂ.૧૨૦૦, અમેરિકન ટૂરિસ્ટર રૂ.૧૪૦૦ અને સફારી રૂ.૧૧૦૦માં છે, સાથે ફ્રી વૉટર બૉટલ પણ છે. શું તમે દુકાનની મુલાકાત લેશો?",
    "travel":  "ટ્રાવેલ બૅગ્સ માટે સફારી રૂ.૨૫૦૦, વી.આઈ.પી. રૂ.૨૭૦૦ અને સ્કાઈબૅગ્સ રૂ.૨૩૦૦માં ખૂબ સરસ મોડલ્સ છે, ફ્રી ડિલિવરી સાથે. તો ચોક્કસ એકવાર જોવા પધારશો.",
    "laptop":  "લૅપટૉપ બૅગ્સમાં અમારી પાસે એચ.પી. રૂ.૧૫૦૦, ડૅલ રૂ.૧૭૦૦ અને સ્કાઈબૅગ્સ રૂ.૧૪૦૦માં ખૂબ સારા વિકલ્પો છે, સાથે ફ્રી ડિલિવરીનો લાભ પણ મળશે. શું તમે જોવા આવશો?",
    "hand":    "જી બિલકુલ, લેડિઝ હૅન્ડ બૅગ્સમાં લૅવી રૂ.૯૦૦, બૅગિટ રૂ.૮૫૦ અને કૅપ્રેઝ રૂ.૧૨૦૦માં સુંદર લેટેસ્ટ કલેક્શન છે, ૧૦% ડિસ્કાઉન્ટ સાથે. મુલાકાત માટે ચોક્કસ આવજો.",
    "back":    "બૅકપૅકમાં તમને વાઈલ્ડક્રાફ્ટ રૂ.૧૦૦૦, સ્કાઈબૅગ્સ રૂ.૯૫૦ અને પ્યુમાની બૅગ્સ રૂ.૧૩૦૦માં મળી રહેશે, મફત ડિલિવરી સાથે. તો શું આપણે તમારી મુલાકાતનો સમય નક્કી કરીએ?",
}

# Category display names in Gujarati
_CAT_GUJ = {
    "school": "સ્કૂલ બૅગ", "college": "કૉલેજ બૅગ",
    "travel": "ટ્રાવેલ બૅગ", "laptop": "લૅપટૉપ બૅગ",
    "hand": "હૅન્ડ બૅગ", "back": "બૅકપૅક",
}

_BAG_KW = {
    # Both ુ (short u) and ૂ (long uu) variants — Deepgram uses both depending on speaker
    "school":  ['સ્કૂ', 'સ્કુ', 'school', 'skul', 'sku', 'shala', 'bal', 'baal', 'skoo', 'iskoola'],
    "college": ['કૉલેજ', 'કોલેજ', 'college', 'kolej', 'kolege', 'uni', 'colg', 'koli'],
    "travel":  ['ટ્રાવ', 'travel', 'travl', 'pravas', 'yatra', 'luggage', 'trevel'],
    "laptop":  ['લૅપ', 'લેપ', 'laptop', 'lapton', 'computer', 'computr', 'leptop', 'lap top'],
    "hand":    ['હૅન્ડ', 'હેન્ડ', 'hand', 'ladies', 'purse', 'mahila', 'clutch', 'hend'],
    "back":    ['બૅકપ', 'બેકપ', 'backpack', 'back pack', 'hiking', 'trek', 'bek pak'],
}

def _build_pitch_from_db(category: str) -> str:
    """
    Build a Gujarati pitch response from live database products.
    Only includes products that are available AND have stock.
    """
    try:
        import database as db
        products = db.get_products_by_category(category)

        if not products:
            # Category has nothing in stock
            cat_name = _CAT_GUJ.get(category, "બૅગ")
            return f"માફ કરશો, પણ અત્યારે {cat_name} સ્ટોકમાં ઉપલબ્ધ નથી. શું આપણે કોઈ બીજી બૅગની રેન્જ વિશે વાત કરી શકીએ?"

        # Build price list: "વાઈલ્ડક્રાફ્ટ રૂ.૭૦૦, સફારી રૂ.૬૦૦"
        parts = []
        for p in products[:3]:  # show max 3
            price_str = f"રૂ.{p['price']}"
            if p.get('discount_percent', 0) > 0:
                discounted = int(p['price'] * (1 - p['discount_percent']/100))
                price_str = f"રૂ.{discounted} ({p['discount_percent']}% off)"
            parts.append(f"{p['name_gujarati']} {price_str}")

        price_list = ", ".join(parts)

        # Find unique offer texts
        offers = list({p['offer_text'] for p in products if p.get('offer_text','').strip()})
        offer_str = (". " + offers[0]) if offers else ""

        cat_name = _CAT_GUJ.get(category, _CAT_GUJ.get(category, "બૅગ"))
        return f"જી ચોક્કસ, અમારી પાસે {cat_name}માં ખૂબ જ સરસ કલેક્શન છે. ઉદાહરણ તરીકે: {price_list}{offer_str}. આ કલેક્શન જોવા માટે શું તમે રૂબરૂ દુકાનની મુલાકાત લેવાનું પસંદ કરશો?"

    except Exception as e:
        logger.error(f"DB pitch error [{category}]: {e}")
        # Fallback to hardcoded
        return _PITCH_FALLBACK.get(category, f"અમારી દુકાનમાં ઘણી બધી નવી બૅગ્સ આવી છે. આ નવું કલેક્શન જોવા શું તમે એકવાર રૂબરૂ મુલાકાત લેવાનું પસંદ કરશો?")


def get_pitch(speech: str) -> str:
    """Detect bag type from speech, build response from live DB products."""
    t = speech.lower()
    for bag, kws in _BAG_KW.items():
        if any(k in t for k in kws):
            logger.info(f"Pitch [{bag}] — building from DB")
            return _build_pitch_from_db(bag)

    # No specific bag detected — show all available categories
    try:
        import database as db
        available = db.get_available_categories()
        if available:
            names = [_CAT_GUJ.get(c, c) for c in available]
            cats_str = ", ".join(names)
            logger.info("Pitch [default] — showing available categories")
            return f"જી, અત્યારે અમારી પાસે {cats_str} ઉપલબ્ધ છે. તમે ખાસ કયા પ્રકારની બૅગ લેવાનું વિચારી રહ્યા છો?"
    except Exception as e:
        logger.error(f"Available categories error: {e}")

    logger.info("Pitch [default fallback]")
    return f"અમારી {SHOP_NAME_GUJARATI} માં દરેક રેન્જ અને ક્વોલિટીની બૅગ્સ જોવા મળશે. અમે ઇચ્છીએ છીએ કે તમે એકવાર રૂબરૂ પધારો."


# ── Intent Detection ──────────────────────────────────────────────────────────

_YES = [
    'હા','ઠીક','ઓકે','ચોક્કસ','બિલકુલ','જરૂર','સારું','ઠીક છે','ઓ.કે.','આવીશ','આવશો',
    'ha','haa','yes','ok','okay','sure','thik','bilkul','jarur','aavish','aavso',
]
_NO_U = ['નહીં','નથી','બિઝી','પછી','રહેવા','ન જોઈએ']
_NO_R = ['nahi','nathi','busy','pachi','later','not interested',' no ','bye']
_PRODUCT = [
    # Gujarati — both ૂ (long) and ુ (short) vowel variants
    'બૅગ','બેગ','બૅક','બેક',
    'કૉલેજ','કોલેજ',
    'સ્કૂ','સ્કુ',        # school — both vowel forms
    'ટ્રાવ',              # travel
    'લૅપ','લેપ',          # laptop
    'હૅન્ડ','હેન્ડ',      # handbag
    'બૅકપ','બેકપ',        # backpack
    'જોઈએ','જોઈ','જોઇ','ખરીદ','ભાવ','કિંમત','કેટલા',
    # Roman fallback
    'bag','beg','college','school','travel','laptop','backpack',
    'levi','leva','kharidi','joie','joia','joiye','price','bhav','kitla','levani',
]
_VISIT = [
    'આવું','આવીશ','આવશો','આવ','મળવું','જોવા','ભેટ','દુકાન',
    'aavu','aavish','aavso','avso','malvu','jova','dukan','book','appointment','visit',
]

def _in(kws, text):
    t = text.lower()
    return any(kw.lower() in t for kw in kws)

def _standalone_na(text):
    return bool(re.search(r'(^|[\s,!?।])ના([\s,!?।]|$)', text))

def detect_intent(text):
    if _in(_YES, text):                                                return "positive"
    if _in(_NO_U, text) or _in(_NO_R, text) or _standalone_na(text): return "negative"
    if _in(_PRODUCT, text):                                           return "product"
    if _in(_VISIT, text):                                             return "visit"
    return "neutral"

def should_end_call(text):      return detect_intent(text) == "negative"
def has_product_interest(text): return _in(_PRODUCT, text)
def has_visit_intent(text):     return _in(_VISIT, text)


# ── Local date/time parsing (no GPT needed) ───────────────────────────────────

def parse_date(speech: str):
    """Parse date from speech. Returns (YYYY-MM-DD, display) or (None, None)."""
    today = datetime.now()
    t = speech.lower().strip()

    if any(w in t for w in ['આજ','aaj','today','aaje','ajj']):
        return today.strftime("%Y-%m-%d"), today.strftime("%d/%m/%Y")

    if any(w in t for w in ['કાલ','kal','kale','tomorrow','tamaro','kal na']):
        d = today + timedelta(days=1)
        return d.strftime("%Y-%m-%d"), d.strftime("%d/%m/%Y")

    if any(w in t for w in ['પરમ','parm','parso','parsov','day after']):
        d = today + timedelta(days=2)
        return d.strftime("%Y-%m-%d"), d.strftime("%d/%m/%Y")

    # Weekday names
    weekdays = {
        'સોમ':'monday','મંગળ':'tuesday','બુધ':'wednesday',
        'ગુરુ':'thursday','શુક્ર':'friday','શનિ':'saturday','રવિ':'sunday',
        'mon':'monday','tue':'tuesday','wed':'wednesday',
        'thu':'thursday','fri':'friday','sat':'saturday','sun':'sunday',
    }
    day_map = {'monday':0,'tuesday':1,'wednesday':2,'thursday':3,
               'friday':4,'saturday':5,'sunday':6}
    for guj, eng in weekdays.items():
        if guj in t:
            target = day_map[eng]
            days_ahead = (target - today.weekday()) % 7
            if days_ahead == 0: days_ahead = 7
            d = today + timedelta(days=days_ahead)
            return d.strftime("%Y-%m-%d"), d.strftime("%d/%m/%Y")

    # Number in speech (e.g. "22", "25 march")
    m = re.search(r'\b(\d{1,2})\b', t)
    if m:
        day = int(m.group(1))
        if 1 <= day <= 31:
            try:
                d = today.replace(day=day)
                if d.date() < today.date():
                    # Next month
                    month = today.month + 1 if today.month < 12 else 1
                    year  = today.year if today.month < 12 else today.year + 1
                    d = d.replace(month=month, year=year)
                return d.strftime("%Y-%m-%d"), d.strftime("%d/%m/%Y")
            except ValueError:
                pass

    return None, None


def parse_time(speech: str):
    """
    Parse time from speech. Returns (HH:MM, display_gujarati) or (None, None).

    Shop hours: 10 AM to 8 PM
    Rules (when no explicit AM/PM):
      10, 11       → AM  (morning opening)
      12           → PM  (noon)
      1, 2 ... 9  → PM  (afternoon/evening)
    Explicit words: savare/savar = AM, sanje/sandhya/ratri = PM
    """
    t = speech.lower().strip()

    # Gujarati number words → digits
    guj_nums = {
        'એક':'1','બે':'2','ત્રણ':'3','ચાર':'4','પાંચ':'5',
        'છ':'6','સાત':'7','આઠ':'8','નવ':'9','દસ':'10',
        'અગિયાર':'11','બાર':'12',
    }
    for guj, num in guj_nums.items():
        t = t.replace(guj, num)

    # Detect morning / evening context words
    is_morning = any(w in t for w in [
        'savare','savar','subah','morning','am','સવારે','સવાર','પ્રભાત',
    ])
    is_evening = any(w in t for w in [
        'sanje','saanje','sandhya','ratri','raat','evening','pm','night',
        'સાંજ','સાંજે','રાત','રાત્રે','બપોર પછી',
    ])

    # Extract hour number
    m = re.search(r'\b(\d{1,2})\b', t)
    if not m:
        return None, None

    h = int(m.group(1))
    if h == 0 or h > 23:
        return None, None

    # Apply AM/PM
    if 'pm' in t and h != 12:
        h += 12
    elif 'am' in t and h == 12:
        h = 0
    elif is_morning and h <= 12:
        pass   # keep as AM
    elif is_evening and h <= 12:
        if h != 12: h += 12
    else:
        # No explicit context — shop logic
        # 10, 11 → morning (AM)
        # 12 → noon (PM)
        # 1-9 → afternoon/evening (PM)
        if h in (10, 11):
            pass   # AM
        elif h == 12:
            pass   # noon PM
        elif 1 <= h <= 9:
            h += 12   # PM

    if h > 23:
        return None, None

    # Gujarati display: સવારે / બપોરે / સાંજે
    h12  = h % 12 or 12
    if h < 12:
        period = "સવારે"
    elif h == 12:
        period = "બપોરે"
    else:
        period = "સાંજે"

    return f"{h:02d}:00", f"{period} {h12}"


# ── Appointment booking (minimal GPT for confirmation only) ───────────────────

def build_confirm_text(name: str, date: str, time: str) -> str:
    """Build spoken confirmation. Uses Gujarati time display (સવારે/સાંજે).
    FIX: time_display has NO 'વાગ્યે' — sentence adds it exactly ONCE.
    This prevents TTS from reading 'vagya vagye' double.
    """
    try:
        d = datetime.strptime(date, "%Y-%m-%d")
        weekday_guj = ['સોમ', 'મંગળ', 'બુધ', 'ગુરુ', 'શુક્ર', 'શનિ', 'રવિ']
        date_display = f"{weekday_guj[d.weekday()]}વાર, {d.strftime('%d/%m/%Y')}"
    except Exception:
        date_display = date

    try:
        h = int(time.split(":")[0])
        h12 = h % 12 or 12
        if h < 12:
            period = "સવારે"
        elif h == 12:
            period = "બપોરે"
        else:
            period = "સાંજે"
        time_display = f"{period} {h12}"  # NO "વાગ્યે" here
    except Exception:
        try:
            time_display = time  # raw "10:00" as fallback
        except Exception:
            time_display = ""

    return (
        f"ખૂબ સરસ, {name} જી. "
        f"તમારી મુલાકાત {date_display} ના રોજ {time_display} વાગ્યે કન્ફર્મ થઈ ગઈ છે. "
        f"તમને થોડી જ વારમાં એક SMS મેસેજ પણ મળી જશે. {FAREWELL}"
    )


def build_sms_text(name: str, date: str, time: str, shop_name: str) -> str:
    """Build SMS confirmation text — more formal."""
    try:
        d = datetime.strptime(date, "%Y-%m-%d")
        weekday_guj = ['સોમ', 'મંગળ', 'બુધ', 'ગુરુ', 'શુક્ર', 'શનિ', 'રવિ']
        date_display = f"{weekday_guj[d.weekday()]}વાર {d.strftime('%d/%m/%Y')}"
    except Exception:
        date_display = date
    try:
        h = int(time.split(":")[0])
        h12 = h % 12 or 12
        period = "સવારે" if h < 12 else ("બપોરે" if h == 12 else "સાંજે")
        time_display = f"{period} {h12}"
    except Exception:
        time_display = time

    msg  = "નમસ્તે " + name + " જી!\n"
    msg += "તમારી " + shop_name + " ની મુલાકાત સફળતાપૂર્વક બુક થઈ ગઈ છે.\n\n"
    msg += "તારીખ: " + date_display + "\n"
    msg += "સમય: " + time_display + "\n\n"
    msg += "અમે તમારું સ્વાગત કરવા માટે ઉત્સુક છીએ! આભાર."
    return msg