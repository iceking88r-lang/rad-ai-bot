import os
import json
import sqlite3
import pathlib
from datetime import datetime, timedelta
from flask import Flask, jsonify, request
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

BASE = pathlib.Path(__file__).parent
DB_PATH  = BASE / "rad_ai.db"
CFG_FILE = BASE / "bot_config.json"
SUBS_FILE = BASE / "subscriptions.json"

DEFAULT_CFG = {
    "trial_days": 3,
    "sub_stars": 75,
    "sub_days": 30,
    "bot_note": "",
    "welcome_msg": "",
    "bot_offline": False,
}


def _db():
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def load_cfg() -> dict:
    if CFG_FILE.exists():
        try:
            data = json.loads(CFG_FILE.read_text())
            for k, v in DEFAULT_CFG.items():
                data.setdefault(k, v)
            return data
        except Exception:
            pass
    return dict(DEFAULT_CFG)


def load_subs() -> dict:
    if SUBS_FILE.exists():
        try:
            return json.loads(SUBS_FILE.read_text())
        except Exception:
            pass
    return {}


def save_subs(subs: dict):
    SUBS_FILE.write_text(json.dumps(subs, ensure_ascii=False, indent=2))


# ─── API Routes ──────────────────────────────────────────────

@app.route("/api/stats")
def api_stats():
    conn = _db()
    users     = conn.execute("SELECT COUNT(*) as c FROM users").fetchone()["c"]
    messages  = conn.execute("SELECT COUNT(*) as c FROM messages").fetchone()["c"]
    stars     = conn.execute("SELECT COALESCE(SUM(amount),0) as c FROM stars_log").fetchone()["c"]
    xo_games  = conn.execute("SELECT COALESCE(SUM(wins+losses+draws),0) as c FROM game_stats WHERE game='xo'").fetchone()["c"]
    rps_games = conn.execute("SELECT COALESCE(SUM(wins+losses+draws),0) as c FROM game_stats WHERE game='rps'").fetchone()["c"]
    conn.close()

    subs = load_subs()
    cfg  = load_cfg()
    now  = datetime.now().isoformat()[:10]

    active_subs = 0
    free_users  = 0
    for uid, sub in subs.items():
        if not isinstance(sub, dict):
            continue
        if sub.get("type") == "free":
            free_users += 1
        elif sub.get("expiry", "") >= now:
            active_subs += 1

    return jsonify({
        "users":       users,
        "active_subs": active_subs,
        "free_users":  free_users,
        "messages":    messages,
        "stars":       int(stars),
        "xo_games":    int(xo_games),
        "rps_games":   int(rps_games),
        "trial_days":  cfg.get("trial_days", 3),
        "sub_stars":   cfg.get("sub_stars", 75),
        "sub_days":    cfg.get("sub_days", 30),
        "bot_offline": cfg.get("bot_offline", False),
    })


@app.route("/api/users")
def api_users():
    conn = _db()
    rows = conn.execute("""
        SELECT u.user_id as id, u.username, u.first_name, u.joined_at,
               COUNT(m.id) as msg_count
        FROM users u
        LEFT JOIN messages m ON m.user_id = u.user_id
        GROUP BY u.user_id
        ORDER BY msg_count DESC
        LIMIT 200
    """).fetchall()

    stars_rows = conn.execute(
        "SELECT user_id, COALESCE(SUM(amount),0) as total FROM stars_log GROUP BY user_id"
    ).fetchall()
    conn.close()

    stars_map = {r["user_id"]: int(r["total"]) for r in stars_rows}
    subs = load_subs()
    now  = datetime.now().isoformat()[:10]

    result = []
    for r in rows:
        uid = str(r["id"])
        sub = subs.get(uid, {})
        if isinstance(sub, dict):
            sub_type = sub.get("type", "free")
            expiry   = sub.get("expiry")
            if sub_type == "free":
                active = True
            else:
                active = bool(expiry and expiry >= now)
        else:
            sub_type = "free"
            expiry   = None
            active   = False

        result.append({
            "id":         r["id"],
            "username":   r["username"] or "",
            "first_name": r["first_name"] or "مستخدم",
            "type":       sub_type,
            "expiry":     expiry,
            "active":     active,
            "stars":      stars_map.get(r["id"], 0),
            "messages":   r["msg_count"],
        })

    return jsonify(result)


