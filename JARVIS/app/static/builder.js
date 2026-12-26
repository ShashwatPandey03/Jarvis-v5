(() => {
  const el = (tag, props = {}) => Object.assign(document.createElement(tag), props);
  const post = async (url, body) => {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(typeof d.detail === "string" ? d.detail : "Request failed (" + r.status + ")"); }
    return r;
  };

  // Local / Cloud switch in the top bar
  const sw = el("div", { className: "mode-switch", title: "Choose where the AI runs" });
  const buttons = { local: el("button", { textContent: "💻 Local" }), cloud: el("button", { textContent: "☁️ Cloud AI" }) };
  const paint = (m) => Object.entries(buttons).forEach(([k, b]) => { b.classList.toggle("on", k === m.mode); b.title = k === m.mode ? m.provider + " / " + m.model : ""; });
  Object.entries(buttons).forEach(([mode, b]) => {
    b.onclick = async () => { try { paint(await (await post("/api/mode", { mode })).json()); } catch (e) { say(e.message); switchView("builder"); } };
    sw.append(b);
  });
  document.querySelector(".topbar-right").prepend(sw);
  fetch("/api/mode").then((r) => r.ok && r.json().then(paint)).catch(() => {});

  // Separate "Build from Idea" view
  VIEW_TITLES.builder = "Build from Idea";
  const nav = el("button", { className: "nav-item", id: "nav-builder", innerHTML: '🚀 Build from Idea <span class="nav-badge">NEW</span>' });
  nav.dataset.view = "builder";
  nav.onclick = () => switchView("builder");
  document.getElementById("nav-home").after(nav);
  const view = el("main", { id: "view-builder", className: "view", innerHTML: `<div class="bx">
    <h2>Describe it. Get a project.</h2><p>Write your idea, review the plan, then JARVIS writes every file.</p>
    <div class="bx-card"><textarea id="bx-idea" rows="5" placeholder="Example: a to-do web app with due dates and dark mode"></textarea>
    <input id="bx-stack" placeholder="Tech stack (optional), e.g. Python + FastAPI"><button class="bx-btn" id="bx-plan">1. Plan project</button>
    <button class="bx-btn" id="bx-build" hidden>2. Generate files</button><button class="bx-btn" id="bx-zip" hidden>⬇ Download ZIP</button></div>
    <div class="bx-card"><progress id="bx-bar" value="0" max="1"></progress><p id="bx-status">Waiting for your idea.</p><div id="bx-files"></div></div></div>` });
  document.getElementById("view-home").after(view);

  const q = (id) => document.getElementById("bx-" + id);
  function say(text) { q("status").textContent = text; }
  let idea = "", plan = null, files = {};
  async function run(job) {
    const all = ["plan", "build", "zip"].map(q);
    all.forEach((b) => (b.disabled = true));
    try { await job(); } catch (e) { say("⚠ " + e.message); }
    all.forEach((b) => (b.disabled = false));
  }
  q("plan").onclick = () => run(async () => {
    idea = q("idea").value.trim();
    if (idea.length < 10) return say("Please describe the idea in a little more detail.");
    say("Planning...");
    q("build").hidden = q("zip").hidden = true;
    plan = await (await post("/api/build/plan", { idea, stack: q("stack").value })).json();
    files = {}; q("bar").value = 0;
    q("files").replaceChildren(...plan.files.map((f) => el("p", { textContent: "📄 " + f.path + " — " + f.purpose })));
    q("build").hidden = false;
    say(plan.name + ": " + plan.summary);
  });
  q("build").onclick = () => run(async () => {
    q("files").replaceChildren(); files = {}; q("zip").hidden = true;
    for (const [i, f] of plan.files.entries()) {
      say("Writing " + f.path + " (" + (i + 1) + "/" + plan.files.length + ")");
      const out = await (await post("/api/build/file", { idea, plan, path: f.path, files })).json();
      files[out.path] = out.content;
      const box = el("details");
      box.append(el("summary", { textContent: (out.warning ? "⚠ " : "✅ ") + out.path + " " + out.warning }), el("pre", { textContent: out.content }));
      q("files").append(box);
      q("bar").value = (i + 1) / plan.files.length;
    }
    q("zip").hidden = false;
    say("Project ready. Review the code before running it.");
  });
  q("zip").onclick = () => run(async () => {
    const blob = await (await post("/api/build/zip", { idea, plan, files })).blob();
    el("a", { href: URL.createObjectURL(blob), download: plan.name + ".zip" }).click();
  });
})();
