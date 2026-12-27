from utils.ai_client import generate, model_name

SECTION_TOKENS = 1100
FINAL_TOKENS = 1800

def build_text(documents):

    parts = []

    for document in documents:

        text = document.get(
            "text",
            "",
        ).strip()

        if not text:
            continue

        page = document.get(
            "page",
            "?",
        )

        parts.append(
            f"Page {page}:\n{text}"
        )

    return "\n\n".join(parts)


# ============================================================
# SUMMARIZE ONE SECTION
# ============================================================

def summarize_section(documents):

    text = build_text(documents)

    if not text:
        return ""

    prompt = f"""
You are a concise study assistant.

Summarize the following PDF content.

Focus only on:
- main ideas
- important concepts
- definitions
- important facts
- formulas
- technical details

Remove repetition.

Do not invent information.

Use short headings and bullet points.

Keep the summary concise.

PDF CONTENT:

{text}

SUMMARY:
"""

    return generate(
        prompt,
        SECTION_TOKENS,
    )


# ============================================================
# FINAL SUMMARY
# ============================================================

def create_final_summary(
    summaries,
):

    if not summaries:
        return ""

    combined = "\n\n".join(
        summaries
    )

    prompt = f"""
Create a concise study guide from
the following section summaries.

Use:

# Overview

# Main Topics

# Important Concepts

# Important Definitions

# Important Facts

# Key Takeaways

Rules:
- Remove duplicate information.
- Keep important technical details.
- Do not invent information.
- Keep it concise.
- Make it useful for exam revision.

SECTION SUMMARIES:

{combined}

FINAL STUDY GUIDE:
"""

    return generate(
        prompt,
        FINAL_TOKENS,
    )


# ============================================================

def summarize_pdf(documents, progress=None):
    """Keep completed batches inside the current PDF session across quota pauses."""
    docs = [d for d in documents if d.get("text", "").strip()]
    if not docs:
        return "No readable text was found in this PDF."
    cache = progress if progress is not None else {}
    if cache.get("model") != model_name():
        cache.clear()
        cache["model"] = model_name()

    def complete(key, fn, material):
        if key not in cache:
            cache[key] = fn(material)
        return cache[key]

    summaries = [complete((0, i), summarize_section, docs[i:i+8]) for i in range(0, len(docs), 8)]
    level = 1
    while len(summaries) > 1:
        summaries = [complete((level, i), create_final_summary, summaries[i:i+3])
                     for i in range(0, len(summaries), 3)]
        level += 1
    cache.clear()
    return summaries[0]