@app.route("/api/messages")
def api_messages():
    conn = _db()
    rows = conn.execute("""
        SELECT m.content, m.created_at, u.first_name, u.username
        FROM messages m
        LEFT JOIN users u ON u.user_id = m.user_id
        ORDER BY m.id DESC
        LIMIT 40
    """).fetchall()
    conn.close()

    result = []
    for r in rows:
        t        = r["created_at"] or ""
        time_str = t[11:16] if len(t) > 11 else ""
        result.append({
            "user": r["first_name"] or r["username"] or "مستخدم",
            "text": r["content"] or "",
            "time": time_str,
            "type": "user",
        })
    return jsonify(result)


@app.route("/api/leaderboard")
def api_leaderboard():
    conn = _db()
    rows = conn.execute("""
        SELECT g.user_id, u.first_name, u.username,
               SUM(CASE WHEN g.game='xo'  THEN g.wins   ELSE 0 END) as xo_wins,
               SUM(CASE WHEN g.game='xo'  THEN g.losses ELSE 0 END) as xo_losses,
               SUM(CASE WHEN g.game='rps' THEN g.wins   ELSE 0 END) as rps_wins,
               SUM(CASE WHEN g.game='rps' THEN g.losses ELSE 0 END) as rps_losses
        FROM game_stats g
        LEFT JOIN users u ON u.user_id = g.user_id
        GROUP BY g.user_id
        ORDER BY (xo_wins + rps_wins) DESC
        LIMIT 10
    """).fetchall()
    conn.close()

    result = [{
        "name":       r["first_name"] or r["username"] or str(r["user_id"]),
        "xo_wins":    int(r["xo_wins"]),
        "xo_losses":  int(r["xo_losses"]),
        "rps_wins":   int(r["rps_wins"]),
        "rps_losses": int(r["rps_losses"]),
    } for r in rows]

    return jsonify(result)


@app.route("/api/settings", methods=["GET"])
def api_get_settings():
    return jsonify(load_cfg())


@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    data = request.json or {}
    cfg  = load_cfg()
    for k in ["trial_days", "sub_stars", "sub_days", "bot_note", "welcome_msg"]:
        if k in data:
            cfg[k] = data[k]
    CFG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
    return jsonify({"ok": True})


@app.route("/api/broadcast", methods=["POST"])
def api_broadcast():
    data = request.json or {}
    msg  = data.get("message", "").strip()
    if not msg:
        return jsonify({"ok": False, "error": "رسالة فارغة"}), 400
    pending = BASE / "pending_broadcast.json"
    pending.write_text(json.dumps({
        "message": msg,
        "target":  data.get("target", "all"),
        "ts":      datetime.now().isoformat(),
    }, ensure_ascii=False))
    return jsonify({"ok": True})


@app.route("/api/users/<int:user_id>/adddays", methods=["POST"])
def api_add_days(user_id):
    data = request.json or {}
    days = max(1, int(data.get("days", 30)))
    subs = load_subs()
    uid  = str(user_id)
    now  = datetime.now()
    sub  = subs.get(uid, {})

    if isinstance(sub, dict) and sub.get("expiry"):
        try:
            current = datetime.fromisoformat(sub["expiry"])
            if current < now:
                current = now
        except Exception:
            current = now
    else:
        current = now

    new_expiry = (current + timedelta(days=days)).isoformat()[:10]
    subs[uid] = {
        "type":   "paid",
        "expiry": new_expiry,
        "stars":  sub.get("stars", 0) if isinstance(sub, dict) else 0,
    }
    save_subs(subs)
    return jsonify({"ok": True, "expiry": new_expiry})


@app.route("/api/users/<int:user_id>/makefree", methods=["POST"])
def api_make_free(user_id):
    subs = load_subs()
    uid  = str(user_id)
    sub  = subs.get(uid, {})
    subs[uid] = {
        "type":   "free",
        "expiry": None,
        "stars":  sub.get("stars", 0) if isinstance(sub, dict) else 0,
    }
    save_subs(subs)
    return jsonify({"ok": True})


@app.route("/api/bot/status", methods=["POST"])
def api_bot_status():
    data   = request.json or {}
    status = data.get("status", "online")
    cfg    = load_cfg()
    cfg["bot_offline"] = (status == "offline")
    CFG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
    return jsonify({"ok": True, "status": status})


def run_dashboard():
    port = int(os.getenv("DASHBOARD_PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
