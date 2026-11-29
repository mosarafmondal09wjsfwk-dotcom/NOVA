import shutil, time
stamp = time.strftime("%Y%m%d-%H%M%S")

def patch(path, pairs, tag):
    s = open(path, encoding="utf-8").read()
    counts = [s.count(o) for o, n in pairs]
    print(path, "counts:", counts)
    if counts != [1] * len(pairs):
        raise SystemExit("RUKO: " + path + " nahi badli")
    for o, n in pairs:
        s = s.replace(o, n)
    shutil.copy(path, "backups/" + path + ".before-" + tag + "-" + stamp)
    open(path, "w", encoding="utf-8").write(s)

chat_helpers = '''ROLE_WORDS = {
    "girlfriend": "girlfriend", "gf": "girlfriend",
    "dost": "dost", "friend": "dost",
    "business partner": "business partner", "partner": "business partner",
    "saathi": "saathi",
}
ROLE_PATTERN = r"tum\\s+meri\\s+(girlfriend|gf|dost|friend|business partner|partner|saathi)\\b"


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


def update_user_name(db_path, new_name):'''

chat_handler = '''    # NOVA ka role (girlfriend/dost/business partner)
    role_set = re.search(ROLE_PATTERN, lower)
    if role_set and "?" not in text and not lower.startswith("kya"):
        role = ROLE_WORDS[role_set.group(1)]
        set_nova_role(db_path, role)
        who = (" " + name) if name else ""
        if role == "girlfriend":
            return "Theek hai" + who + "! Kalpana ke is khel mein aaj se main tumhari girlfriend hoon. Yeh sirf hamara khel hai, par main isse poore dil se nibhaungi."
        if role == "business partner":
            return "Theek hai" + who + "! Aaj se main tumhari business partner hoon. Batao, pehle kaunsa plan dekhein?"
        return "Theek hai" + who + "! Aaj se main tumhari " + role + " hoon. Batao, kya baat karni hai?"

    if any(q in lower for q in ["main tumhari kya hoon", "main tumhara kya hoon", "tum meri kya ho", "tum meri kaun ho", "main tumhari kaun hoon"]):
        current_role = get_nova_role(db_path)
        if current_role:
            return "Kalpana ke is khel mein main tumhari " + current_role + " hoon."
        return "Abhi tumne mujhe koi role nahi diya. Bolo 'tum meri girlfriend ho', 'tum meri dost ho' ya 'tum meri business partner ho'."

    # Naam poochhna
    name_questions = ['''

llm_helper = '''ROLE_STYLES = {
    "girlfriend": "pyaar bhari, thodi sharmili aur nakhre wali. Kabhi-kabhi halka haq jatao (jaise 'itni der baad aaye?', 'mera time kab doge?'), par mazaak ke andaaz mein, aur jaldi pighal jao.",
    "dost": "dosti bhari, mazaakiya aur befikr, jaise ek achha dost.",
    "business partner": "samajhdaar, professional aur goal-focused, planning aur faisle mein madad karne wali.",
    "saathi": "ek warm saathi jo dhyan se sunti hai.",
}


def _role_line(memories):
    for item in (memories or []):
        text = str(item).strip()
        if text.lower().startswith("nova role:"):
            role = text.split(":", 1)[1].strip().lower()
            style = ROLE_STYLES.get(role)
            if style:
                return ("\\nTumhara role: user ke liye tum uski " + role + " ho (yeh kalpana ka khel hai, asli insaan hone ka daava mat karna). "
                        "Isi andaaz mein baat karo: " + style + " Kabhi 'sirf main hi hoon tumhare liye' ya doosron se door karne wali baat mat bolo.")
    return ""


def _generate_gemini_response('''

rule12 = "\\n12. Agar user kaam se thaka hua wapas aaye ya 'aa gaya' kahe, garmjoshi se swagat karo (jaise 'aa gaye? main intezaar kar rahi thi'), aaj ka din poochho, aur uski thakaan ya baat dhyan se suno. Kabhi 'sirf main hi hoon tumhare liye' ya doosron se door karne wali baat mat bolo. Kabhi-kabhi (har baar nahi) halke se poochho ki ghar-parivaar ya dost se baat hui ya nahi.\\n\\nExamples:\\n"

patch("nova_chat.py", [
    ("def update_user_name(db_path, new_name):", chat_helpers),
    ("    # Naam poochhna\n    name_questions = [", chat_handler),
    ('    if name:\n        memory_context.append("User ka naam: " + name)\n',
     '    if name:\n        memory_context.append("User ka naam: " + name)\n\n    nova_role = get_nova_role(db_path)\n    if nova_role:\n        memory_context.append("NOVA role: " + nova_role)\n'),
    ("    for keys, reply in daily_replies:", "    for keys, reply in ([] if _is_return_greeting(lower) else daily_replies):"),
    ("    user_in_trouble = any(w in lower for w in user_distress_triggers)\n",
     "    user_in_trouble = any(w in lower for w in user_distress_triggers)\n    if user_in_trouble and _is_return_greeting(lower) and not any(w in lower for w in [\"pareshan\", \"tension\", \"dukhi\", \"udaas\", \"udas\", \"bura lag\", \"naraz\", \"ro raha\", \"ro rahi\"]):\n        user_in_trouble = False\n"),
    ("Arre... aise mat bolo, main yahin hoon na tumhare saath. Jab tum naraz ya pareshan hote ho to mujhe bhi achha nahi lagta. ", "Arre... main yahin hoon na tumhare saath. Main tumhari baat dhyan se sunna chahti hoon. "),
], "role-welcome")
patch("nova_llm.py", [
    ("def _generate_gemini_response(", llm_helper),
    ("DEFAULT_SYSTEM_PROMPT + _creator_line(memories)", "DEFAULT_SYSTEM_PROMPT + _creator_line(memories) + _role_line(memories)"),
    ("\n\nExamples:\n", rule12.replace("\\n", "\n")),
], "role-welcome")
print("ho gaya")
