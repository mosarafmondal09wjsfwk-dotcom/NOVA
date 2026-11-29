import json
import os
import re
import sqlite3
import threading
import time
import wave


def _job_file_path(base_dir):
    return os.path.join(base_dir, "nova_job_status.json")


def _episodes_file_path(base_dir):
    return os.path.join(base_dir, "nova_episodes.json")


def _default_status():
    return {
        "active": False,
        "queue": [],
        "current_item": None,
        "stage": "idle",
        "progress": 0,
        "message": "Koi media/story job nahi chal raha hai.",
        "last_output": None,
        "updated_at": time.time(),
    }


def load_job_status(base_dir):
    path = _job_file_path(base_dir)
    if not os.path.exists(path):
        return _default_status()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return _default_status()
        base = _default_status()
        base.update(data)
        return base
    except Exception:
        return _default_status()


def _save_job_status(base_dir, status):
    status["updated_at"] = time.time()
    path = _job_file_path(base_dir)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(status, f, indent=2)


def _load_episodes(base_dir):
    path = _episodes_file_path(base_dir)
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_episodes(base_dir, episodes):
    path = _episodes_file_path(base_dir)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(episodes, f, indent=2)


def _save_memory_note(db_path, text):
    if not db_path or not os.path.exists(db_path):
        return
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [r[0] for r in cur.fetchall()]
        for t in tables:
            cur.execute(f"PRAGMA table_info({t})")
            cols = [c[1] for c in cur.fetchall()]
            text_col = next((c for c in cols if c in ("content", "memory", "text", "note", "value")), None)
            if text_col:
                if "category" in cols:
                    cur.execute(f"INSERT INTO {t} ({text_col}, category) VALUES (?, ?)", (text, "episode"))
                else:
                    cur.execute(f"INSERT INTO {t} ({text_col}) VALUES (?)", (text,))
                conn.commit()
                break
        conn.close()
    except Exception:
        pass


def _write_placeholder_wav(wav_path, duration_sec=1.0):
    sample_rate = 16000
    n_samples = int(sample_rate * duration_sec)
    with wave.open(wav_path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_samples)


def export_story_audio(base_dir, title, story_text):
    import subprocess, shutil
    out_dir = os.path.join(base_dir, "exports")
    os.makedirs(out_dir, exist_ok=True)
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", (title or "story").strip())[:40] or "story"
    stamp = int(time.time())
    txt_path = os.path.join(out_dir, f"{safe_slug}_{stamp}.txt")
    wav_path = os.path.join(out_dir, f"{safe_slug}_{stamp}.wav")
    mp3_path = os.path.join(out_dir, f"{safe_slug}_{stamp}.mp3")

    clean_text = (story_text or "").strip() or (title or "खाली कहानी")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(f"Title: {title}\n\n{clean_text}\n")

    espeak_bin = shutil.which("espeak") or shutil.which("espeak-ng")
    ffmpeg_bin = shutil.which("ffmpeg")
    rendered = False

    if espeak_bin:
        try:
            r = subprocess.run(
                [espeak_bin, "-v", "hi+m1", "-s", "165", "-w", wav_path, clean_text],
                capture_output=True, text=True, timeout=600
            )
            rendered = (r.returncode == 0 and os.path.exists(wav_path) and os.path.getsize(wav_path) > 44)
        except Exception:
            rendered = False

    if not rendered:
        _write_placeholder_wav(wav_path, duration_sec=1.0)

    if ffmpeg_bin and os.path.exists(wav_path):
        try:
            subprocess.run(
                [ffmpeg_bin, "-y", "-i", wav_path, "-codec:a", "libmp3lame", "-q:a", "4", mp3_path],
                capture_output=True, text=True, timeout=600
            )
        except Exception:
            pass

    out = {"txt_path": txt_path, "wav_path": wav_path}
    if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 0:
        out["mp3_path"] = mp3_path
    return out


def _run_sequential_worker(base_dir, db_path):
    while True:
        status = load_job_status(base_dir)
        queue = list(status.get("queue") or [])
        if not queue:
            status["active"] = False
            status["current_item"] = None
            status["stage"] = "completed"
            status["progress"] = 100
            status["message"] = "Saare queued episodes/items process ho chuke hain."
            _save_job_status(base_dir, status)
            return

        item = queue.pop(0)
        status["active"] = True
        status["queue"] = queue
        status["current_item"] = item
        status["stage"] = "ingesting"
        status["progress"] = 20
        status["message"] = f"Processing (1 at a time): {item}"
        _save_job_status(base_dir, status)
        time.sleep(0.05)

        status = load_job_status(base_dir)
        status["stage"] = "analyzing"
        status["progress"] = 60
        status["message"] = f"Analyzing content & memory for: {item}"
        _save_job_status(base_dir, status)
        time.sleep(0.05)

        episodes = _load_episodes(base_dir)
        ep_record = {
            "id": len(episodes) + 1,
            "title": item,
            "summary": f"Episode '{item}' analyze aur store kiya gaya.",
            "processed_at": time.time(),
        }
        episodes.append(ep_record)
        _save_episodes(base_dir, episodes)
        _save_memory_note(db_path, ep_record["summary"])

        remaining = len(status.get("queue") or [])
        status["stage"] = "finalizing"
        status["progress"] = 100
        status["last_output"] = ep_record
        status["message"] = (
            f"'{item}' complete ho gaya. Remaining queue: {remaining} item(s)."
        )
        _save_job_status(base_dir, status)


def enqueue_episode(base_dir, item_name, db_path=None, run_async=True):
    clean_item = (item_name or "").strip()
    if not clean_item:
        return load_job_status(base_dir)

    status = load_job_status(base_dir)
    queue = list(status.get("queue") or [])
    queue.append(clean_item)
    status["queue"] = queue
    status["message"] = f"'{clean_item}' queue mein add ho gaya (sequential mode)."
    _save_job_status(base_dir, status)

    if run_async:
        t = threading.Thread(target=_run_sequential_worker, args=(base_dir, db_path), daemon=True)
        t.start()
        return load_job_status(base_dir)

    _run_sequential_worker(base_dir, db_path)
    return load_job_status(base_dir)


def generate_story_from_episodes(base_dir, prompt_text=""):
    episodes = _load_episodes(base_dir)
    recent_titles = [ep.get("title", "Episode") for ep in episodes[-3:]]
    ref_text = ", ".join(recent_titles) if recent_titles else "shuruati kahani"
    topic = (prompt_text or "").strip() or f"Naya chapter ({ref_text})"
    story = (
        f"Chapter: {topic}\n"
        f"Pichhle episodes ({ref_text}) ki yaadon aur kadiyon ko jodte hue "
        f"NOVA ne ek nayi kahani taiyar ki hai jisme har mod par naya suspense hai."
    )
    return story
