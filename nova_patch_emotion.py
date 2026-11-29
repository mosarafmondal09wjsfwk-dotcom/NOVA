import os, shutil, time
stamp = time.strftime("%Y%m%d-%H%M%S")


def patch(path, pairs, tag):
    s = open(path, encoding="utf-8").read()
    counts = [s.count(o) for o, n in pairs]
    print(path, "counts:", counts)
    if counts != [1] * len(pairs):
        raise SystemExit("RUKO: " + path + " nahi badli")
    for o, n in pairs:
        s = s.replace(o, n)
    shutil.copy(path, "backups/" + os.path.basename(path) + ".before-" + tag + "-" + stamp)
    open(path, "w", encoding="utf-8").write(s)


llm_head = r'''EMOTION_TAGS = ("khush", "pyaar", "sharmila", "naraz", "udaas", "mazaak", "shant")
last_emotion = "shant"


def _split_emotion(text):
    global last_emotion
    emotion = "shant"
    match = re.match(r"^\s*\[(\w+)\]\s*", text or "")
    if match:
        tag = match.group(1).lower()
        if tag in EMOTION_TAGS:
            emotion = tag
        text = text[match.end():]
    last_emotion = emotion
    return (text or "").strip()


def generate_response('''

llm_old_tail = """    if online_reply:
        return online_reply

    return _generate_local_response(
        message, history=history, memories=memories, instructions=instructions
    )"""

llm_new_tail = """    if online_reply:
        return _split_emotion(online_reply)

    local_reply = _generate_local_response(
        message, history=history, memories=memories, instructions=instructions
    )
    return _split_emotion(local_reply) if local_reply else local_reply"""

rule13 = "\n13. Har jawab ki sabse pehli cheez ek emotion tag ho, square brackets mein: [khush], [pyaar], [sharmila], [naraz], [udaas], [mazaak] ya [shant]. Tag us pal ki bhavna batata hai. Uske baad seedha jawab likho. Jawab mein emoji ya *action* wale shabd mat likho.\n\nExamples:\n"

patch("nova_llm.py", [
    ("def generate_response(", llm_head),
    (llm_old_tail, llm_new_tail),
    ("\n\nExamples:\n", rule13),
], "emotion-tags")

app_guess = '''def guess_emotion(text):
    t = str(text).lower()
    if "hmph" in t or "naraz" in t:
        return "naraz"
    if "sharma" in t:
        return "sharmila"
    if "intezaar" in t or "yaad aayi" in t:
        return "pyaar"
    if "arre wah" in t or "badhai" in t or "congrat" in t:
        return "khush"
    return "shant"


@app.route("/chat", methods=["POST"])
'''

patch("app.py", [
    ("from flask import Flask, render_template, request, jsonify\n",
     "from flask import Flask, render_template, request, jsonify\nimport nova_llm\n"),
    ('@app.route("/chat", methods=["POST"])\n', app_guess),
    ("    reply = process_message(message, db_path, history=history)\n",
     '    nova_llm.last_emotion = "shant"\n    reply = process_message(message, db_path, history=history)\n    emotion = nova_llm.last_emotion\n    if emotion == "shant":\n        emotion = guess_emotion(reply)\n'),
    ('    return jsonify({"reply": reply})\n',
     '    return jsonify({"reply": reply, "emotion": emotion})\n'),
], "emotion-tags")

js_voice_new = r'''    const spoken = String(message).replace(/\*[^*]*\*/g, " ").replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, " ").replace(/\s+/g, " ").trim();
    const voice = new SpeechSynthesisUtterance(spoken || message);
    const styles = {
        khush: [1.1, 1.3, 1], pyaar: [0.9, 1.2, 0.85], sharmila: [0.85, 1.4, 0.75],
        naraz: [1.15, 0.75, 1], udaas: [0.8, 0.85, 0.8], mazaak: [1.2, 1.35, 1], shant: [1, 1.05, 1]
    };
    const style = styles[emotion] || styles.shant;
    voice.lang = VOICE_LANG;
    voice.rate = style[0];
    voice.pitch = style[1];
    voice.volume = style[2];
'''

patch("static/script.js", [
    ("let ignoreSpeechUntil = 0;\n", 'const VOICE_LANG = "hi-IN";\nlet ignoreSpeechUntil = 0;\n'),
    ("        speak(data.reply);\n", "        speak(data.reply, data.emotion);\n"),
    ("function speak(message) {\n", "function speak(message, emotion) {\n"),
    ('    const voice = new SpeechSynthesisUtterance(message);\n    voice.lang = "hi-IN";\n    voice.rate = 1;\n', js_voice_new),
], "emotion-tags")
print("ho gaya")
