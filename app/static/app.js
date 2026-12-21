"use strict";
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c =>
  ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  } [c]));
const icons = {
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  spark: "M11 3Q12 11 20 12Q12 13 11 21Q10 13 2 12Q10 11 11 3ZM19 2v5m-2.5-2.5h5",
  list: "M9 5h12M9 12h12M9 19h12M2 5l1.5 1.5L6 4M2 12l1.5 1.5L6 11M2 19l1.5 1.5L6 18",
  diff: "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM9 9h6m-3-3v6m-3 4h6",
  folder: "M3 7V5q0-2 2-2h5l2 3h7q2 0 2 2v10q0 2-2 2H5q-2 0-2-2V7ZM3 9h18",
  flow: "M8 5.5a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM22 18.5a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM5 9v6q0 3.5 4 3.5h7M9 5.5h9M19 3l2.5 2.5L19 8",
  history: "M3 4v5h5M3 9a9 9 0 1 1 1 8m8-10v5l3 2",
  settings: "M9 4l1-2h4l1 2 2 1 2-.3 2 3.5-1.4 2v3.5L21 16l-2 3.3-2-.3-2 1-1 2h-4l-1-2-2-1-2 .3L3 16l1.4-2V10L3 8l2-3.3 2 .3zM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  book: "M3 5q5-2 9 1 4-3 9-1v15q-5-2-9 1-4-3-9-1zM12 6v15",
  terminal: "M4 4h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2ZM6 9l3 3-3 3m6 0h5",
  panel: "M4 4h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2ZM9 4v16",
  right: "M9 6l6 6-6 6",
  down: "M6 9l6 6 6-6",
  out: "M6 18 18 6M7 6h11v11",
  repo: "M4 18V5q0-2 2-2h13v13H6q-2 0-2 2t2 2h2m9 0h2v-4M8 7h6m-3 12v3l2-1 2 1v-3",
  arrows: "m8 9 4-4 4 4m-8 6 4 4 4-4",
  refresh: "M21 4v6h-6M3 20v-6h6M21 10A9 9 0 0 0 4 8m-1 6a9 9 0 0 0 17 2",
  check: "M5 12l4 4L19 6",
  close: "M6 6l12 12M6 18 18 6",
  up: "M12 20V4M5 11l7-7 7 7",
  file: "M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h5",
  branch: "M6 3v12m0 0a3 3 0 1 0 .1 0m3 2q9 0 9-8m0 0a3 3 0 1 0-.1 0",
  shield: "M12 2 3 6v6q0 6 9 10 9-4 9-10V6zM8 12l3 3 5-6",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  code: "M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
  arrow: "M3 12h17m-6-6 6 6-6 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  copy: "M9 9h12v12H9zM5 15H3V3h12v2",
  plus: "M12 5v14M5 12h14",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  box: "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5m-9 5v10",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0m-2 6 5 5"
};
const icon = name => `<svg aria-hidden="true" class="i" viewBox="0 0 24 24"><path d="${icons[name]}"/></svg>`;
document.querySelectorAll("[data-icon]").forEach(el => el.insertAdjacentHTML("afterbegin", icon(el.dataset
  .icon)));
const main = $("#main"),
  modal = $("#modal");
const state = {
  repo: null,
  health: {},
  useModel: false,
  provider: "",
  question: "",
  task: "",
  chat: null,
  context: "",
  answer: null,
  plan: null,
  done: new Set(),
  path: "",
  original: null,
  draft: null,
  proposal: null,
  instruction: "",
  page: "overview"
};
const labels = {
  overview: "Overview",
  ask: "Ask codebase",
  plan: "Planner",
  changes: "Changes",
  files: "File explorer",
  runs: "CI runs",
  activity: "Activity"
};
const btn = (action, label, ico, cls = "btn", data = "") =>
  `<button type="button" class="${cls}" data-action="${action}" data-value="${esc(data)}">${ico?icon(ico):""}${esc(label)}</button>`;
const link = (url, text) =>
  `<a class="external" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)} ${icon("out")}</a>`;
const warn = text => text ? `<p class="warning" role="alert">${esc(text)}</p>` : "";
const note = text => `<p class="muted">${esc(text)}</p>`;
const list = items => `<ul>${items.map(x=>`<li>${esc(x)}</li>`).join("")}</ul>`;
const title = (name, sub, action = "") =>
  `<div class="title"><div><h1>${esc(name)}</h1>${note(sub)}</div>${action}</div>`;
const when = value => new Date(value.match(/Z|[+-]\d\d:\d\d$/) ? value : value + "Z").toLocaleString();
let toastTimer, requestId = 0;

