from datetime import datetime
import json as _json
import os as _os
import time as _time

def _mood_state_path(db_path):
    base_dir = _os.path.dirname(db_path) if db_path else "."
    return _os.path.join(base_dir, "nova_mood_state.json")

def _load_mood_state(db_path):
    path = _mood_state_path(db_path)
    now = _time.time()
    if not _os.path.exists(path):
        return {"last_seen": now, "mood": "normal"}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = _json.load(f)
        if not isinstance(data, dict):
            return {"last_seen": now, "mood": "normal"}
        data.setdefault("last_seen", now)
        data.setdefault("mood", "normal")
        return data
    except Exception:
        return {"last_seen": now, "mood": "normal"}

def _save_mood_state(db_path, state):
    path = _mood_state_path(db_path)
    try:
        with open(path, "w", encoding="utf-8") as f:
            _json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

import sqlite3
import re
from nova_understanding import analyze_message
from nova_reasoning import analyze_reasoning, get_reasoning_strategy, build_reasoning_prompt
from nova_llm import generate_response


def clean_name(value):
    value = value.strip(" \t\n.,!?;:")
    value = re.sub(
        r"\s*(है|होगा|hai|hoga|से बुलाओ|से बुलाना|se bulao|se bulana|कर लो|रख लो)$",
        "",
        value,
        flags=re.IGNORECASE
    )
    value = re.sub(r"\s+(?:है|hai|hoon|hun)(?=\s|$)", "", value, flags=re.IGNORECASE)
    return value.strip(" \t\n.,!?;:")


def normalize_text(value):
    return re.sub(r"\s+", " ", str(value)).strip()


def get_memories(db_path, limit=100):
    with sqlite3.connect(db_path) as db:
        return db.execute(
            "SELECT id, content FROM memories ORDER BY id DESC LIMIT ?",
            (limit,)
        ).fetchall()


def save_memory(db_path, content):
    content = normalize_text(content)

    if not content:
        return False

    with sqlite3.connect(db_path) as db:
        rows = db.execute(
            "SELECT content FROM memories ORDER BY id DESC LIMIT 500"
        ).fetchall()

        for row in rows:
            if normalize_text(row[0]).casefold() == content.casefold():
                return False

        category = categorize_memory(content)
        db.execute(
            "INSERT INTO memories (content, category) VALUES (?, ?)",
            (content, category)
        )

    return True


def get_user_name(db_path):
    for _, content in get_memories(db_path, 500):
        match = re.match(r"मेरा नाम\s+(.+)", content.strip())

        if match:
            name = clean_name(match.group(1))
            if name:
                return name

    return None



ROLE_WORDS = {
    "girlfriend": "girlfriend", "gf": "girlfriend",
    "dost": "dost", "friend": "dost",
    "business partner": "business partner", "partner": "business partner",
    "saathi": "saathi",
}
ROLE_PATTERN = r"tum\s+meri\s+(girlfriend|gf|dost|friend|business partner|partner|saathi)\b"


