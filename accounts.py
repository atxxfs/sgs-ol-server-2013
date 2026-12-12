"""MySQL account and session storage for the local game gateway."""

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from uuid import uuid4

import pymysql
from pymysql.cursors import DictCursor

from player_profile import DEFAULT_SETTINGS


PASSWORD_ROUNDS = 600_000


@dataclass(frozen=True)
class Account:
    id: int
    username: str
    nickname: str
    registered_at: int


def connect(database="sgs_2013"):
    return pymysql.connect(
        host="127.0.0.1",
        user="root",
        password="root",
        database=database,
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=5,
        read_timeout=5,
        write_timeout=5,
        init_command="SET time_zone = '+00:00'",
    )


def initialize():
    with connect(None) as conn, conn.cursor() as cursor:
        cursor.execute("CREATE DATABASE IF NOT EXISTS sgs_2013 CHARACTER SET utf8mb4")
        conn.select_db("sgs_2013")
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
                username VARCHAR(48) COLLATE utf8mb4_bin NOT NULL UNIQUE,
                nickname VARCHAR(40) COLLATE utf8mb4_bin NOT NULL UNIQUE,
                password_salt BINARY(16) NOT NULL,
                password_hash BINARY(32) NOT NULL,
                password_rounds INT UNSIGNED NOT NULL,
                created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        migrate_profile(cursor)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS login_sessions (
                id CHAR(32) CHARACTER SET ascii PRIMARY KEY,
                account_id INT UNSIGNED NOT NULL,
                login_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                last_seen_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
                logout_at TIMESTAMP(6) NULL DEFAULT NULL,
                end_reason VARCHAR(20) DEFAULT NULL,
                INDEX account_online (account_id, logout_at),
                FOREIGN KEY (account_id) REFERENCES accounts (id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)


def migrate_profile(cursor):
    defaults = json.dumps(DEFAULT_SETTINGS, separators=(",", ":"))
    columns = {
        "game_settings": f"JSON NOT NULL DEFAULT ('{defaults}')",
        "experience": "INT UNSIGNED NOT NULL DEFAULT 0",
        "title_id": "INT UNSIGNED NOT NULL DEFAULT 0",
        **dict.fromkeys(("civil", "military", "valor", "yuanbao", "silver", "gold", "coins"),
                        "INT NOT NULL DEFAULT 0"),
        "game_statistics": "JSON NOT NULL DEFAULT (JSON_OBJECT())",
        "achievements": "JSON NOT NULL DEFAULT (JSON_ARRAY())",
    }
    cursor.execute("SHOW COLUMNS FROM accounts")
    existing = {row[0] for row in cursor.fetchall()}
    additions = [f"ADD COLUMN {key} {ddl}" for key, ddl in columns.items()
                 if key not in existing]
    if additions:
        cursor.execute("ALTER TABLE accounts " + ", ".join(additions))


def profile(nickname):
    with connect() as conn, conn.cursor(DictCursor) as cursor:
        cursor.execute("""
            SELECT id, nickname, CAST(UNIX_TIMESTAMP(created_at) AS UNSIGNED) AS registered_at,
                   experience, title_id, civil, military, valor, yuanbao, silver, gold, coins,
                   game_settings, game_statistics, achievements
            FROM accounts WHERE nickname = %s
        """, (nickname,))
        row = cursor.fetchone()
    if row:
        for field in ("game_settings", "game_statistics", "achievements"):
            row[field] = json.loads(row[field])
    return row


def save_settings(account_id, changes):
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute("""
            UPDATE accounts SET game_settings = JSON_MERGE_PATCH(game_settings, %s)
            WHERE id = %s
        """, (json.dumps(changes), account_id))


def password_hash(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode("gbk"), salt, rounds)


def create_account(username, password, nickname=None):
    username = username.strip().lower()
    nickname = username if nickname is None else nickname.strip()
    for label, value, limit in (
        ("username", username, 48),
        ("password", password, 48),
        ("nickname", nickname, 40),
    ):
        if not value or "\0" in value or len(value.encode("gbk")) > limit:
            raise ValueError(f"{label} must use 1 to {limit} GBK bytes")
    if password != password.strip():
        raise ValueError("the Flash client strips leading and trailing password whitespace")

    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt, PASSWORD_ROUNDS)
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            """INSERT INTO accounts
               (username, nickname, password_salt, password_hash, password_rounds)
               VALUES (%s, %s, %s, %s, %s)""",
            (username, nickname, salt, digest, PASSWORD_ROUNDS),
        )
        return cursor.lastrowid


def authenticate(username, password):
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            """SELECT id, username, nickname, CAST(UNIX_TIMESTAMP(created_at) AS UNSIGNED),
                      password_salt, password_hash, password_rounds
               FROM accounts WHERE username = %s""",
            (username,),
        )
        row = cursor.fetchone()
    if row is None:
        return 55, None
    account_id, username, nickname, registered_at, salt, expected_hash, rounds = row
    if not hmac.compare_digest(password_hash(password, salt, rounds), expected_hash):
        return 6, None
    return 1, Account(account_id, username, nickname, registered_at)


def open_session(account_id):
    session_id = uuid4().hex
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO login_sessions (id, account_id) VALUES (%s, %s)",
            (session_id, account_id),
        )
    return session_id


def touch_session(session_id):
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            """UPDATE login_sessions SET last_seen_at = UTC_TIMESTAMP(6)
               WHERE id = %s AND logout_at IS NULL""",
            (session_id,),
        )


def close_session(session_id, reason):
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            """UPDATE login_sessions SET logout_at = UTC_TIMESTAMP(6), end_reason = %s
               WHERE id = %s AND logout_at IS NULL""",
            (reason, session_id),
        )


def close_abandoned_sessions():
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute(
            """UPDATE login_sessions SET logout_at = last_seen_at, end_reason = 'server_restart'
               WHERE logout_at IS NULL"""
        )


def list_status():
    with connect() as conn, conn.cursor() as cursor:
        cursor.execute("""
            SELECT accounts.username, accounts.nickname,
                   COUNT(CASE WHEN sessions.logout_at IS NULL THEN sessions.id END),
                   MAX(sessions.login_at), MAX(sessions.last_seen_at),
                   MAX(sessions.logout_at)
            FROM accounts
            LEFT JOIN login_sessions AS sessions ON accounts.id = sessions.account_id
            GROUP BY accounts.id, accounts.username, accounts.nickname
            ORDER BY accounts.username
        """)
        return cursor.fetchall()