// Browser privacy modes and full storage must not disable navigation.
const memory = new Map();
const tabStore = {
  getItem(key) {
    if (memory.has(key)) return memory.get(key);
    try { return sessionStorage.getItem(key); } catch { return null; }
  },
  setItem(key, value) {
    memory.set(key, value);
    try { sessionStorage.setItem(key, value); } catch { /* use this tab's memory */ }
  },
  removeItem(key) {
    memory.set(key, null);
    try { sessionStorage.removeItem(key); } catch { /* use this tab's memory */ }
  },
  read(key) {
    try { return JSON.parse(this.getItem(key)); }
    catch { this.removeItem(key); return null; }
  }
};

function toast(message) {
  $("#toast").textContent = message;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("#toast").textContent = "", 4500);
}
async function api(path, data, method = data ? "POST" : "GET") {
  const connecting = path === "repositories/folder" || path === "repositories/inspect";
  const reading = method === "GET";
  const body = data ? JSON.stringify(data) : undefined;
  // Only retry snapshot imports. Never replay a task, key change, CI action or publication.
  for (let attempt = 0; ; attempt++) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), reading ? 22000 : connecting ? 45000 : 125000);
    try {
      const response = await fetch("/api/v1/" + path, {
        method, signal: controller.signal, body, cache: "no-store",
        headers: {"Content-Type": "application/json"}
      });
      if (response.status === 204) return;
      const text = await response.text();
      let result;
      try { result = JSON.parse(text); } catch { /* A gateway can send an HTML error page. */ }
      if (!response.ok) {
        if (response.status === 413) throw Error("Too much data. Select fewer files and retry.");
        if (response.status === 401) throw Error("Your workspace sign-in expired. Sign in and retry.");
        if (typeof result?.detail === "string") throw Error(result.detail);
        if (connecting && [502,503,504].includes(response.status) && !attempt) {
          await new Promise(resolve => setTimeout(resolve, 600));
          continue;
        }
        throw Error(`Workspace request failed (${response.status}).`);
      }
      if (result == null) throw Error("Unexpected response from the workspace.");
      return result;
    } catch (error) {
      if (!controller.signal.aborted && !(error instanceof TypeError)) throw error;
      if (connecting) {
        if (!attempt && !controller.signal.aborted && navigator.onLine !== false) {
          await new Promise(resolve => setTimeout(resolve, 500));
          continue;
        }
        const reason = controller.signal.aborted ? "Import timed out." :
          `Can't reach NexPilot at ${location.origin}.`;
        throw Error(`${reason} Check that the server is running and retry. Your selection is still here.`);
      }
      throw Error(reading ? "Couldn’t reach the workspace. Check the connection and retry." :
        "Connection lost. Check the result before repeating this action.");
    } finally {
      clearTimeout(timeout);
    }
  }
}

function download(filename, text) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], {
    type: "text/plain;charset=utf-8"
  }));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
// Keep the active checklist through reloads in this tab, scoped to one snapshot.
function saveProgress() {
  if (!state.plan) return;
  const {
    sources,
    ...plan
  } = state.plan;
  const refs = sources.map(({
    path,
    start,
    end,
    url
  }) => ({
    path,
    start,
    end,
    url,
    excerpt: "Open the cited file to read the source."
  }));
  tabStore.setItem("checklist", JSON.stringify({
    id: state.repo?.snapshot_id ?? null,
    task: state.task,
    context: state.context,
    done: [...state.done],
    plan: {
      ...plan,
      sources: refs
    }
  }));
}

function restoreChecklist(id) {
  const saved = tabStore.read("checklist");
  if (saved?.id !== id) return;
  const plan = saved.plan;
  if (!Array.isArray(saved.done) || !Array.isArray(plan?.steps) ||
      !plan.steps.every(s => s && typeof s.title === "string" && typeof s.details === "string") ||
      ![plan.risks, plan.acceptance_criteria, plan.assumptions, plan.sources].every(Array.isArray) ||
      !plan.sources.every(s => s && typeof s.path === "string") ||
      typeof plan.summary !== "string") {
    tabStore.removeItem("checklist");
    return;
  }
  state.task = saved.task;
  state.context = saved.context;
  state.done = new Set(saved.done);
  state.plan = saved.plan;
}

function go(page) {
  if (!Object.hasOwn(labels, page)) return;
  const target = "#" + page;
  if (location.hash !== target) {
    try { history.pushState(null, "", target); }
    catch { location.hash = target; }
  }
  render();
  main.focus({preventScroll: true});
}

// Render the selected destination immediately, including repeated clicks and
// embedded browsers that update the fragment without emitting hashchange.
document.addEventListener("click", event => {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
      event.shiftKey || event.altKey) return;
  const anchor = event.target.closest('a[href^="#"]');
  if (!anchor) return;
  const page = anchor.hash.slice(1);
  if (page === "main") {
    event.preventDefault();
    main.focus();
  } else if (Object.hasOwn(labels, page)) {
    event.preventDefault();
    go(page);
  }
});

