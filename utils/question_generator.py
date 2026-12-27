import re
import json
from utils.ai_client import AIError, generate


def _batch(
    context,
    num_questions=5,
    difficulty="Medium",
    question_type="MCQ",
):

    if not context or not context.strip():
        raise ValueError(
            "No study material was provided."
        )

    prompt = f"""
You are a college exam question generator.

Create exactly {num_questions} questions.

Difficulty: {difficulty}
Question type: {question_type}

Use ONLY the study material below.

Do not invent information.

Return ONLY a JSON object with a single key "questions" containing an array.
Do not use markdown.
Do not write anything before or after the JSON.

For MCQ, use this format for the questions array:

[
  {{
    "question": "Question text",
    "options": [
      "Option A",
      "Option B",
      "Option C",
      "Option D"
    ],
    "answer": "Option A",
    "explanation": "Short explanation"
  }}
]

For non-MCQ questions, use this questions array:

[
  {{
    "question": "Question text",
    "answer": "Correct answer",
    "explanation": "Short explanation"
  }}
]

STUDY MATERIAL:

{context}
"""

    questions = parse_questions(generate(prompt, max_tokens=3000, json_object=True))
    if question_type == "MCQ":
        questions = [q for q in questions if len(q["options"]) == 4]
    if not questions:
        raise AIError("The model returned invalid question data. Try fewer questions or another model.")
    return questions[:num_questions]


def generate_questions(context, num_questions=5, difficulty="Medium", question_type="MCQ"):
    # Limit prompt and output size per call. Sample across the PDF, including the last pages.
    if not context or not context.strip() or not 1 <= num_questions <= 50:
        raise ValueError("Supply readable material and 1–50 questions.")
    windows = [context[i:i+9200] for i in range(0, len(context), 9200)]
    n = (num_questions + 4) // 5
    result, seen = [], set()
    for i in range(n):
        if len(windows) > n:
            section = windows[round(i * (len(windows)-1) / (n-1))] if n > 1 else context
            if len(section) > 9200:
                section = "\n...\n".join(context[round(j*(len(context)-1800)/4):][:1800] for j in range(5))
        else:
            section = windows[i % len(windows)]
        if result:
            section += "\n\nAvoid repeating these questions: " + str([q["question"][:65] for q in result[-10:]])
        for q in _batch(section, min(5, num_questions - i*5), difficulty, question_type):
            key = q["question"].casefold()
            if key not in seen:
                result.append(q)
                seen.add(key)
    return result


def parse_questions(text):

    text = text.strip()

    # Remove markdown fences
    text = re.sub(
        r"```json\s*",
        "",
        text,
        flags=re.IGNORECASE,
    )

    text = re.sub(
        r"```\s*",
        "",
        text,
    )

    text = text.strip()

    if text.startswith("{"):
        try:
            items = json.loads(text).get("questions")
            return clean_questions(items) if isinstance(items, list) else []
        except (ValueError, AttributeError):
            return []

    # Find JSON array
    start = text.find("[")
    end = text.rfind("]")

    if start == -1 or end == -1:
        return []

    json_text = text[
        start:end + 1
    ]

    try:

        data = json.loads(
            json_text
        )

    except json.JSONDecodeError:

        # Try repairing common trailing commas
        json_text = re.sub(
            r",\s*([}\]])",
            r"\1",
            json_text,
        )

        try:

            data = json.loads(
                json_text
            )

        except json.JSONDecodeError:

            return []

    if not isinstance(data, list):
        return []

    return clean_questions(data)


def clean_questions(data):

    questions = []

    for item in data:

        if not isinstance(
            item,
            dict
        ):
            continue

        question = str(
            item.get(
                "question",
                ""
            )
        ).strip()

        answer = str(
            item.get(
                "answer",
                ""
            )
        ).strip()

        if not question or not answer:
            continue

        options = item.get(
            "options",
            []
        )

        if not isinstance(
            options,
            list
        ):
            options = []

        options = [
            str(option).strip()
            for option in options
            if str(option).strip()
        ]

        # MCQ validation
        if options and len(options) < 2:
            options = []

        questions.append(
            {
                "question": question,
                "options": options,
                "answer": answer,
                "explanation": str(
                    item.get(
                        "explanation",
                        ""
                    )
                ).strip(),
            }
        )

    return questions
