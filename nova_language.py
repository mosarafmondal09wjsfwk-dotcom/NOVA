"""NOVA Hindi Language Helper - buniyadi shabd aur vaakya samajh."""

import re
import unicodedata

VERSION = "0.1.0"

# Shabd, arth aur unki shreni
LEXICON = {
    "अच्छा": {"meaning": "achhi ya pasand aane wali quality", "type": "visheshan"},
    "अच्छी": {"meaning": "achhi ya pasand aane wali quality", "type": "visheshan"},
    "अजीब": {"meaning": "jo saamanya se alag ya ajeeb ho", "type": "visheshan"},
    "मैं": {"meaning": "baat karne wala vyakti", "type": "sarvanaam"},
    "मुझे": {"meaning": "mere liye ya mujhko", "type": "sarvanaam"},
    "पसंद": {"meaning": "kisi cheez ko achha maanna", "type": "bhaav"},
    "है": {"meaning": "vartamaan kaal mein hone ka bodh", "type": "sahayak_kriya"},
    "तुम": {"meaning": "jis vyakti se baat ki ja rahi hai", "type": "sarvanaam"},
    "आप": {"meaning": "samman ke saath sambodhit vyakti", "type": "sarvanaam"},
    "हम": {"meaning": "bolne wala aur uske saath anya log", "type": "sarvanaam"},
    "वह": {"meaning": "kisi teesre vyakti ya vastu ka sanket", "type": "sarvanaam"},
    "यह": {"meaning": "paas ki kisi vastu ya vyakti ka sanket", "type": "sarvanaam"},
    "मेरा": {"meaning": "bolne wale se sambandhit", "type": "sambandh"},
    "मेरी": {"meaning": "bolne wale se sambandhit", "type": "sambandh"},
    "तुम्हारी": {"meaning": "sunne wale se sambandhit", "type": "sambandh"},
    "प्यार": {"meaning": "sneh ya prem", "type": "bhaav"},
    "दोस्ती": {"meaning": "do logon ke beech mitrata", "type": "bhaav"},
    "खुशी": {"meaning": "prasann hone ka bhaav", "type": "bhaav"},
    "दुख": {"meaning": "udaasi ya kasht ka bhaav", "type": "bhaav"},
    "डर": {"meaning": "khatre ya anjaani baat se bhay", "type": "bhaav"},
    "विश्वास": {"meaning": "kisi par bharosa hona", "type": "bhaav"},
    "मदद": {"meaning": "kisi ki sahayata karna", "type": "sangya"},
    "बात": {"meaning": "kahi gayi baat ya vichar", "type": "sangya"},
    "पानी": {"meaning": "peene aur jeevan ke liye zaroori taral", "type": "sangya"},
    "खाना": {"meaning": "bhojan karna ya bhojan", "type": "kriya/sangya"},
    "जाना": {"meaning": "ek jagah se doosri jagah pahunchna", "type": "kriya"},
    "आना": {"meaning": "kisi jagah ki taraf pahunchna", "type": "kriya"},
    "करना": {"meaning": "kisi kaam ko anjaam dena", "type": "kriya"},
    "करूँगी": {"meaning": "main bhavishya mein kaam karungi", "type": "kriya"},
    "चाहती": {"meaning": "kisi cheez ki ichchha rakhna", "type": "kriya"},
    "सीखना": {"meaning": "nayi jaankari ya hunar haasil karna", "type": "kriya"},
    "समझना": {"meaning": "kisi baat ka arth jaan pana", "type": "kriya"},
    "क्योंकि": {"meaning": "kisi baat ka kaaran batana", "type": "sambandhbodhak"},
    "लेकिन": {"meaning": "do vipreet ya alag baaton ko jodna", "type": "sambandhbodhak"},
    "आज": {"meaning": "vartamaan din", "type": "samay"},
    "कल": {"meaning": "beeta hua ya aane wala din", "type": "samay"},
    "अभी": {"meaning": "isi samay", "type": "samay"},
    "बहुत": {"meaning": "badi maatra ya teevrata", "type": "visheshan"},
    "सुंदर": {"meaning": "dekhne ya mehsoos karne mein achha", "type": "visheshan"},
}

LEXICON = {
    unicodedata.normalize("NFC", word): data
    for word, data in LEXICON.items()
}


def lookup_word(word):
    """Kisi shabd ka arth khojo. Anjaan arth kabhi mat ghadho."""
    if not isinstance(word, str):
        return None

    word = unicodedata.normalize("NFC", word.strip())
    return LEXICON.get(word)


def suggest_split(word):
    """Dictionary mein maujood shabdon se sambhavit tukde khojo."""
    if not isinstance(word, str):
        return []

    word = unicodedata.normalize("NFC", word.strip())
    suggestions = []

    for i in range(2, len(word) - 1):
        left = word[:i]
        right = word[i:]

        if left in LEXICON and right in LEXICON:
            suggestions.append({
                "left": left,
                "right": right,
                "left_meaning": LEXICON[left]["meaning"],
                "right_meaning": LEXICON[right]["meaning"],
                "status": "sambhavit_tukde",
            })

    return suggestions


