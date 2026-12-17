"use strict";
Object.assign(labels, {
  overview: "New task",
  jobs: "Tasks",
  run: "Task details",
  project: "Project"
});
Object.assign(state, {
  prompt: "",
  tool: "agent",
  runId: "",
  job: null,
  folder: null,
  profile: {},
  github: false
});
const presets = {
  ci: ["flow", "Set up CI", "Create a GitHub Actions workflow from the project manifests."],
  docker: ["box", "Containerize", "Build a Dockerfile and .dockerignore for this application."],
  verify: ["check", "Check code", "Validate syntax and workflow configuration in the indexed files."],
  tests: ["code", "Write tests", "Add regression tests for the main application behavior and one failure case."],
};
const repositoryName = r => r.url ? r.repository.split("/").pop() : r.repository;
const promptPage = () => `<div class="launch">
  <div class="signal" aria-hidden="true"><canvas id="wave"></canvas></div>
  <h1>What should we <em>build?</em></h1>
  <p>${state.repo?"Describe a change or choose a task for your project.":"Connect a project to edit code, write tests or fix CI."}</p>
  <form id="task-run" class="taskbox">
    <textarea rows="3" required maxlength="2400" minlength="3" name="prompt" aria-label="Task for NexPilot" placeholder="Describe a feature, fix a bug, or automate your CI…" ${state.tool!=="agent"?"readonly":""}>${esc(state.prompt)}</textarea>
    <div class="toolbar">
      ${btn("connect",state.repo?repositoryName(state.repo):"Connect project",state.repo?"branch":"plus","attach")}
      ${state.tool==="agent"?btn("settings",state.useModel?"AI mode":"Local mode","spark","mode"):btn("reset-tool",presets[state.tool][1],"close","mode")}
      <span class="spacer"></span>
      <button class="primary launch-send" title="Run task (Ctrl + Enter)">Run task ${icon("up")}</button>
    </div>
    <div class="error" role="status"></div>
  </form>
  <div class="shortcuts">${Object.entries(presets).map(([key,[ic,label]])=>`<button data-action="preset" data-value="${key}">${icon(ic)}<span>${esc(label)}</span>${icon("out")}</button>`).join("")}</div>
  ${state.repo?`<div class="project-line">${icon("repo")} <b>${esc(repositoryName(state.repo))}</b> · ${state.repo.file_count} files <a href="#project">Project details ${icon("arrow")}</a></div>`:""}
  <div id="recents"></div>
</div>`;

function connect(value = "") {
  dialog(state.repo ? "Switch project" : "Connect a project", `
    <form id="connect">
      <label>GitHub repository<input name="url" required placeholder="owner/repository or https://github.com/…" value="${esc(value)}" autofocus></label>
      <p>${state.github?"Your connected GitHub account can read the projects you granted access to.":"Use a public repository or connect your GitHub account for private access."}</p>
      ${state.github?'<label class="check"><input type="checkbox" name="auth" checked> Use my GitHub account</label>':btn("github","Connect GitHub account","branch","text")}
      <div class="error"></div>
      <button class="primary wide">Open repository ${icon("arrow")}</button>
    </form>
    <hr>
    ${btn("folder","Choose project folder","folder","btn wide")}
    <input id="folder-upload" type="file" webkitdirectory multiple hidden>
    ${window.showDirectoryPicker?btn("upload-folder","Upload a read-only copy","folder","text"):""}
    <p>Review the selected text files before uploading them. The agent works on a copy.</p>
    ${state.repo?btn("detach","Disconnect this project","close","text"):""}`);
  $("#folder-upload").addEventListener("change", async e => {
    const files = [...e.target.files];
    e.target.value = "";
    if (!files.length) return;
    try { await collectFiles(files, null); }
    catch (err) { toast(err.message); }
  });
}

function eligible(path) {
  if (!/^[\w./@+-]{1,250}$/.test(path) || /secret|credentials?|private|password|tokens?|\.min\./i.test(path))
    return false;
  if (path === ".dockerignore" || path === ".gitignore") return true;
  if (path.split("/").some(p => !p || (p.startsWith(".") && p !== ".github") ||
      /^(vendor|node_modules|dist|build|target|out|venv|__pycache__|coverage|generated|migrations|fixtures)$/.test(
        p))) return false;
  return /(?:\.(py|js|jsx|ts|tsx|html|css|sh|tf|vue|go|rs|rb|java|cs|kt|cpp|c|md|mdx|rst|yml|yaml|php|swift)|(?:^|\/)(package\.json|pyproject\.toml|requirements\.txt|cargo\.toml|go\.mod|gemfile|pom\.xml|composer\.json|build\.gradle|tsconfig\.json|dockerfile|pytest\.ini|makefile|procfile|readme))$/i
    .test(path);
}