function syncNavigation() {
  const page = location.hash.slice(1);
  if (state.page !== page) {
    render();
    main.focus({preventScroll: true});
  }
}
window.addEventListener("popstate", syncNavigation);
window.addEventListener("hashchange", syncNavigation);

function dialog(heading, html) {
  modal.innerHTML =
    `<div class="row"><h2 id="dialog-title">${esc(heading)}</h2><button class="icon" aria-label="Close dialog" data-action="close">${icon("close")}</button></div>${html}`;
  if (!modal.open) modal.showModal();
}

function displayRepo(r) {
  return r.repository.split("/").pop();
}

function selectMode(provider) {
  state.provider = provider || "";
  state.useModel = Boolean(provider);
  // Keep an explicit local-mode choice across reloads, even with an admin default.
  tabStore.setItem("ai-provider", state.provider);
  render();
}

async function settings(selected = "", message = "") {
  const items = await api("settings/providers");
  const chosen = selected || state.provider || items.find(p => p.source !== "none")?.id;
  const current = items.find(p => p.id === chosen) || items[0];
  const enabled = state.provider === current.id;
  const stored = current.source !== "none";
  const backups = items.filter(p => p.id !== current.id && p.fallback_rank && p.source !== "none")
    .sort((a, b) => a.fallback_rank - b.fallback_rank).map(p => esc(p.name));
  dialog("Settings", `<section class="config">
    <div class="row"><h3>${icon("spark")} AI mode</h3>
      <label class="switcher"><input type="checkbox" id="ai-mode" aria-label="Use AI mode" ${state.useModel?"checked":""}><span></span></label>
    </div>
    <p>AI tasks send your prompt, project paths, CI failure details and selected files to your provider. Ask Nex sends typed questions and help topics only.</p>
    <form id="provider-settings" autocomplete="off">
      <label>Provider<select name="provider" id="provider">${items.map(p=>
        `<option value="${esc(p.id)}" ${p.id===current.id?"selected":""}>${esc(p.name)}${p.id===state.provider?" · Active":p.source!=="none"?" · Saved":""}</option>`
      ).join("")}</select></label>
      <div class="provider-info"><code>${esc(current.model)}</code>
        <small class="${stored?"pass":""}">${current.source==="environment"?"Server key":stored?"Key saved":"No key"}</small></div>
      ${current.needs_account?'<label>Account ID<input name="account" autocomplete="off" maxlength="32" placeholder="32-character account ID"></label>':""}
      ${backups.length ? `<p class="backup-order">If ${esc(current.name)} fails, the same request and project context go to the next available provider.<br><strong>${backups.join(" → ")}</strong></p>` : ""}
      <label>${stored?"Replace API key":"API key"}<input id="api-key" type="password" autocomplete="new-password" maxlength="1024" spellcheck="false" autocapitalize="none" placeholder="${stored?"Leave blank to keep the current key":"Paste API key"}"></label>
      <small>Keys are encrypted on this server. Test sends a short prompt without repository data.</small>
      <div class="row controls"><button class="btn" value="test" type="submit">Test connection</button>
      ${current.source==="saved"?'<button class="remove" value="remove" type="submit">Remove key</button>':""}</div>
      <div class="error" role="status">${message?`<p class="pass">${esc(message)}</p>`:""}</div>
      <button class="primary wide" value="save" type="submit">${enabled?"Save changes":stored?"Use for AI mode":"Save key and enable AI mode"}</button>
    </form>
    <div class="settings-links">${btn("github",state.github?"Manage GitHub":"Connect GitHub","branch","text")}
      ${state.profile.operator&&state.profile.managed?btn("members","Manage users","list","text"):""}</div>
    <details><summary>Workspace data ${icon("down")}</summary>
      <p>GitHub writes require approval. Activity stores your tasks and questions. Clear it from Activity. This tab keeps your current checklist.</p>
    </details>
  </section>`);
  const form = $("#provider-settings");
  form.addEventListener("submit", async event => {
    event.preventDefault();
    event.stopPropagation();
    if (form.hasAttribute("aria-busy")) return;
    const action = event.submitter?.value || "save";
    const apiKey = $("#api-key").value.trim();
    const account = form.elements.namedItem("account")?.value.trim();
    const payload = apiKey ? {
      api_key: apiKey,
      account_id: account || null
    } : null;
    const path = "settings/providers/" + current.id;
    const status = form.querySelector(".error");
    if (action !== "remove" && !apiKey && (!stored || account)) {
      status.innerHTML = warn("Enter an API key first.");
      return;
    }
    if (action === "remove" && !confirm("Remove the saved key for this provider?")) return;
    status.innerHTML = "";
    form.setAttribute("aria-busy", "true");
    const controls = [...modal.querySelectorAll("button,input,select")];
    controls.forEach(el => el.disabled = true);
    try {
      if (action === "test") {
        await api(path + "/test", payload, "POST");
        status.innerHTML = '<p class="pass">Connection verified.</p>';
      } else if (action === "remove") {
        await api(path, null, "DELETE");
        if (enabled) selectMode("");
        $("#toast").textContent = "";
        if (modal.open) await settings(current.id, "Key removed.");
      } else {
        if (payload) await api(path, payload);
        selectMode(current.id);
        modal.close();
        toast("AI mode enabled.");
      }
    } catch (error) {
      status.innerHTML = warn(error.message);
    } finally {
      form.removeAttribute("aria-busy");
      controls.forEach(el => el.disabled = false);
    }
  });
  $("#provider").addEventListener("change", e => {
    $("#api-key").value = "";
    settings(e.target.value).catch(err => toast(err.message));
  });
  $("#ai-mode").addEventListener("change", e => {
    if (e.target.checked && !stored) {
      e.target.checked = false;
      form.querySelector(".error").innerHTML = warn("Add a key to enable AI mode.");
      $("#api-key").focus();
      return;
    }
    selectMode(e.target.checked ? current.id : "");
    modal.close();
  });
}

