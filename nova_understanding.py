import re


FOLLOW_UP_PATTERNS = [
    r"\buska\b",
    r"\buski\b",
    r"\buse\b",
    r"\buske\b",
    r"\bit\b",
    r"\bthat\b",
    r"\bthis\b",
    r"\bthey\b",
    r"\bthem\b",
    r"उसका",
    r"उसकी",
    r"उसके",
    r"उसे",
    r"वह",
    r"यह",
    r"इसका",
    r"इसकी"
]


def is_follow_up(message):
    text = str(message).strip().lower()

    if not text:
        return False

    return any(
        re.search(pattern, text)
        for pattern in FOLLOW_UP_PATTERNS
    )


def get_last_user_message(history):
    for item in reversed(history):
        if item.get("role") == "user":
            content = str(item.get("content", "")).strip()
            if content:
                return content

    return None


def get_context_reference(message, history):
    if not is_follow_up(message):
        return None

    previous = get_last_user_message(history)

    if not previous:
        return None

    return previous


def analyze_message(message, history):
    return {
        "is_follow_up": is_follow_up(message),
        "previous_user_message": get_last_user_message(history),
        "context_reference": get_context_reference(message, history)
    }