async function pickFolder() {
  if (!window.showDirectoryPicker) return $("#folder-upload").click();
  let folder;
  try {
    folder = await window.showDirectoryPicker({
      mode: "read"
    });
  } catch (e) {
    if (e.name !== "AbortError") $("#folder-upload").click();
    return;
  }
  const items = [];
  let skipped = 0;
  async function visit(dir, base = "") {
    for await (const [name, handle] of dir.entries()) {
      const path = base + name;
      if (items.length >= 5000) return;
      try {
        if (handle.kind === "directory" && eligible(path + "/index.py")) await visit(handle, path + "/");
        if (handle.kind === "file" && (eligible(path) || path === "package-lock.json")) {
          items.push({file: await handle.getFile(), path});
        }
      } catch { skipped++; }
    }
  }
  try { await visit(folder); }
  catch { throw Error("Couldn’t read this folder. Try uploading a read-only copy."); }
  await collectFiles(items, folder, skipped);
}

async function collectFiles(items, folder, skipped = 0) {
  const name = folder?.name || items[0]?.webkitRelativePath.split("/")[0] || "Folder";
  const pending = {};
  const hasLockfile = items.some(item => (item.path || item.webkitRelativePath.split("/").slice(1).join("/")) ===
    "package-lock.json");
  let size = 0;
  for (const item of items) {
    const file = item.file || item,
      path = item.path || file.webkitRelativePath.split("/").slice(1).join("/");
    if (Object.keys(pending).length >= 150) break;
    if (!eligible(path) || file.size > 49152 || !file.size) continue;
    let value;
    try { value = await file.text(); } catch { skipped++; continue; }
    if (value.split("\n").some(s => s.length > 2000) ||
      /[\x00\ufffd]|-----BEGIN [A-Z ]*PRIVATE KEY|(?:gh[pousr]_|github_pat_|sk-|nvapi-|gsk_|AIza)[\w-]{16,}|(?:password|secret|api[_-]?key|token)['"]?\s*[:=]\s*['"]?[\w+/=-]{8,}/i
      .test(value)) continue;
    const count = new Blob([JSON.stringify(path), JSON.stringify(value)]).size + 2;
    if (size + count > 1850000) continue;
    size += count;
    pending[path] = value;
  }
  const keys = Object.keys(pending);
  dialog("Review folder upload",
    `<p>${esc(name)} · ${keys.length} eligible text files selected for review. Uncheck anything sensitive. Up to 150 small text files are sent to this server.${hasLockfile?" Detected an npm lockfile. Its contents stay local.":""}</p>
    ${skipped ? warn(`Skipped ${skipped} unreadable items.`) : ""}
    ${keys.length ? "" : warn("No supported text files found. Select another folder with small, readable source files.")}
    <div class="folder-list">${keys.map((path,i)=>`<label class="check"><input type="checkbox" value="${i}" checked>${esc(path)}</label>`).join("")}</div>
    <p id="folder-error" role="alert"></p><button id="open-folder" class="primary wide" ${keys.length?"":"disabled"}>Connect folder</button>`
    );
  $("#open-folder").onclick = async e => {
    const button = e.currentTarget;
    const files = Object.fromEntries([...modal.querySelectorAll("input:checked")].map(el => [keys[el.value],
      pending[keys[el.value]]
    ]));
    const status = $("#folder-error");
    if (!Object.keys(files).length) {
      status.textContent = "Select at least one file to connect.";
      return;
    }
    button.disabled = true;
    status.textContent = "Indexing selected files…";
    try {
      const report = await api("repositories/folder", {
        name,
        files,
        has_npm_lock: hasLockfile
      });
      if (button.isConnected) await openRepo("", true, "", report, folder);
    } catch (err) {
      button.disabled = false;
      status.textContent = err.message;
    }
  };
}

async function github() {
  const status = await api("settings/github").catch(() => ({
    connected: true
  }));
  dialog("GitHub connection", `<form id="github-key">
    <p>${status.connected?"Connected to GitHub. Replace or remove the current token below.":"Use a fine-grained personal access token scoped to the repositories you want to work on."}</p>
    <p>Read access opens private code. Publishing needs Contents and Pull requests write access. Workflow edits also need Workflows write access. Use Actions write only for CI retries.</p>
    <label>GitHub token<input type="password" autocomplete="new-password" required name="credential" minlength="16" maxlength="255"></label>
    <div class="error"></div>
    <button class="primary wide">Verify and connect</button>
    ${status.connected?btn("disconnect-github","Remove token","close","btn wide"):""}
  </form>`);
}

async function members() {
  const items = await api("members");
  dialog("Workspace access",
    `<p>Each person gets a separate workspace. Give them the username <b>nexpilot</b> and their individual password over a private channel.</p>
    <form id="invite"><label>Member name<input required name="member" maxlength="48" minlength="2"></label><div class="error"></div>
      <button class="primary wide">Create access key</button></form>
    <div id="members">${items.map(m=>`<div class="row"><span>${esc(m.name)}</span>${btn("revoke","Revoke","close","text",m.id)}</div>`).join("")}</div>`
    );
}

let poller;
async function showJobs(compact) {
  const el = $(compact ? "#recents" : "#job-list");
  if (!el) return;
  try {
    const jobs = await api("jobs");
    if (!el.isConnected) return;
    if (!jobs.length) {
      el.innerHTML = compact ? "" : emptyList("list", "No tasks yet",
        "Start a task to review its progress, checks and file changes here.",
        '<a class="btn" href="#plan">Start with a plan</a>');
      return;
    }
    el.innerHTML = (compact ? '<h3>Recent tasks</h3>' : '') + jobs.slice(0, compact ? 3 : 18).map(j => `<button class="job-row" data-action="job" data-value="${j.id}">
      ${icon("terminal")}<span><b>${esc(j.task)}</b><small>${esc(j.repository.split("/").pop())} · ${when(j.created_at)}</small></span>
      <span class="tag">${esc(j.status)}</span>${icon("right")}</button>`).join("");
    if (jobs.some(j => ["running", "publishing"].includes(j.status))) poller = setTimeout(() => showJobs(
      compact), 2200);
  } catch (e) {
    el.innerHTML = warn(e.message) + btn("reload-page", "Retry", "refresh");
  }
}

function selectJob(id) {
  state.runId = id;
  state.job = null;
  tabStore.setItem("run-id", id);
  go("run");
}

async function loadJob() {
  const id = state.runId || tabStore.getItem("run-id");
  const el = $("#task-detail");
  if (!id || !/^[a-f0-9]{32}$/.test(id)) return go("jobs");
  try {
    const j = await api("jobs/" + id);
    if (!el?.isConnected) return;
    state.job = j;
    const pending = ["running", "publishing"].includes(j.status);
    const canPublish = j.status === "review" && j.remote;
    const canWrite = j.status === "review" && !j.remote && state.folder && state.repo?.snapshot_id === j
      .snapshot_id;
    el.innerHTML = title(j.task, j.repository.split("/").pop() + " · " + j.revision.slice(0, 8), btn("new",
        "New task", "plus")) +
      `<section class="card"><div class="row"><h2>${icon("terminal")} Execution log</h2><span class="tag ${pending?"working":""}">${esc(j.status)}</span></div>
        <ol class="log">${j.events.map(item=>`<li>${esc(item)}</li>`).join("")}</ol>
        ${j.status==="running"?btn("cancel-job","Stop task","close"):""}
        ${j.checks.length?`<h3>Validation</h3>${list(j.checks)}<small>Static checks only. Run the project’s test suite before merging.</small>`:""}
        ${j.status==="failed"?btn("repeat","Revise task","refresh"):""}</section>
        ${j.changes.map(c=>`<section class="result card"><div class="row"><h2>${icon("diff")}${esc(c.path)}</h2><span class="tag">${c.created?"New":"Modified"}</span></div>
        <pre class="diff">${c.patch.split("\n").map(l=>`<span class="${l.startsWith("+")?"added":l.startsWith("-")?"removed":""}">${esc(l)}</span>`).join("\n")}</pre></section>`).join("")}
        ${j.branch?`<p class="branch-note">Review branch · ${esc(j.branch)}</p>`:""}
        ${j.pull_request?`<section class="result card"><div class="row">${link(j.pull_request,"Open draft pull request")}
          ${btn("pr-checks","Refresh CI","refresh")}</div><div id="pr-checks" role="status"></div></section>`:""}
        ${j.changes.length?`<div class="actions">
        ${canPublish?btn(state.github?"publish":"github",state.github?"Review and open PR":"Connect GitHub to publish","branch","primary"):""}
        ${canWrite?btn("write","Apply to folder","folder","primary"):""}
        ${btn("download-job","Download patch","download")}</div>`:""}
        <div id="job-error"></div>`;
    if (j.pull_request) await showChecks(j);
    if (pending) poller = setTimeout(loadJob, 1450);
  } catch (e) {
    el.innerHTML = warn(e.message) + btn("new", "New task", "plus");
  }
}

async function showChecks(job) {
  const target = $("#pr-checks");
  if (!target) return;
  target.textContent = "Reading GitHub Actions…";
  try {
    const rows = await api("jobs/" + job.id + "/ci");
    target.innerHTML = rows.length ? rows.map(row =>
        `<div class="row run">${link(row.url,row.name)}<span class="tag">${esc(row.status)}</span></div>`).join(
        "") :
      note("GitHub has no workflow runs for this commit yet.");
  } catch (e) {
    target.innerHTML = warn(e.message);
  }
}

async function startTask() {
  if (!state.repo) return connect();
  if (state.tool === "agent" && !state.useModel) return settings("",
    "Enable AI mode to run a custom task. The CI, container and code checks also work in local mode.");
  const job = await api("jobs", {
    snapshot_id: state.repo.snapshot_id,
    task: state.prompt,
    tool: state.tool,
    provider: state.tool === "agent" ? state.provider : null
  });
  selectJob(job.id);
}

function clearProject() {
  requestId++;
  tabStore.removeItem("source");
  tabStore.removeItem("checklist");
  state.repo = state.folder = state.original = state.draft = state.proposal = null;
  state.plan = state.answer = null;
  state.task = state.question = state.context = state.instruction = "";
  state.done.clear();
  state.path = state.prompt = "";
  state.tool = "agent";
}

async function writeToFolder(j) {
  const folder = state.folder;
  if (!folder || j.remote || j.status !== "review" || j.snapshot_id !== state.repo?.snapshot_id)
    throw Error("Reopen the matching project before applying changes.");
  if (!confirm(
      `Apply ${j.changes.length} reviewed changes to ${folder.name}? Existing files will be overwritten after checking the original contents.`
      )) return;
  if (await folder.requestPermission({
      mode: "readwrite"
    }) !== "granted") throw Error("Write permission was not granted.");
  async function target(path, create) {
    const parts = path.split("/");
    if (parts.some(p => !p || p === "." || p === ".." || p.includes("\\"))) throw Error("Invalid file path.");
    const file = parts.pop();
    let dir = folder;
    for (const part of parts) dir = await dir.getDirectoryHandle(part, {
      create
    });
    return dir.getFileHandle(file, {
      create
    });
  }
  async function verify(c) {
    let file;
    try {
      file = await (await target(c.path, false)).getFile();
    } catch (e) {
      if (e.name === "NotFoundError" && c.created) return;
      throw e;
    }
    if (c.created) throw Error(c.path + " already exists.");
    const source = await file.text();
    const data = new TextEncoder().encode(source.replaceAll("\r\n", "\n"));
    const hash = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", data)), n => n.toString(16)
      .padStart(2, "0")).join("");
    if (c.before_hash !== hash) throw Error(c.path + " changed since import. Reopen the folder.");
    return source.includes("\r\n");
  }
  for (const change of j.changes) await verify(change);
  const written = [];
  try {
    for (const c of j.changes) {
      const useCRLF = await verify(c);
      const stream = await (await target(c.path, true)).createWritable();
      try {
        await stream.write(useCRLF ? c.content.replaceAll("\n", "\r\n") : c.content);
        await stream.close();
      } catch (e) {
        await stream.abort().catch(() => {});
        throw e;
      }
      written.push(c.path);
    }
    if (state.repo?.snapshot_id === j.snapshot_id) {
      clearProject();
      $("#switch").innerHTML = icon("repo") + "<strong>Connect project</strong>" + icon("arrows");
    }
    const message = "Applied to the folder. Reconnect to read the updated files.";
    if (state.page === "run" && state.job?.id === j.id) {
      await loadJob();
      if ($("#job-error")) $("#job-error").innerHTML = note(message) + btn("connect","Reconnect","folder");
    } else {
      render();
      toast(message);
    }
  } catch (e) {
    throw Error(e.message + (written.length ? " Files already written — " + written.join(", ") : ""));
  }
}

