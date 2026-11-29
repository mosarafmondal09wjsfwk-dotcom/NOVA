let recognition;
let isSpeaking = false;
let recognitionActive = false;
const VOICE_LANG = "hi-IN";
const AUTO_VOICE = true;
let ignoreSpeechUntil = 0;
let shouldListen = false;
let restartTimer;

async function sendMessage() {
    const input = document.getElementById("message");
    const message = input.value.trim();

    if (!message) return;

    addMessage("You", message);
    input.value = "";

    try {
        const response = await fetch("/chat", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({message})
        });

        const data = await response.json();
        const emo = data.emotion || "shant";
        addMessage("NOVA", data.reply, emo);
        if (shouldListen || AUTO_VOICE) {
            playNovaVoice(data.reply, emo);
        }
    } catch (error) {
        addMessage("NOVA", "Server se connection nahi ho raha.");
    }
}

function addMessage(sender, message, emotion) {
    const chat = document.getElementById("chat");
    const item = document.createElement("div");
    item.className = "message";
    item.textContent = sender + ": " + message;
    if (sender === "NOVA" && emotion) {
        const btn = document.createElement("button");
        btn.textContent = "▶";
        btn.style.cssText = "margin-left:8px;width:26px;height:18px;padding:0;border:0;border-radius:5px;background:#f00;color:#fff;font-size:10px;line-height:18px;cursor:pointer;vertical-align:middle;";
        btn.onclick = () => playNovaVoice(message, emotion, btn);
        item.appendChild(btn);
    }
    chat.appendChild(item);
    chat.scrollTop = chat.scrollHeight;
}

let novaAudio = null;

async function playNovaVoice(text, emotion, btn) {
    if (btn) btn.textContent = "…";
    try {
        const response = await fetch("/tts", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({text, emotion})
        });
        if (!response.ok) throw new Error("tts " + response.status);
        const blob = await response.blob();
        if (novaAudio) novaAudio.pause();
        window.speechSynthesis.cancel();
        novaAudio = new Audio(URL.createObjectURL(blob));
        isSpeaking = true;
        const done = () => {
            isSpeaking = false;
            ignoreSpeechUntil = Date.now() + 1200;
            if (btn) btn.textContent = "▶";
            if (shouldListen && !recognitionActive) {
                clearTimeout(restartTimer);
                restartTimer = setTimeout(startRecognition, 800);
            }
        };
        novaAudio.onended = done;
        novaAudio.onerror = done;
        await novaAudio.play();
        if (btn) btn.textContent = "▶";
    } catch (error) {
        if (btn) btn.textContent = "✖";
        isSpeaking = false;
        ignoreSpeechUntil = Date.now() + 1200;
        if (shouldListen && !recognitionActive) {
            clearTimeout(restartTimer);
            restartTimer = setTimeout(startRecognition, 800);
        }
    }
}

let novaVoice = null;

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
    if (!("speechSynthesis" in window)) return;

    isSpeaking = true;
    window.speechSynthesis.cancel();

    const spoken = String(message).replace(/\*[^*]*\*/g, " ").replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, " ").replace(/\s+/g, " ").trim();
    const voice = new SpeechSynthesisUtterance(spoken || message);
    const styles = {
        khush: [1.1, 1.3, 1], pyaar: [0.9, 1.2, 0.85], sharmila: [0.85, 1.35, 0.75],
        naraz: [1.15, 1.05, 1], udaas: [0.8, 1.0, 0.8], mazaak: [1.2, 1.3, 1], shant: [1, 1.15, 1]
    };
    const style = styles[emotion] || styles.shant;
    voice.lang = VOICE_LANG;
    const picked = pickNovaVoice();
    if (picked) voice.voice = picked;
    voice.rate = style[0];
    voice.pitch = style[1];
    voice.volume = style[2];

    voice.onend = () => {
        isSpeaking = false;
        ignoreSpeechUntil = Date.now() + 1200;
        if (shouldListen && !recognitionActive) {
            clearTimeout(restartTimer);
            restartTimer = setTimeout(startRecognition, 800);
        }
    };

    voice.onerror = () => {
        isSpeaking = false;
        ignoreSpeechUntil = Date.now() + 1200;
        if (shouldListen && !recognitionActive) {
            clearTimeout(restartTimer);
            restartTimer = setTimeout(startRecognition, 800);
        }
    };

    window.speechSynthesis.speak(voice);
}

