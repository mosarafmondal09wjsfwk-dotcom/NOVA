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


old_shy = '''        state["mood"] = "shy_acting_angry"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return (
            "Kuch bhi bolte ho... *thoda sharma kar* ... par main gussa hone ki acting kar rahi hoon, "
            "ab zyada mat chhedo! Sach mein naraz hone ka naatak karungi."
        )
'''
new_shy = '''        state["mood"] = "normal"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return "Kuch bhi bolte ho... Hehe, main sharma gayi! Par tumse yeh sunke achha laga."
'''

old_block = '''    if mood == "shy_acting_angry":
        if is_apology:
            state["mood"] = "normal"
            state["last_seen"] = now
            _save_mood_state(db_path, state)
            return "Hehe, achha baba, bas itni si baat mein pighal gayi. Ab bolo kya kehna tha?"
        state["last_seen"] = now
        _save_mood_state(db_path, state)
        return "Hmph! Abhi bhi gusse ki acting chal rahi hai... aise hi manate rahenge kya?"
'''
new_block = '''    if mood == "shy_acting_angry":
        mood = "normal"
        state["mood"] = "normal"
        _save_mood_state(db_path, state)
'''

patch("nova_chat.py", [
    (old_shy, new_shy),
    (old_block, new_block),
], "shy-fix")

old_styles = '''        khush: [1.1, 1.3, 1], pyaar: [0.9, 1.2, 0.85], sharmila: [0.85, 1.4, 0.75],
        naraz: [1.15, 0.75, 1], udaas: [0.8, 0.85, 0.8], mazaak: [1.2, 1.35, 1], shant: [1, 1.05, 1]
'''
new_styles = '''        khush: [1.1, 1.3, 1], pyaar: [0.9, 1.2, 0.85], sharmila: [0.85, 1.35, 0.75],
        naraz: [1.15, 1.05, 1], udaas: [0.8, 1.0, 0.8], mazaak: [1.2, 1.3, 1], shant: [1, 1.15, 1]
'''
voice_fn = '''let novaVoice = null;

function pickNovaVoice() {
    if (novaVoice) return novaVoice;
    const voices = window.speechSynthesis.getVoices().filter(
        v => v.lang.replace("_", "-").toLowerCase().startsWith("hi")
    );
    if (!voices.length) return null;
    novaVoice = voices.find(v => /female|hia|hic|neerja|swara/i.test(v.name + " " + v.voiceURI)) || voices[0];
    return novaVoice;
}

function speak(message, emotion) {
'''
patch("static/script.js", [
    (old_styles, new_styles),
    ("    voice.lang = VOICE_LANG;\n", "    voice.lang = VOICE_LANG;\n    const picked = pickNovaVoice();\n    if (picked) voice.voice = picked;\n"),
    ("function speak(message, emotion) {\n", voice_fn),
], "voice-fix")
print("ho gaya")
