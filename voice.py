"""
routes/voice.py
"""

import logging
import os
import re
from flask import Blueprint, request, Response

import database as db
from services import gpt as gpt_svc
from services import deepgram as dg_svc
from services import twilio_service as twilio_svc
from config import SHOP_NAME_GUJARATI, BASE_URL

logger   = logging.getLogger(__name__)
voice_bp = Blueprint("voice", __name__, url_prefix="/voice")

MAX_SILENCE = 2
_CACHE = {}

_NOISE = {'આ','ઉ','હં','ઓ','uh','um','hmm','hm','ah','oh'}


def _is_noise(speech: str) -> bool:
    s = speech.strip()
    if len(s) <= 1: return True
    if s.lower() in _NOISE: return True
    if len(s) == 2 and s not in {'હા','ના','ha','na','ok','no'}: return True
    return False


# ── Audio Cache ───────────────────────────────────────────────────────────────

def warm_audio_cache():
    phrases = {
        "greeting":  gpt_svc.GREETING_TEXT,
        "intro":     gpt_svc.get_intro_text(),
        "farewell":  gpt_svc.FAREWELL,
        "silence":   gpt_svc.SILENCE_MSG,
        "ask_visit": gpt_svc.ASK_VISIT,
        "ask_name":  gpt_svc.ASK_NAME,
        "ask_date":  gpt_svc.ASK_DATE,
        "ask_time":  gpt_svc.ASK_TIME,
        "error":     "માફ કરો. ફરી call કરો.",
    }
    os.makedirs("static/audio/cache", exist_ok=True)
    for key, text in phrases.items():
        path = f"static/audio/cache/{key}.mp3"
        if os.path.exists(path):
            _CACHE[key] = path
            logger.info(f"Cache loaded: {key}")
            continue
        try:
            audio = dg_svc.synthesize_speech(text)
            if audio:
                with open(path, "wb") as f:
                    f.write(audio)
                _CACHE[key] = path
                logger.info(f"Cache built: {key}")
        except Exception as e:
            logger.warning(f"Cache failed [{key}]: {e}")


def _url(key):
    if key in _CACHE:
        return f"{BASE_URL}/{_CACHE[key]}"
    return None


# ── TwiML helpers ─────────────────────────────────────────────────────────────

def _gather(audio_url, call_sid, timeout=7):
    from twilio.twiml.voice_response import VoiceResponse, Gather
    r = VoiceResponse()
    g = Gather(
        input="speech", action=f"{BASE_URL}/voice/respond", method="POST",
        timeout=timeout, speech_timeout="auto", language="gu-IN",
    )
    g.play(audio_url)
    r.append(g)
    r.redirect(f"{BASE_URL}/voice/no-input?call_sid={call_sid}", method="POST")
    return str(r)


def _hangup(audio_url):
    from twilio.twiml.voice_response import VoiceResponse
    r = VoiceResponse()
    if audio_url:
        r.play(audio_url)
    r.hangup()
    return str(r)


def _error_twiml():
    from twilio.twiml.voice_response import VoiceResponse
    r = VoiceResponse()
    url = _url("error")
    if url: r.play(url)
    else: r.say("Sorry, please call back.", language="en-IN")
    r.hangup()
    return Response(str(r), mimetype="text/xml")


def _play_cached(key, call_sid, timeout=7):
    audio_url = _url(key)
    if not audio_url:
        text_map = {
            "greeting":  gpt_svc.GREETING_TEXT,
            "intro":     gpt_svc.INTRO_TEXT,
            "farewell":  gpt_svc.FAREWELL,
            "silence":   gpt_svc.SILENCE_MSG,
            "ask_visit": gpt_svc.ASK_VISIT,
            "ask_name":  gpt_svc.ASK_NAME,
            "ask_date":  gpt_svc.ASK_DATE,
            "ask_time":  gpt_svc.ASK_TIME,
        }
        text = text_map.get(key, "")
        audio_url = dg_svc.get_tts_url_for_twilio(text, call_sid) if text else None
    if not audio_url:
        return _error_twiml()
    return Response(_gather(audio_url, call_sid, timeout), mimetype="text/xml")


def _play_text(text, call_sid, timeout=7):
    audio_url = dg_svc.get_tts_url_for_twilio(text, call_sid)
    if not audio_url:
        return _error_twiml()
    return Response(_gather(audio_url, call_sid, timeout), mimetype="text/xml")


# ── Incoming call ─────────────────────────────────────────────────────────────

@voice_bp.route("/incoming", methods=["POST", "GET"])
def incoming_call():
    try:
        call_sid = request.values.get("CallSid", "unknown")
        caller   = request.values.get("From", "unknown")
        logger.info(f"INCOMING SID={call_sid} from={caller}")
        db.create_session(call_sid, caller)
        db.log_call(call_sid, caller, "inbound", "ringing")
        return _play_cached("greeting", call_sid, timeout=8)
    except Exception as e:
        logger.error(f"FATAL incoming: {e}", exc_info=True)
        return _error_twiml()


# ── Outbound answered ─────────────────────────────────────────────────────────