async function openRepo(url = "", index = true, id = "", report = null, folder = null, authenticated = false) {
  const serial = ++requestId;
  const r = report || (id ? await api("repositories/" + id) :
    await api("repositories/inspect", {
      repository_url: url,
      index,
      authenticated
    }));
  if (serial !== requestId) return;
  if (!mayDiscard()) return;
  const attaching = !state.repo;
  Object.assign(state, {
    repo: r,
    folder,
    path: r.indexed_files[0] || "",
    plan: null,
    answer: null,
    chat: null,
    proposal: null,
    draft: null,
    original: null,
    task: attaching ? state.task : "",
    context: attaching ? state.context : "",
    instruction: "",
    question: attaching ? state.question : "",
    done: new Set(),
    index
  });
  restoreChecklist(r.snapshot_id);
  if (!state.plan) tabStore.removeItem("checklist");
  tabStore.setItem("source", JSON.stringify({
    url,
    index,
    id: r.snapshot_id
  }));
  $("#switch").innerHTML =
    `${icon("repo")}<strong>${esc(displayRepo(r))}</strong>${icon("arrows")}`;
  modal.close();
  if (!id && ["activity", "jobs", "run"].includes(state.page)) go("overview");
  else render();
  main.dataset.loaded = "true";
}

const suggestions = [
  ["layers", "Explain the architecture", "Where are the entry points, API routes and database?"],
  ["flow", "How does CI work?", "What tests and lint commands run in the CI workflow?"],
  ["list", "Plan a change", "Add API rate limiting with tests and a rollout plan"]
];

function composer(plan = false) {
  const value = plan ? state.task : state.question;
  return `<form id="${plan?"plan":"ask"}" class="composer">
    <textarea name="${plan?"task":"question"}" aria-label="${plan?"Task":"Question"}" rows="${plan?4:2}" required minlength="${plan?8:3}" maxlength="${plan?4000:1000}" placeholder="${plan?"Describe what you want to build or fix…":"Ask about your codebase, CI workflows, or deployment…"}">${esc(value)}</textarea>
    ${plan?`<details ${state.context?"open":""}><summary>Add constraints or context</summary><textarea name="context" rows="2" maxlength="8000" placeholder="Compatibility, performance, rollout…">${esc(state.context)}</textarea></details>`:""}
    <div class="row"><button class="mode" type="button" data-action="settings">${icon("box")}${state.useModel?"AI mode":"Local mode"} ${icon("down")}</button>
      <span class="spacer"></span><small class="hint">${plan?"Ctrl + Enter":"Enter"}</small>
      <button class="primary send" aria-label="${plan?"Generate plan":"Ask NexPilot"}">${plan?"Generate plan ":state.repo?"":"Connect to ask "}${icon("up")}</button></div>
    <div class="error"></div></form>`;
}

function checks(r) {
  const count = r.findings.filter(f => f.status === "present").length;
  return `<section class="card checks"><div class="row"><h2>${icon("shield")} Delivery checks</h2><span class="tag">${count} / ${r.findings.length} found</span></div>
    ${r.findings.map(f=>`<details><summary><span class="dotcheck ${f.status}">${icon(f.status==="present"?"check":"search")}</span>${esc(f.category)}<span class="spacer"></span>${icon("right")}</summary>
    <p>${esc(f.recommendation)}</p>${f.paths.map(fileLink).join("")}</details>`).join("")}
    <small>Checks show file presence. See CI runs for test outcomes.</small></section>`;
}

function fileLink(path) {
  if (state.repo.indexed_files.includes(path)) return btn("source", path, "file", "path", path);
  if (state.repo.url) return link(state.repo.url + "/blob/" + state.repo.revision + "/" + path.split("/").map(
    encodeURIComponent).join("/"), path);
  return `<span class="path">${esc(path)}</span>`;
}

