import sqlite3


def get_user(conn, username):
    return conn.execute("SELECT * FROM users WHERE name = ?", (username,)).fetchone()