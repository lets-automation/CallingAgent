# 🛍️ AI Calling Agent — Gujarati Bag Store

A production-ready AI phone agent that calls customers, speaks natural Gujarati,
handles incoming calls, books appointments, and sends SMS confirmations.

---

## 🏗️ Architecture

```
Customer Phone
     │
     ▼
  Twilio ──────────────────────────────────────────────────────┐
     │                                                          │
     │  webhook (audio recording URL)                          │ TwiML response
     ▼                                                          │
  Flask App (app.py)                                           │
     │                                                          │
     ├── /voice/incoming  ◄─── inbound calls                  │
     ├── /voice/outbound-answer ◄─── outbound call answered   │
     └── /voice/respond   ◄─── after each user speech         │
          │                                                     │
          ├── Deepgram STT  (audio URL → Gujarati text)        │
          ├── GPT-4o-mini   (text → AI reply + intent)         │
          └── Deepgram TTS  (reply text → MP3 file) ───────────┘
               │
               └── SQLite DB (sessions, appointments, call logs)
                    │
                    └── Twilio SMS (appointment confirmations)
```

---

## 📁 File Structure

```
ai_calling_agent/
├── app.py                      # Main Flask server
├── config.py                   # All config + product catalog
├── database.py                 # SQLite DB layer
├── make_test_call.py           # Test script to call your number
├── requirements.txt
├── .env.example
│
├── routes/
│   ├── voice.py                # Incoming & conversation webhooks
│   └── outbound.py             # Campaign management endpoints
│
├── services/
│   ├── deepgram.py             # STT + TTS via Deepgram API
│   ├── gpt.py                  # GPT-4o-mini conversations
│   └── twilio_service.py       # Twilio calls, TwiML, SMS
│
├── static/audio/               # TTS MP3 files (auto-created)
└── logs/                       # Rotating log files (auto-created)
```

---

## 🚀 Quick Start

### 1. Install dependencies

```bash
cd ai_calling_agent
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in all values in .env
```

