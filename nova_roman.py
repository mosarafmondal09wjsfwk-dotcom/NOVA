"""NOVA: Devanagari Hindi ko Roman Hindi mein badalne ka module."""

import re
import unicodedata

CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
}

VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u",
    "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
}

MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
    "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
}

SIGNS = {"ं": "n", "ँ": "n", "ः": "h"}

WORD_CORRECTIONS = {
    "aapako": "aapko",
    "aapaka": "aapka",
    "aapakee": "aapki",
    "aapake": "aapke",
    "unaka": "unka",
    "unakee": "unki",
    "unake": "unke",
    "isaka": "iska",
    "isakee": "iski",
    "isake": "iske",
    "usaka": "uska",
    "usakee": "uski",
    "kisaka": "kiska",
    "kisakee": "kiski",
    "kisako": "kisko",
    "kisalie": "kisliye",
    "kisase": "kisse",
    "kisamen": "kismein",
    "kisapar": "kispar",
    "jahaan": "jahan",
    "vaisee": "vaisi",
    "haalaanki": "halanki",
    "bheee": "bhi",
    "bhe": "bhi",
    "vaastav": "vastav",
    "men": "mein",
    "sachamuch": "sachmuch",
    "behatar": "behtar",
    "jarooree": "zaroori",
    "mumakin": "mumkin",
    "naamumakin": "namumkin",
    "naaraaj": "naraz",
    "thakee": "thaki",
    "gaee": "gayi",
    "sakatee": "sakti",
    "rahee": "rahi",
    "vaakaee": "waqai",
    "philahaal": "filhaal",
    "daraasal": "darasal",
    "dobaara": "dobara",
    "pahale": "pehle",
    "jaldee": "jaldi",
    "aasaanee": "aasani",
    "jaroorat": "zaroorat",
    "phaisala": "faisla",
    "javaab": "jawab",
    "savaal": "sawal",
    "khayaal": "khayal",
    "bhoolana": "bhoolna",
    "sikhaana": "sikhana",
    "bataana": "batana",
    "poochhana": "poochna",
    "sunana": "sunna",
    "bolana": "bolna",
    "hansana": "hansna",
    "muskuraana": "muskurana",
    "khelana": "khelna",
    "ghoomana": "ghoomna",
    "baithana": "baithna",
    "uthana": "uthna",
    "jaagana": "jagna",
    "khaana": "khana",
    "lagata": "lagta",
    "lagatee": "lagti",
    "bataaoongee": "bataungi",
    "sunoongee": "sunungi",
    "dekhoongee": "dekhungi",
    "samajhaaoongee": "samjhaungi",
    "miloongee": "milungi",
    "tumase": "tumse",
    "mujhase": "mujhse",
    "tumhen": "tumhe",
    "kyon": "kyun",
    "chaahie": "chahiye",
    "sahee": "sahi",
    "jyaada": "zyada",
    "abhee": "abhi",
    "yahaan": "yahan",
    "vahaan": "wahan",
    "meree": "meri",
    "tumhaara": "tumhara",
    "hamaara": "hamara",
    "hamaaree": "hamari",
    "hamaare": "hamare",
    "isalie": "isliye",
    "shaayad": "shayad",
    "kabhee": "kabhi",
    "achchhe": "acche",
    "achchhee": "acchi",
    "samajhana": "samajhna",
    "samajhatee": "samajhti",
    "karatee": "karti",
    "rahatee": "rehti",
    "jaatee": "jati",
    "aatee": "aati",
    "dekhana": "dekhna",
    "sochana": "sochna",
    "khushee": "khushi",
    "intajaar": "intezar",
    "dhanyavaad": "dhanyavad",
    "jaroor": "zaroor",
    "seekhana": "seekhna",
    "chaahatee": "chahti",
    "karana": "karna",
    "kaisee": "kaisi",
    "karoongee": "karungi",
    "jaaoongee": "jaungi",
    "kyonki": "kyunki",
    "achchhaa": "achha",
    "tumhaaree": "tumhari",
    "chaahoongee": "chahungi",
    "rahoongee": "rahungi",
    "samajhoongee": "samjhungi",
    "achchha": "achha",
    "vishvaas": "vishwas",
    "dostee": "dosti",
    "khoobasoorat": "khubsurat",
}


def _romanize_word(word):
    result = []
    i = 0

    while i < len(word):
        char = word[i]

        if char in CONSONANTS:
            result.append(CONSONANTS[char] + "a")
        elif char in VOWELS:
            result.append(VOWELS[char])
        elif char in MATRAS:
            if result and result[-1].endswith("a"):
                result[-1] = result[-1][:-1] + MATRAS[char]
            else:
                result.append(MATRAS[char])
        elif char == "्":
            if result and result[-1].endswith("a"):
                result[-1] = result[-1][:-1]
        elif char in SIGNS:
            result.append(SIGNS[char])
        elif char == "़":
            pass
        else:
            result.append(char)

        i += 1

    roman = "".join(result)

    # Aam Hindi mein shabd ke ant ka anuchcharit 'a' hatao.
    if roman.endswith("a"):
        roman = roman[:-1]

    return roman


def devanagari_to_roman(text):
    """Hindi Devanagari ko padhne layak Roman Hindi mein badlo."""
    if not isinstance(text, str) or not text:
        return text

    output = []

    for token in re.split(r"(\s+)", text):
        if not token or token.isspace():
            output.append(token)
            continue

        match = re.match(r"^([\u0900-\u097f]+)([^\w]*)$", token, re.UNICODE)
        if not match:
            output.append(token)
            continue

        word, punctuation = match.groups()

        if not any("\u0900" <= char <= "\u097f" for char in word):
            output.append(token)
            continue

        normalized = unicodedata.normalize("NFC", word)
        roman = _romanize_word(normalized)
        roman = WORD_CORRECTIONS.get(roman, roman)

        output.append(roman + punctuation)

    return "".join(output)
