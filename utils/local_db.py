"""Optional local development store. Cloud Run uses Firestore."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from utils.passwords import hash_password, verify_password

DB_PATH = Path(os.getenv("LOCAL_DB", str(Path(__file__).resolve().parents[1] / "users.db")))

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            student_id TEXT NOT NULL, college TEXT NOT NULL,
            course TEXT NOT NULL, semester TEXT NOT NULL,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
            activity_type TEXT NOT NULL, details TEXT, created_at TEXT NOT NULL
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_conversations_user_updated ON conversations(user_id, updated_at DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_messages_conversation ON chat_messages(conversation_id, id)")

def create_user(name, email, student_id, college, course, semester, password):
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("""INSERT INTO users
                (full_name,email,student_id,college,course,semester,password_hash,created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (name.strip(), email.strip().lower(), student_id.strip(), college.strip(),
                 course.strip(), semester, hash_password(password),
                 datetime.now().isoformat(timespec="seconds")))
            conn.commit()
        return True, "Account created successfully. Please log in."
    except sqlite3.IntegrityError:
        return False, "An account with this email already exists."
    except sqlite3.Error:
        return False, "Cannot write the local database."

def authenticate(email, password):
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("""SELECT id,full_name,email,student_id,college,course,semester,password_hash,created_at
                             FROM users WHERE email=?""", (email.strip().lower(),)).fetchone()
    if not row or not verify_password(password, row[7]):
        return None
    if row[7].count("$") == 1:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(password), row[0]))
    return {"id":row[0],"full_name":row[1],"email":row[2],"student_id":row[3],
            "college":row[4],"course":row[5],"semester":row[6],"created_at":row[8]}

def save_chat_exchange(user_id, conversation_id, question, answer):
    now = datetime.now().isoformat(timespec="seconds")
    with sqlite3.connect(DB_PATH) as conn:
        if conversation_id is None:
            title = " ".join(question.split())[:100] or "Study conversation"
            cursor = conn.execute(
                "INSERT INTO conversations (user_id,title,created_at,updated_at) VALUES (?,?,?,?)",
                (user_id, title, now, now)
            )
            conversation_id = cursor.lastrowid
        else:
            owner = conn.execute(
                "SELECT id FROM conversations WHERE id=? AND user_id=?",
                (conversation_id, user_id)
            ).fetchone()
            if owner is None:
                raise ValueError("Conversation does not belong to the signed-in user.")
            conn.execute(
                "UPDATE conversations SET updated_at=? WHERE id=? AND user_id=?",
                (now, conversation_id, user_id)
            )
        conn.executemany(
            "INSERT INTO chat_messages (conversation_id,role,content,created_at) VALUES (?,?,?,?)",
            [(conversation_id, "user", question, now),
             (conversation_id, "assistant", answer, now)]
        )
    return conversation_id

def list_conversations(user_id):
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute(
            "SELECT id,title,created_at,updated_at FROM conversations WHERE user_id=? ORDER BY updated_at DESC",
            (user_id,)
        ).fetchall()

def load_conversation(user_id, conversation_id):
    with sqlite3.connect(DB_PATH) as conn:
        owner = conn.execute(
            "SELECT id FROM conversations WHERE id=? AND user_id=?",
            (conversation_id, user_id)
        ).fetchone()
        if owner is None:
            return None
        return conn.execute(
            "SELECT m.role,m.content FROM chat_messages AS m "
            "JOIN conversations AS c ON c.id=m.conversation_id "
            "WHERE c.id=? AND c.user_id=? ORDER BY m.id",
            (conversation_id, user_id)
        ).fetchall()

def log_activity(user_id, kind, details=""):
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute("INSERT INTO activity(user_id,activity_type,details,created_at) VALUES(?,?,?,?)",
                         (user_id, kind, details[:250], datetime.now().isoformat(timespec="seconds")))
            conn.commit()
    except Exception:
        pass

def activity_count(user_id, kind):
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute("SELECT COUNT(*) FROM activity WHERE user_id=? AND activity_type=?",
                            (user_id, kind)).fetchone()[0]

def recent_activity(user_id):
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute("SELECT activity_type,details,created_at FROM activity WHERE user_id=? ORDER BY id DESC LIMIT 8",
                            (user_id,)).fetchall()
