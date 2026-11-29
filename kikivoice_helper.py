import json
import os
import re
import time
from urllib.parse import quote

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HELPER_OUT_DIR = os.path.join(BASE_DIR, "exports", "kiki_helper")
KIKIVOICE_URL = "https://kikivoice.ai/ai-voice-changer"

# Lagbhag 6 minute (~850-900 words / ~5200 chars) ke hisaab se safe chunks
DEFAULT_CHUNK_CHARS = 5200


def _slug(name, fallback="story"):
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(name or "").strip().lower()).strip("_")
    return s[:40] or fallback


def split_for_kikivoice(text, max_chars=DEFAULT_CHUNK_CHARS):
    clean = re.sub(r"\n{3,}", "\n\n", str(text or "").strip())
    if not clean:
        return []
    paras = clean.split("\n\n")
    chunks, cur = [], ""
    for p in paras:
        p = p.strip()
        if not p:
            continue
        if len(p) > max_chars:
            # Lamba paragraph ho to sentence/limit ke hisaab se todo
            for i in range(0, len(p), max_chars):
                seg = p[i : i + max_chars].strip()
                if cur and len(cur) + len(seg) + 2 > max_chars:
                    chunks.append(cur.strip())
                    cur = seg
                else:
                    cur = (cur + "\n\n" + seg).strip() if cur else seg
            continue
        if cur and len(cur) + len(p) + 2 > max_chars:
            chunks.append(cur.strip())
            cur = p
        else:
            cur = (cur + "\n\n" + p).strip() if cur else p
    if cur.strip():
        chunks.append(cur.strip())
    return chunks


def prepare_helper_package(story_text, title="kahani", voice_label="Male Voice (Fixed)"):
    os.makedirs(HELPER_OUT_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    base = f"{_slug(title)}_{stamp}"
    chunks = split_for_kikivoice(story_text)

    saved_parts = []
    for idx, ch in enumerate(chunks, 1):
        fname = f"{base}_part_{idx:02d}_of_{len(chunks):02d}.txt"
        fpath = os.path.join(HELPER_OUT_DIR, fname)
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(ch)
        saved_parts.append({
            "part": idx,
            "total": len(chunks),
            "filename": fname,
            "chars": len(ch),
            "words": len(ch.split()),
            "approx_minutes": round(max(1.0, len(ch.split()) / 145.0), 1),
            "download_url": "/studio/download/" + quote(fname),
        })

    full_fname = f"{base}_full.txt"
    full_path = os.path.join(HELPER_OUT_DIR, full_fname)
    with open(full_path, "w", encoding="utf-8") as f:
        f.write(str(story_text or "").strip())

    manifest = {
        "helper": "kikivoice_helper",
        "voice_mode": "male_only_fixed",
        "selected_voice": voice_label,
        "external_tool_url": KIKIVOICE_URL,
        "max_minutes_per_pass": 6,
        "tts_credit_used": False,
        "full_file": full_fname,
        "full_download_url": "/studio/download/" + quote(full_fname),
        "parts": saved_parts,
    }
    manifest_name = f"{base}_manifest.json"
    with open(os.path.join(HELPER_OUT_DIR, manifest_name), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    manifest["manifest_file"] = manifest_name
    return manifest
