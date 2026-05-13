import os
import sqlite3
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)

DB_PATH = "rad_ai.db"

TEMPLATE = """
<!DOCTYPE html>
<html dir="rtl" lang="ar">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Rad-Ai Dashboard</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', sans-serif; background: #0f0f1a; color: #e0e0e0; padding: 20px; }
  h1 { color: #a78bfa; text-align: center; margin-bottom: 24px; font-size: 2rem; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 32px; }
  .card { background: #1a1a2e; border-radius: 12px; padding: 20px; text-align: center; border: 1px solid #2d2d4e; }
  .card .num { font-size: 2.5rem; font-weight: bold; color: #a78bfa; }
  .card .label { font-size: 0.9rem; color: #888; margin-top: 6px; }
  table { width: 100%; border-collapse: collapse; background: #1a1a2e; border-radius: 12px; overflow: hidden; }
  th { background: #2d2d4e; padding: 12px; text-align: right; color: #a78bfa; }
  td { padding: 10px 12px; border-bottom: 1px solid #2d2d4e; }
  tr:last-child td { border-bottom: none; }
  h2 { color: #a78bfa; margin: 24px 0 12px; }
</style>
</head>
<body>
<h1>🤖 Rad-Ai Dashboard</h1>
<div class="grid">
  <div class="card"><div class="num">{{ stats.users }}</div><div class="label">👤 المستخدمين</div></div>
  <div class="card"><div class="num">{{ stats.messages }}</div><div class="label">💬 الرسائل</div></div>
  <div class="card"><div class="num">{{ stats.games }}</div><div class="label">🎮 مباريات</div></div>
  <div class="card"><div class="num">{{ stats.stars }}</div><div class="label">⭐ نجوم مُرسلة</div></div>
</div>

<h2>🏆 أعلى اللاعبين (إكس-أو)</h2>
<table>
  <tr><th>المستخدم</th><th>فوز</th><th>خسارة</th><th>تعادل</th></tr>
  {% for r in xo_top %}
  <tr>
    <td>{{ r.first_name or r.username or r.user_id }}</td>
    <td>✅ {{ r.wins }}</td>
    <td>❌ {{ r.losses }}</td>
    <td>🤝 {{ r.draws }}</td>
  </tr>
  {% endfor %}
</table>

<h2>🏆 أعلى اللاعبين (حجر ورقة مقص)</h2>
<table>
  <tr><th>المستخدم</th><th>فوز</th><th>خسارة</th><th>تعادل</th></tr>
  {% for r in rps_top %}
  <tr>
    <td>{{ r.first_name or r.username or r.user_id }}</td>
    <td>✅ {{ r.wins }}</td>
    <td>❌ {{ r.losses }}</td>
    <td>🤝 {{ r.draws }}</td>
  </tr>
  {% endfor %}
</table>
</body>
</html>
"""


def _db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


@app.route("/")
def index():
    conn = _db()
    users = conn.execute("SELECT COUNT(*) as c FROM users").fetchone()["c"]
    messages = conn.execute("SELECT COUNT(*) as c FROM messages").fetchone()["c"]
    games = conn.execute("SELECT COUNT(*) as c FROM game_stats").fetchone()["c"]
    stars = conn.execute("SELECT COALESCE(SUM(amount),0) as c FROM stars_log").fetchone()["c"]

    xo_top = [dict(r) for r in conn.execute("""
        SELECT g.user_id, g.wins, g.losses, g.draws, u.first_name, u.username
        FROM game_stats g LEFT JOIN users u ON u.user_id = g.user_id
        WHERE g.game='xo' ORDER BY g.wins DESC LIMIT 10
    """).fetchall()]

    rps_top = [dict(r) for r in conn.execute("""
        SELECT g.user_id, g.wins, g.losses, g.draws, u.first_name, u.username
        FROM game_stats g LEFT JOIN users u ON u.user_id = g.user_id
        WHERE g.game='rps' ORDER BY g.wins DESC LIMIT 10
    """).fetchall()]
    conn.close()

    return render_template_string(
        TEMPLATE,
        stats={"users": users, "messages": messages, "games": games, "stars": stars},
        xo_top=xo_top,
        rps_top=rps_top,
    )


def run_dashboard():
    port = int(os.getenv("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