function breakdown(r) {
  const langs = Object.entries(r.languages),
    total = langs.reduce((n, [, val]) => n + val, 0);
  const rows = langs.slice(0, 4);
  if (langs.length > 4) rows.push(["Other", langs.slice(4).reduce((n, [, v]) => n + v, 0)]);
  return `<section class="card stats"><div class="row"><h2>${icon("layers")} Codebase</h2><a href="#files">Explore ${icon("arrow")}</a></div>
    <div class="numbers"><div><b>${r.file_count}</b><small>Total files</small></div><div><b>${r.indexed_files.length}</b><small>Indexed files</small></div><div><b>${langs.length}</b><small>Languages</small></div></div>
    <h3>Languages by file count</h3>
    <div class="bar">${rows.map(([,v],i)=>`<span class="color${i}" data-size="${v}"></span>`).join("")}</div>
    ${rows.map(([l,v],i)=>`<div class="lang"><i class="color${i}"></i>${esc(l)}<span>${(v*100/total).toFixed(1)}%</span></div>`).join("")||note("No recognized source files.")}</section>`;
}

function refs(sources) {
  if (!state.repo || !sources.length) return "";
  return `<h3>Sources</h3>${sources.map((s,i)=>`<details class="source" ${i===0?"open":""}><summary>[${i+1}] ${esc(s.path)} · L${s.start}–${s.end} ${icon("down")}</summary>
    <pre>${esc(s.excerpt)}</pre><div class="actions">${fileLink(s.path)}${s.url?link(s.url,"View on GitHub"):""}</div></details>`).join("")}`;
}

function answers() {
  const a = state.answer;
  const r = state.repo;
  const description = r ? `Search ${r.indexed_files.length} indexed files in ${displayRepo(r)}.` :
    "Write your question, then connect a project to get an answer with file and line references.";
  return title("Ask codebase", description, btn("connect", r ? "Switch project" : "Connect project", "repo")) +
    composer() +
    (r ? '<div class="row"><small>Follow-ups use up to four recent answers in this mode. AI providers can receive this history.</small>' +
      (state.chat ? btn("new-chat", "New chat", "", "text") : "") + '</div>' : "") +
    (a ? `<section class="card result"><div class="row"><h2>${icon("spark")}${a.generated_by==="local"?"Source matches":"AI mode"}</h2>${btn("copy","Copy","copy","text")}</div>
      ${warn(a.warning)}<p class="prose">${esc(a.answer)}</p>${refs(a.sources)}
      ${btn("from-answer","Use in a plan","list")}</section>` :
      `<div class="suggestions">${suggestions.slice(0,2).map(([ic,l],i)=>btn("suggest",l,ic,"chip",i)).join("")}</div>`
    );
}

function planner() {
  const p = state.plan;
  const description = state.repo ? `Build a checklist for ${displayRepo(state.repo)}.` :
    "Break a task into steps and acceptance criteria. Connect a project to include its code.";
  return title("Planner", description, btn("connect", state.repo ? "Switch project" : "Connect project", "repo")) +
    composer(true) +
    (p ? `<section class="card result"><div class="row"><h2>${esc(p.title)}</h2>${btn("export","Markdown","download")}</div>
      ${warn(p.warning)}<p>${esc(p.repository && state.repo?p.summary.replace(p.repository,displayRepo(state.repo)):p.summary)}</p>
      <div class="row"><span class="tag">${p.generated_by==="deterministic"?"Local mode":"AI mode"}</span><small id="progress">${state.done.size} / ${p.steps.length} complete</small></div>
      ${p.steps.map((s,i)=>`<label class="step"><input type="checkbox" data-step="${i}" ${state.done.has(i)?"checked":""}><span><strong>${esc(s.title)}</strong>${esc(s.details)}</span></label>`).join("")}
      <h3>Risks</h3>${list(p.risks)}<h3>Acceptance criteria</h3>${list(p.acceptance_criteria)}
      <h3>Assumptions</h3>${list(p.assumptions)}${refs(p.sources)}
      ${btn("from-plan","Run with agent","diff","primary")}</section>` : "");
}

function markdown(p) {
  const bullets = items => items.map(t => "- " + t).join("\n");
  return `# ${p.title}\n\n${p.summary}\n\n## Steps\n${p.steps.map((s,i)=>`- [${state.done.has(i)?"x":" "}] **${s.title}** — ${s.details}`).join("\n")}
\n## Risks\n${bullets(p.risks)}\n\n## Acceptance criteria\n${bullets(p.acceptance_criteria)}
\n## Assumptions\n${bullets(p.assumptions)}\n\n## Sources\n${bullets(p.sources.map(s=>s.url||s.path+":"+s.start))}\n`;
}

