(() => {
  const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
  const get = async (url) => {
    const r = await fetch(url), d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.detail || "Request failed (" + r.status + ")");
    return d;
  };
  VIEW_TITLES.repo = "Repository Explorer";
  const nav = el("button", { className: "nav-item", id: "nav-repo" }, "📁 Repo Explorer");
  nav.dataset.view = "repo";
  document.getElementById("nav-projects").after(nav);
  const pick = el("select"), tabs = el("span"), info = el("p"), side = el("div", { className: "rp-box" }), main = el("div", { className: "rp-box" });
  const view = el("main", { id: "view-repo", className: "view" },
    el("div", { className: "rp" }, el("div", { className: "rp-bar" }, pick, tabs), info, el("div", { className: "rp-grid" }, side, main)));
  document.getElementById("view-home").after(view);
  let repo = null;
  const sev = { high: "🔴", medium: "🟠", low: "🔵" };

  async function openFile(path, line) {
    try {
      const f = await get(`/api/repo/${repo.id}/file?path=${encodeURIComponent(path)}`);
      const bad = new Map(repo.problems.filter((p) => p.path === path).map((p) => [p.line, p.title]));
      main.replaceChildren(el("h3", { textContent: path }), ...f.content.split("\n").map((t, i) =>
        el("div", { className: "rp-line" + (bad.has(i + 1) ? " bad" : ""), title: bad.get(i + 1) || "" }, el("b", { textContent: i + 1 }), el("span", { textContent: t }))));
      if (line) main.children[line]?.scrollIntoView({ block: "center" });
    } catch (e) { main.textContent = "⚠ " + e.message; }
  }

  function tree() {
    const dirs = { "": side };
    side.replaceChildren();
    for (const path of repo.files) {
      const parts = path.split("/"), name = parts.pop();
      let key = "";
      for (const part of parts) {
        const next = key + part + "/";
        if (!dirs[next]) { dirs[next] = el("details", {}, el("summary", { textContent: "📁 " + part })); dirs[key].append(dirs[next]); }
        key = next;
      }
      const count = repo.problems.filter((p) => p.path === path).length;
      dirs[key].append(el("button", { className: "rp-row", textContent: "📄 " + name + (count ? `  (${count} ⚠)` : ""), onclick: () => openFile(path) }));
    }
  }

  const bars = (title, rows) => {
    const max = Math.max(1, ...rows.map((r) => r[1]));
    return el("div", { className: "bi" }, el("h4", { textContent: title }), ...(rows.length ? rows.map(([name, v]) =>
      el("div", { className: "bi-row" }, el("span", { textContent: name }), el("i", { style: `width:${(v * 100) / max}%` }), el("b", { textContent: v }))) : [el("p", { textContent: "Nothing found" })]));
  };
  function report() {
    const r = repo.report, h = r.levels.high || 0, m = r.levels.medium || 0, l = r.levels.low || 0, all = h + m + l || 1;
    const kpi = (label, value) => el("div", { className: "bi" }, el("small", { textContent: label }), el("strong", { textContent: value }));
    const donut = el("div", { className: "bi-donut" });
    donut.style.background = `conic-gradient(#f87171 0 ${(h * 100) / all}%,#fb923c 0 ${((h + m) * 100) / all}%,#60a5fa 0 ${h + m + l ? 100 : 0}%,#475569 0)`;
    main.replaceChildren(
      el("div", { className: "bi-grid" }, kpi("Health score", r.score + "/100"), kpi("Findings", h + m + l), kpi("Security threats", r.threats), kpi("Files", repo.files.length)),
      el("div", { className: "bi-grid wide" },
        el("div", { className: "bi" }, el("h4", { textContent: "Severity" }), donut, el("p", { textContent: `🔴 ${h} high · 🟠 ${m} medium · 🔵 ${l} low` })),
        bars("Problem types", r.types), bars("Riskiest files", r.hot), bars("Languages %", repo.languages.map((x) => [x.name, x.percent])),
        el("div", { className: "bi" }, el("h4", { textContent: "What is missing" }), ...(r.missing.length ? r.missing : ["Nothing from the basic checklist"]).map((x) => el("p", { textContent: "• " + x })))),
      el("small", { textContent: "Pattern-based scan: findings need human review, and a clean score does not prove the code is safe." }));
  }

  const show = {
    Report: report,
    Code: () => main.replaceChildren(el("h3", { textContent: "README" }), el("pre", { textContent: repo.readme || "No README in this repository." })),
    Problems: () => main.replaceChildren(el("p", { textContent: "Quick static scan. These are hints to review, not a full audit." }),
      ...repo.problems.map((p) => el("button", { className: "rp-row", textContent: `${sev[p.level]} ${p.title} — ${p.path}:${p.line}`, onclick: () => openFile(p.path, p.line) }))),
    Issues: async () => {
      const id = repo.id;
      main.textContent = "Loading GitHub issues...";
      try {
        const { issues } = await get(`/api/repo/${id}/issues`);
        if (repo.id !== id) return;
        if (!issues.length) { main.textContent = "No open issues found."; return; }
        main.replaceChildren(...issues.map((i) => el("details", {},
          el("summary", { textContent: `#${i.number} ${i.title} ${i.labels.map((l) => "[" + l + "]").join(" ")}` }),
          el("pre", { textContent: i.body || "No description." }),
          el("button", { textContent: "🛠 Fix with JARVIS", onclick: async () => {
            state.projectId = id;
            switchView("workbench");
            await loadWorkbenchInit();
            document.getElementById("wb-project").value = id;
            document.getElementById("wb-project").dispatchEvent(new Event("change"));
            document.getElementById("wb-issue").value = `#${i.number} ${i.title}\n${i.body}`;
          } }))));
      } catch (e) { main.textContent = "⚠ " + e.message; }
    },
  };

  function tab(name) {
    [...tabs.children].forEach((b) => b.classList.toggle("on", b.dataset.t === name));
    show[name]();
  }

  async function load(id) {
    info.textContent = "Loading...";
    tabs.replaceChildren(); side.replaceChildren(); main.replaceChildren();
    try {
      repo = await get("/api/repo/" + id);
      info.textContent = `${repo.origin || repo.name} · ${repo.files.length} files · ${repo.languages.map((l) => l.name + " " + l.percent + "%").join(", ")} · ${repo.has_tests ? "tests found" : "⚠ no tests found"}`;
      for (const [name, label] of [["Report", "📊 Report"], ["Code", "Code"], ["Problems", `Problems (${repo.problems.length})`], ["Issues", "GitHub Issues"]]) {
        const b = el("button", { textContent: label, onclick: () => tab(name) });
        b.dataset.t = name; tabs.append(b);
      }
      tree(); tab("Report"); window.jarvisRepo = repo;
    } catch (e) { info.textContent = "⚠ " + e.message; }
  }

  async function list(selected) {
    try {
      const { projects } = await get("/api/projects");
      pick.replaceChildren(...projects.filter((p) => p.id !== "sample").map((p) => el("option", { value: p.id, textContent: p.origin || p.name })));
      if (selected) pick.value = selected;
      if (pick.value) load(pick.value);
      else info.textContent = "No repository yet. Import one from GitHub in Projects.";
    } catch (e) { info.textContent = "⚠ " + e.message; }
  }
  pick.onchange = () => load(pick.value);
  nav.onclick = () => { switchView("repo"); list(pick.value); };
  window.openRepo = (id) => { switchView("repo"); list(id); };
})();
