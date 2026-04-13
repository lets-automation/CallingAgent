"""
Test call script
"""
import os
from twilio.rest import Client
from config import TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_PHONE_NUMBER, BASE_URL

client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# ─── CHANGE THIS to your number ──────────────────────────────────────────────
to_number = os.getenv("TEST_PHONE", "+910000000000")

print(f"Calling {to_number} ...")
print(f"Webhook URL: {BASE_URL}/voice/incoming")

call = client.calls.create(
    url=f"{BASE_URL}/voice/incoming",   # FIXED: was /incoming_call
    to=to_number,
    from_=TWILIO_PHONE_NUMBER,
    status_callback=f"{BASE_URL}/voice/call-status",
    status_callback_method="POST",
)
 
print(f"\nCall placed successfully!")
print(f"  To      : {to_number}")
print(f"  From    : {TWILIO_PHONE_NUMBER}")
print(f"  Call SID: {call.sid}")
print(f"  Status  : {call.status}")
print(f"\nYour phone will ring now. Speak in Gujarati!")
