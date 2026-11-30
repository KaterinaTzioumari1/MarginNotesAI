// Margin Notes AI - chat page logic (plain JavaScript, no external libraries).
//
// Flow for one question:
//   POST /api/ask  ->  Server-Sent Events:
//     "sources" : passages found        -> drawn as notes in the margin
//     "token"   : a piece of the answer -> appended and re-rendered (streaming)
//     "done"    : citations, warnings, timing stats, answer id (for feedback)
//     "final"   : no LLM call needed (invalid input, refused, not found) -> message
//     "error"   : friendly error message + reference id (details only in server log)
//
// Security: model output is HTML-escaped BEFORE any formatting is applied, so an
// answer can never inject HTML or scripts into the page (XSS protection).

"use strict";

const state = {
  companies: [], selected: new Set(), busy: false, maxChars: 500,
  suggestions: {},          // ticker -> list of suggested questions (from /api/info)
  asked: new Set(),         // questions already asked in this session (not suggested again)
  follow: true,             // keep the newest text in view; turned off when the user scrolls up
  lastAutoTop: 0,           // scroll position the app itself last set
};
const $ = (selector, root = document) => root.querySelector(selector);

// ---------- Start-up ----------

document.addEventListener("DOMContentLoaded", async () => {
  bindComposer();
  bindScrolling();
  $("#menu-button").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
  await loadInfo();
});

async function loadInfo() {
  try {
    const response = await fetch("/api/info");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const info = await response.json();
    state.companies = info.companies;
    state.maxChars = info.max_question_chars;
    state.suggestions = info.suggestions || {};
    renderWelcomeExamples();
    $("#snapshot-date").textContent = formatDate(info.snapshot_date);
    $("#model-name").textContent = info.model;
    const dot = $("#llm-status");
    dot.classList.add(info.llm_available ? "ok" : "down");
    dot.title = info.llm_available ? "Model is ready" : "Model is not reachable";
    renderCompanyChips();
    updateCounter();
  } catch (error) {
    console.error("Could not load app info", error);
    $("#snapshot-date").textContent = "unavailable";
  }
}

function renderCompanyChips() {
  const list = $("#company-list");
  list.innerHTML = "";
  for (const company of state.companies) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.setAttribute("aria-pressed", "false");
    chip.innerHTML = `${escapeHtml(company.name)}<span class="ticker">${escapeHtml(company.ticker)}</span>`;
    chip.addEventListener("click", () => {
      const on = !state.selected.has(company.ticker);
      on ? state.selected.add(company.ticker) : state.selected.delete(company.ticker);
      chip.setAttribute("aria-pressed", String(on));
    });
    list.appendChild(chip);
  }
}

// ---------- Composer (input box) ----------

function bindComposer() {
  const form = $("#composer");
  const box = $("#question");
  box.addEventListener("input", () => { autoGrow(box); updateCounter(); });
  box.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const question = box.value.trim();
    if (!question || state.busy) return;
    box.value = "";
    autoGrow(box);
    updateCounter();
    ask(question);
  });
}

// ---------- Suggested questions ----------

// Welcome page: 3 random questions, each from a different company.
function renderWelcomeExamples() {
  const tickers = shuffle(Object.keys(state.suggestions)).slice(0, 3);
  const questions = tickers.map((t) => shuffle(state.suggestions[t])[0]);
  const box = $("#examples");
  if (!box) return;
  box.innerHTML = "";
  for (const question of questions) box.appendChild(suggestionButton(question, "example"));
}

// After an answer: 3 questions, first about the companies in that answer, then others.
// Questions already asked in this session are skipped.
function pickSuggestions(preferredTickers, count = 3) {
  const others = shuffle(Object.keys(state.suggestions).filter((t) => !preferredTickers.includes(t)));
  const picked = [];
  for (const ticker of [...preferredTickers, ...others]) {
    const fresh = (state.suggestions[ticker] || []).filter((q) => !state.asked.has(q) && !picked.includes(q));
    if (fresh.length) picked.push(fresh[0]);
    if (picked.length === count) return picked;
  }
  // Few companies in the answer: fill up with more questions from any company.
  for (const question of shuffle(Object.values(state.suggestions).flat())) {
    if (picked.length === count) break;
    if (!state.asked.has(question) && !picked.includes(question)) picked.push(question);
  }
  return picked;
}

