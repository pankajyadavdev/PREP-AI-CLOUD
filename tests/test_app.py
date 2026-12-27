import io
import os
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch, Mock

from utils import ai_client as ai
from utils import local_db
from utils.chunker import split_pages_into_chunks
from utils.embeddings import create_embeddings, create_query_embedding
from utils.pdf_loader import extract_pages_from_pdf, MaterialError
from utils.vector_store import search_vector_store, create_vector_store
from utils.rag_pipeline import generate_answer
from utils.question_generator import generate_questions
from utils.summarizer import summarize_pdf
from utils.prep_tools import make_pptx, make_docx


def response(data, status=200):
    result = Mock(status_code=status, headers={})
    result.json.return_value = data
    return result


def reply(text):
    return response({"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})


@patch.dict(os.environ, {"GROQ_API_KEY": "fake-test-token"}, clear=True)
class ApiTests(unittest.TestCase):
    @patch("requests.post")
    def test_shared_groq(self, post):
        post.return_value = reply("solar")
        self.assertEqual(generate_answer("why", "material"), "solar")
        self.assertEqual(summarize_pdf([{"page": 1, "text": "material"}]), "solar")
        ai.check_connection()
        self.assertEqual(post.call_count, 3)
        for call in post.call_args_list:
            self.assertEqual(call.args[0], "https://api.groq.com/openai/v1/chat/completions")
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer fake-test-token")
            self.assertFalse(call.kwargs["allow_redirects"])
            body = call.kwargs["json"]
            self.assertFalse(body["stream"])
            self.assertFalse(body["include_reasoning"])
            self.assertEqual(body["model"], "openai/gpt-oss-20b")
            self.assertGreater(body["max_completion_tokens"], 0)
            self.assertNotIn("max_tokens", body)

    @patch("requests.post")
    def test_select_model(self, post):
        os.environ["GROQ_MODEL"] = "llama-3.3-70b-versatile"
        post.return_value = reply("yes")
        self.assertEqual(ai.generate("Hello"), "yes")
        self.assertEqual(post.call_args.kwargs["json"]["model"], os.environ["GROQ_MODEL"])
        self.assertNotIn("reasoning_effort", post.call_args.kwargs["json"])

    @patch("requests.post")
    def test_failures(self, post):
        for code in [301, 400, 401, 403, 404, 413, 429, 500, 200]:
            post.return_value = response({"error": "private detail"}, code)
            with self.assertRaises(ai.AIError) as ctx:
                ai.generate("hello")
            self.assertNotIn("private detail", str(ctx.exception))
        post.side_effect = ai.requests.Timeout
        with self.assertRaises(ai.AIError):
            ai.generate("hello")

    @patch("requests.post")
    def test_invalid_settings(self, post):
        for name, value in (("GROQ_API_KEY", ""), ("GROQ_MODEL", "invalid model"),
                            ("GROQ_API_KEY", "bad\nkey"), ("AI_TIMEOUT_SECONDS", "0")):
            with patch.dict(os.environ, {name: value}):
                with self.assertRaises(ai.AIError):
                    ai.generate("hello")
        post.assert_not_called()

    @patch("requests.post")
    def test_questions(self, post):
        post.return_value = reply('{"questions":[{"question":"Q","answer":"A","options":["A","B","C","D"]}]}')
        for mode in ("MCQ", "Short Answer", "Long Answer"):
            self.assertEqual(generate_questions("facts", 1, question_type=mode)[0]["answer"], "A")
            self.assertEqual(post.call_args.kwargs["json"]["response_format"], {"type": "json_object"})

    @patch("utils.ai_client.time.sleep")
    @patch("requests.post")
    def test_short_rate_limit_retry(self, post, sleep):
        limited = response({}, 429)
        limited.headers = {"retry-after": "1.2"}
        post.side_effect = [limited, reply("yes")]
        self.assertEqual(ai.generate("go"), "yes")
        sleep.assert_called_once_with(2)

    @patch("requests.post")
    def test_summary_resume(self, post):
        docs = [{"page": i, "text": "example"} for i in range(9)]
        limited = response({}, 429)
        limited.headers = {"retry-after": "45"}
        post.side_effect = [reply("part one"), limited, reply("part two"), reply("complete")]
        progress = {}
        with self.assertRaisesRegex(ai.AIError, "45 seconds"):
            summarize_pdf(docs, progress)
        self.assertEqual(summarize_pdf(docs, progress), "complete")
        self.assertEqual(post.call_count, 4)
        self.assertFalse(progress)

    @patch("requests.post")
    def test_malformed_answer(self, post):
        for value in (None, [], {"choices": [{}]}, {"choices": [{"finish_reason": "length"}]}):
            post.return_value = response(value)
            with self.assertRaises(ai.AIError):
                ai.generate("test")


class MaterialTests(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    @patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected network access"))
    def test_search(self, request):
        chunks = split_pages_into_chunks([{"page": 1, "text": "A dog sleeps on the floor."},
                                         {"page": 2, "text": "Plants convert sunlight into food."}])
        index = create_vector_store(create_embeddings([c["text"] for c in chunks]))
        found = search_vector_store(index, create_query_embedding("How do plants get energy?"), chunks)
        self.assertEqual(index.shape, (2, 384))
        request.assert_not_called()
        self.assertEqual([x["page"] for x in found], [2, 1])

    def test_bad_pdf(self):
        with self.assertRaises(MaterialError):
            extract_pages_from_pdf(io.BytesIO(b"%PDF-1.7\ninvalid"))

    def test_exports(self):
        for data, part in ((make_pptx("## Slide 1: Plants\n- Solar\nNotes: Test"), "ppt/slides/slide1.xml"),
                           (make_docx("# Student\n- Python"), "word/document.xml")):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                self.assertIn(part, archive.namelist())
                self.assertIsNone(archive.testzip())


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = patch.object(local_db, "DB_PATH", Path(self.tmp.name) / "sample.db")
        override.start()
        self.addCleanup(override.stop)
        local_db.init_db()
        self.email = uuid.uuid4().hex + "@example.org"

    def exercise(self, db):
        profile = ("Student", self.email, "ID", "College", "Course", "3rd", "examplepassword")
        self.assertTrue(db.create_user(*profile)[0])
        self.assertFalse(db.create_user(*profile)[0])
        self.assertIsNone(db.authenticate(self.email, "wrong"))
        account = db.authenticate(self.email.upper(), "examplepassword")
        self.assertNotIn("password_hash", account)
        uid = account["id"]
        chat = db.save_chat_exchange(uid, None, "Question", "Answer")
        db.save_chat_exchange(uid, chat, "Second", "Next")
        self.assertEqual(len(db.list_conversations(uid)), 1)
        self.assertEqual(db.load_conversation(uid, chat)[-1], ("assistant", "Next"))
        self.assertIsNone(db.load_conversation("other", chat))
        db.log_activity(uid, "upload", "book.pdf")
        self.assertEqual(db.activity_count(uid, "upload"), 1)
        self.assertEqual(db.recent_activity(uid)[0][1], "book.pdf")
        return chat

    def test_sqlite(self):
        self.exercise(local_db)

    @unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST", "").startswith(("localhost:", "127.0.0.1:")),
                         "Requires local Firestore emulator")
    def test_cloud_and_import(self):
        from utils import cloud_db
        from migrate import read_accounts, write_account
        self.exercise(cloud_db)
        self.email = uuid.uuid4().hex + "@example.org"
        self.exercise(local_db)
        account = next(read_accounts(local_db.DB_PATH))
        self.assertTrue(write_account(*account))
        self.assertFalse(write_account(*account))
        uid = cloud_db.authenticate(self.email, "examplepassword")["id"]
        chat = cloud_db.list_conversations(uid)[0]["id"]
        self.assertEqual(cloud_db.load_conversation(uid, chat)[-1], ("assistant", "Next"))
        self.assertEqual(cloud_db.activity_count(uid, "upload"), 1)
