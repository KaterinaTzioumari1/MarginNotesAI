// Margin Notes AI - admin review page. The browser already sent the admin password
// (HTTP Basic) to open /admin, and re-sends it automatically for /api/admin/* calls.

"use strict";

let currentFilter = "flagged";
const $ = (selector, root = document) => root.querySelector(selector);

document.addEventListener("DOMContentLoaded", () => {
  for (const chip of document.querySelectorAll(".filters .chip")) {
    chip.addEventListener("click", () => {
      currentFilter = chip.dataset.filter;
      document.querySelectorAll(".filters .chip")
        .forEach((c) => c.setAttribute("aria-pressed", String(c === chip)));
      load();
    });
  }
  load();
});

async function load() {
  const items = $("#items");
  try {
    const query = currentFilter ? `?only=${encodeURIComponent(currentFilter)}` : "";
    const response = await fetch(`/api/admin/feedback${query}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    renderSummary(data.summary);
    items.innerHTML = data.items.length
      ? data.items.map(renderItem).join("")
      : '<p class="empty">Nothing here yet.</p>';
    for (const form of items.querySelectorAll(".review-row")) {
      form.addEventListener("submit", (event) => { event.preventDefault(); review(form); });
    }
  } catch (error) {
    console.error(error);
    items.innerHTML = '<p class="empty">Could not load feedback. Please reload the page.</p>';
  }
}

function renderSummary(s) {
  $("#summary").innerHTML = `
    <span class="pill ${s.open_flags ? "alert" : ""}"><strong>${s.open_flags}</strong> to review</span>
    <span class="pill">&#128077; <strong>${s.up}</strong></span>
    <span class="pill">&#128078; <strong>${s.down}</strong></span>
    <span class="pill">Reports <strong>${s.report}</strong></span>`;
}

function renderItem(item) {
  const label = { up: "&#128077; helpful", down: "&#128078; not helpful", report: "reported incorrect" }[item.rating];
  const sources = item.sources.map((s) =>
    `<li><strong>${esc(s.id)}</strong> ${esc(s.company)} &middot; ${esc(s.form)} &middot; ${esc(s.period)} &middot;
     ${esc(s.section)} &middot; <a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">EDGAR</a></li>`).join("");
  const warnings = item.warnings.length
    ? `<details><summary>Automatic warnings (${item.warnings.length})</summary><ul class="source-list">${
      item.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></details>` : "";
  const review = item.reviewed
    ? `<p class="muted">Reviewed${item.review_note ? `: ${esc(item.review_note)}` : ""}</p>`
    : `<form class="review-row" data-id="${item.id}">
         <input type="text" maxlength="1000" placeholder="What was wrong? (e.g. quarterly figure presented as annual)">
         <button class="small-button" type="submit">Mark reviewed</button>
       </form>`;
  return `
    <article class="item ${item.reviewed ? "reviewed" : ""}">
      <div class="item-head">
        <span class="badge ${esc(item.rating)}">${label}</span>
        ${item.reviewed ? '<span class="badge reviewed">reviewed</span>' : ""}
        <span>${esc(item.created_at.replace("T", " ").replace("+00:00", " UTC"))}</span>
        <span>&middot; ${esc(item.model || "")}</span>
      </div>
      <h3>${esc(item.question)}</h3>
      <pre class="answer-text">${esc(item.answer)}</pre>
      ${item.comment ? `<p class="comment"><strong>User comment:</strong> ${esc(item.comment)}</p>` : ""}
      <details><summary>Sources shown (${item.sources.length})</summary><ul class="source-list">${sources}</ul></details>
      ${warnings}
      ${review}
    </article>`;
}

async function review(form) {
  const note = $("input", form).value.trim();
  const button = $("button", form);
  button.disabled = true;
  try {
    const response = await fetch(`/api/admin/feedback/${form.dataset.id}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ note }),
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    load();
  } catch (error) {
    console.error(error);
    button.disabled = false;
    alert("Could not save the review. Please try again.");
  }
}

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