const mobileRail = matchMedia("(max-width: 800px)");

function updateRail() {
  const visible = mobileRail.matches ? document.body.classList.contains("menu") :
    !document.body.classList.contains("collapsed");
  $("header [data-action=menu]").setAttribute("aria-expanded", String(visible));
  $("#body").inert = $("#nex-assistant").inert = mobileRail.matches && visible;
}

mobileRail.addEventListener("change", () => {
  document.body.classList.remove("menu");
  updateRail();
});

function emptyList(symbol, heading, explanation, action) {
  return `<div class="blank">${icon(symbol)}<h2>${esc(heading)}</h2>
    <p>${esc(explanation)}</p>${action}</div>`;
}

function emptyProject(page) {
  const [symbol, message] = {
    files: ["folder", "Search project paths and inspect indexed source files."],
    changes: ["diff", "Edit a file and review its patch before saving changes."],
    runs: ["flow", "Connect a GitHub repository to inspect workflows and retry failed jobs."],
    project: ["repo", "See the project’s languages, entry points and delivery checks."]
  }[page];
  return title(labels[page], message) +
    `<section class="card">${emptyList(symbol,"No project connected",
      page==="runs"?"Use a repository with GitHub Actions enabled.":"Choose a GitHub repository or a local folder.",
      btn("connect","Connect project","plus","primary"))}</section>`;
}