function files(r) {
  return title("File explorer",
      `${r.indexed_files.length} files available for questions and edits. Showing up to 80 paths per group.`,
      btn("connect", "Connect project", "plus")) +
    `<input type="search" aria-label="Filter files" id="filter" placeholder="Filter by path…"><section class="card result">
      ${Object.entries(r.file_map).map(([k,v])=>`<details open class="group"><summary>${icon("folder")}${esc(k)} · ${v.length} ${icon("down")}</summary><div>${v.map(fileLink).join("")}</div></details>`).join("")}
      <p id="none" hidden>No matching files.</p></section>`;
}

function runs(r) {
  const failures = r.runs.filter(x => ["failure", "timed_out"].includes(x.status));
  return title("CI runs", r.url ?
      `Latest runs on ${r.default_branch}. ${failures.length} failed or timed out.` :
      "Open a GitHub repository to see its GitHub Actions history.",
      r.url ? btn("refresh", "Refresh", "refresh") : btn("live", "Connect GitHub repository", "flow", "primary")) +
    `<section class="card"><h2>${icon("flow")} Workflow timeline</h2>
      ${r.runs.map((run,i)=>`<article class="run"><div class="row">${link(run.url,run.name+" #"+run.number)}<span class="tag ${run.status==="success"?"pass":"neutral"}">${esc(run.status)}</span></div>
        <small>${esc(run.commit)} · ${when(run.created_at)}</small>
        ${run.failures.length?list(run.failures):""}
        ${failures.includes(run)?btn("fix","Fix with agent","spark","btn",i)+btn("retry-ci","Rerun failed jobs","refresh","btn",i):""}</article>`).join("")||
      note(r.url?"No run data returned for this branch.":"Folder imports have no Actions history.")}
      <h3>Configuration</h3>${["CI workflow","Container setup","Deployment"].map(k=>(r.file_map[k]||[]).map(fileLink).join("")).join("")||note("No recognized workflow or deployment paths.")}
      ${btn("runbook","Find recovery instructions","book","btn")}</section>`;
}

function changes(r) {
  const p = state.proposal;
  return title("Changes", "Preview one file at a time and export a patch or CLI review bundle.") +
    (!r.indexed_files.length ? btn("connect", "Open an indexed repository", "plus") :
      `<section class="card"><form id="edit"><label>Source file<select id="path">${r.indexed_files.map(f=>`<option ${f===state.path?"selected":""}>${esc(f)}</option>`).join("")}</select></label>
    ${state.useModel?`<label>Describe an edit<input name="instruction" maxlength="4000" value="${esc(state.instruction)}"></label>
      <p>Model edits send this file and instruction to your provider and use the original snapshot.</p><button class="btn" value="ai">Suggest edit</button>`:""}
    <label>Proposed content<textarea name="draft" id="code" spellcheck="false" required rows="16" ${state.draft===null?"disabled":""}>${esc(state.draft)}</textarea></label>
    <div class="error"></div><div class="actions"><button class="primary" value="manual">${icon("diff")}Preview diff</button>${btn("reset","Reset","refresh")}</div></form>
    <p>Enable a configured model in Settings to suggest an edit from instructions.</p></section>
    ${p?`<section id="preview" class="card result"><h2>Review diff</h2>
      <pre class="diff">${p.diff.split("\n").map(l=>`<span class="${l.startsWith("+")?"added":l.startsWith("-")?"removed":""}">${esc(l)}</span>`).join("\n")}</pre>
      <div class="actions">${btn("bundle","Review bundle","download","primary")}${btn("patch","Raw diff","download")}</div>
      <p>Save the bundle outside your clean checkout. From its root, run the command below with the bundle’s path. NexPilot rechecks the file and asks before creating a branch.</p>
      <pre>nexpilot apply ../nexpilot.json</pre></section>`:""}`);
}
async function loadDraft() {
  const box = $("#code"),
    path = state.path;
  try {
    const {
      content
    } = await api(`repositories/${state.repo.snapshot_id}/source?path=${encodeURIComponent(path)}`);
    if (!box.isConnected) return;
    state.original = state.draft = box.value = content;
    box.disabled = false;
  } catch (e) {
    toast(e.message);
  }
}
async function showSource(path) {
  dialog(path, "<p>Reading file…</p>");
  const content = await api(`repositories/${state.repo.snapshot_id}/source?path=${encodeURIComponent(path)}`);
  if (!modal.open || $("#dialog-title").textContent !== path) return;
  modal.classList.add("reader");
  modal.querySelector("p").outerHTML =
    `<pre class="code">${content.content.split("\n").map((l,i)=>`<span><i>${i+1}</i>${esc(l)}</span>`).join("\n")}</pre>
    <div class="actions">${btn("edit-file","Edit proposal","diff","primary",path)}${btn("close","Close")}</div>`;
}
async function historyPage() {
  const target = $("#events");
  try {
    const events = await api("history?limit=50");
    if (!target.isConnected) return;
    $("[data-action=clear]").hidden = !events.length;
    target.innerHTML = events.map(x =>
        `<div class="event"><span class="tag">${esc(x.kind)}</span><span>${esc(["preview","repository"].includes(x.kind)?x.subject.replace(/^[^/]+\//,""):x.subject)}</span><small>${when(x.created_at)}</small>${["plan","question","repository"].includes(x.kind)&&!x.subject.startsWith("[Sensitive")?btn("reopen-"+x.kind,"Reuse","arrow","text",x.subject):""}</div>`
      ).join("") ||
      emptyList("history", "No activity yet", "Questions, plans and project checks will appear here.",
          '<a class="btn" href="#plan">Create a plan</a>');
  } catch (e) {
    target.innerHTML = warn(e.message) + btn("reload-page", "Retry", "refresh");
  }
}