@voice_bp.route("/outbound-answer", methods=["POST"])
def outbound_answer():
    try:
        call_sid    = request.values.get("CallSid", "unknown")
        to_phone    = request.values.get("To", "unknown")
        answered_by = request.values.get("AnsweredBy", "human")
        logger.info(f"OUTBOUND SID={call_sid} AnsweredBy={answered_by}")
        if answered_by in ("machine_start","machine_end_beep","machine_end_silence","fax"):
            db.update_call_log(call_sid, outcome="voicemail")
            return Response(twilio_svc.build_hangup_twiml(), mimetype="text/xml")
        db.create_session(call_sid, to_phone)
        db.log_call(call_sid, to_phone, "outbound", "answered")
        return _play_cached("greeting", call_sid, timeout=8)
    except Exception as e:
        logger.error(f"FATAL outbound: {e}", exc_info=True)
        return _error_twiml()


# ── Main conversation ─────────────────────────────────────────────────────────

@voice_bp.route("/respond", methods=["POST"])
def respond():
    try:
        call_sid = request.values.get("CallSid", "unknown")
        speech   = request.values.get("SpeechResult", "").strip()
        logger.info(f"User [{call_sid}]: {speech!r}")

        session = db.get_session(call_sid)
        if not session:
            db.create_session(call_sid, request.values.get("From", "unknown"))
            session = db.get_session(call_sid)

        if not speech or _is_noise(speech):
            return _handle_silence(call_sid, session)

        current = session.get("stage", "greeting")

        # Don't end call mid-appointment — name/date might contain negative words
        if gpt_svc.should_end_call(speech) and current != "appointment":
            return _goodbye(call_sid)

        intent = gpt_svc.detect_intent(speech)
        nxt    = _next_stage(current, intent, speech)
        db.update_session(call_sid, stage=nxt)
        logger.info(f"Stage: {current} -> {nxt} | intent={intent}")

        if nxt == "greeting":
            return _play_cached("greeting", call_sid, timeout=8)

        if nxt == "intro":
            return _play_cached("intro", call_sid, timeout=7)

        if nxt == "pitching":
            reply = gpt_svc.get_pitch(speech)
            return _play_text(reply, call_sid, timeout=7)

        if nxt == "appointment":
            # KEY FIX: always re-fetch session after db.update_session above.
            # The old `session` variable is stale and has the old appt_step,
            # which caused the agent to keep asking for the name repeatedly.
            fresh_session = db.get_session(call_sid)
            return _handle_appointment(call_sid, fresh_session, speech)

        return _play_cached("intro", call_sid, timeout=7)

    except Exception as e:
        logger.error(f"FATAL respond: {e}", exc_info=True)
        return _error_twiml()


# ── Appointment flow ──────────────────────────────────────────────────────────

def _handle_appointment(call_sid, session, speech):
    """
    Flow:
      ask_visit  -> ask "shop par avi ne josho?"
      wait_visit -> yes -> ask name | no -> goodbye
      wait_name  -> save name -> ask date
      wait_date  -> save date -> ask time
      wait_time  -> save time -> book
    """
    appt_step = session.get("appt_step") or "ask_visit"

    logger.info(
        f"Appt step={appt_step!r} | "
        f"name={session.get('customer_name')!r} | "
        f"date={session.get('appointment_date')!r} | "
        f"time={session.get('appointment_time')!r}"
    )

    # Step 0: First entry — ask if they want to visit
    if appt_step == "ask_visit":
        db.update_session(call_sid, appt_step="wait_visit")
        return _play_cached("ask_visit", call_sid, timeout=8)

    # Step 0b: They replied to visit question
    if appt_step == "wait_visit":
        intent = gpt_svc.detect_intent(speech)
        if intent == "negative" or gpt_svc.should_end_call(speech):
            return _goodbye(call_sid)
        db.update_session(call_sid, appt_step="wait_name")
        return _play_cached("ask_name", call_sid, timeout=8)

    # Step 1: They said their name — save it, ask date
    if appt_step == "wait_name":
        raw   = speech.strip()
        noise = ['મારું', 'નામ', 'my', 'name', 'is', 'chhe', 'che']
        cleaned = raw
        for n in noise:
            cleaned = re.sub(rf'(?i)\b{re.escape(n)}\b', '', cleaned).strip()
        name = cleaned if cleaned else raw
        db.update_session(call_sid, customer_name=name, appt_step="wait_date")
        logger.info(f"Name saved: {name!r}")
        return _play_cached("ask_date", call_sid, timeout=8)  # ask DATE next

    # Step 2: They said the date — save it, ask time
    if appt_step == "wait_date":
        parsed_date, _ = gpt_svc.parse_date(speech)
        if parsed_date:
            db.update_session(call_sid, appointment_date=parsed_date, appt_step="wait_time")
            logger.info(f"Date saved: {parsed_date}")
            return _play_cached("ask_time", call_sid, timeout=8)
        logger.info(f"Date parse failed: {speech!r}")
        retry = "માફ કરો, તારીખ સમજ ન પડી. ઉદાહરણ: કાલે, ૨૨ તારીખ."
        return _play_text(retry, call_sid, timeout=8)

    # Step 3: They said the time — save it, book
    if appt_step == "wait_time":
        parsed_time, _ = gpt_svc.parse_time(speech)
        if parsed_time:
            db.update_session(call_sid, appointment_time=parsed_time, appt_step="done")
            logger.info(f"Time saved: {parsed_time}")
            final_session = db.get_session(call_sid)  # re-fetch all saved fields
            return _book_appointment(call_sid, final_session)
        logger.info(f"Time parse failed: {speech!r}")
        retry = "માફ કરો, સમય સમજ ન પડ્યો. ઉદાહરણ: ૧૦ વાગ્યે, ૪ વાગ્યે."
        return _play_text(retry, call_sid, timeout=8)

    # Already done
    return _book_appointment(call_sid, session)