function startRecognition() {
    if (!recognition || !shouldListen || isSpeaking || recognitionActive) return;

    try {
        recognition.start();
    } catch (error) {
        clearTimeout(restartTimer);
        restartTimer = setTimeout(startRecognition, 1200);
    }
}

function startListening() {
    const Recognition =
        window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!Recognition) {
        document.getElementById("voiceStatus").textContent =
            "Is browser mein voice recognition available nahi hai.";
        return;
    }

    if (shouldListen) {
        holdListening();
        return;
    }

    if (!recognition) {
        recognition = new Recognition();
        recognition.lang = "hi-IN";
        recognition.continuous = true;
        recognition.interimResults = false;
        recognition.maxAlternatives = 5;

        recognition.onstart = () => {
            recognitionActive = true;
            document.getElementById("voiceStatus").textContent =
                "NOVA aapki baat sun rahi hai...";
            updateVoiceButton();
        };

        recognition.onresult = (event) => {
            const result = event.results[event.results.length - 1];
            if (result.isFinal && !isSpeaking && shouldListen && Date.now() > ignoreSpeechUntil) {
                document.getElementById("message").value =
                    result[0].transcript;
                sendMessage();
            }
        };

        recognition.onerror = () => {
            document.getElementById("voiceStatus").textContent =
                "Microphone ya voice connection check karein.";
        };

        recognition.onend = () => {
            recognitionActive = false;
            if (shouldListen && !isSpeaking) {
                clearTimeout(restartTimer);
                restartTimer = setTimeout(startRecognition, 700);
            }
        };
    }

    shouldListen = true;
    startRecognition();
    updateVoiceButton();
}

function holdListening() {
    shouldListen = false;
    clearTimeout(restartTimer);
    if (recognition) recognition.stop();
    document.getElementById("voiceStatus").textContent =
        "NOVA HOLD par hai. Abhi nahi sun rahi.";
    updateVoiceButton();
}

function resumeListening() {
    startListening();
}

function updateVoiceButton() {
    const button = document.getElementById("voiceButton");
    if (!button) return;
    button.textContent = shouldListen ? "⏸ HOLD" : "🎙️ RESUME";
}

async function updateSystemPanels() {
    try {
        const response = await fetch("/system-status");
        if (!response.ok) throw new Error("System status unavailable");

        const data = await response.json();

        const battery = document.getElementById("battery");
        const cpu = document.getElementById("cpu");
        const cpuBar = document.getElementById("cpuBar");
        const memory = document.getElementById("memory");
        const memoryBar = document.getElementById("memoryBar");
        const storage = document.getElementById("storage");
        const storageBar = document.getElementById("storageBar");
        const network = document.getElementById("network");

        if (cpu && data.cpu && !data.cpu.error) {
            cpu.textContent = String(data.cpu.usage_percent) + "%";
            if (cpuBar) cpuBar.style.width = String(Math.min(100, Math.max(0, data.cpu.usage_percent))) + "%";
        }

        if (memory && data.ram && !data.ram.error) {
            memory.textContent =
                `${data.ram.used_gb} / ${data.ram.total_gb} GB (${data.ram.usage_percent}%)`;
            if (memoryBar) memoryBar.style.width = `${Math.min(100, Math.max(0, data.ram.usage_percent))}%`;
        }

        if (storage && data.storage && !data.storage.error) {
            storage.textContent =
                `${data.storage.used_gb} / ${data.storage.total_gb} GB (${data.storage.usage_percent}%)`;
            if (storageBar) storageBar.style.width = `${Math.min(100, Math.max(0, data.storage.usage_percent))}%`;
        }

        if (battery && data.battery && data.battery.percentage !== undefined) {
            battery.textContent = String(data.battery.percentage) + "% · " + data.battery.status + " · " + data.battery.temperature + "°C";
        }

        if (network) {
            network.textContent = navigator.onLine ? "Online" : "Offline";
        }

    } catch (error) {
        console.log("NOVA system panel:", error.message);
    }
}

document.getElementById("message").addEventListener("keydown", function(event) {
    if (event.key === "Enter") {
        sendMessage();
    }
});

updateSystemPanels();
setInterval(updateSystemPanels, 5000);

