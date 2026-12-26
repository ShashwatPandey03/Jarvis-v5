(() => {
  const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const history = [];
  const log = el("div", { className: "va-log" });
  const lang = el("select", {}, el("option", { value: "hi-IN", textContent: "Hindi / Hinglish" }), el("option", { value: "en-IN", textContent: "English" }));
  const input = el("input", { placeholder: "Type or press the mic" });
  const mic = el("button", { textContent: "🎙️", title: "Speak" }), stop = el("button", { textContent: "⏹", title: "Stop speaking" });
  const panel = el("div", { className: "va", hidden: true }, el("b", { textContent: "JARVIS Voice" }), lang, log, el("div", { className: "va-row" }, input, mic, stop));
  const orb = el("button", { className: "va-orb", textContent: "🎙️", title: "Voice assistant", onclick: () => (panel.hidden = !panel.hidden) });
  document.body.append(panel, orb);
  const add = (who, text) => { log.append(el("p", { textContent: who + ": " + text })); log.scrollTop = log.scrollHeight; };
  const speak = (text) => {
    if (!window.speechSynthesis) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = /[\u0900-\u097F]/.test(text) ? "hi-IN" : lang.value === "en-IN" ? "en-IN" : "hi-IN";
    speechSynthesis.speak(u);
  };
  // Spoken shortcuts that only navigate; anything else goes to the AI.
  const screens = [["build", /build from idea|project builder/i], ["repo", /repo|report/i], ["doctor", /code doctor/i], ["workbench", /workbench/i], ["models", /models? hub/i]];

  async function ask(text) {
    if (!text.trim()) return;
    add("You", text);
    const hit = /\b(open|show|kholo|dikhao)\b/i.test(text) && screens.find(([, re]) => re.test(text));
    if (hit) {
      const view = hit[0] === "build" ? "builder" : hit[0];
      (document.getElementById("nav-" + view)?.click(), add("JARVIS", "Opened " + view + "."));
      return speak("Done");
    }
    add("JARVIS", "...");
    try {
      const repo = window.jarvisRepo;
      const r = await fetch("/api/voice", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, history, context: repo ? JSON.stringify({ name: repo.name, ...repo.report }).slice(0, 3000) : "" }) });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || "Request failed");
      log.lastChild.textContent = "JARVIS: " + d.reply;
      history.push("User: " + text, "JARVIS: " + d.reply);
      history.splice(0, history.length - 10);
      speak(d.reply);
    } catch (e) { log.lastChild.textContent = "⚠ " + e.message; }
  }
  input.onkeydown = (e) => { if (e.key === "Enter") { ask(input.value); input.value = ""; } };
  stop.onclick = () => window.speechSynthesis?.cancel();
  mic.onclick = () => {
    if (!SR) return add("JARVIS", "This browser has no speech recognition. Use Chrome or Edge, or type.");
    window.speechSynthesis?.cancel();
    const rec = new SR();
    rec.lang = lang.value;
    rec.onstart = () => mic.classList.add("on");
    rec.onend = () => mic.classList.remove("on");
    rec.onerror = (e) => add("JARVIS", "Mic error: " + e.error);
    rec.onresult = (e) => ask(e.results[0][0].transcript);
    rec.start();
  };
})();
