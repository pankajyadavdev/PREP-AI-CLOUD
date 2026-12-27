"""User-specific paths keep chat and activity reads scoped to the signed-in user."""
import hashlib
import os
from datetime import datetime, timezone
from functools import lru_cache

from google.api_core.exceptions import AlreadyExists
from google.cloud import firestore

from utils.passwords import hash_password, verify_password


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@lru_cache(maxsize=1)
def init_db():
    return firestore.Client(project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
                            database=os.getenv("FIRESTORE_DATABASE", "(default)"))


def uid_for(email):
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def user_ref(uid):
    return init_db().collection("prepai_users").document(uid)


def create_user(name, email, student_id, college, course, semester, password):
    data = dict(full_name=name.strip(), email=email.strip().lower(), student_id=student_id.strip(),
                college=college.strip(), course=course.strip(), semester=semester,
                password_hash=hash_password(password), created_at=now())
    try:
        user_ref(uid_for(email)).create(data)
    except AlreadyExists:
        return False, "An account with this email already exists."
    return True, "Account created successfully. Please log in."


def authenticate(email, password):
    ref = user_ref(uid_for(email))
    data = ref.get().to_dict()
    if not data:
        return None
    stored = data.pop("password_hash")
    if not verify_password(password, stored):
        return None
    if stored.count("$") == 1:
        ref.update({"password_hash": hash_password(password)})
    return dict(data, id=ref.id)


def chats(uid):
    return user_ref(uid).collection("conversations")


def save_chat_exchange(user_id, conversation_id, question, answer):
    if conversation_id is not None and (not conversation_id or "/" in conversation_id):
        raise ValueError("Invalid conversation.")
    ref = chats(user_id).document(conversation_id)
    batch = init_db().batch()
    stamp = now()
    if conversation_id is None:
        batch.create(ref, dict(title=" ".join(question.split())[:100] or "Study conversation",
                               created_at=stamp, updated_at=stamp))
    else:
        # Update fails atomically for a missing or foreign conversation.
        batch.update(ref, {"updated_at": stamp})
    batch.create(ref.collection("turns").document(),
                 dict(question=question, answer=answer, created_at=stamp))
    batch.commit()
    return ref.id


def list_conversations(user_id):
    docs = chats(user_id).order_by("updated_at", direction=firestore.Query.DESCENDING).stream()
    return [dict(doc.to_dict(), id=doc.id) for doc in docs]


def load_conversation(user_id, conversation_id):
    if not conversation_id or "/" in conversation_id:
        return None
    ref = chats(user_id).document(conversation_id)
    if not ref.get().exists:
        return None
    rows = []
    for turn in ref.collection("turns").order_by("created_at").stream():
        rows.extend([("user", turn.get("question")), ("assistant", turn.get("answer"))])
    return rows


def log_activity(user_id, kind, details=""):
    ref = user_ref(user_id)
    batch = init_db().batch()
    batch.create(ref.collection("activity").document(),
                 dict(activity_type=kind, details=details[:250], created_at=now()))
    batch.set(ref.collection("stats").document("counts"), {kind: firestore.Increment(1)}, merge=True)
    batch.commit()


def activity_count(user_id, kind):
    stats = user_ref(user_id).collection("stats").document("counts").get().to_dict() or {}
    return stats.get(kind, 0)


def recent_activity(user_id):
    query = user_ref(user_id).collection("activity").order_by("created_at", direction=firestore.Query.DESCENDING)
    return [(doc.get("activity_type"), doc.get("details"), doc.get("created_at"))
            for doc in query.limit(8).stream()]
