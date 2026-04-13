"""services/twilio_service.py"""

import logging
import time
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Gather
from config import (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN,
                    TWILIO_PHONE_NUMBER, BASE_URL, SHOP_NAME_GUJARATI, OWNER_PHONE)

logger  = logging.getLogger(__name__)
_client = None


def get_twilio_client():
    global _client
    if _client is None:
        _client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    return _client


def make_outbound_call(to_phone):
    try:
        call = get_twilio_client().calls.create(
            to=to_phone, from_=TWILIO_PHONE_NUMBER,
            url=f"{BASE_URL}/voice/outbound-answer",
            status_callback=f"{BASE_URL}/voice/call-status",
            status_callback_event=["initiated","ringing","answered","completed"],
            status_callback_method="POST",
            timeout=30,
            machine_detection="DetectMessageEnd",
            machine_detection_timeout=5,
        )
        logger.info(f"Outbound call SID={call.sid} to={to_phone}")
        return call.sid
    except Exception as e:
        logger.error(f"make_outbound_call failed: {e}")
        return None


def build_gather_twiml(say_text, action_url, call_sid,
                        audio_urls=None, timeout=6):
    """Build TwiML with multiple <Play> inside <Gather>."""
    response = VoiceResponse()
    gather   = Gather(
        input="speech", action=action_url, method="POST",
        timeout=timeout, speech_timeout="auto", language="gu-IN",
    )
    if audio_urls:
        for url in audio_urls:
            if url:
                gather.play(url)
    else:
        gather.say(say_text, language="gu-IN", voice="Polly.Aditi")

    response.append(gather)
    response.redirect(f"{BASE_URL}/voice/no-input?call_sid={call_sid}", method="POST")
    return str(response)


def build_play_and_hangup(audio_urls=None, say_text=""):
    response = VoiceResponse()
    if audio_urls:
        for url in audio_urls:
            if url:
                response.play(url)
    else:
        response.say(say_text, language="gu-IN", voice="Polly.Aditi")
    response.hangup()
    return str(response)


def build_hangup_twiml():
    r = VoiceResponse()
    r.hangup()
    return str(r)


def send_sms(to_phone, message):
    for attempt in range(1, 4):
        try:
            msg = get_twilio_client().messages.create(
                to=to_phone, from_=TWILIO_PHONE_NUMBER, body=message)
            logger.info(f"SMS sent to {to_phone}: SID={msg.sid}")
            return True
        except Exception as e:
            logger.warning(f"SMS attempt {attempt}: {e}")
            if attempt < 3:
                time.sleep(1.5)
    return False


def send_appointment_sms(customer_phone, customer_name, appt_date, appt_time):
    from services.gpt import build_sms_text

    # Use build_sms_text for proper Gujarati time (સવારે/સાંજે)
    customer_msg = build_sms_text(customer_name, appt_date, appt_time, SHOP_NAME_GUJARATI)

    # Owner SMS — show raw time with AM/PM for clarity
    try:
        from datetime import datetime as _dt
        h = int(appt_time.split(":")[0])
        h12 = h % 12 or 12
        period = "સવારે" if h < 12 else ("બપોરે" if h == 12 else "સાંજે")
        time_display = f"{period} {h12} વાગ્યે"
    except Exception:
        time_display = appt_time

    owner_msg = (
        f"નવી Appointment!\n"
        f"Customer: {customer_name}\n"
        f"Phone No: {customer_phone}\n"
        f"Date: {appt_date}\n"
        f"Time: {time_display}"
    )
    ok1 = send_sms(customer_phone, customer_msg)
    ok2 = send_sms(OWNER_PHONE, owner_msg) if OWNER_PHONE else True
    return ok1 and ok2