function hasDraft() {
  return state.draft !== null && state.original !== state.draft;
}

function mayDiscard() {
  return !hasDraft() || window.confirm(
    "Discard the current file edit? Download a review bundle first to keep it.");
}
window.addEventListener("beforeunload", e => {
  if (hasDraft()) {
    e.preventDefault();
    e.returnValue = true;
  }
});

function setFile(path) {
  if (state.path !== path) {
    state.path = path;
    state.original = state.draft = state.proposal = null;
  }
}

function startPlan(task, context = "") {
  state.task = task;
  state.context = context;
  state.plan = null;
  go("plan");
}
async function handle(action, value, el) {
  const r = state.repo;
  switch (action) {
    case "menu":
      document.body.classList.toggle(mobileRail.matches ? "menu" : "collapsed");
      updateRail();
      if (mobileRail.matches && document.body.classList.contains("menu")) $("#new-task").focus();
      return;
    case "connect":
      return connect();
    case "reopen-plan":
      return startPlan(value);
    case "new-chat":
      if (state.chat) await api("repositories/" + state.repo.snapshot_id + "/forget", {conversation_id: state.chat.id});
      state.chat = state.answer = null;
      state.question = "";
      return go("ask");
    case "reopen-question":
      state.question = value;
      state.answer = null;
      return go("ask");
    case "reopen-repository":
      return connect("https://github.com/" + value);
    case "live":
      return connect();
    case "close":
      return modal.close();
    case "settings":
      return settings();

    case "refresh":
      if (!r?.url) return connect();
      el.disabled = true;
      try {
        await openRepo(r.url, state.index, "", null, null, r.authenticated);
        toast("Snapshot refreshed.");
      } finally {
        el.disabled = false;
      }
      return;
    case "suggest":
      if (value === "2") return startPlan(suggestions[value][2]);
      state.question = suggestions[value][2];
      $("#ask textarea").value = state.question;
      return $("#ask").requestSubmit();
    case "from-answer":
      return startPlan(state.question, state.answer.answer);
    case "from-plan":
      if (!mayDiscard()) return;
      return newTask(state.plan.title + "\n" + state.plan.steps.map(s => s.details).join("\n").slice(0, 2000));
    case "fix": {
      const run = r.runs[value];
      return newTask("Fix the failing CI workflow " + run.name + " #" + run.number + "\n" + run.failures.join(
        "\n"));
    }
    case "runbook":
      state.question = "Where is the deployment incident recovery or rollback runbook?";
      state.answer = null;
      go("ask");
      return;
    case "copy":
      await navigator.clipboard.writeText(state.answer.answer + "\n" + state.answer.sources.map(s => s.url ||
        s.path + ":" + s.start).join("\n"));
      return toast("Answer copied.");
    case "export":
      return download("engineering-plan.md", markdown(state.plan));
    case "source":
      return showSource(value);
    case "edit-file":
      if (!mayDiscard()) return;
      modal.close();
      setFile(value);
      return go("changes");
    case "reset":
      if (!mayDiscard()) return;
      state.draft = state.original;
      state.proposal = null;
      return render();
    case "bundle":
      return download("nexpilot.json", JSON.stringify(state.proposal, null, 2));
    case "patch":
      return download("nexpilot.patch", state.proposal.diff);
    case "clear":
      return dialog("Clear local activity?",
        `<p>This deletes all saved events, including check results.</p><div class="actions">${btn("close","Cancel")}${btn("confirm-clear","Clear activity","","primary")}</div>`
      );
    case "confirm-clear":
      await api("history", null, "DELETE");
      state.chat = state.answer = null;
      tabStore.removeItem("checklist");
      modal.close();
      return historyPage();
    case "reload-page":
      return render();
    case "retry":
      return boot();
    default:
      return actionFor(action, value, el);
  }
}
document.addEventListener("click", e => {
  const el = e.target.closest("[data-action]");
  if (el) handle(el.dataset.action, el.dataset.value, el).catch(err => {
    if (modal.open) dialog("Action unavailable", warn(err.message));
    else toast(err.message);
  });
});
document.addEventListener("input", e => {
  const t = e.target;
  if (["question", "task", "context", "draft", "instruction", "prompt"].includes(t.name)) state[t.name] = t
    .value;
  if (t.id === "code") {
    state.proposal = null;
    $("#preview")?.remove();
  }
  if (t.id === "filter") {
    let any = false;
    document.querySelectorAll(".group").forEach(group => {
      let found = false;
      group.querySelectorAll(".path,.external").forEach(f => {
        f.hidden = !f.textContent.toLowerCase().includes(t.value.toLowerCase());
        if (!f.hidden) found = true;
      });
      group.hidden = !found;
      if (found) any = true;
    });
    $("#none").hidden = any;
  }
});
document.addEventListener("change", e => {
  const t = e.target;
  if (t.id === "path") {
    if (!mayDiscard()) {
      t.value = state.path;
      return;
    }
    setFile(t.value);
    render();
  }
  if (t.hasAttribute("data-step")) {
    const i = Number(t.dataset.step);
    if (t.checked) state.done.add(i);
    else state.done.delete(i);
    saveProgress();
    $("#progress").textContent = `${state.done.size} / ${state.plan.steps.length} complete`;
  }
});
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && document.body.classList.contains("menu") && !modal.open) {
    document.body.classList.remove("menu");
    updateRail();
    $("header [data-action=menu]").focus();
  }
  if (e.key === "Enter" && !e.shiftKey && (e.target.name === "question" || (e.target.name === "task" && (e
      .ctrlKey || e.metaKey)))) {
    e.preventDefault();
    e.target.form.requestSubmit();
  }
});
document.addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target;
  if (!f.querySelector(".error")) return;
  if (f.getAttribute("aria-busy") === "true") return;
  const data = new FormData(f),
    err = f.querySelector(".error"),
    r = state.repo;
  err.innerHTML = "";
  f.setAttribute("aria-busy", "true");
  const controls = f.querySelectorAll("button,textarea,input,select");
  controls.forEach(c => c.disabled = true);
  try {
    const payload = {
      snapshot_id: r?.snapshot_id,
      use_model: state.useModel,
      ...(state.useModel ? {
        provider: state.provider
      } : {})
    };
    if (f.id === "connect") {
      const raw = data.get("url").trim();
      const url = raw.includes("://") ? raw : /^((www\.)?github\.com)\//i.test(raw) ?
        "https://" + raw : "https://github.com/" + raw;
      err.textContent = "Reading the repository and indexing files…";
      await openRepo(url, true, "", null, null, data.has("auth"));
    }
    if (f.id === "task-run") await startTask();
    if (f.id === "github-key") {
      await api("settings/github", {
        token: data.get("credential").trim()
      });
      state.github = true;
      modal.close();
      render();
      toast("GitHub connected.");
    }
    if (f.id === "invite") {
      const result = await api("members", {
        name: data.get("member").trim()
      });
      dialog("Workspace created",
        '<p>Copy this personal password now. It is shown once.</p><input id="access-key" type="password" readonly><button id="copy-key" class="primary wide">Copy password</button>'
        );
      $("#access-key").value = result.key;
      $("#copy-key").onclick = async () => {
        await navigator.clipboard.writeText(result.key);
        $("#copy-key").textContent = "Copied";
      };
    }
    if (f.id === "ask") {
      if (!r) return connect();
      const answer = await api("ask", {
        ...payload,
        question: data.get("question"),
        remember: true,
        conversation_id: state.chat?.ai === payload.use_model ? state.chat.id : null
      });
      if (f.isConnected) {
        state.answer = answer;
        state.chat = answer.conversation_id ? {id: answer.conversation_id, ai: payload.use_model} : null;
        go("ask");
      }
    }
    if (f.id === "plan") {
      const plan = await api("plans", {
        ...payload,
        task: data.get("task"),
        context: data.get("context")
      });
      if (f.isConnected) {
        state.plan = plan;
        state.done.clear();
        saveProgress();
        render();
        $(".result").scrollIntoView({
          block: "nearest"
        });
      }
    }
    if (f.id === "edit") {
      if (!data.has("draft")) throw Error("Load the file before editing.");
      const ai = e.submitter?.value === "ai";
      const p = await api("proposals", {
        snapshot_id: r.snapshot_id,
        path: state.path,
        ...(ai ? {
          provider: state.provider,
          instruction: data.get("instruction")
        } : {
          content: data.get("draft")
        })
      });
      if (f.isConnected) {
        state.proposal = p;
        state.draft = p.content;
        render();
        $("#preview").scrollIntoView();
      }
    }
  } catch (error) {
    err.innerHTML = warn(error.message) + (error.message.includes("expired") ? btn("refresh",
      "Reload snapshot", "refresh") : "");
  } finally {
    f.removeAttribute("aria-busy");
    controls.forEach(c => c.disabled = false);
  }
});
modal.addEventListener("close", () => {
  modal.classList.remove("reader");
  if (!modal.open) modal.replaceChildren();
});