function renderSuggestions(view, preferredTickers) {
  const questions = pickSuggestions(preferredTickers);
  if (!questions.length) return;
  const list = $(".suggestion-list", view.node);
  list.innerHTML = "";
  for (const question of questions) list.appendChild(suggestionButton(question, "suggestion"));
  $(".suggestions", view.node).hidden = false;
}

function suggestionButton(question, className) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = question;
  button.addEventListener("click", () => { if (!state.busy) ask(question); });
  return button;
}

function shuffle(items) {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function autoGrow(box) {
  box.style.height = "auto";
  box.style.height = `${Math.min(box.scrollHeight, 180)}px`;
}

function updateCounter() {
  const length = $("#question").value.length;
  const counter = $("#char-count");
  counter.textContent = `${length} / ${state.maxChars}`;
  counter.classList.toggle("over", length > state.maxChars);
}

function setBusy(busy) {
  state.busy = busy;
  $("#send-button").disabled = busy;
}

// ---------- Asking a question ----------

async function ask(question) {
  state.asked.add(question);
  $("#welcome")?.remove();
  $("#sidebar").classList.remove("open");
  const view = createExchange(question);
  setBusy(true);
  const started = performance.now();
  const timer = setInterval(() => {
    view.time.textContent = `${((performance.now() - started) / 1000).toFixed(0)} s`;
  }, 500);

  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, companies: [...state.selected] }),
    });
    if (!response.ok) {
      showMessage(view, "error", httpErrorMessage(response.status));
      return;
    }
    await readEvents(response, (name, data) => handleEvent(view, name, data));
  } catch (error) {
    console.error(error);
    showMessage(view, "error", "Could not reach the server. Please check your connection and try again.");
  } finally {
    clearInterval(timer);
    view.progress.hidden = true;
    view.answer.querySelector(".cursor")?.remove();
    setBusy(false);
    $("#question").focus();
  }
}

function httpErrorMessage(status) {
  if (status === 429) return "Too many questions in a short time. Please wait a moment and try again.";
  if (status === 413 || status === 422) return "This question could not be processed. Please shorten or rephrase it.";
  return `The server returned an error (HTTP ${status}). Please try again.`;
}

// Read a Server-Sent Events stream from fetch() and call onEvent(name, data) for each event.
async function readEvents(response, onEvent) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let name = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) name = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (data) onEvent(name, JSON.parse(data));
    }
  }
}

function handleEvent(view, name, data) {
  switch (name) {
    case "sources":
      view.sources = data.sources;
      view.validIds = new Set(data.sources.map((s) => s.id));
      renderSources(view);
      view.progressText.textContent =
        `Reading ${data.sources.length} passages. On a CPU the first words can take up to a minute...`;
      break;
    case "token":
      if (!view.text) view.progressText.textContent = "Writing the answer...";
      view.text += data.text;
      view.answer.innerHTML = renderMarkdown(view.text, view.validIds) + '<span class="cursor"></span>';
      bindCitations(view);
      scrollToBottom();
      break;
    case "done":
      view.answerId = data.answer_id;
      view.answer.innerHTML = renderMarkdown(view.text, view.validIds);
      bindCitations(view);
      markCited(view, new Set(data.cited));
      renderWarnings(view, data.warnings);
      renderStats(view, data.stats);
      view.footer.hidden = false;
      renderSuggestions(view, [...new Set(view.sources.map((s) => s.ticker))]);
      break;
    case "final":
      showMessage(view, data.status, data.message);
      renderSuggestions(view, [...state.selected]);   // help the user find a question that works
      break;
    case "error":
      showMessage(view, "error", data.message, data.reference);
      break;
  }
}

// ---------- Building one exchange in the page ----------

