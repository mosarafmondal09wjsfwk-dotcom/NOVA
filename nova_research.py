"""NOVA Research Intelligence - query intent detection."""

import re

VERSION = "0.1.0"

PERSONAL_CHAT_HINTS = (
    "kaisi ho", "kaise ho", "how are you",
    "kya kar rahi ho", "क्या कर रही हो", "कैसी हो",
    "tum kaun ho", "तुम कौन हो", "who are you",
    "mera naam", "मेरा नाम", "my name",
    "mujhe yaad", "मुझे याद", "meri memory", "मेरी मेमोरी",
    "yaad rakh", "याद रखना", "remember that",
    "tumhe kya pasand", "तुम्हें क्या पसंद",
)

RESEARCH_HINTS = (
    "latest", "current", "today", "recent", "news",
    "update", "price", "rate", "weather", "forecast",
    "version", "release", "documentation", "tutorial",
    "research", "source", "reference", "official",
    "github", "stackoverflow", "python", "javascript",
    "programming", "coding", "code", "error", "bug",
    "api", "library", "framework", "technology",
    "science", "scientific", "history", "geography",
    "kya hota hai", "kya hai", "kaise kaam karta",
    "kaise kaam karti", "kyon", "kyun", "kab",
    "kahan", "kitna", "kitne", "kisne",
    "jaankari", "jankari", "jaanna hai", "samjhao",
    "taza", "taaza", "naya", "nayi", "samachar",
    "mausam", "keemat", "daam", "vigyan",
    "क्या है", "क्या होता है", "कैसे काम करता",
    "क्यों", "कब", "कहाँ", "कितना", "कितने",
    "किसने", "जानकारी", "समझाओ", "ताज़ा",
    "समाचार", "मौसम", "कीमत", "विज्ञान",
)

QUESTION_STARTS = (
    "what ", "why ", "how ", "when ", "where ",
    "who ", "which ", "क्यों", "कैसे", "कब",
    "कहाँ", "कौन", "क्या", "किसने", "कितना",
    "kya ", "kyun ", "kaise ", "kab ", "kahan ",
    "kaun ", "kisne ", "kitna ",
)


def is_research_query(message):
    """Return True when a message likely needs factual web research."""
    if not isinstance(message, str):
        return False

    text = re.sub(r"\s+", " ", message.strip().lower())
    if not text:
        return False

    if any(hint in text for hint in PERSONAL_CHAT_HINTS):
        return False

    if any(hint in text for hint in RESEARCH_HINTS):
        return True

    if "?" in text or "？" in text:
        return True

    return text.startswith(QUESTION_STARTS)


def get_info():
    return {
        "name": "NOVA Research Intelligence",
        "version": VERSION,
        "internet_search_enabled": False,
        "intent_detection_enabled": True,
    }
