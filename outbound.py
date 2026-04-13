"""Campaign management
routes/outbound.py"""

import logging
import threading
import time
from datetime import datetime
from flask import Blueprint, request, jsonify

import database as db
from services import twilio_service as twilio_svc
from config import MAX_CALLS_PER_DAY, CALL_INTERVAL_SECONDS

logger      = logging.getLogger(__name__)
outbound_bp = Blueprint("outbound", __name__, url_prefix="/outbound")

_calls_today      = {"date": None, "count": 0}
_campaign_running = False


@outbound_bp.route("/start-campaign", methods=["POST"])
def start_campaign():
    global _campaign_running
    if _campaign_running:
        return jsonify({"status": "already_running"}), 409
    data  = request.get_json(silent=True) or {}
    limit = min(int(data.get("limit", 50)), MAX_CALLS_PER_DAY)
    threading.Thread(target=_run_campaign, args=(limit,), daemon=True).start()
    return jsonify({"status": "started", "limit": limit})


@outbound_bp.route("/stop-campaign", methods=["POST"])
def stop_campaign():
    global _campaign_running
    _campaign_running = False
    return jsonify({"status": "stopped"})


@outbound_bp.route("/status", methods=["GET"])
def status():
    today = datetime.now().strftime("%Y-%m-%d")
    return jsonify({
        "running":    _campaign_running,
        "calls_today": _calls_today["count"] if _calls_today["date"] == today else 0,
        "max_per_day": MAX_CALLS_PER_DAY,
    })


@outbound_bp.route("/call", methods=["POST"])
def single_call():
    data  = request.get_json(silent=True) or {}
    phone = data.get("phone")
    if not phone:
        return jsonify({"error": "phone required"}), 400
    if not _check_limit():
        return jsonify({"error": "daily limit reached"}), 429
    sid = twilio_svc.make_outbound_call(phone)
    if sid:
        _inc_limit()
        return jsonify({"status": "called", "call_sid": sid, "phone": phone})
    return jsonify({"error": "call failed"}), 500


@outbound_bp.route("/add-customer", methods=["POST"])
def add_customer():
    data  = request.get_json(silent=True) or {}
    phone = data.get("phone")
    if not phone:
        return jsonify({"error": "phone required"}), 400
    db.add_customer(phone, data.get("name"))
    return jsonify({"status": "added", "phone": phone})


@outbound_bp.route("/customers", methods=["GET"])
def list_customers():
    return jsonify({"customers": db.get_customers_to_call(int(request.args.get("limit", 50)))})


@outbound_bp.route("/appointments", methods=["GET"])
def list_appointments():
    return jsonify({"appointments": db.get_appointments(request.args.get("date"))})


def _run_campaign(limit):
    global _campaign_running
    _campaign_running = True
    try:
        customers = db.get_customers_to_call(limit)
        logger.info(f"Campaign: {len(customers)} customers")
        for i, c in enumerate(customers):
            if not _campaign_running or not _check_limit():
                break
            sid = twilio_svc.make_outbound_call(c["phone"])
            db.mark_customer_called(c["phone"], "called" if sid else "failed")
            if sid:
                _inc_limit()
            if i < len(customers) - 1 and _campaign_running:
                time.sleep(CALL_INTERVAL_SECONDS)
    except Exception as e:
        logger.error(f"Campaign error: {e}", exc_info=True)
    finally:
        _campaign_running = False


def _check_limit():
    today = datetime.now().strftime("%Y-%m-%d")
    if _calls_today["date"] != today:
        _calls_today.update({"date": today, "count": 0})
    return _calls_today["count"] < MAX_CALLS_PER_DAY


def _inc_limit():
    today = datetime.now().strftime("%Y-%m-%d")
    if _calls_today["date"] != today:
        _calls_today.update({"date": today, "count": 0})
    _calls_today["count"] += 1