function createExchange(question) {
  const node = $("#exchange-template").content.firstElementChild.cloneNode(true);
  $(".question", node).textContent = question;
  $("#conversation").appendChild(node);
  const view = {
    node,
    text: "",
    sources: [],
    validIds: new Set(),
    answerId: null,
    answer: $(".answer", node),
    margin: $(".margin", node),
    progress: $(".progress", node),
    progressText: $(".progress-text", node),
    time: $(".progress-time", node),
    warnings: $(".warnings", node),
    footer: $(".answer-footer", node),
    stats: $(".stats", node),
    reportForm: $(".report-form", node),
  };
  bindFeedback(view);
  scrollToBottom(true);          // a new question always brings the user to the bottom
  return view;
}

function showMessage(view, kind, message, reference) {
  const ref = reference ? `<span class="ref">Reference: ${escapeHtml(reference)}</span>` : "";
  view.answer.innerHTML = `<div class="message ${escapeHtml(kind)}">${escapeHtml(message)}${ref}</div>`;
  scrollToBottom();
}

function renderSources(view) {
  const notes = view.sources.map((s) => `
    <div class="note" data-source="${escapeHtml(s.id)}">
      <div class="note-head">
        <span class="note-id">${escapeHtml(s.id)}</span>
        <span class="note-company">${escapeHtml(s.company)}</span>
      </div>
      <div class="note-meta">${escapeHtml(s.form_name)}<br>${escapeHtml(capitalise(s.period))}<br>${escapeHtml(s.section)}</div>
      <details><summary>Show passage</summary><p>${escapeHtml(s.snippet)}...</p></details>
      <a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">Open filing on SEC EDGAR &#8599;</a>
    </div>`).join("");
  view.margin.innerHTML = `<h3 class="margin-title">Sources in the margin</h3>${notes}`;
}

function bindCitations(view) {
  for (const chip of view.answer.querySelectorAll(".cite[data-source]")) {
    chip.addEventListener("click", () => highlightSource(view, chip.dataset.source, true));
    chip.addEventListener("mouseenter", () => highlightSource(view, chip.dataset.source, false));
  }
}

function highlightSource(view, id, scroll) {
  for (const el of view.node.querySelectorAll(".note, .cite")) {
    el.classList.toggle("active", el.dataset.source === id);
  }
  const note = view.margin.querySelector(`.note[data-source="${id}"]`);
  if (scroll && note) note.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function markCited(view, cited) {
  for (const note of view.margin.querySelectorAll(".note")) {
    note.classList.toggle("uncited", !cited.has(note.dataset.source));
  }
}

function renderWarnings(view, warnings) {
  if (!warnings || !warnings.length) return;
  view.warnings.innerHTML = `<strong>Please verify</strong><ul>${
    warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul>`;
  view.warnings.hidden = false;
}

function renderStats(view, stats) {
  // Cached answers: no timing line (the stored timings would not describe this request).
  if (!stats || stats.cached || stats.ttft_seconds == null) return;
  const parts = [`first words after ${stats.ttft_seconds.toFixed(1)} s`];
  if (stats.tokens_per_second) parts.push(`${stats.tokens_per_second.toFixed(1)} tokens/s`);
  view.stats.textContent = parts.join(" · ");
}

// ---------- Feedback ----------

function bindFeedback(view) {
  const buttons = view.node.querySelectorAll(".fb");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      if (button.dataset.rating === "report") {
        view.reportForm.hidden = false;
        $("textarea", view.reportForm).focus();
      } else {
        sendFeedback(view, button.dataset.rating, null, button);
      }
    });
  }
  $(".report-cancel", view.reportForm).addEventListener("click", () => { view.reportForm.hidden = true; });
  view.reportForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const comment = $("textarea", view.reportForm).value.trim();
    sendFeedback(view, "report", comment, $(".fb-report", view.node));
  });
}

async function sendFeedback(view, rating, comment, button) {
  if (!view.answerId) return;
  const buttons = view.node.querySelectorAll(".fb");
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const response = await fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answer_id: view.answerId, rating, comment }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    button.setAttribute("aria-pressed", "true");
    view.reportForm.hidden = true;
    const thanks = document.createElement("span");
    thanks.className = "thanks";
    thanks.textContent = rating === "report"
      ? "Thank you - a reviewer will check this answer."
      : "Thank you for the feedback.";
    $(".feedback", view.node).after(thanks);
  } catch (error) {
    console.error(error);
    buttons.forEach((b) => { b.disabled = false; });
    alert("Sorry, the feedback could not be saved. Please try again.");
  }
}

