"""
app.py — Flask server + Complete Dashboard API
FIX: specific routes (bulk/all) registered BEFORE parameterized routes (<id>)
"""
import os, sys, logging, json
from logging.handlers import RotatingFileHandler
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, jsonify, redirect, render_template, request, session
import database as db
from routes.voice    import voice_bp, warm_audio_cache
from routes.outbound import outbound_bp


def setup_logging():
    os.makedirs("logs", exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                             datefmt="%Y-%m-%d %H:%M:%S")
    fh = RotatingFileHandler("logs/app.log", maxBytes=10*1024*1024,
                              backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt); fh.setLevel(logging.INFO)
    if sys.platform == "win32":
        import io
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")
    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(fmt); ch.setLevel(logging.INFO)
    root = logging.getLogger()
    root.setLevel(logging.INFO); root.addHandler(fh); root.addHandler(ch)
    for lib in ["urllib3","httpx","httpcore","openai","twilio"]:
        logging.getLogger(lib).setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

SETTINGS_FILE = "agent_settings.json"

def load_settings():
    defaults = {
        "agent_enabled": True, "appointments_enabled": True,
        "voice_name": "gu-IN-Wavenet-A", "language": "gu-IN",
        "speaking_rate": 0.90,
        "greeting_text": "નમસ્તે! હું શ્રી બૅગ સ્ટોર માંથી પ્રિયા બોલું છું. શું તમારી પાસે ૨ મિનિટ છે?",
        "intro_text": "આભાર! અમારી શ્રી બૅગ સ્ટોર માં સ્કૂલ, કૉલેજ, ટ્રાવેલ ને લૅપટૉપ બૅગ છે.",
    }
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                defaults.update(json.load(f))
        except Exception:
            pass
    return defaults

