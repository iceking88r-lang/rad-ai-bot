import sqlite3
import threading
from datetime import datetime

DB_PATH = "rad_ai.db"
_lock = threading.Lock()


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _lock:
        conn = get_conn()
        c = conn.cursor()
        c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id   INTEGER PRIMARY KEY,
                username  TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                last_name TEXT DEFAULT '',
                joined_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS messages (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id   INTEGER,
                content   TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS game_stats (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id  INTEGER,
                chat_id  INTEGER,
                game     TEXT,
                wins     INTEGER DEFAULT 0,
                losses   INTEGER DEFAULT 0,
                draws    INTEGER DEFAULT 0,
                UNIQUE(user_id, chat_id, game)
            );

            CREATE TABLE IF NOT EXISTS stars_log (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id   INTEGER,
                amount    INTEGER,
                logged_at TEXT
            );
        """)
        conn.commit()
        conn.close()


def upsert_user(user_id: int, username: str, first_name: str, last_name: str):
    with _lock:
        conn = get_conn()
        conn.execute("""
            INSERT INTO users (user_id, username, first_name, last_name, joined_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                last_name=excluded.last_name
        """, (user_id, username, first_name, last_name, datetime.now().isoformat()))
        conn.commit()
        conn.close()


def save_message(user_id: int, content: str):
    with _lock:
        conn = get_conn()
        conn.execute(
            "INSERT INTO messages (user_id, content, created_at) VALUES (?, ?, ?)",
            (user_id, content, datetime.now().isoformat())
        )
        conn.commit()
        conn.close()


def update_game_stat(user_id: int, chat_id: int, game: str, outcome: str):
    col = {"win": "wins", "loss": "losses", "draw": "draws"}.get(outcome, "draws")
    with _lock:
        conn = get_conn()
        conn.execute(f"""
            INSERT INTO game_stats (user_id, chat_id, game, {col})
            VALUES (?, ?, ?, 1)
            ON CONFLICT(user_id, chat_id, game) DO UPDATE SET
                {col} = {col} + 1
        """, (user_id, chat_id, game))
        conn.commit()
        conn.close()


def get_chat_leaderboard(chat_id: int, game: str) -> list:
    with _lock:
        conn = get_conn()
        rows = conn.execute("""
            SELECT g.user_id, g.wins, g.losses, g.draws,
                   u.first_name, u.username
            FROM game_stats g
            LEFT JOIN users u ON u.user_id = g.user_id
            WHERE g.chat_id = ? AND g.game = ?
            ORDER BY g.wins DESC, g.losses ASC
        """, (chat_id, game)).fetchall()
        conn.close()
        return [dict(r) for r in rows]


def log_stars(user_id: int, amount: int):
    with _lock:
        conn = get_conn()
        conn.execute(
            "INSERT INTO stars_log (user_id, amount, logged_at) VALUES (?, ?, ?)",
            (user_id, amount, datetime.now().isoformat())
        )
        conn.commit()
        conn.close()


def get_all_user_ids() -> list:
    with _lock:
        conn = get_conn()
        rows = conn.execute("SELECT user_id FROM users").fetchall()
        conn.close()
        return [r["user_id"] for r in rows]


def get_global_stats() -> dict:
    with _lock:
        conn = get_conn()
        users    = conn.execute("SELECT COUNT(*) as c FROM users").fetchone()["c"]
        messages = conn.execute("SELECT COUNT(*) as c FROM messages").fetchone()["c"]
        stars    = conn.execute("SELECT COALESCE(SUM(amount),0) as c FROM stars_log").fetchone()["c"]
        xo_games = conn.execute("SELECT COALESCE(SUM(wins+losses+draws),0) as c FROM game_stats WHERE game='xo'").fetchone()["c"]
        rps_games= conn.execute("SELECT COALESCE(SUM(wins+losses+draws),0) as c FROM game_stats WHERE game='rps'").fetchone()["c"]
        conn.close()
        return {
            "users": users,
            "messages": messages,
            "stars": stars,
            "xo_games": xo_games,
            "rps_games": rps_games,
        }


def get_user_stats(user_id: int) -> dict:
    with _lock:
        conn = get_conn()
        result = {}
        for game in ("xo", "rps"):
            row = conn.execute("""
                SELECT COALESCE(SUM(wins),0) as wins,
                       COALESCE(SUM(losses),0) as losses,
                       COALESCE(SUM(draws),0) as draws
                FROM game_stats
                WHERE user_id = ? AND game = ?
            """, (user_id, game)).fetchone()
            result[game] = dict(row) if row else {"wins": 0, "losses": 0, "draws": 0}
        stars_row = conn.execute(
            "SELECT COALESCE(SUM(amount),0) as total FROM stars_log WHERE user_id = ?",
            (user_id,)
        ).fetchone()
        result["stars"] = stars_row["total"] if stars_row else 0
        conn.close()
        return result
