"""Optional, one-time SQLite to Firestore import. No writes unless --apply is set."""
import argparse
import os
import sqlite3
from collections import Counter
from pathlib import Path

from utils import cloud_db as cloud


def read_accounts(path):
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        for row in conn.execute("SELECT * FROM users"):
            data = dict(row)
            uid = data.pop("id")
            events = [dict(r) for r in conn.execute(
                "SELECT activity_type,details,created_at FROM activity WHERE user_id=? ORDER BY id", (uid,))]
            chats = []
            for item in conn.execute("SELECT * FROM conversations WHERE user_id=?", (uid,)):
                meta = dict(item)
                meta.pop("user_id")
                cid = meta.pop("id")
                msgs = conn.execute("SELECT role,content,created_at FROM chat_messages "
                                    "WHERE conversation_id=? ORDER BY id", (cid,)).fetchall()
                turns = []
                for i in range(0, len(msgs), 2):
                    if i+1 >= len(msgs) or (msgs[i][0], msgs[i+1][0]) != ("user", "assistant"):
                        raise ValueError("Unpaired messages. Review the source database before importing.")
                    turns.append(dict(question=msgs[i][1], answer=msgs[i+1][1], created_at=msgs[i][2]))
                chats.append((meta, turns))
            if 2 + len(events) + sum(1 + len(t) for _, t in chats) > 450:
                raise ValueError("This importer supports up to 450 records per account.")
            yield data, events, chats
    finally:
        conn.close()


def write_account(data, events, chats):
    ref = cloud.user_ref(cloud.uid_for(data["email"]))
    if ref.get().exists:
        return False
    batch = cloud.init_db().batch()
    batch.create(ref, data)
    for i, event in enumerate(events):
        batch.create(ref.collection("activity").document(f"old-{i:06d}"), event)
    counts = Counter(event["activity_type"] for event in events)
    batch.create(ref.collection("stats").document("counts"), dict(counts))
    for meta, turns in chats:
        chat = ref.collection("conversations").document()
        batch.create(chat, meta)
        for i, turn in enumerate(turns):
            batch.create(chat.collection("turns").document(f"old-{i:06d}"), turn)
    batch.commit()
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--project")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    accounts = list(read_accounts(args.database))
    print(f"{len(accounts)} accounts, {sum(len(e) for _, e, _ in accounts)} events, "
          f"{sum(len(c) for _, _, c in accounts)} chats.")
    if args.apply:
        if not args.project:
            parser.error("--project is required with --apply")
        os.environ["GOOGLE_CLOUD_PROJECT"] = args.project
        count = sum(write_account(*account) for account in accounts)
        print(f"{count} imported, {len(accounts) - count} existing accounts skipped.")
    else:
        print("Dry run complete. No data written.")