def save_settings(data):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def create_app() -> Flask:
    setup_logging()
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config["JSON_AS_ASCII"] = False
    app.secret_key = os.getenv("SECRET_KEY", "shree-bag-2026-secret")
    os.makedirs("static/audio/cache", exist_ok=True)

    app.register_blueprint(voice_bp)
    app.register_blueprint(outbound_bp)
    db.init_db()
    db.seed_products()
    logger.info("Database initialized.")

    try:
        warm_audio_cache()
        logger.info("Audio cache ready.")
    except Exception as e:
        logger.warning(f"Audio cache warmup failed: {e}")

    DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD")

    def login_required(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not session.get("logged_in"):
                return redirect("/login")
            return f(*args, **kwargs)
        return decorated

    # ── Auth ──────────────────────────────────────────────────────────────────
    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = ""
        if request.method == "POST":
            if request.form.get("password","") == DASHBOARD_PASSWORD:
                session["logged_in"] = True
                return redirect("/dashboard")
            error = "Wrong password."
        return render_template("login.html", error=error)

    @app.route("/logout")
    def logout():
        session.clear(); return redirect("/login")

    @app.route("/", methods=["GET"])
    def index(): return redirect("/dashboard")

    @app.route("/dashboard", methods=["GET"], strict_slashes=False)
    @login_required
    def dashboard(): return render_template("dashboard.html")

    # ── Stats ──────────────────────────────────────────────────────────────────
    @app.route("/api/stats", methods=["GET"])
    @login_required
    def api_stats():
        from routes.outbound import _campaign_running
        try:
            today    = datetime.now().strftime("%Y-%m-%d")
            week_ago = (datetime.now()-timedelta(days=7)).strftime("%Y-%m-%d")
            with db.get_db() as conn:
                tc  = conn.execute("SELECT COUNT(*) FROM call_logs").fetchone()[0]
                tdc = conn.execute("SELECT COUNT(*) FROM call_logs WHERE created_at LIKE ?", (today+"%",)).fetchone()[0]
                wc  = conn.execute("SELECT COUNT(*) FROM call_logs WHERE created_at >= ?", (week_ago,)).fetchone()[0]
                cm  = conn.execute("SELECT COUNT(*) FROM call_logs WHERE status='completed'").fetchone()[0]
                ms  = conn.execute("SELECT COUNT(*) FROM call_logs WHERE status IN ('no-answer','busy','failed')").fetchone()[0]
                ta  = conn.execute("SELECT COUNT(*) FROM appointments").fetchone()[0]
                tda = conn.execute("SELECT COUNT(*) FROM appointments WHERE created_at LIKE ?", (today+"%",)).fetchone()[0]
                tcu = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
            return jsonify({"total_calls":tc,"today_calls":tdc,"week_calls":wc,"completed":cm,
                           "missed":ms,"total_appts":ta,"today_appts":tda,"total_customers":tcu,
                           "conversion_rate":round((ta/tc*100) if tc>0 else 0,1),
                           "campaign_running":_campaign_running})
        except Exception as e:
            logger.error(f"Stats: {e}")
            return jsonify({"total_calls":0,"today_calls":0,"week_calls":0,"completed":0,
                           "missed":0,"total_appts":0,"today_appts":0,"total_customers":0,
                           "conversion_rate":0,"campaign_running":False})

    # ── Calls — SPECIFIC routes FIRST, then parameterized ────────────────────
    @app.route("/api/calls", methods=["GET"])
    @login_required
    def api_calls():
        f   = request.args.get("filter","all")
        d   = request.args.get("direction","all")
        today    = datetime.now().strftime("%Y-%m-%d")
        week_ago = (datetime.now()-timedelta(days=7)).strftime("%Y-%m-%d")
        try:
            with db.get_db() as conn:
                q = "SELECT * FROM call_logs WHERE 1=1"; p = []
                if f=="today":   q+=" AND created_at LIKE ?"; p.append(today+"%")
                elif f=="week":  q+=" AND created_at >= ?";   p.append(week_ago)
                if d!="all":     q+=" AND direction=?";       p.append(d)
                q += " ORDER BY created_at DESC LIMIT 200"
                rows = conn.execute(q,p).fetchall()
            return jsonify({"calls":[dict(r) for r in rows]})
        except Exception as e: return jsonify({"calls":[],"error":str(e)})

    @app.route("/api/calls/bulk", methods=["DELETE"])   # ← BEFORE /<int:call_id>
    @login_required
    def api_calls_bulk_delete():
        ids = request.json.get("ids",[])
        if not ids: return jsonify({"ok":False}),400
        with db.get_db() as conn:
            conn.execute(f"DELETE FROM call_logs WHERE id IN ({','.join('?'*len(ids))})",ids)
        return jsonify({"ok":True,"deleted":len(ids)})

    @app.route("/api/calls/all", methods=["DELETE"])    # ← BEFORE /<int:call_id>
    @login_required
    def api_calls_delete_all():
        with db.get_db() as conn: conn.execute("DELETE FROM call_logs")
        return jsonify({"ok":True})

    @app.route("/api/calls/<int:call_id>", methods=["DELETE"])
    @login_required
    def api_calls_delete(call_id):
        with db.get_db() as conn: conn.execute("DELETE FROM call_logs WHERE id=?",(call_id,))
        return jsonify({"ok":True})

    # ── Conversations — SPECIFIC routes FIRST ─────────────────────────────────
    @app.route("/api/conversations", methods=["GET"])
    @login_required
    def api_conversations():
        search = request.args.get("search","").strip()
        try:
            with db.get_db() as conn:
                if search:
                    rows = conn.execute("SELECT * FROM call_sessions WHERE customer_phone LIKE ? ORDER BY updated_at DESC",(f"%{search}%",)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM call_sessions ORDER BY updated_at DESC LIMIT 100").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                try: d["conversation_history"] = json.loads(d["conversation_history"])
                except: d["conversation_history"] = []
                result.append(d)
            return jsonify({"conversations":result})
        except Exception as e: return jsonify({"conversations":[],"error":str(e)})

    @app.route("/api/conversations/bulk", methods=["DELETE"])   # ← BEFORE /<call_sid>
    @login_required
    def api_conversations_bulk_delete():
        sids = request.json.get("sids",[])
        if not sids: return jsonify({"ok":False}),400
        with db.get_db() as conn:
            conn.execute(f"DELETE FROM call_sessions WHERE call_sid IN ({','.join('?'*len(sids))})",sids)
        return jsonify({"ok":True,"deleted":len(sids)})

    @app.route("/api/conversations/all", methods=["DELETE"])    # ← BEFORE /<call_sid>
    @login_required
    def api_conversations_delete_all():
        with db.get_db() as conn: conn.execute("DELETE FROM call_sessions")
        return jsonify({"ok":True})

    @app.route("/api/conversations/<call_sid>", methods=["DELETE"])
    @login_required
    def api_conversations_delete(call_sid):
        with db.get_db() as conn: conn.execute("DELETE FROM call_sessions WHERE call_sid=?",(call_sid,))
        return jsonify({"ok":True})

    # ── Appointments — SPECIFIC routes FIRST ──────────────────────────────────
    @app.route("/api/appointments", methods=["GET"])
    @login_required
    def api_appointments():
        date_filter = request.args.get("date","")
        try:
            with db.get_db() as conn:
                if date_filter:
                    rows = conn.execute("SELECT * FROM appointments WHERE appointment_date=? ORDER BY appointment_time",(date_filter,)).fetchall()
                else:
                    rows = conn.execute("SELECT * FROM appointments ORDER BY appointment_date DESC, appointment_time DESC").fetchall()
            return jsonify({"appointments":[dict(r) for r in rows]})
        except Exception as e: return jsonify({"appointments":[]})

    @app.route("/api/appointments/bulk", methods=["DELETE"])    # ← BEFORE /<int:id>
    @login_required
    def api_appointments_bulk_delete():
        ids = request.json.get("ids",[])
        if not ids: return jsonify({"ok":False}),400
        with db.get_db() as conn:
            conn.execute(f"DELETE FROM appointments WHERE id IN ({','.join('?'*len(ids))})",ids)
        return jsonify({"ok":True,"deleted":len(ids)})

    @app.route("/api/appointments/all", methods=["DELETE"])     # ← BEFORE /<int:id>
    @login_required
    def api_appointments_delete_all():
        with db.get_db() as conn: conn.execute("DELETE FROM appointments")
        return jsonify({"ok":True})

    @app.route("/api/appointments/<int:appt_id>", methods=["PUT","DELETE"])
    @login_required
    def api_appointments_one(appt_id):
        if request.method == "DELETE":
            with db.get_db() as conn: conn.execute("DELETE FROM appointments WHERE id=?",(appt_id,))
            return jsonify({"ok":True})
        data = request.json or {}
        with db.get_db() as conn:
            conn.execute("UPDATE appointments SET customer_name=?,customer_phone=?,appointment_date=?,appointment_time=?,notes=? WHERE id=?",
                (data.get("customer_name"),data.get("customer_phone"),data.get("appointment_date"),data.get("appointment_time"),data.get("notes"),appt_id))
        return jsonify({"ok":True})

    # ── Customers — SPECIFIC routes FIRST ─────────────────────────────────────
    @app.route("/api/customers", methods=["GET"])
    @login_required
    def api_customers_list():
        try:
            with db.get_db() as conn:
                rows = conn.execute("SELECT * FROM customers ORDER BY created_at DESC").fetchall()
            return jsonify({"customers":[dict(r) for r in rows]})
        except Exception as e: return jsonify({"customers":[]})

    @app.route("/api/customers", methods=["POST"])
    @login_required
    def api_customers_add():
        data = request.json or {}
        phone = data.get("phone","").strip()
        if not phone: return jsonify({"ok":False,"error":"phone required"}),400
        db.add_customer(phone, data.get("name","").strip() or None)
        return jsonify({"ok":True})

    @app.route("/api/customers/bulk", methods=["DELETE"])       # ← BEFORE /<int:id>
    @login_required
    def api_customers_bulk_delete():
        ids = request.json.get("ids",[])
        if not ids: return jsonify({"ok":False}),400
        with db.get_db() as conn:
            conn.execute(f"DELETE FROM customers WHERE id IN ({','.join('?'*len(ids))})",ids)
        return jsonify({"ok":True,"deleted":len(ids)})

    @app.route("/api/customers/all", methods=["DELETE"])        # ← BEFORE /<int:id>
    @login_required
    def api_customers_delete_all():
        with db.get_db() as conn: conn.execute("DELETE FROM customers")
        return jsonify({"ok":True})

    @app.route("/api/customers/<int:cust_id>", methods=["DELETE"])
    @login_required
    def api_customers_delete(cust_id):
        with db.get_db() as conn: conn.execute("DELETE FROM customers WHERE id=?",(cust_id,))
        return jsonify({"ok":True})

    @app.route("/api/customers/template", methods=["GET"])
    @login_required
    def api_customers_template():
        """Download a sample CSV template."""
        from flask import make_response
        csv_content = "phone,name\n+919377050972,Raj Patel\n9825012345,Priya Shah\n9099876543,Amit Kumar\n"
        response = make_response(csv_content)
        response.headers["Content-Type"] = "text/csv"
        response.headers["Content-Disposition"] = "attachment; filename=customers_template.csv"
        return response

    # ── Excel / CSV Upload ────────────────────────────────────────────────────
    @app.route("/api/customers/upload", methods=["POST"])
    @login_required
    def api_customers_upload():
        """
        Upload .xlsx or .csv file to bulk-add customers.
        Accepts any column named: phone/Phone/PHONE/mobile/Mobile/number/Number/ફોન
        Name column (optional): name/Name/NAME/customer/Customer/ગ્રાહક
        """
        import re, io

        def normalize_phone(raw):
            if not raw: return None
            s = str(raw).strip()
            if s.endswith('.0'): s = s[:-2]
            cleaned = re.sub(r'[^\d+]', '', s)
            if not cleaned: return None
            if cleaned.startswith('+91') and len(cleaned) == 13: return cleaned
            if cleaned.startswith('91') and len(cleaned) == 12: return '+' + cleaned
            if len(cleaned) == 10 and cleaned[0] in '6789': return '+91' + cleaned
            if len(cleaned) == 11 and cleaned.startswith('0'): return '+91' + cleaned[1:]
            if cleaned.startswith('+') and len(cleaned) >= 10: return cleaned
            return None

        PHONE_COLS = {'phone','mobile','number','contact','ફોન','mobilenumber','phonenumber','ph'}
        NAME_COLS  = {'name','customer','customername','ગ્રાહક','clientname','fullname'}

        if 'file' not in request.files:
            return jsonify({"ok":False,"error":"No file uploaded"}),400

        f    = request.files['file']
        ext  = f.filename.rsplit('.',1)[-1].lower() if '.' in f.filename else ''

        if ext not in ('xlsx','xls','csv'):
            return jsonify({"ok":False,"error":"Only .xlsx, .xls or .csv files allowed"}),400

        rows = []
        try:
            if ext in ('xlsx','xls'):
                try:
                    import openpyxl
                except ImportError:
                    return jsonify({"ok":False,"error":"openpyxl not installed. Run: pip install openpyxl"}),500
                wb = openpyxl.load_workbook(io.BytesIO(f.read()), data_only=True)
                ws = wb.active
                raw_rows = list(ws.iter_rows(values_only=True))
            else:  # csv
                import csv
                content  = f.read().decode('utf-8-sig', errors='replace')
                raw_rows = list(csv.reader(io.StringIO(content)))

            if not raw_rows:
                return jsonify({"ok":False,"error":"File is empty"}),400

            # Detect header row and column positions
            header = [str(c).strip().lower().replace(' ','') if c else '' for c in raw_rows[0]]
            phone_col = name_col = None

            for i, h in enumerate(header):
                if h in PHONE_COLS and phone_col is None: phone_col = i
                if h in NAME_COLS  and name_col  is None: name_col  = i

            # No header found — assume col 0 = phone, col 1 = name
            data_start = 1
            if phone_col is None:
                phone_col  = 0
                name_col   = 1 if len(header) > 1 else None
                data_start = 0  # no header row, start from row 0

            rows = raw_rows[data_start:]

        except Exception as e:
            return jsonify({"ok":False,"error":f"Could not read file: {str(e)}"}),400

        added = skipped = errors = 0
        error_details = []

        for i, row in enumerate(rows, start=data_start+1):
            if not row: continue
            raw_phone = row[phone_col] if phone_col < len(row) else None
            raw_name  = row[name_col]  if name_col is not None and name_col < len(row) else None

            phone = normalize_phone(raw_phone)
            name  = str(raw_name).strip() if raw_name and str(raw_name).strip() not in ('None','nan','') else None

            if not phone:
                errors += 1
                if errors <= 5:
                    error_details.append(f"Row {i}: invalid phone '{raw_phone}'")
                continue

            try:
                with db.get_db() as conn:
                    existing = conn.execute("SELECT id FROM customers WHERE phone=?", (phone,)).fetchone()
                    if existing:
                        skipped += 1
                    else:
                        conn.execute("INSERT INTO customers (phone,name) VALUES (?,?)", (phone, name))
                        added += 1
            except Exception as e:
                errors += 1

        logger.info(f"Excel upload: added={added} skipped={skipped} errors={errors}")
        return jsonify({
            "ok": True,
            "added": added,
            "skipped": skipped,
            "errors": errors,
            "error_details": error_details,
            "total_rows": len(rows),
        })

    # ── Products ──────────────────────────────────────────────────────────────

    @app.route("/api/products", methods=["GET"])
    @login_required
    def api_products_list():
        return jsonify({"products": db.get_all_products()})

    @app.route("/api/products", methods=["POST"])
    @login_required
    def api_products_add():
        d = request.json or {}
        if not all([d.get("category"), d.get("name_guj"), d.get("brand"), d.get("price")]):
            return jsonify({"ok": False, "error": "Fields required"}), 400
        pid = db.add_product(
            category        = d["category"],
            brand           = d["brand"],
            name_gujarati   = d["name_guj"],
            price           = int(d["price"]),
            stock_qty       = int(d.get("stock", 999)),
            is_available    = int(d.get("available", 1)),
            discount_percent= int(d.get("discount_percent", 0)),
            offer_text      = d.get("offer") or "",
        )
        return jsonify({"ok": True, "id": pid})

    @app.route("/api/products/toggle/<int:pid>", methods=["POST"])
    @login_required
    def api_products_toggle(pid):
        with db.get_db() as conn:
            row = conn.execute("SELECT is_available FROM products WHERE id=?", (pid,)).fetchone()
            if not row:
                return jsonify({"ok": False, "error": "not found"}), 404
            new_val = 0 if row["is_available"] else 1
            conn.execute("UPDATE products SET is_available=? WHERE id=?", (new_val, pid))
        return jsonify({"ok": True, "is_available": new_val})

    @app.route("/api/products/<int:pid>", methods=["PUT"])
    @login_required
    def api_products_update(pid):
        d = request.json or {}
        updates = {}
        for field in ["category","brand","name_gujarati","price","stock_qty","is_available","offer_text"]:
            if field in d:
                updates[field] = int(d[field]) if field in ("price","stock_qty","is_available") else d[field]
        db.update_product(pid, **updates)
        return jsonify({"ok": True})

    @app.route("/api/products/<int:pid>", methods=["DELETE"])
    @login_required
    def api_products_delete(pid):
        db.delete_product(pid)
        return jsonify({"ok": True})
    
    # ── Regenerate Product Audio ─────────────────────────────────

    @app.route("/api/products/regenerate-audio", methods=["POST"])
    @login_required
    def api_products_regenerate_audio():
        try:
            products = db.get_all_products()
            count = 0

            for p in products:
                try:
                    text = f"{p['name_gujarati']} {p['brand']} {p['price']} રૂપિયા"
                    
                    # generate audio using your deepgram / TTS
                    from services import deepgram as dg_svc
                    audio = dg_svc.synthesize_speech(text)

                    if audio:
                        filename = f"static/audio/products_{p['id']}.mp3"
                        with open(filename, "wb") as f:
                            f.write(audio)
                        count += 1

                except Exception as e:
                    logger.warning(f"Audio failed for product {p['id']}: {e}")

            return jsonify({"ok": True, "generated": count})

        except Exception as e:
            logger.error(f"Regenerate audio error: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    # ── Settings ───────────────────────────────────────────────────────────────
    @app.route("/api/settings", methods=["GET"])
    @login_required
    def api_settings_get():
        return jsonify(load_settings())

    @app.route("/api/settings", methods=["POST"])
    @login_required
    def api_settings_save():
        current = load_settings()
        current.update(request.json or {})
        save_settings(current)
        return jsonify({"ok": True})

    # ── Health ─────────────────────────────────────────────────────────────────
    @app.route("/health", methods=["GET"])
    def health(): return jsonify({"status":"ok"})

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"): return jsonify({"error":"not found"}),404
        return redirect("/dashboard")

    @app.errorhandler(500)
    def server_error(e):
        logger.error(f"500: {e}")
        return jsonify({"error":"server error"}),500

    return app


if __name__ == "__main__":
    app = create_app()
    port = int(os.getenv("PORT",5000))
    logger.info(f"Stagithubrting on port {port}")
    app.run(host="0.0.0.0", port=port, debug=False)