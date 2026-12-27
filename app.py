import streamlit as st
import hmac
import os
from pathlib import Path
from html import escape
from utils.prep_tools import show_tool
from utils.sidebar import render_sidebar

from utils.question_ui import show_question_generator
from utils.pdf_loader import extract_pages_from_pdf, MaterialError
from utils.ai_client import AIError, check_connection, model_name
from utils.chunker import split_pages_into_chunks
from utils.embeddings import create_embeddings, create_query_embedding
from utils.vector_store import create_vector_store, search_vector_store
from utils.rag_pipeline import generate_answer


# ============================================================
# PAGE CONFIG
# ============================================================

st.set_page_config(
    page_title="Prep AI",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ============================================================
# TITLE
# ============================================================
# Load custom CSS
css_path = Path(__file__).parent / "assets" / "style.css"

st.html(css_path)
# ============================================================
# LOGIN / SIGNUP DATABASE
# ============================================================

CLOUD = bool(os.getenv("K_SERVICE")) or os.getenv("PREPAI_STORAGE") == "firestore"
if CLOUD:
    from utils import cloud_db as db
    if not os.getenv("SIGNUP_CODE"):
        st.error("Set the SIGNUP_CODE secret before starting cloud registration.")
        st.stop()
else:
    from utils import local_db as db

try:
    db.init_db()
except Exception:
    st.error("Cannot open storage. Check the database, project and service identity.")
    st.stop()

# ============================================================
# LOGIN PAGE
# ============================================================

if "authenticated" not in st.session_state:
    st.session_state.authenticated = False
if "user" not in st.session_state:
    st.session_state.user = None

def reset_user_session():
    for key in list(st.session_state.keys()):
        st.session_state.pop(key, None)

def show_auth_page():
    st.markdown("<h1 style='text-align:center'>Prep AI</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align:center;color:gray'>Login or create a student account to continue</p>", unsafe_allow_html=True)
    left, center, right = st.columns([1, 2, 1])
    with center:
        login_tab, signup_tab = st.tabs(["🔐 Login", "📝 Sign Up"])
        with login_tab:
            email = st.text_input("Email", key="auth_login_email")
            password = st.text_input("Password", type="password", key="auth_login_password")
            if st.button("Login", type="primary", width="stretch"):
                if not email or not password:
                    st.warning("Please enter email and password.")
                else:
                    user = db.authenticate(email, password)
                    if user:
                        reset_user_session()
                        st.session_state.authenticated = True
                        st.session_state.user = user
                        db.log_activity(user["id"], "login", "User logged in")
                        st.rerun()
                    else:
                        st.error("Invalid email or password.")
        with signup_tab:
            name = st.text_input("Full Name", key="auth_name")
            email = st.text_input("Email", key="auth_signup_email")
            student_id = st.text_input("Student ID / Roll Number", key="auth_student_id")
            college = st.text_input("College Name", key="auth_college")
            course = st.text_input("Course / Branch", key="auth_course")
            semester = st.selectbox("Semester", ["1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th"], key="auth_semester")
            password = st.text_input("Password", type="password", key="auth_signup_password")
            confirm = st.text_input("Confirm Password", type="password", key="auth_confirm_password")
            required_code = os.getenv("SIGNUP_CODE", "")
            invite = st.text_input("Invite code", type="password", key="auth_invite") if required_code else ""
            if st.button("Create Account", type="primary", width="stretch"):
                if required_code and not hmac.compare_digest(invite.encode(), required_code.encode()):
                    st.error("Enter a valid invite code.")
                elif not all(v.strip() for v in (name,email,student_id,college,course,password,confirm)):
                    st.warning("Please fill in all fields.")
                elif "@" not in email or len(email) > 254 or max(map(len, (name, student_id, college, course))) > 250:
                    st.error("Check your email and keep each profile field under 250 characters.")
                elif password != confirm:
                    st.error("Passwords do not match.")
                elif len(password) < 8:
                    st.error("Password must contain at least 8 characters.")
                else:
                    ok,msg=db.create_user(name,email,student_id,college,course,semester,password)
                    if ok: st.success(msg)
                    else: st.error(msg)

if not st.session_state.authenticated or not st.session_state.user:
    try:
        show_auth_page()
    except Exception as error:
        print("Authentication/storage error:", type(error).__name__, flush=True)
        st.error("Account service unavailable. Check database permissions and configuration.")
    st.stop()

current_user = st.session_state.user

# ============================================================
# SESSION STATE
# ============================================================

if "chunks" not in st.session_state:
    st.session_state.chunks = []

if "index" not in st.session_state:
    st.session_state.index = None

if "messages" not in st.session_state:
    st.session_state.messages = []

if "file_name" not in st.session_state:
    st.session_state.file_name = ""

if "pdf_processed" not in st.session_state:
    st.session_state.pdf_processed = False

if "page" not in st.session_state:
    st.session_state.page = "Dashboard"

if "current_conversation_id" not in st.session_state:
    st.session_state.current_conversation_id = None

# Navigation must run before page rendering.
if render_sidebar(current_user):
    db.log_activity(current_user["id"], "logout", "User logged out")
    reset_user_session()
    st.session_state.authenticated = False
    st.session_state.user = None
    st.rerun()

if st.session_state.page in ("Summary", "Q&A Assistant"):

    with st.expander("Study material", expanded=True):

        st.markdown("**Upload your study material**")
        st.caption("Text PDF • up to 20 MB and 300 pages. The PDF index is kept for this session. AI requests send relevant text to Groq.")

        uploaded_file = st.file_uploader(
            "Choose a PDF document",
            type=["pdf"],
            key=f"pdf_upload_{current_user['id']}",
            label_visibility="collapsed"
        )

        if uploaded_file is not None:

            if st.button(
                "Build knowledge base",
                type="primary",
                width="stretch"
            ):

                try:
                    with st.spinner("Reading PDF..."):
                        pages = extract_pages_from_pdf(uploaded_file)
                    if not pages:
                        raise MaterialError("No selectable text found. Run OCR on scanned pages first.")
                    with st.spinner("Building the search index..."):
                        all_documents = [dict(chunk, source=uploaded_file.name)
                                         for chunk in split_pages_into_chunks(pages)]
                        index = create_vector_store(create_embeddings([d["text"] for d in all_documents]))
                except MaterialError as error:
                    st.error(str(error))
                    st.stop()
                except Exception as error:
                    print("Index error:", type(error).__name__, flush=True)
                    st.error("Could not build the index. Check model files or try a smaller PDF.")
                    st.stop()
                st.session_state.messages = []
                st.session_state.current_conversation_id = None
                st.session_state.pop("summary_progress", None)
                st.session_state.chunks = all_documents
                st.session_state.index = index
                st.session_state.file_name = uploaded_file.name
                st.session_state.pdf_processed = True
                st.session_state.pop("generated_questions", None)
                st.session_state.get("prep_outputs", {}).pop("Summary", None)

                st.success(
                    "✅ PDF added to knowledge base!"
                )
                db.log_activity(
                    current_user["id"],
                    "upload",
                    uploaded_file.name
                )

                st.rerun()

        # --------------------------------------------------------
        # STATUS
        # --------------------------------------------------------

        st.divider()

        document, sections, questions = st.columns(3)
        document.metric("Document", "Ready" if st.session_state.pdf_processed else "Not loaded")
        sections.metric("Knowledge sections", len(st.session_state.chunks))
        questions.metric("Questions asked", db.activity_count(current_user["id"], "question"))

        if st.session_state.pdf_processed:
            st.caption(f"Active PDF: {st.session_state.file_name}")

        if st.button(
            "➕ New Chat",
            width="stretch"
        ):

            st.session_state.messages = []
            st.session_state.current_conversation_id = None
            st.session_state.page = "Q&A Assistant"
            st.rerun()

# ============================================================
# STUDENT DASHBOARD
# ============================================================

if st.session_state.page == "Dashboard":
    st.markdown(f"""<div class="prep-hero"><small>YOUR LEARNING JOURNEY</small><h1>Welcome back, {escape(current_user['full_name'].split()[0]) if current_user['full_name'].split() else 'Student'}!</h1><p>Build your knowledge and prepare for your next opportunity.</p></div>""", unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Questions", db.activity_count(current_user["id"], "question"))
    c2.metric("PDF Uploads", db.activity_count(current_user["id"], "upload"))
    c3.metric("Question sets", db.activity_count(current_user["id"], "exam_question"))
    c4.metric("Quizzes", db.activity_count(current_user["id"], "quiz"))

    st.divider()
    left, right = st.columns(2)

    with left:
        st.subheader("👤 Student Details")
        st.write(f"**Name:** {current_user['full_name']}")
        st.write(f"**Email:** {current_user['email']}")
        st.write(f"**Student ID:** {current_user['student_id']}")
        st.write(f"**College:** {current_user['college']}")
        st.write(f"**Course:** {current_user['course']}")
        st.write(f"**Semester:** {current_user['semester']}")
        st.write(f"**Account Created:** {current_user['created_at']}")

    with right:
        st.subheader("🕒 Recent Activity")
        rows = db.recent_activity(current_user["id"])
        if rows:
            for kind, details, created in rows:
                st.write(f"**{kind.replace('_', ' ').title()}** — {details}")
                st.caption(created)
        else:
            st.info("No activity yet.")

    st.divider()
    st.caption("Accounts and history • " + ("Firestore" if CLOUD else "Local SQLite"))
    st.caption("Groq • " + model_name())
    if st.button("Test AI connection"):
        try:
            with st.spinner("Checking the configured model..."):
                check_connection()
            st.success("The model responded successfully.")
        except AIError as error:
            st.error(str(error))

    if st.button("🗂️ View Study History", type="primary"):
        st.session_state.page = "History"
        st.rerun()

elif st.session_state.page == "History":
    st.header("🗂️ Your Study History")
    st.caption("Saved questions and answers from your study sessions")
    conversations = db.list_conversations(current_user["id"])
    if not conversations:
        st.info("Your saved conversations will appear here after you ask a question.")
    else:
        for conversation in conversations:
            with st.container():
                st.subheader(conversation["title"])
                st.caption(f"Last activity: {conversation['updated_at']}")
                if st.button("Open conversation", key=f"open_conversation_{conversation['id']}"):
                    messages = db.load_conversation(current_user["id"], conversation["id"])
                    if messages is not None:
                        st.session_state.messages = [
                            {"role": row[0], "content": row[1]} for row in messages
                        ]
                        st.session_state.current_conversation_id = conversation["id"]
                        st.session_state.page = "Q&A Assistant"
                        st.rerun()
                st.divider()

    if st.button("➕ Start a new chat"):
        st.session_state.messages = []
        st.session_state.current_conversation_id = None
        st.session_state.page = "Q&A Assistant"
        st.rerun()

# ============================================================
# SIDEBAR
# ============================================================



if st.session_state.page == "Q&A Assistant":

    st.header("Question Studio")

    st.caption(
        "Learn, practise and prepare "
        "from your study material."
    )

    mode = st.segmented_control(
        "Question format",
        options=[
            "Ask AI",
            "MCQ",
            "Short Answer",
            "Long Answer"
        ],
        default="Ask AI",
        label_visibility="collapsed",
        key="qna_mode"
    )

    if mode and mode != "Ask AI":
        show_question_generator(mode, lambda count: db.log_activity(current_user["id"], "exam_question", f"{count} {mode}"))
        st.stop()

    # ============================================================
    # WELCOME
    # ============================================================

    if not st.session_state.messages:

        st.info(
            "Upload your study PDFs using Study material, then ask questions "
            "from the uploaded material."
        )


    # ============================================================
    # CHAT HISTORY
    # ============================================================

    for message in st.session_state.messages:

        with st.chat_message(message["role"]):

            st.write(message["content"])


    # ============================================================
    # CHAT INPUT
    # ============================================================

    question = st.chat_input(
        "💬 Ask a question about your uploaded PDFs...", max_chars=3000
    )


    # ============================================================
    # QUESTION PROCESSING
    # ============================================================

    if question:

        if st.session_state.index is None:
            st.error("Knowledge base is not ready. Upload a PDF using Study material first.")
            st.stop()

        # --------------------------------------------------------
        # SHOW USER MESSAGE
        # --------------------------------------------------------

        with st.chat_message("user"):

            st.write(question)

        st.session_state.messages.append(
            {
                "role": "user",
                "content": question
            }
        )

        # --------------------------------------------------------
        # RAG SEARCH
        # --------------------------------------------------------


        with st.chat_message("assistant"):

            with st.spinner(
                "🔎 Searching knowledge base..."
            ):

                query_embedding = (
                    create_query_embedding(
                        question
                    )
                )

                results = search_vector_store(
                    st.session_state.index,
                    query_embedding,
                    st.session_state.chunks,
                    top_k=5
                )

            if not results:

                answer = (
                    "I could not find relevant "
                    "information in the current "
                    "knowledge base."
                )

                st.warning(answer)

                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": answer
                    }
                )

            else:

                # --------------------------------------------
                # BUILD CONTEXT
                # --------------------------------------------

                context_parts = []

                for result in results:

                    context_parts.append(
                        f"""
SOURCE:
{result["source"]}

SECTION / PAGE:
{result["page"]}

CONTENT:
{result["text"]}
"""
                    )

                context = "\n\n".join(
                    context_parts
                )

                # --------------------------------------------
                # GENERATE ANSWER
                # --------------------------------------------

                with st.spinner(
                    "AI is thinking..."
                ):

                    try:
                        answer = generate_answer(question, context)
                    except AIError as error:
                        st.session_state.messages.pop()
                        st.error(str(error))
                        st.stop()

                st.markdown(answer)

                # --------------------------------------------
                # SOURCES
                # --------------------------------------------

                st.divider()

                st.subheader("📚 Sources")

                displayed = set()

                for result in results:

                    key = (
                        result["source"],
                        result["page"]
                    )

                    if key in displayed:
                        continue

                    displayed.add(key)

                    st.markdown(
                        f"📄 **{result['source']} — "
                        f"Page {result['page']}**"
                    )

                # --------------------------------------------
                # RETRIEVED INFORMATION
                # --------------------------------------------

                with st.expander(
                    "🔎 View Retrieved Information"
                ):

                    for i, result in enumerate(results):

                        st.markdown(
                            f"### Source {i + 1}"
                        )

                        st.write(
                            f"**Source:** "
                            f"{result['source']}"
                        )

                        st.write(
                            f"**Section/Page:** "
                            f"{result['page']}"
                        )

                        st.write(
                            result["text"]
                        )

                        st.divider()

                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": answer
                    }
                )

        try:
            st.session_state.current_conversation_id = db.save_chat_exchange(
                current_user["id"],
                st.session_state.current_conversation_id,
                question,
                answer
            )
            db.log_activity(current_user["id"], "question", question)
        except Exception as error:
            print("Save error:", type(error).__name__, flush=True)
            st.warning("Could not confirm chat history storage. Copy this response before leaving.")


if st.session_state.page in ("Summary", "Interview Prep", "Aptitude", "PPT", "Resume"):
    if st.session_state.page != "Summary":
        st.caption("Submitted details and resume text are sent to Groq.")
    show_tool(st.session_state.page)
