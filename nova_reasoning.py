import re


QUESTION_PATTERNS = {
    "why": [
        "kyun", "क्यों", "why"
    ],
    "how": [
        "kaise", "कैसे", "how"
    ],
    "what": [
        "kya", "क्या", "what"
    ],
    "comparison": [
        "difference", "फर्क", "अंतर", "compare", "तुलना"
    ],
    "solution": [
        "solution", "समाधान", "solve", "हल", "problem", "समस्या"
    ],
    "planning": [
        "plan", "योजना", "schedule", "तैयारी"
    ]
}


def classify_question(message):
    text = str(message).strip().lower()

    if not text:
        return "empty"

    priority_order = [
        "comparison",
        "solution",
        "planning",
        "why",
        "how",
        "what"
    ]

    for question_type in priority_order:
        patterns = QUESTION_PATTERNS[question_type]
        if any(pattern in text for pattern in patterns):
            return question_type

    if "?" in text or "？" in text:
        return "general_question"

    return "general_message"


def analyze_reasoning(message, context=None):
    text = str(message).strip()
    question_type = classify_question(text)

    context = context or {}

    return {
        "message": text,
        "question_type": question_type,
        "has_context": bool(
            context.get("context_reference")
        ),
        "context_reference": context.get(
            "context_reference"
        ),
        "has_comparison_signal": question_type == "comparison",
        "context_aware": bool(context.get("context_reference")),
        "needs_clarification": (
            question_type == "empty"
        ),
        "requires_reasoning": question_type in [
            "why",
            "how",
            "comparison",
            "solution",
            "planning"
        ]
    }


def get_reasoning_strategy(analysis):
    """Choose a response strategy based on the question type."""

    question_type = analysis.get("question_type", "general_message")

    strategies = {
        "why": "Explain the cause step by step and include supporting reasons.",
        "how": "Explain the process in clear, ordered steps.",
        "what": "Give a direct definition followed by useful details.",
        "comparison": "Compare both subjects using similarities and differences.",
        "solution": "Understand the problem, identify possible causes, and suggest practical steps.",
        "planning": "Break the goal into manageable steps and arrange them in a sensible order.",
        "general_question": "Give a direct and relevant answer.",
        "general_message": "Respond naturally and maintain conversation.",
        "empty": "Ask the user what they would like to discuss."
    }

    return strategies.get(
        question_type,
        strategies["general_message"]
    )


def build_reasoning_prompt(analysis):
    """Build structured instructions for a future response generator."""

    question_type = analysis.get(
        "question_type",
        "general_message"
    )

    message = analysis.get("message", "").strip()
    context = analysis.get("context_reference")

    instructions = {
        "why": "Explain the main cause, supporting reasons, and a simple example.",
        "how": "Explain the process in chronological, numbered steps.",
        "what": "Start with a clear definition, then explain important details.",
        "comparison": "Identify both subjects and compare their similarities, differences, advantages, and disadvantages.",
        "solution": "Understand the problem, identify possible causes, and suggest safe, practical steps.",
        "planning": "Identify the goal, divide it into manageable tasks, and arrange them in a sensible order.",
        "general_question": "Answer directly, accurately, and clearly.",
        "general_message": "Respond naturally and conversationally.",
        "empty": "Ask the user what they would like to discuss."
    }

    prompt = (
        "You are NOVA, a thoughtful Hindi and Hinglish digital companion.\n"
        "Understand the user's actual intent before responding.\n"
        "Never invent facts. Clearly express uncertainty when needed.\n"
        "Use simple language and relevant examples.\n"
        "Response strategy: " + instructions.get(
            question_type,
            instructions["general_message"]
        ) + "\n"
        "User message: " + message
    )

    if context:
        prompt += "\nPrevious context: " + str(context)

    return prompt