async function showMemories() {
    try {
        const response = await fetch("/memory");
        if (!response.ok) throw new Error("Memory load failed");

        const data = await response.json();

        if (!data.memories.length) {
            addMessage("NOVA", "Abhi meri memory khaali hai.");
            return;
        }

        addMessage("NOVA", "Mujhe ye baatein yaad hain:");

        data.memories.forEach((memory, index) => {
            addMessage("Memory " + (index + 1), memory.content);
        });
    } catch (error) {
        addMessage("NOVA", "Memory load nahi ho paayi.");
    }
}

function openApps() {
    const choice = prompt("NOVA OPEN APPS\n\n1. Settings\n2. Dialer\n3. Camera\n\nNumber enter karein:");
    const actions = {
        "1": "android.settings.SETTINGS",
        "2": "android.intent.action.DIAL",
        "3": "android.media.action.IMAGE_CAPTURE"
    };

    if (!choice) return;

    const action = actions[choice.trim()];
    if (!action) {
        addMessage("NOVA", "Invalid choice.");
        return;
    }

    window.location.href = "intent://#Intent;action=" + action + ";end";
}

window.addEventListener('load', startListening);

async function checkJobStatus() {
  const label = document.getElementById("jobStatusLabel");
  try {
    const res = await fetch("/job-status");
    const data = await res.json();
    const stateText = data.status || data.state || "Idle";
    if (label) label.textContent = String(stateText);
    if (typeof addMessage === "function") {
      addMessage("NOVA", "Job Status: " + JSON.stringify(data));
    }
  } catch (err) {
    if (label) label.textContent = "Error";
    if (typeof addMessage === "function") {
      addMessage("NOVA", "Job status fetch mein dikkat aayi: " + err.message);
    }
  }
}

async function triggerMediaJob() {
  const label = document.getElementById("jobStatusLabel");
  if (label) label.textContent = "Running Media...";
  try {
    const res = await fetch("/media-job", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: "NOVA studio media job" })
    });
    const data = await res.json();
    if (label) label.textContent = data.status || "Queued";
    if (typeof addMessage === "function") {
      addMessage("NOVA", "Media Job Response: " + JSON.stringify(data));
    }
  } catch (err) {
    if (label) label.textContent = "Failed";
    if (typeof addMessage === "function") {
      addMessage("NOVA", "Media job trigger fail hua: " + err.message);
    }
  }
}

async function triggerStoryExport() {
  const label = document.getElementById("jobStatusLabel");
  if (label) label.textContent = "Exporting...";
  try {
    const res = await fetch("/story-export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: "NOVA Episode Export" })
    });
    const data = await res.json();
    if (label) label.textContent = data.status || "Exported";
    if (typeof addMessage === "function") {
      addMessage("NOVA", "Story Export Response: " + JSON.stringify(data));
    }
  } catch (err) {
    if (label) label.textContent = "Failed";
    if (typeof addMessage === "function") {
      addMessage("NOVA", "Story export fail hua: " + err.message);
    }
  }
}

// Clean single chat persistence & deduplication hook (no auto-restore of stale history on load)
(function() {
  const STORAGE_KEY = "nova_chat_history_v1";
  const chatBox = document.getElementById("chat");

  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch (_) {}

  function readList() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed : [];
    } catch (_) {
      return [];
    }
  }

  function writeList(items) {
    try {
      const deduped = [];
      for (const it of items) {
        if (!it || !it.text) continue;
        const prev = deduped[deduped.length - 1];
        if (prev && prev.sender === it.sender && prev.text === it.text) continue;
        deduped.push({ sender: String(it.sender || ""), text: String(it.text) });
      }
      localStorage.setItem(STORAGE_KEY, JSON.stringify(deduped.slice(-100)));
    } catch (_) {}
  }

  if (typeof window.addMessage === "function") {
    const origAdd = window.addMessage;
    let lastSender = null;
    let lastText = null;
    let lastTs = 0;

    window.addMessage = function(sender, text) {
      const s = String(sender || "");
      const t = String(text || "");
      const now = Date.now();
      if (s === lastSender && t === lastText && (now - lastTs) < 800) {
        return;
      }
      lastSender = s;
      lastText = t;
      lastTs = now;

      const list = readList();
      const prev = list[list.length - 1];
      if (!(prev && prev.sender === s && prev.text === t)) {
        list.push({ sender: s, text: t });
        writeList(list);
      }
      origAdd.apply(this, arguments);
      if (chatBox) {
        chatBox.scrollTop = chatBox.scrollHeight;
      }
    };
  }
})();