function pageContent(page, r) {
  switch (page) {
    case "overview": return promptPage();
    case "jobs":
      return title("Tasks", "Track runs and review changes for up to 30 minutes.",
        btn("new","New task","plus","primary")) +
        '<section id="job-list" class="card" aria-live="polite">Loading tasks…</section>';
    case "run": return '<div id="task-detail">Reading task…</div>';
    case "activity":
      return title("Activity", "Recent project events, questions and plans.",
        btn("clear","Clear activity","history")) +
        '<section id="events" class="card" aria-live="polite">Loading activity…</section>';
    case "ask": return answers();
    case "plan": return planner();
  }
  if (!r) return emptyProject(page);
  if (page === "project") {
    return title(repositoryName(r), (r.default_branch || "Folder") + " · " + r.revision.slice(0, 8),
      btn(r.url ? "refresh" : "connect", r.url ? "Refresh" : "Reconnect", "refresh")) +
      r.limitations.map(warn).join("") + `<div class="columns">${checks(r)}${breakdown(r)}</div>`;
  }
  return ({files, runs, changes})[page](r);
}

let stopWave;
function render() {
  clearTimeout(poller);
  stopWave?.();
  stopWave = null;
  const hash = location.hash.slice(1);
  const page = state.page = Object.hasOwn(labels, hash) ? hash : "overview";
  document.body.classList.remove("menu");
  updateRail();
  for (const a of document.querySelectorAll("nav a")) {
    if (a.hash === "#" + (page === "run" ? "jobs" : page)) a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
  $("#crumb").textContent = labels[page];
  $("#switch").innerHTML = icon("repo") + "<strong>" +
    esc(state.repo ? repositoryName(state.repo) : "Connect project") + "</strong>" + icon("arrows");
  document.title = labels[page] + " · NexPilot";
  main.classList.toggle("home", page === "overview");
  main.dataset.page = page;
  main.innerHTML = pageContent(page, state.repo);
  document.querySelectorAll("[data-size]").forEach(el => el.style.flex = el.dataset.size);
  if (page === "changes" && $("#code") && state.draft === null) loadDraft();
  if (page === "activity") historyPage();
  if (page === "jobs" || page === "overview") showJobs(page === "overview");
  if (page === "run") loadJob();
  window.scrollTo(0, 0);
  if (page === "overview" && typeof startWave === "function") stopWave = startWave($("#wave"));
}

function newTask(task = "", tool = "agent") {
  state.prompt = task;
  state.tool = tool;
  go("overview");
  requestAnimationFrame(() => $("#task-run textarea")?.focus());
}

async function actionFor(action, value, el) {
  const j = state.job;
  switch (action) {
    case "new":
      return newTask();
    case "job":
      return selectJob(value);
    case "preset":
      newTask(presets[value][2], value === "tests" ? "agent" : value);
      if (!state.repo) return connect();
      return;
    case "reset-tool":
      return newTask();
    case "folder":
      return pickFolder();
    case "upload-folder":
      return $("#folder-upload").click();
    case "github":
      return github();
    case "members":
      return members();
    case "revoke":
      if (!confirm("Revoke this workspace key?")) return;
      await api("members/" + value, null, "DELETE");
      return members();
    case "disconnect-github":
      if (!confirm("Remove this GitHub connection?")) return;
      await api("settings/github", null, "DELETE");
      state.github = false;
      modal.close();
      render();
      return;
    case "detach":
      if (!mayDiscard()) return;
      clearProject();
      modal.close();
      return newTask();
    case "cancel-job":
      await api("jobs/" + j.id + "/cancel", {});
      return loadJob();
    case "repeat":
      if (state.repo?.snapshot_id !== j.snapshot_id) {
        const old = await api("repositories/" + j.snapshot_id);
        await openRepo(old.url || "", true, "", old);
        if (state.repo?.snapshot_id !== j.snapshot_id) return;
      }
      return newTask(j.task);
    case "download-job":
      return download("nexpilot-" + j.id.slice(0, 8) + ".patch", j.changes.map(c => c.patch).join(""));
    case "write":
      el.disabled = true;
      try {
        return await writeToFolder(j);
      } finally {
        el.disabled = false;
      }
    case "pr-checks":
      return showChecks(j);
    case "publish":
      if (!confirm(
          `Publish ${j.changes.length} reviewed file(s) to a NEW branch on ${j.repository} and open a draft pull request? This may trigger CI. Nothing will be merged.`
          )) return;
      el.disabled = true;
      el.textContent = "Publishing…";
      try {
        await api("jobs/" + j.id + "/publish", {
          confirm: true,
          digest: j.digest
        });
        await loadJob();
      } catch (err) {
        await loadJob();
        if ($("#job-error")) $("#job-error").innerHTML = warn(err.message);
      }
      return;
    case "retry-ci": {
      const run = state.repo.runs[value];
      if (!state.github) return github();
      if (!confirm(
          `Rerun failed jobs in ${run.name} #${run.number} on ${state.repo.repository}? This can consume Actions minutes and repeat deployment steps.`
          )) return;
      el.disabled = true;
      try {
        await api("ci/retry", {
          snapshot_id: state.repo.snapshot_id,
          run_id: Number(run.url.split("/").pop()),
          confirm: true
        });
        run.status = "queued";
        render();
        toast("GitHub accepted the retry.");
      } finally {
        el.disabled = false;
      }
      return;
    }
  }
}

async function boot() {
  try {
    state.profile = await api("workspace");
    $("#workspace-name").textContent = state.profile.name;
    if (tabStore.getItem("profile") !== state.profile.id) {
      ["source", "checklist", "ai-provider", "run-id"].forEach(k => tabStore.removeItem(k));
      tabStore.setItem("profile", state.profile.id);
    }
    state.health = await api("health");
    $("#health").className = "online";
    $("#health").textContent = "Online";
    $("#version").textContent = "NexPilot v" + state.health.version;
    try {
      state.github = (await api("settings/github")).connected;
    } catch {
      state.github = false;
      toast("Reconnect your GitHub account in Settings.");
    }
    const active = tabStore.getItem("ai-provider") ?? state.profile.default_provider;
    if (active) {
      const ready = (await api("settings/providers")).filter(p => p.source !== "none");
      const selected = ready.find(p => p.id === active) || ready.filter(p => p.fallback_rank)
        .sort((a, b) => a.fallback_rank - b.fallback_rank)[0];
      state.provider = selected?.id || "";
      state.useModel = Boolean(selected);
    }
    const saved = tabStore.read("source");
    if (saved?.id && /^[a-f0-9]{32}$/.test(saved.id)) {
      try {
        await openRepo(saved.url, saved.index, saved.id);
        return;
      } catch {
        tabStore.removeItem("source");
        toast("The project snapshot expired. Reconnect to continue.");
      }
    }
    restoreChecklist(null);
    render();
  } catch (err) {
    $("#health").className = "";
    $("#health").textContent = "Unavailable";
    main.innerHTML = warn(err.message) + btn("retry", "Retry", "refresh");
  }
}
document.addEventListener("keydown", e => {
  if (modal.open) return;
  if (e.altKey && e.key.toLowerCase() === "n") {
    e.preventDefault();
    newTask();
  }
  if (e.target.name === "prompt" && e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    e.target.form.requestSubmit();
  }
});
document.addEventListener("pointermove", e => {
  const card = e.target.closest(".shortcuts button,.taskbox");
  if (!card) return;
  const rect = card.getBoundingClientRect();
  card.style.setProperty("--x", (e.clientX - rect.left) + "px");
  card.style.setProperty("--y", (e.clientY - rect.top) + "px");
});
boot();