// ---------- Safe mini-markdown ----------
// Supports paragraphs, **bold**, `code`, bullet and numbered lists, headings and
// citation chips [S1]. Everything is escaped first, so no HTML from the model survives.

function renderMarkdown(text, validIds) {
  const html = [];
  let paragraph = [];
  let list = null;
  const flushParagraph = () => {
    if (paragraph.length) html.push(`<p>${inline(paragraph.join(" "), validIds)}</p>`);
    paragraph = [];
  };
  const closeList = () => { if (list) html.push(`</${list}>`); list = null; };
  const openList = (type) => {
    if (list !== type) { flushParagraph(); closeList(); html.push(`<${type}>`); list = type; }
  };

  for (const raw of text.split("\n")) {
    const line = raw.trim();
    let match;
    if (!line) { flushParagraph(); closeList(); continue; }
    if ((match = line.match(/^[-*•]\s+(.*)$/))) {
      openList("ul"); html.push(`<li>${inline(match[1], validIds)}</li>`);
    } else if ((match = line.match(/^\d+[.)]\s+(.*)$/))) {
      openList("ol"); html.push(`<li>${inline(match[1], validIds)}</li>`);
    } else if ((match = line.match(/^#{1,6}\s+(.*)$/))) {
      flushParagraph(); closeList(); html.push(`<h4>${inline(match[1], validIds)}</h4>`);
    } else {
      closeList(); paragraph.push(line);
    }
  }
  flushParagraph();
  closeList();
  return html.join("");
}

function inline(text, validIds) {
  return escapeHtml(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[((?:\s*S\d+\s*,?)+)\]/g, (_match, inner) => inner.match(/S\d+/g).map((id) =>
      validIds.has(id)
        ? `<button type="button" class="cite" data-source="${id}" aria-label="Source ${id}">${id}</button>`
        : `<span class="cite" title="This source does not exist">${id}?</span>`).join(""));
}

// ---------- Small helpers ----------

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function capitalise(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
}

function formatDate(iso) {
  const date = new Date(`${iso}T00:00:00`);
  return Number.isNaN(date.getTime())
    ? iso
    : date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}

// ---------- Scrolling while streaming ----------
// The page follows the answer only while the user is at the bottom. As soon as the
// user scrolls up (to read from the start), following stops and a "Jump to latest"
// button appears. Scrolling back to the bottom turns following on again.

function bindScrolling() {
  const conversation = $("#conversation");
  const stopFollowing = () => { state.follow = false; updateJumpButton(); };
  conversation.addEventListener("wheel", (event) => { if (event.deltaY < 0) stopFollowing(); }, { passive: true });
  conversation.addEventListener("touchmove", stopFollowing, { passive: true });
  conversation.addEventListener("keydown", (event) => {
    if (["ArrowUp", "PageUp", "Home"].includes(event.key)) stopFollowing();
  });
  conversation.addEventListener("scroll", () => {
    // Any upward move from where the app last scrolled (scrollbar drag, keyboard ...) = the user's choice.
    if (conversation.scrollTop < state.lastAutoTop - 4) state.follow = false;
    if (isNearBottom()) state.follow = true;     // user came back down: follow again
    updateJumpButton();
  }, { passive: true });
  $("#jump-latest").addEventListener("click", () => scrollToBottom(true));
}

function isNearBottom() {
  const c = $("#conversation");
  return c.scrollHeight - c.scrollTop - c.clientHeight < 60;
}

function updateJumpButton() {
  $("#jump-latest").hidden = state.follow || isNearBottom();
}

// force = true: always scroll (new question, "Jump to latest"); otherwise only when following.
function scrollToBottom(force = false) {
  if (force) state.follow = true;
  if (!state.follow) { updateJumpButton(); return; }
  const conversation = $("#conversation");
  conversation.scrollTop = conversation.scrollHeight;
  state.lastAutoTop = conversation.scrollTop;   // remember where *we* scrolled to
  updateJumpButton();
}