def _book_appointment(call_sid, session):
    name  = session.get("customer_name")
    date  = session.get("appointment_date")
    atime = session.get("appointment_time")

    if not (name and date and atime):
        logger.error(f"Missing: name={name} date={date} time={atime}")
        if not name:
            db.update_session(call_sid, appt_step="wait_name")
            return _play_cached("ask_name", call_sid, timeout=8)
        if not date:
            db.update_session(call_sid, appt_step="wait_date")
            return _play_cached("ask_date", call_sid, timeout=8)
        db.update_session(call_sid, appt_step="wait_time")
        return _play_cached("ask_time", call_sid, timeout=8)

    appt_id = db.save_appointment(
        customer_name=name,
        customer_phone=session["customer_phone"],
        appointment_date=date,
        appointment_time=atime,
    )
    logger.info(f"Booked ID={appt_id}: {name} on {date} at {atime}")

    try:
        twilio_svc.send_appointment_sms(
            customer_phone=session["customer_phone"],
            customer_name=name,
            appt_date=date,
            appt_time=atime,
        )
    except Exception as e:
        logger.error(f"SMS failed: {e}")

    confirm = gpt_svc.build_confirm_text(name, date, atime)
    logger.info(f"Confirm: {confirm!r}")
    return _play_and_hangup(confirm, call_sid)


# ── Silence / no-input ────────────────────────────────────────────────────────

@voice_bp.route("/no-input", methods=["POST"])
def no_input():
    try:
        call_sid = request.args.get("call_sid") or request.values.get("CallSid", "unknown")
        session  = db.get_session(call_sid)
        if not session:
            return Response(twilio_svc.build_hangup_twiml(), mimetype="text/xml")
        return _handle_silence(call_sid, session)
    except Exception as e:
        logger.error(f"FATAL no_input: {e}", exc_info=True)
        return _error_twiml()


def _handle_silence(call_sid, session):
    count = (session.get("silence_count") or 0) + 1
    db.update_session(call_sid, silence_count=count)
    if count >= MAX_SILENCE:
        return _goodbye(call_sid)
    stage = session.get("stage", "greeting")
    if stage == "greeting":
        return _play_cached("greeting", call_sid, timeout=8)
    return _play_cached("silence", call_sid, timeout=7)


# ── Call status ───────────────────────────────────────────────────────────────

@voice_bp.route("/call-status", methods=["POST"])
def call_status():
    call_sid = request.values.get("CallSid", "")
    status   = request.values.get("CallStatus", "")
    duration = request.values.get("CallDuration")
    logger.info(f"Status SID={call_sid} {status} {duration}s")
    db.update_call_log(call_sid, status=status,
                       duration=int(duration) if duration else None)
    if status == "completed":
        db.delete_session(call_sid)
        _cleanup(call_sid)
    return "", 204


def _cleanup(call_sid):
    import glob
    for f in glob.glob(f"static/audio/{call_sid}*.mp3"):
        try: os.remove(f)
        except Exception: pass


# ── Stage machine ─────────────────────────────────────────────────────────────

def _next_stage(current, intent, text):
    has_prod  = gpt_svc.has_product_interest(text)
    has_visit = gpt_svc.has_visit_intent(text)
    is_yes    = intent == "positive" or gpt_svc._in(gpt_svc._YES, text)

    if current == "greeting":
        return "intro" if (is_yes or has_prod or has_visit) else "greeting"

    if current == "intro":
        if has_visit or is_yes: return "appointment"
        if has_prod:            return "pitching"
        return "intro"

    if current == "pitching":
        if has_visit or is_yes: return "appointment"
        if has_prod:            return "pitching"
        return "appointment"

    return "appointment"  # stays in appointment until booked


# ── Goodbye ───────────────────────────────────────────────────────────────────

def _goodbye(call_sid):
    db.update_call_log(call_sid, outcome="completed")
    return _play_and_hangup("farewell", call_sid, is_key=True)


def _play_and_hangup(text_or_key, call_sid, is_key=False):
    if is_key:
        audio_url = _url(text_or_key)
        if not audio_url:
            audio_url = dg_svc.get_tts_url_for_twilio(gpt_svc.FAREWELL, call_sid)
    else:
        audio_url = dg_svc.get_tts_url_for_twilio(text_or_key, call_sid)
    return Response(_hangup(audio_url), mimetype="text/xml")