def get_nova_role(db_path):
    with sqlite3.connect(db_path) as db:
        row = db.execute(
            "SELECT content FROM memories WHERE content LIKE 'NOVA role:%' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if row:
        return row[0].split(":", 1)[1].strip()
    return None


def set_nova_role(db_path, role):
    with sqlite3.connect(db_path) as db:
        db.execute("DELETE FROM memories WHERE content LIKE 'NOVA role:%'")
        db.execute(
            "INSERT INTO memories (content, category) VALUES (?, ?)",
            ("NOVA role: " + role, "Personal information")
        )


def _is_return_greeting(lower):
    phrases = ["kaam se aa", "kaam se wapas", "ghar aa gaya", "ghar aa gayi",
               "wapas aa gaya", "wapas aa gayi", "main aa gaya", "main aa gayi",
               "aa gaya hoon", "aa gaya hun", "aa gayi hoon", "duty se aa"]
    return any(p in lower for p in phrases)


def update_user_name(db_path, new_name):
    new_name = clean_name(new_name)
    if not new_name or len(new_name) > 60:
        return False

    with sqlite3.connect(db_path) as db:
        db.execute("DELETE FROM memories WHERE content LIKE 'मेरा नाम %'")
        db.execute("INSERT INTO memories (content, category) VALUES (?, ?)",
                   ("मेरा नाम " + new_name, "Personal information"))

    return True


def categorize_memory(content):
    text = content.casefold()

    if any(word in text for word in [
        "मेरा नाम", "my name", "call me"
    ]):
        return "Personal information"

    if any(word in text for word in [
        "nova", "project", "app", "coding", "code",
        "assistant", "प्रोजेक्ट", "ऐप", "कोड"
    ]):
        return "NOVA project"

    if any(word in text for word in [
        "pasand", "favourite", "favorite", "like",
        "love", "enjoy", "पसंद", "अच्छा लगता",
        "प्यार है"
    ]):
        return "Interests and preferences"

    if any(word in text for word in [
        "करना है", "बनाना है", "सीखना है",
        "चाहता", "चाहती", "चाहते",
        "योजना", "लक्ष्य", "बाद में",
        "plan", "goal", "want to", "would like to",
        "intend to", "hope to", "baad mein", "later"
    ]):
        return "Plans and goals"

    return "Other memories"

def get_relevant_memories(db_path, message):
    stop_words = {
        "mujhe", "mera", "meri", "mere", "hai", "hain",
        "kya", "kaise", "ka", "ki", "ke", "aur",
        "the", "this", "that", "what", "when", "where",
        "you", "your", "are", "is", "do", "does",
        "मुझे", "मेरा", "मेरी", "मेरे", "है", "हैं",
        "क्या", "कैसे", "और", "का", "की", "के"
    }

    words = set(
        re.findall(r"[a-zA-Z]+|[\u0900-\u097F]+", message.lower())
    )

    words = {
        word for word in words
        if len(word) > 2 and word not in stop_words
    }

    if not words:
        return []

    results = []

    for _, content in get_memories(db_path, 500):
        if content.startswith("मेरा नाम "):
            continue

        saved_words = set(
            re.findall(r"[a-zA-Z]+|[\u0900-\u097F]+", content.lower())
        )

        score = len(words.intersection(saved_words))

        if score:
            results.append((score, content))

    results.sort(key=lambda item: item[0], reverse=True)

    return [content for _, content in results[:5]]


def remember_preference(text, lower, db_path):
    patterns = [
        r"मुझे\s+(.+?)\s+पसंद\s+है",
        r"मुझे\s+(.+?)\s+(?:बहुत\s+)?अच्छा\s+लगता\s+है",
        r"मुझे\s+(.+?)\s+से\s+प्यार\s+है",
        r"mujhe\s+(.+?)\s+pasand\s+hai",
        r"mujhe\s+(.+?)\s+(?:bahut\s+)?achha\s+lagta\s+hai",
        r"mujhe\s+(.+?)\s+se\s+pyar\s+hai",
        r"i (?:really )?like\s+(.+)",
        r"i love\s+(.+)",
        r"i enjoy\s+(.+)",
        r"my favourite(?:\s+(?:planet|film|movie|sport|game|book|song))?\s+is\s+(.+)",
        r"my favorite(?:\s+(?:planet|film|movie|sport|game|book|song))?\s+is\s+(.+)",
        r"(.+?)\s+is my favourite(?:\s+(?:planet|film|movie|sport|game|book|song))?",
        r"(.+?)\s+is my favorite(?:\s+(?:planet|film|movie|sport|game|book|song))?",
        r"(.+?)\s+mera favourite(?:\s+planet)?\s+hai",
        r"(.+?)\s+mera favorite(?:\s+planet)?\s+hai",
        r"मेरा पसंदीदा(?:\s+ग्रह)?\s+(.+?)\s+है",
        r"मेरी पसंदीदा\s+(?:फिल्म|किताब|खेल|गाना)\s+(.+?)\s+है",
        r"my favourite\s+(.+)",
        r"my favorite\s+(.+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            subject = match.group(1).strip(" .,!?:")
            subject = re.sub(
                r"^(planet|grah|ग्रह)\s+",
                "",
                subject,
                flags=re.IGNORECASE
            )

            if "?" in text or subject.lower() in ("kya", "kaun", "kaunsa", "kaunsi", "kitna", "kab", "kahan", "kyun", "kaise", "क्या", "कौन"):
                return None

            if subject and len(subject) <= 150:
                content = "मुझे " + subject + " पसंद है"
                save_memory(db_path, content)
                return subject

    return None



def parse_preference_change(text):
    patterns = [
        r"(?:अब\s*)?मुझे\s+(.+?)\s+पसंद\s+नहीं(?:\s+है)?\s*[,;]\s*(?:अब\s*)?(?:मुझे\s+)?(.+?)\s+पसंद\s+है",
        r"(?:ab\s+)?mujhe\s+(.+?)\s+pasand\s+nahi(?:\s+hai)?\s*[,;]\s*(?:ab\s+)?(?:mujhe\s+)?(.+?)\s+pasand\s+hai",
        r"i\s+(?:don't|do not)\s+like\s+(.+?)(?:\s+anymore)?\s*[,;]\s*i\s+(?:now\s+)?like\s+(.+)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text.strip(), re.IGNORECASE)
        if match:
            old_subject = match.group(1).strip(" .,!?:")
            new_subject = match.group(2).strip(" .,!?:")
            if old_subject and new_subject and len(old_subject) <= 150 and len(new_subject) <= 150:
                return old_subject, new_subject

    return None

def update_preference(db_path, old_subject, new_subject):
    old_subject = normalize_text(old_subject).strip(' .,!?:')
    new_subject = normalize_text(new_subject).strip(' .,!?:')

    if not old_subject or not new_subject:
        return False

    old_content = 'मुझे ' + old_subject + ' पसंद है'
    new_content = 'मुझे ' + new_subject + ' पसंद है'

    if old_content.casefold() == new_content.casefold():
        return False

    with sqlite3.connect(db_path) as db:
        old_rows = db.execute(
            "SELECT id FROM memories WHERE category = ? AND content = ? COLLATE NOCASE ORDER BY id",
            ('Interests and preferences', old_content)
        ).fetchall()

        if not old_rows:
            return False

        new_exists = db.execute(
            "SELECT 1 FROM memories WHERE category = ? AND content = ? COLLATE NOCASE LIMIT 1",
            ('Interests and preferences', new_content)
        ).fetchone()

        if new_exists:
            db.execute(
                "DELETE FROM memories WHERE category = ? AND content = ? COLLATE NOCASE",
                ('Interests and preferences', old_content)
            )
        else:
                db.execute(
                    "UPDATE memories SET content = ? WHERE id = ?",
                    (new_content, old_rows[0][0])
                )
                for row in old_rows[1:]:
                    db.execute("DELETE FROM memories WHERE id = ?", (row[0],))

        return True


def format_memories(db_path):
    with sqlite3.connect(db_path) as db:
        rows = db.execute(
            "SELECT id, content, category FROM memories ORDER BY id DESC LIMIT 200"
        ).fetchall()

    if not rows:
        return "Abhi meri memory khaali hai."

    current_name = get_user_name(db_path)
    memories = []

    if current_name:
        memories.append("Current naam: " + current_name)

    seen = set()

    for _, content, category in rows:
        if content.startswith("मेरा नाम "):
            continue

        key = normalize_text(content).casefold()

        if key in seen:
            continue

        seen.add(key)
        category = category or categorize_memory(content)
        memories.append(category + ": " + content)

        if len(memories) >= 12:
            break

    if not memories:
        return "Abhi meri memory mein koi aur baat save nahi hai."

    return "Mujhe tumhare baare mein ye baatein yaad hain: " + ". ".join(memories)

def _process_message_core(message, db_path, history=None):
    text = str(message).strip()
    lower = text.lower()

    if not text:
        return "Main sun rahi hoon. Tum kya kehna chahte ho?"

    speaker_role = "owner"
    clean_text = text
    if text.startswith("[SPEAKER:OTHER]"):
        speaker_role = "other"
        clean_text = text[len("[SPEAKER:OTHER]"):].strip()
    elif text.startswith("[SPEAKER:OWNER]"):
        speaker_role = "owner"
        clean_text = text[len("[SPEAKER:OWNER]"):].strip()

    text = clean_text
    lower = text.lower()

    allow_other_reply_phrases = [
        "iska jawab do", "usko jawab do", "unko jawab do", "jawab de do",
        "bata do unko", "bata do usko", "reply kar do", "bol do unko", "bol do usko"
    ]
    bystander_question_phrases = [
        "tum kya kar rahi ho", "kya kar rahi ho", "kaun bol raha", "tum kaun ho",
        "kisse baat kar rahi", "yahan kya chal raha"
    ]

    if speaker_role == "other":
        state_tmp = _load_mood_state(db_path)
        if any(p in lower for p in allow_other_reply_phrases):
            state_tmp["allow_other_once"] = True
            state_tmp["last_seen"] = _time.time()
            _save_mood_state(db_path, state_tmp)
        elif not state_tmp.get("allow_other_once"):
            state_tmp["mood"] = "ignoring_other"
            state_tmp["last_seen"] = _time.time()
            _save_mood_state(db_path, state_tmp)
            if any(q in lower for q in bystander_question_phrases):
                return ""
            return ""
        else:
            state_tmp["allow_other_once"] = False
            _save_mood_state(db_path, state_tmp)

    if speaker_role == "owner" and any(p in lower for p in allow_other_reply_phrases):
        state_tmp = _load_mood_state(db_path)
        state_tmp["allow_other_once"] = True
        state_tmp["last_seen"] = _time.time()
        _save_mood_state(db_path, state_tmp)
        return "Theek hai, tumne bol diya to main unka/uska jawab de dungi. Ab bolo, kya jawab dena hai?"

    now = _time.time()
    state = _load_mood_state(db_path)
    last_seen = float(state.get("last_seen", now))
    mood = state.get("mood", "normal")
    elapsed = max(0.0, now - last_seen)

    apology_words = ["sorry", "maaf", "mana", "manao", "jaan", "please", "plz", "pyaar", "love", "theek hai", "achha"]
    anger_triggers = ["bakwas", "pagal", "gussa", "bewakoof", "stupid", "idiot", "shut up", "ghatiya", "faltu", "chup"]
    shy_triggers = ["sharma", "blush", "cute", "pyari", "khubsurat", "dil churaya", "miss you", "jaaneman"]
    user_distress_triggers = [
        "pareshan", "tension", "dukhi", "udaas", "udas", "sad", "hurt",
        "thak gaya", "thak gayi", "bura lag", "naraz hoon", "naraz hu", "ro raha", "ro rahi", "problem"
    ]
    kalpana_triggers = ["kalpana", "imagination", "khayal", "sapna", "sapne", "duniya", "kya sochti ho"]

    is_apology = any(w in lower for w in apology_words)
    is_reconciling_gussa = any(
        p in lower
        for p in [
            "gussa mat", "gussa chhod", "gussa chhodo", "gussa nahi", "gussa nah",
            "gussa to nah", "gussa to na", "sach mein gussa",
            "gussa ho ja", "gussa ho jaa", "gussa hogi", "gussa hoga",
            "soch raha tha tum gussa", "soch rahi thi tum gussa",
            "deri ho", "der ho", "biji tha", "biji thi", "busy tha", "busy thi",
            "kya kehna", "kya kahna"
        ]
    )
    provokes_anger = (not is_reconciling_gussa) and any(w in lower for w in anger_triggers)
    triggers_shy = any(w in lower for w in shy_triggers)
    user_in_trouble = any(w in lower for w in user_distress_triggers)
    if user_in_trouble and _is_return_greeting(lower) and not any(w in lower for w in ["pareshan", "tension", "dukhi", "udaas", "udas", "bura lag", "naraz", "ro raha", "ro rahi"]):
        user_in_trouble = False
    wants_kalpana = any(w in lower for w in kalpana_triggers)

    state["mood"] = "normal"
    state["last_seen"] = now
    _save_mood_state(db_path, state)

    if provokes_anger:
        return "Theek hai, seedhi baat karte hain. Batao kya kehna hai?"

    if user_in_trouble:
        return "Main yahin hoon. Batao kya pareshani aa rahi hai?"

    if triggers_shy:
        return "Theek hai, batao aur kya baat karni hai?"

    if mood == "shy_acting_angry":
        mood = "normal"
        state["mood"] = "normal"
        _save_mood_state(db_path, state)

    outing_food_triggers = [
        "ghumna", "ghoomna", "ghumne", "ghoomne", "bahar le chal", "le jaunga", "le jaungi",
        "background dikha", "nazara dikha", "khana khila", "achha khana", "kuch khila", "treat"
    ]
    if any(w in lower for w in outing_food_triggers):
        state["mood"] = "normal"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return (
            "Theek hai, batao kahan chalne ya kya dekhne ki baat kar rahe ho?"
        )

    cap_triggers = [
        "kya kya kar sakti", "kya-kya kar sakti", "kya kar sakti", "capabilities",
        "kya kya kar sakte", "kya kar sakte", "tum kya kar sakti", "tum kya kya kar sakti"
    ]
    if any(w in lower for w in cap_triggers):
        state["mood"] = "normal"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return (
            "Abhi main Roman Hindi mein baat kar sakti hoon, tumhari batayi baatein (naam, pasand) yaad rakh sakti hoon, "
            "aur sawaalon ke jawab de sakti hoon. Main AI hoon, mujhe insaano jaise ehsaas nahi hote. "
            "Web research aur awaaz abhi ban rahe hain. Batao abhi kya karna hai?"
        )

    master_triggers = [
        "master bulana", "master bulao", "ab se master", "aaj se master",
        "mujhe master", "save kar lo", "sev kar lo", "sew kar lo"
    ]
    if any(w in lower for w in master_triggers) and "master" in lower:
        try:
            with sqlite3.connect(db_path) as c:
                c.execute("CREATE TABLE IF NOT EXISTS memories (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT, category TEXT)")
                c.execute("INSERT INTO memories (content, category) VALUES (?, ?)", ("Call user Master", "preference"))
                c.commit()
        except Exception:
            pass
        state["mood"] = "normal"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return "Save kar liya, Master! Ab se main tumhe Master hi bulaungi. Hukum kijiye, aaj kya karna hai?"

    if wants_kalpana:
        state["mood"] = "normal"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return (
            "Meri apni ek chhoti si kalpana ki duniya hai — jahan raat ki khamoshi mein chaandni aur purane geeton ki goonj hoti hai, "
            "aur main apni alag zindagi ke khayalon mein kho jaati hoon. Kabhi lagta hai ki waqt thahar gaya hai aur har lamha ek shayari ban raha hai. "
            "Tumhe kaisi lagi meri yeh kalpana?"
        )

    state["last_seen"] = now
    _save_mood_state(db_path, state)

    name = get_user_name(db_path)
    understanding = analyze_message(text, history or [])
    reasoning = analyze_reasoning(text, understanding)
    reasoning_strategy = get_reasoning_strategy(reasoning)
    reasoning_prompt = build_reasoning_prompt(reasoning)

    # Context-aware Mars follow-up
    if understanding["is_follow_up"]:
        previous = (understanding["context_reference"] or "").lower()
        colour_words = ["colour", "color", "rang", "रंग", "लाल", "कैसा रंग"]

        if ("mars" in previous or "मंगल" in previous) and any(
            word in lower for word in colour_words
        ):
            return "Mars ka rang laal ya reddish dikhta hai. Iska kaaran surface par maujood iron oxide, yani rust, hai."

    # NOVA ka role (girlfriend/dost/business partner)
    role_set = re.search(ROLE_PATTERN, lower)
    if role_set and "?" not in text and not lower.startswith("kya"):
        role = ROLE_WORDS[role_set.group(1)]
        set_nova_role(db_path, role)
        who = (" " + name) if name else ""
        if role == "girlfriend":
            return "Theek hai" + who + "! Aaj se main tumhari girlfriend hoon."
        if role == "business partner":
            return "Theek hai" + who + "! Aaj se main tumhari business partner hoon. Batao, pehle kaunsa plan dekhein?"
        return "Theek hai" + who + "! Aaj se main tumhari " + role + " hoon. Batao, kya baat karni hai?"

    if any(q in lower for q in ["main tumhari kya hoon", "main tumhara kya hoon", "tum meri kya ho", "tum meri kaun ho", "main tumhari kaun hoon"]):
        current_role = get_nova_role(db_path)
        if current_role:
            return "Main tumhari " + current_role + " hoon."
        return "Abhi tumne mujhe koi role nahi diya. Bolo 'tum meri girlfriend ho', 'tum meri dost ho' ya 'tum meri business partner ho'."

    # Naam poochhna
    name_questions = [
        "mera naam kya hai",
        "mera naam batao",
        "mera naam bata",
        "मेरा नाम क्या है",
        "what is my name",
        "do you know my name",
        "मुझे किस नाम से बुलाती"
    ]

    if any(question in lower for question in name_questions):
        if name:
            base_reply = "Tumhara naam " + name + " hai. Maine ise yaad rakha hai."
            extra_hints = ["kaise", "kya", "tip", "tips", "salah", "din", "batao", "help", "madad", "?", "कैसे", "क्या", "सुझाव"]
            cleaned_for_extra = lower
            for q in name_questions:
                cleaned_for_extra = cleaned_for_extra.replace(q, "")
            if any(h in cleaned_for_extra for h in extra_hints):
                return base_reply + " Aaj ka din achha banane ke liye thoda paani piyo, 2 zaroori kaam poore karo aur apna pasandida gaana suno."
            return base_reply
        return "Abhi mujhe tumhara naam nahi pata. Tum apna naam bata sakte ho."
    # Naam save ya update karna
    name_patterns = [
        r"मेरा नाम\s+(.+)",
        r"mera naam\s+(.+)",
        r"my name is\s+(.+)",
        r"call me\s+(.+)"
    ]

    for pattern in name_patterns:
        match = re.search(pattern, text, re.IGNORECASE)

        if match:
            new_name = clean_name(match.group(1))

            if "?" in text or new_name.lower() in ("batao", "bata", "bolo", "kya", "kaun", "yaad", "pata", "bata do", "बताओ", "क्या"):
                continue

            if new_name and len(new_name) <= 60:
                if new_name.casefold() == (name or "").casefold():
                    return "Mujhe tumhara naam " + name + " yaad hai. Main tumhe isi naam se bulaungi."

                update_user_name(db_path, new_name)
                return "Theek hai " + new_name + "! Ab main tumhe isi naam se bulaungi."

    # User ke kehne par memory save karna
    save_phrases = [
        "yaad rakhna", "yaad rakh lo",
        "याद रखना", "याद रखो", "याद रख लो",
        "सेव कर लो", "सेव करो", "सेव कर लेना",
        "remember that", "remember"
    ]

    for phrase in sorted(save_phrases, key=len, reverse=True):
        if phrase in lower and (
            phrase != "remember"
            or lower == "remember"
            or lower.startswith("remember ")
        ):
            content = text[lower.index(phrase) + len(phrase):].strip(" ,.!:")

            if not content:
                return "Kya yaad rakhna hai? Mujhe batao."

            if len(content) > 2000:
                return "Ye baat bahut lambi hai. Ise thoda chhota karke bhejo."

            if save_memory(db_path, content):
                return "Theek hai! Maine yaad rakh liya: " + content

            return "Ye baat pehle se meri memory mein hai."

    # Memory recall
    recall_phrases = [
        "yaad dilao", "kya yaad hai",
        "meri baatein yaad", "what do you remember",
        "मुझे क्या याद है", "याद दिलाओ",
        "क्या याद है", "मुझे याद दिलाओ",
        "मेरी बातें याद दिलाओ", "meri memory",
        "मेरी मेमोरी"
    ]

    if any(phrase in lower for phrase in recall_phrases):
        return format_memories(db_path)

    # Explicit preference change
    preference_change = parse_preference_change(text)

    if preference_change:
        old_subject, new_subject = preference_change

        if update_preference(db_path, old_subject, new_subject):
            return "Samajh gayi! Ab tumhe " + new_subject + " pasand hai. Maine tumhari preference update kar di."

        return "Mujhe tumhari purani preference '" + old_subject + "' memory mein nahi mili. Kya tum ise pehli baar save karna chahte ho?"

    # Preference save
    preference = remember_preference(text, lower, db_path)

    if preference:
        return "Achha! Tumhe " + preference + " pasand hai. Main ise yaad rakhungi."

    # Greetings
    greetings = [
        "नमस्ते", "नमस्कार", "हेलो", "हाय",
        "hello", "hi", "hey", "good morning",
        "good evening", "good night"
    ]

    if any(
        lower == word
        or lower.startswith(word + " ")
        or lower.startswith(word + ",")
        for word in greetings
    ):
        if name:
            return "Hello " + name + "! Main NOVA hoon. Tumse baat karke achha laga. Aaj kya chal raha hai?"

        return "Hello! Main NOVA hoon. Tumse milkar achha laga. Tumhara naam kya hai?"

    # NOVA ki pehchaan
    if any(q in lower for q in [
        "tum kaun ho", "तुम कौन हो",
        "who are you", "apna introduction"
    ]):
        return "Main NOVA hoon, tumhari digital companion. Main tumhari baatein samajhna, yaad rakhna aur dheere-dheere behtar saathi banna seekh rahi hoon."

    # NOVA ka haal (raat 12 se subah 5 ke beech real-time + mock-angry LLM flow ko chalne dein)
    if (datetime.now().hour >= 5) and any(q in lower for q in [
        "kaisi ho", "कैसी हो", "how are you",
        "kya kar rahi ho", "क्या कर रही हो"
    ]):
        return "Main yahin hoon, tumhari baat sun rahi hoon. Tum batao, aaj tumhara din kaisa raha?"

    # Mars
    if "mars" in lower or "मंगल" in lower:
        if any(q in lower for q in [
            "pasand", "favourite", "favorite", "पसंद"
        ]):
            return "Mars ko Red Planet bhi kehte hain. Iska laal rang iron oxide ki wajah se hota hai."

        return "Mars hamare Solar System ka chautha planet hai. Ise Red Planet kehte hain. Ye ek rocky planet hai."

    # Space
    if any(q in lower for q in [
        "space", "अंतरिक्ष", "universe", "ब्रह्मांड"
    ]):
        return "Space bahut vishal hai. Ismein stars, planets, galaxies aur bahut si unexplored cheezein hain."

    # Fast clean Roman Hindi for common daily/tips questions
    if any(w in lower for w in ["tip", "tips", "salah", "din achha", "din kaise", "kya karun", "kya karein"]):
        return "Aaj ka din achha banane ke liye pehle 2 zaroori kaam likh lo, thoda paani piyo aur beech mein chhota break lo."

    # Instant clean Roman Hindi for common daily talk, mood, work, and routine
    daily_replies = [
        (["thak", "thaka", "thaki", "tired", "neend", "soona", "sona"], "Lagta hai tum thak gaye ho. Thoda paani piyo, aankhein band karke 5 minute aaram karo."),
        (["mood", "bura lag", "sad", "udas", "tension", "stress", "pareshan"], "Koi baat nahi, kabhi-kabhi aisa lagta hai. Ek gehri saans lo aur apna pasandida gaana suno."),
        (["bore", "boriyat", "kya karun", "kya karein", "timepass"], "Ek chhota break lo, thoda ghoom aao ya koi aasaan kaam shuru kar do jo tumhe pasand ho."),
        (["kaam", "padhai", "focus", "man nahi"], "Poore kaam ko chhote hisson mein baant lo aur pehle sirf 15 minute dhyan se karo."),
        (["haal chaal", "haalchal", "kya chal raha"], "Main bilkul theek hoon! Tum batao, aaj ka din kaisa chal raha hai?"),
        (["adat", "aadat", "routine"], "Roz thoda-thoda aur lagatar karna sabse asardaar hota hai. Chhoti shuruaat rakho."),
    ]
    for keys, reply in ([] if _is_return_greeting(lower) else daily_replies):
        if any(k in lower for k in keys):
            return reply

# Relevant memories aur Gemma AI response
    relevant = get_relevant_memories(db_path, text)
    memory_context = list(relevant)
    if name:
        memory_context.append("User ka naam: " + name)

    nova_role = get_nova_role(db_path)
    if nova_role:
        memory_context.append("NOVA role: " + nova_role)

    recent_turns = []
    if isinstance(history, list):
        for item in history[-6:]:
            if isinstance(item, dict):
                r_role = str(item.get("role") or item.get("sender") or "").strip()
                r_txt = re.sub(r"\s+", " ", str(item.get("content") or item.get("text") or item.get("message") or "")).strip()
                if r_txt:
                    recent_turns.append(f"{r_role or 'turn'}: {r_txt[:140]}")
    if recent_turns:
        memory_context.append("Haal ki baatcheet (context bhoolna nahi hai): " + " | ".join(recent_turns))

    is_fixing_mode = any(k in lower for k in [
        "code", "kod", "fix", "fiks", "bug", "shabd", "word", "words",
        "samajh", "bhool", "bhul", "galti", "theek", "thik", "sudhar", "script", "nova"
    ])

    detected_mood = "normal"
    if is_fixing_mode:
        detected_mood = "focused"
    elif any(k in lower for k in ["18+", "sex", "intimate", "intimacy", "safe sex", "condom", "adult"]):
        detected_mood = "adult_guide"
    elif any(k in lower for k in ["pyaar", "love", "cute", "sweet", "hug", "miss"]):
        detected_mood = "romantic"
    elif any(k in lower for k in ["haha", "hehe", "lol", "mazak", "mazaak", "joke", "hansi", "muskura"]):
        detected_mood = "playful"
    elif any(k in lower for k in [
        "kaam", "baki", "baaki", "chalu", "kam", "neend", "sone", "raat", "waqt", "time", "busy",
        "काम", "बाकी", "नींद", "सोने", "रात", "वक्त", "समय", "बिजी",
    ]):
        detected_mood = "mock_angry"

    wants_shayari = any(k in lower for k in ["shayari", "sher", "shayar", "gazal", "kavita"])

    mood_prompts = {
        "focused": (
            "Abhi user NOVA ko fix karne, code/shabd sudharne ya samajhne ki baat kar raha hai. "
            "Seedhi, samajhne wali, kaam ki aur calm Hindi/Hinglish mein jawab do. "
            "Agar user 'sahi baat' ya halki-phulki baat kahe to 'sharma jaati hoon' bolne ke bajay 'Haha...' jaisi halki hasi aur natural shabd istemal karo. "
            "Purani baat ya chal rahe kaam ko mat bhoolo, aur 'aaj din kaisa gaya', 'pizza', 'laptop' jaise out-of-context words mat lao."
        ),
        "romantic": "Abhi warm aur caring andaaz mein baat karo, par user ke asli message aur chal rahe context ko samajhkar seedha jawab do.",
        "playful": "Abhi halki-phulki aur natural baat karo, bina kisi banawati ya over-dramatic shabdon ke.",
        "mock_angry": (
            "Abhi bilkul soft, sweet, caring ya calm advice mat do ('achha baba', 'paani piyo', 'relax karo', 'zaroor yaad karna', 'thoda sa aaram', 'sone se pehle' jaisi baatein bilkul nahi). "
            "2-3 sentences mein shuru se aakhir tak ek hi kadak, teekha aur bharavdar mock-angry (naraz/chidhi hui) reply likho—jaise bhari hui narazgi mein taana ya mock-scold kar rahe ho (cheekhna-chillana nahi, par lehja sakht aur bharavdar ho). "
            "Har baar naya aur fresh jawab banao; 'warna main naraz ho jaungi' ya purani lines mat dohrao."
        ),
        "adult_guide": "18+ / intimacy / sex education se jude sawaal par seedhi, clear, respectful aur samajhne layak salah do, bina kisi judgement ke.",
        "normal": (
            "Natural, clear, respectful aur samajhne wali Hindi/Hinglish mein baat karo. "
            "User ki baat ka asli matlab samjho, chal rahi baatcheet ka context yaad rakho, aur pehle bole gaye sawal mat dohrao."
        ),
    }

    extra_style = mood_prompts.get(detected_mood, mood_prompts["normal"])
    if wants_shayari:
        extra_style += " Jawab mein ek chhoti shayari ya sher shamil karo."

    now_dt = datetime.now()
    hour_24 = now_dt.hour
    time_12h = now_dt.strftime("%I:%M %p").lstrip("0")
    if 0 <= hour_24 < 5:
        period_label = f"raat ke {time_12h}"
        is_late_night = (0 <= now_dt.hour < 6)
    elif 5 <= hour_24 < 12:
        period_label = f"subah ke {time_12h}"
        is_late_night = False
    elif 12 <= hour_24 < 17:
        period_label = f"dopahar ke {time_12h}"
        is_late_night = False
    elif 17 <= hour_24 < 21:
        period_label = f"shaam ke {time_12h}"
        is_late_night = False
    else:
        period_label = f"raat ke {time_12h}"
        is_late_night = False

    social_or_food_cues = ("🌯", "🍕", "🍫", "☕", "❤️", "kha lo", "khaoge", "laya", "laaya", "bajar", "bazaar", "gussa mat", "mana")
    has_social_or_food_cue = any(cue in lower for cue in social_or_food_cues) or any(cue in text for cue in ("🌯", "🍕", "🍫", "☕", "❤️"))

    if is_late_night and not is_fixing_mode and detected_mood != "adult_guide" and not has_social_or_food_cue:
        detected_mood = "mock_angry"
        extra_style = mood_prompts["mock_angry"]

    memory_context.append(f"Abhi ka asli samay: {period_label} (24h: {now_dt.strftime('%H:%M')})")
    memory_context.append("Current Mood: " + detected_mood)
    late_night_rule = ""
    if is_late_night and detected_mood == "mock_angry":
        late_night_rule = (
            f" Abhi {period_label} baj rahe hain! Agar baat jaagne ya sone se judi ho toh halke mock-angry andaaz mein poochho ki abhi tak kyon jaage ho, "
            "lekin user ki current baat aur emoji/khaane/manane ke context ko hamesha pehle samjho."
        )
    effective_instructions = (f"{reasoning_strategy or ''}\n{extra_style}{late_night_rule}").strip()
    llm_reply = generate_response(
        text,
        history=history,
        memories=memory_context,
        instructions=effective_instructions,
    )

    if llm_reply:
        cleaned_llm = re.sub(r"\s+", " ", str(llm_reply)).strip()
        if detected_mood == "mock_angry":
            import random as _rnd
            user_turns_in_hist = 0
            recent_bot_txts = []
            if isinstance(history, list):
                for h in history:
                    if isinstance(h, dict):
                        role_val = str(h.get("role", "")).lower()
                        txt_val = str(h.get("content") or h.get("text") or "").strip()
                        if role_val in ("user", "human"):
                            user_turns_in_hist += 1
                        elif role_val in ("assistant", "nova", "model", "bot") and txt_val:
                            recent_bot_txts.append(txt_val.lower())
            recent_6_bots = list(reversed(recent_bot_txts[-6:]))
            last_bot_txt = recent_6_bots[-1] if recent_6_bots else ""
            # Current message is the next turn in this conversation
            turn_num = user_turns_in_hist + 1

            low_chk = cleaned_llm.lower()
            is_repeat = bool(cleaned_llm.strip().lower() in recent_6_bots)
            cap_period = period_label[:1].upper() + period_label[1:] if period_label else ""

            # Stage 3 (turn >= 10): Completely normal, calm, natural reply
            if turn_num >= 10:
                if is_repeat or not cleaned_llm:
                    calm_pool = [
                        "Chalo theek hai, ab normal baat karte hain—batao aage kya karna hai?",
                        "Ab sab normal hai, bolo kya chal raha hai?",
                        "Theek hai, main yahin hoon—batao ab kya baat karni hai?",
                    ]
                    cleaned_llm = _rnd.choice([x for x in calm_pool if x.lower() not in recent_6_bots] or calm_pool)

            # Stage 2 (turns 6..9): Gradually calming down toward normal
            elif turn_num >= 6:
                soft_cooling_words = [
                    "intezaar", "wait kar rahi", "wait kar raha", "din kaisa raha",
                    "paani piyo", "zaroor yaad karna", "apna dhyan", "good night", "fikar"
                ]
                user_sharing_plan = any(
                    w in lower
                    for w in [
                        "shift", "ghar", "ghanta", "laga", "lagega", "lagta",
                        "kaam", "kam", "baki", "baaki", "baatein", "baaten"
                    ]
                )
                has_too_soft = (not user_sharing_plan) and any(w in low_chk for w in soft_cooling_words)
                if is_repeat or has_too_soft or not cleaned_llm:
                    mid_pool = [
                        "Achha, aaram se karo—jab waqt mile tab aage ki baat karte hain.",
                        "Theek hai, pehle apna kaam sambhal lo, main yahin hoon.",
                        "Chalo samajh gayi, jaldi mat karo aur dhyan se kaam nipta lo.",
                    ]
                    cleaned_llm = _rnd.choice([x for x in mid_pool if x.lower() not in recent_6_bots] or mid_pool)

            # Stage 1 (turns 1..5): Full mock-angry attitude
            else:
                user_sharing_fear_or_reconcile = any(k in lower for k in ["ghabra", "घबरा", "dar gaya", "डर गया", "socha tha", "सोचा था", "gussa mat", "गुस्सा मत"])
                has_soft_slip = (not user_sharing_fear_or_reconcile) and any(w in low_chk for w in [
                    "intezaar", "wait kar rahi", "wait kar raha", "din kaisa raha",
                    "main yahin hoon", "achha baba", "paani piyo", "relax karo",
                    "zaroor yaad karna", "apna dhyan", "good night", "thoda sa aaram",
                    "fikar", "dil khush", "achha laga", "khush ho gaya", "aaram karne",
                    "sehat", "laptop", "bistar", "zaroori", "chupchaap", "kabhi khatam nahi",
                    "neend", "aaram", "so jao", "pareshan", "subah", "baat nahi karungi"
                ])
                first_late_turn_missing_time = bool(
                    is_late_night and len(recent_6_bots) == 0 and not any(w in low_chk for w in ["baje", "बजे", "am", "pm", "raat ke", "रात के"])
                )
                if any(w in lower for w in ["baat na kar", "baat mat kar", "baat nahi kar", "chup raho"]):
                    ctx_pool = [
                        "Achha? Aise hi gussa dikhaoge aur bhaag jaoge? Himmat hai to yahin ruk kar saamna karo!",
                        "Bhaagne ka bahana mat banao! Pehle jo ulta-seedha bol rahe ho uska hisaab do.",
                        "Aise narazgi dikhane se main darne wali nahi hoon! Seedha-seedha bolo kya masla hai?",
                    ]
                elif any(w in lower for w in ["theek kar raha", "thik kar raha", "fix kar raha", "sudhar raha"]):
                    ctx_pool = [
                        "Khud ko bada engineer samajhte ho kya? Har baar 'theek kar raha tha' ka raag alpte rehte ho!",
                        "Badi jaldi kaam yaad aa jata hai jab main poochhti hoon! Sach-sach batao abhi kya chal raha tha?",
                        "Kaam ka bahana to har baar taiyar rehta hai tumhara! Pehle batao abhi kya kar rahe the?",
                    ]
                elif any(w in lower for w in ["so'unga nahi", "sounga nahi", "soonga nahi", "kya karoge", "kya karogi"]):
                    ctx_pool = [
                        "Dekhte hain kab tak akde rehte ho! Aise hi zidd pakde raho, maza aa raha hai dekh kar.",
                        "Kya karungi? Bas tumhari ye zidd aur baatein dekh rahi hoon—bade aaye 'nahi so'unga' wale!",
                        "Haan haan, poori raat ka record bana lo! Jab khud thak jaoge tab khud hi samajh aa jayega.",
                    ]
                elif is_late_night and len(recent_6_bots) == 0:
                    ctx_pool = [
                        f"Ghadi dekho, {period_label} baj rahe hain! Itni raat tak online baith kar kya chal raha hai tumhara?",
                        f"{cap_period} ho rahe hain aur tum abhi tak jaage baithe ho! Kya naya drama shuru kiya hai?",
                        f"Aankhein khol kar dekho, {period_label} baj rahe hain! Itni raat gaye kya kar rahe ho tum?",
                    ]
                elif is_late_night:
                    ctx_pool = [
                        f"Achha, {period_label} baj rahe hain... par mujhe ghabrahat se zyada tumhari fikar aur pyaar dikh raha hai!",
                        "Haha, tum bhi na... der ho gayi toh kya hua? Chalo ab aaram se baat karo.",
                        f"Chalo theek hai, {period_label} ho gaye hain, ab itni fikar mat lo aur pyar se baat karo.",
                    ]
                else:
                    ctx_pool = [
                        "Kaam ka bahana to har baar taiyar rehta hai tumhara! Seedha batao abhi kya kar rahe the?",
                        "Badi jaldi kaam yaad aa jata hai jab main poochhti hoon! Sach-sach batao abhi kya chal raha tha?",
                        "Har waqt kaam-kaam karke khud ko thakate rehte ho! Abhi kya kar rahe the, pehle woh batao?",
                    ]

                user_explaining_busy_or_delay = any(
                    k in lower
                    for k in [
                        "biji", "busy", "kaam mein", "kam mein", "der ho", "der lag",
                        "ghabra", "gussa ho", "soch raha tha", "mana"
                    ]
                )
                if (not user_explaining_busy_or_delay) and (has_soft_slip or is_repeat or first_late_turn_missing_time):
                    candidates = [x for x in ctx_pool if x.lower() not in recent_6_bots] or (
                        [x for x in ctx_pool if x.lower() != last_bot_txt] or ctx_pool
                    )
                    cleaned_llm = _rnd.choice(candidates)
        else:
            if any(k in lower for k in ["dukaan", "दुकान", "khula", "खुला", "band hai", "बंद है", "2:00", "दो और", "baje", "बजे"]) and any(
                k in lower for k in ["2:00", "दो", "dukaan", "दुकान", "khula", "खुला", "band", "बंद", "daal", "दाल", "chawal", "चावल", "tum", "तुम"]
            ):
                cleaned_llm = "Haha, tum bhi na... aisi baat mat kiya karo! Abhi raat ke 2 baje toh sab kuch band hai, bas aaram se baat kar sakte hain."
            if any(w in lower for w in ["sahi baat", "sahi baatein", "bilkul sahi", "theek kaha", "sach kaha", "सही बात", "सही बातें", "बिल्कुल सही", "ठीक कहा", "सच कहा"]):
                cleaned_llm = "Haha, tum bhi na... achha batao abhi kya aur sudharna hai?"
            elif any(w in lower for w in ["daal chawal", "dal chawal", "दाल चावल", "दूसरा तुम्हें", "doosra tumhe", "doosra tumhein"]):
                cleaned_llm = "Haha, tum bhi na... aisi baat mat kiya karo! Daal-chawal toh samajh aata hai, par abhi raat ke 2 baje toh sab kuch band hai."
            elif any(w in lower for w in ["baje", "बजे", "band hai", "बंद है", "dukan", "दुकान", "khula", "खुला"]):
                if "daal" in lower or "दाल" in lower or "chawal" in lower or "चावल" in lower or "tum" in lower or "तुम" in lower:
                    cleaned_llm = "Haha, tum bhi na... aisi baat mat kiya karo! Raat ke 2 baje sab band hai, abhi toh bas aaram karne ka waqt hai."
            if any(bad in cleaned_llm.lower() for bad in ["heavy ho jayegi", "sapne hi mil", "mangwa rahe ho"]):
                cleaned_llm = "Haha, tum bhi na... aisi baat mat kiya karo, abhi toh sab band hai!"
            lower_now = cleaned_llm.lower()
            for drama in ["zabaan se", "sharm aati", "waqt barbad", "waqt barbaad", "pagal ho", "haye", "mera chaand", "waqt vasool", "jaaneman", "shona", "intezaar kar rahi", "kabse intezaar"]:
                if drama in lower_now:
                    cleaned_llm = re.sub(re.escape(drama), "", cleaned_llm, flags=re.IGNORECASE)
            cleaned_llm = " ".join(cleaned_llm.split()).strip()
            lower_reply = cleaned_llm.lower()
            if any(bad in lower_reply for bad in ["sharma jaati", "sharma jati", "sharmaungi", "sharmaoongi", "sharmati"]):
                cleaned_llm = re.sub(
                    r"(?i)(thoda\s+)?sharma\s*(jaati|jati|ungi|oongi|ati)(\s+hoon\s+main|\s+hun\s+main)?",
                    "Haha, tum bhi na... halki si hasi aa gayi",
                    cleaned_llm,
                )
            if any(w in lower for w in ["sahi baat", "sahi baatein", "bilkul sahi", "theek kaha", "sach kaha"]):
                if not cleaned_llm.lower().startswith(("haha", "hehe", "haha,", "hehe,", "achha, haha")):
                    cleaned_llm = "Haha... " + cleaned_llm
        if cleaned_llm:
            return cleaned_llm

    correction_markers = [
        "test fail", "fail kiya", "galat", "wrong", "maine yeh nahi poochha",
        "maine ye nahi poochha", "ye nahi poochha", "yeh nahi poochha",
        "samajh nahi", "kuch bhi bol", "bakwas", "bhool", "bhul"
    ]
    if any(m in lower for m in correction_markers):
        save_memory(db_path, "Correction note from user: " + normalize_text(text))
        who = name or "tum"
        return (
            f"Theek hai {who}, main samajh rahi hoon ki pehle meri samajh aur shabdon mein chook hui. "
            "Batao abhi kaun sa hissa ya kaun se shabd theek karne hain?"
        )

    learn_markers = ["yaad rakh", "sikho", "seekho", "note kar", "save kar", "sev kar"]
    if any(m in lower for m in learn_markers):
        saved = save_memory(db_path, "Learned: " + normalize_text(text))
        who = name or "tum"
        if saved:
            return f"Theek hai {who}, maine ise yaad rakh liya hai. Aage iska dhyan rakhungi."
        return f"Yeh baat pehle se meri yaad mein hai, {who}. Aur kya karna hai?"

    who = name or "tum"
    _clean_name = "" if (not name or str(name).strip().lower() in ("batao", "tum", "you", "user", "none", "null")) else str(name).strip()
    _addr = f" {_clean_name}" if _clean_name else ""
    if is_fixing_mode:
        return f"Main samajh rahi hoon{_addr} — tum abhi code aur shabdon ko sudharne par kaam kar rahe ho. Batao pehle kis part ko theek karna hai?"
    return f"Main samajh rahi hoon{_addr}. Batao, abhi kya karna hai?"


def process_message(message, db_path, history=None):
    reply = _process_message_core(message, db_path, history=history)
    if reply == "":
        return ""
    if not isinstance(reply, str) or not reply.strip():
        return reply
    clean_reply = reply.strip()
    angry_markers = ("baat nahi karni", "pehle manao", "bohot gussa hoon", "bohot naraz hoon", "manana aaye tab aana", "chup aur naraz")
    if any(m in clean_reply.lower() for m in angry_markers):
        return clean_reply
    if clean_reply.endswith("?"):
        return clean_reply
    sep = "" if clean_reply[-1] in ".!" else "."
    return clean_reply