Required values:
| Key | Where to get it |
|-----|----------------|
| `TWILIO_ACCOUNT_SID` | [Twilio Console](https://console.twilio.com) |
| `TWILIO_AUTH_TOKEN` | [Twilio Console](https://console.twilio.com) |
| `TWILIO_PHONE_NUMBER` | Buy a number in Twilio Console |
| `DEEPGRAM_API_KEY` | [Deepgram Console](https://console.deepgram.com) |
| `OPENAI_API_KEY` | [OpenAI Platform](https://platform.openai.com) |
| `OWNER_PHONE` | Your WhatsApp/SMS number (+91...) |
| `BASE_URL` | Your ngrok public URL |

### 3. Start ngrok (for Twilio webhooks)

```bash
ngrok http 5000
# Copy the https URL → paste as BASE_URL in .env
```

### 4. Start the server

```bash
python app.py
```

### 5. Configure Twilio webhook

In Twilio Console → Phone Numbers → your number:
- **Voice webhook**: `https://your-ngrok-url.ngrok.io/voice/incoming`
- Method: `HTTP POST`

### 6. Make a test call

```bash
python make_test_call.py --phone +91xxxxxxxxxx
```

---

## 📞 API Endpoints

### Voice Webhooks (called by Twilio)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/voice/incoming` | Incoming call entry point |
| POST | `/voice/outbound-answer` | Outbound call answered |
| POST | `/voice/respond` | User speech → AI response |
| POST | `/voice/no-input` | Silence handler |
| POST | `/voice/call-status` | Call status updates |

### Campaign Management

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/outbound/start-campaign` | Start calling all pending customers |
| POST | `/outbound/stop-campaign` | Stop running campaign |
| GET | `/outbound/status` | Campaign status + call count |
| POST | `/outbound/call` | Call a single number |
| POST | `/outbound/add-customer` | Add customer to DB |
| GET | `/outbound/customers` | List pending customers |
| GET | `/outbound/appointments` | List appointments |

### Example: Start a campaign

```bash
curl -X POST http://localhost:5000/outbound/start-campaign \
  -H "Content-Type: application/json" \
  -d '{"limit": 50}'
```

### Example: Add customers

```bash
curl -X POST http://localhost:5000/outbound/add-customer \
  -H "Content-Type: application/json" \
  -d '{"phone": "+919876543210", "name": "Raj Patel"}'
```

### Example: View appointments

```bash
curl http://localhost:5000/outbound/appointments
# or for a specific date:
curl "http://localhost:5000/outbound/appointments?date=2024-12-25"
```

---

## 🤖 AI Agent Behavior

### Conversation Flow

```
[GREETING]
"નમસ્તે, હું Raj Bag Store માંથી બોલું છું..."
          │
          ├── Negative ("ના", "busy") → Polite farewell → Hang up
          │
          └── Positive / Neutral
                    │
              [PITCHING]
              Products, prices, offers
                    │
                    ├── Negative → Hang up
                    │
                    └── Interested
                              │
                        [APPOINTMENT]
                        Ask name, date, time
                              │
                        [BOOKING CONFIRMED]
                        SMS sent → Thank you → Hang up
```

### Anti-Repeat System

Every sentence the AI says is recorded in the session. Before generating a new response,
the system passes the used-sentences list to GPT and checks for >70% word overlap.
If repeated, it regenerates automatically.

### Products Catalog (configurable in `config.py`)

| Product | Gujarati | Price |
|---------|----------|-------|
| School Bag | સ્કૂલ બેગ | ₹500 |
| College Bag | કૉલેજ બેગ | ₹800 |
| Travel Bag | ટ્રાવેલ બેગ | ₹1500 |
| Laptop Bag | લેપટૉપ બેગ | ₹1200 |
| Handbag | હૅન્ડ બેગ | ₹700 |
| Backpack | બૅકપૅક | ₹950 |

---

## 🗓️ Daily Campaign Schedule (Optional Cron)

To run automatically every day at 10 AM:

```bash
# Add to crontab: crontab -e
0 10 * * * curl -s -X POST http://localhost:5000/outbound/start-campaign \
  -H "Content-Type: application/json" \
  -d '{"limit": 100}' >> /var/log/campaign.log 2>&1
```

---

## 🚀 Production Deployment

### Using Gunicorn

```bash
gunicorn app:create_app() \
  --workers 4 \
  --bind 0.0.0.0:5000 \
  --timeout 120 \
  --log-file logs/gunicorn.log
```

### Using systemd

```ini
# /etc/systemd/system/ai-agent.service
[Unit]
Description=AI Calling Agent
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/ai_calling_agent
ExecStart=gunicorn "app:create_app()" --workers 4 --bind 0.0.0.0:5000 --timeout 120
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable ai-agent
sudo systemctl start ai-agent
```

---

## ⚠️ Twilio Trial Account Notes

- Trial accounts can only call **verified** numbers
- Verify your number at: Twilio Console → Verified Caller IDs
- Outbound calls will play a brief trial notice before connecting
- Upgrade to a paid account to remove restrictions

---

## 📊 Database Schema

```sql
customers        -- phone numbers + call status
appointments     -- booked appointments with date/time
call_logs        -- every call with SID, duration, outcome
call_sessions    -- live conversation state per call
```

All stored in `bag_store.db` (SQLite).

---

## 🔧 Troubleshooting

| Problem | Solution |
|---------|----------|
| Twilio webhook 403 | Check ngrok is running and BASE_URL is updated |
| No Gujarati TTS | Deepgram Gujarati TTS may be in beta; falls back to English voice |
| Call hangs up immediately | Check voicemail detection logic in `twilio_service.py` |
| GPT not responding | Verify OPENAI_API_KEY in .env |
| SMS not sending | Verify TWILIO_PHONE_NUMBER supports SMS |