def analyze_text(text):
    """Vaakya ke shabd, unke arth aur anjaan shabd alag karo."""
    if not isinstance(text, str) or not text.strip():
        return {
            "words": [],
            "known": [],
            "unknown": [],
            "possible_splits": [],
        }

    tokens = re.findall(r"[\u0900-\u0963\u0971-\u097f]+", text)
    known = []
    unknown = []
    possible_splits = []

    for word in tokens:
        result = lookup_word(word)

        if result:
            known.append({
                "word": word,
                "meaning": result["meaning"],
                "type": result["type"],
            })
        else:
            unknown.append(word)

            for split in suggest_split(word):
                possible_splits.append({
                    "original": word,
                    **split,
                })

    return {
        "words": tokens,
        "known": known,
        "unknown": unknown,
        "possible_splits": possible_splits,
    }


def get_info():
    return {
        "name": "NOVA Hindi Language Helper",
        "version": VERSION,
        "dictionary_size": len(LEXICON),
        "language": "Hindi",
    }


def online_lookup_word(word, timeout=8):
    """Hindi Wiktionary se kisi anjaan shabd ki jaankari lao."""
    import json
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
    from urllib.error import URLError, HTTPError

    if not isinstance(word, str):
        return None

    word = unicodedata.normalize("NFC", word.strip())
    if not word or len(word) > 100:
        return None

    params = urlencode({
        "action": "query",
        "prop": "extracts",
        "explaintext": 1,
        "format": "json",
        "formatversion": 2,
        "redirects": 1,
        "titles": word,
    })
    url = "https://hi.wiktionary.org/w/api.php?" + params
    request = Request(
        url,
        headers={"User-Agent": "NOVA-Hindi-Helper/1.0"}
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))

        pages = data.get("query", {}).get("pages", [])
        if not pages or pages[0].get("missing"):
            return None

        page = pages[0]
        extract = page.get("extract", "").strip()
        if not extract:
            return None

        lines = []
        for line in extract.splitlines():
            line = line.strip()
            if not line or line.startswith("="):
                continue
            lines.append(line)

        meaning = " ".join(lines).strip()
        if not meaning:
            return None

        return {
            "word": page.get("title", word),
            "meaning": meaning[:1500],
            "source": "Hindi Wiktionary",
            "status": "online_result",
        }

    except (
        HTTPError, URLError, TimeoutError,
        OSError, ValueError, KeyError, TypeError
    ):
        return None



def online_lookup_wikipedia(query, timeout=8):
    """Hindi Wikipedia par vishay khojkar uska parichay lao."""
    import json
    from urllib.parse import urlencode
    from urllib.request import Request, urlopen
    from urllib.error import URLError, HTTPError

    if not isinstance(query, str):
        return None

    query = unicodedata.normalize("NFC", query.strip())
    if not query or len(query) > 150:
        return None

    base_url = "https://hi.wikipedia.org/w/api.php"
    headers = {"User-Agent": "NOVA-Hindi-Helper/1.0"}

    try:
        search_params = urlencode({
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": 3,
            "format": "json",
            "utf8": 1
        })

        request = Request(base_url + "?" + search_params, headers=headers)
        with urlopen(request, timeout=timeout) as response:
            search_data = json.loads(response.read().decode("utf-8"))

        results = search_data.get("query", {}).get("search", [])

        for result in results:
            page_id = result.get("pageid")
            title = result.get("title", "")

            if not page_id:
                continue

            page_params = urlencode({
                "action": "query",
                "prop": "extracts",
                "explaintext": 1,
                "exintro": 1,
                "format": "json",
                "pageids": page_id
            })

            request = Request(base_url + "?" + page_params, headers=headers)
            with urlopen(request, timeout=timeout) as response:
                page_data = json.loads(response.read().decode("utf-8"))

            pages = page_data.get("query", {}).get("pages", {})
            page = pages.get(str(page_id), {})
            extract = page.get("extract", "").strip()

            if extract:
                return {
                    "query": query,
                    "title": title,
                    "meaning": extract[:4000],
                    "source": "Hindi Wikipedia",
                    "status": "online_result"
                }

        return None

    except (
        HTTPError, URLError, TimeoutError, OSError,
        ValueError, KeyError, TypeError, IndexError
    ):
        return None


def online_lookup(query, timeout=8):
    """Pehle Wiktionary, phir zaroorat par Wikipedia se khoj karo."""
    result = online_lookup_word(query, timeout=timeout)

    if result:
        return result

    return online_lookup_wikipedia(query, timeout=timeout)
