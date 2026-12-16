"use strict";

(() => {
  const assistant = $("#nex-assistant");
  const launcher = $("#nex-launcher");
  const chat = $("#nex-chat");
  const thread = $("#nex-thread");
  const form = $("#nex-form");
  const field = form.querySelector("input");
  const send = form.querySelector("button");
  const prompts = $("#nex-prompts");
  const note = $("#nex-note");
  let opener = launcher;
  let previous = null;
  let busy = false;

  // Help is read-only. No model or server response can invoke a task or a write.
  const destinations = {
    connect: ["Connect project", () => connect()],
    settings: ["Open Settings", () => settings()],
    overview: ["Go to task screen", () => go("overview")],
    runs: ["View CI runs", () => go("runs")],
    ask: ["Ask codebase", () => go("ask")],
    plan: ["Open Planner", () => go("plan")],
    activity: ["View Activity", () => go("activity")],
    jobs: ["View tasks", () => go("jobs")]
  };

  function openNex(origin) {
    opener = origin;
    chat.hidden = false;
    launcher.setAttribute("aria-expanded", "true");
    note.textContent = state.useModel ?
      "Typed questions use AI mode. Project files stay out of chat." :
      "Product help only. No project files are shared.";
    const initial = matchMedia("(pointer: coarse)").matches ? $("#nex-close") : field;
    initial.focus({preventScroll: true});
    sizeForKeyboard();
  }

  // Some mobile browsers shrink the visual viewport alone when the keyboard opens.
  function sizeForKeyboard() {
    const view = window.visualViewport;
    if (!view || chat.hidden) return;
    const hidden = Math.max(0, window.innerHeight - view.height - view.offsetTop);
    assistant.style.bottom = hidden > 0 ? hidden + 8 + "px" : "";
    chat.style.maxHeight = Math.max(160, view.height - 30) + "px";
  }

  window.visualViewport?.addEventListener("resize", sizeForKeyboard);
  window.visualViewport?.addEventListener("scroll", sizeForKeyboard);

  function closeNex(restoreFocus = true) {
    if (chat.hidden) return;
    chat.hidden = true;
    assistant.style.bottom = "";
    launcher.setAttribute("aria-expanded", "false");
    if (restoreFocus) (opener.isConnected ? opener : launcher).focus({preventScroll: true});
  }

  function bubble(text, className) {
    const message = document.createElement("p");
    message.className = className;
    message.textContent = text;
    thread.append(message);
    return message;
  }

  function jump(destination) {
    const requiresProject = ["ask", "plan", "runs", "overview"].includes(destination);
    const target = requiresProject && !state.repo ? "connect" : destination;
    if (!Object.hasOwn(destinations, target)) return;
    const [label, visit] = destinations[target];
    const button = document.createElement("button");
    button.type = "button";
    button.className = "nex-jump";
    button.textContent = label;
    button.insertAdjacentHTML("beforeend", icon("arrow"));
    button.addEventListener("click", async () => {
      closeNex(false);
      try {
        await visit();
        if (!modal.open) main.focus({preventScroll: true});
      } catch (error) {
        toast(error.message);
      }
    });
    thread.append(button);
  }

  async function askNex(text, typed) {
    const question = text.trim();
    if (!question || busy) return;
    busy = true;
    prompts.hidden = true;
    send.disabled = true;
    if (typed) field.value = "";
    if (typed || !matchMedia("(pointer: coarse)").matches) field.focus({preventScroll: true});
    else thread.focus({preventScroll: true});
    const user = bubble(question, "nex-question");
    const response = bubble("Checking the guide…", "nex-reply");
    thread.scrollTop = thread.scrollHeight;
    try {
      const reply = await api("guide", {
        question,
        previous,
        provider: typed && state.useModel ? state.provider : null
      });
      previous = reply.topic;
      response.textContent = reply.answer;
      jump(reply.destination);
    } catch (error) {
      user.remove();
      response.textContent = error.message;
    } finally {
      busy = false;
      send.disabled = false;
      // Keep conversation in this tab only. Never write the chat to storage.
      while (thread.childElementCount > 48) thread.firstElementChild.remove();
      thread.scrollTop = Math.min(thread.scrollHeight, response.offsetTop - thread.offsetTop - 8);
    }
  }

  launcher.addEventListener("click", () => openNex(launcher));
  $("#nex-close").addEventListener("click", () => closeNex());
  prompts.addEventListener("click", event => {
    const prompt = event.target.closest("button");
    if (prompt) askNex(prompt.textContent, false);
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    event.stopPropagation();
    askNex(field.value, true);
  });
  document.addEventListener("click", event => {
    const robot = event.target.closest(".launch-art");
    if (robot) openNex(robot);
    else if (!assistant.contains(event.target)) closeNex(false);
  }, true);
  assistant.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      event.stopPropagation();
      closeNex();
    }
  });
  window.addEventListener("hashchange", () => closeNex(false));

  const motion = matchMedia("(hover: hover) and (prefers-reduced-motion: no-preference)");
  let frame = 0;
  document.addEventListener("pointermove", event => {
    if (!motion.matches || frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const robot = main.querySelector(".launch-art");
      if (!robot) return;
      const rect = robot.getBoundingClientRect();
      const x = Math.tanh((event.clientX - rect.left - rect.width / 2) / 235);
      const y = Math.tanh((event.clientY - rect.top - rect.height * .35) / 190);
      robot.style.setProperty("--look-x", x * 6 + "px");
      robot.style.setProperty("--look-y", y * 4 + "px");
      robot.style.setProperty("--tilt", x * 5 - 2 + "deg");
    });
  }, {passive: true});
})();
