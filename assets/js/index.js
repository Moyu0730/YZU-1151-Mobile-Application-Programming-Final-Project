"use strict";

// API contract: README "Web UI and API Contract".
const API = "/api/papers";
const MAX_RETRY = 2;
const LABELS = { title: "Title", outline: "Outline", introduction: "Introduction", related_work: "Related Work", method: "Method",
                 results: "Results", abstract: "Abstract", conclusion: "Conclusion" };
const REDO_SECTIONS = ["introduction", "related_work", "method", "results", "abstract", "conclusion"];

// Paper Format (README). These mirror core/paper.py; tests/test_paper.py fails if they drift apart.
const WATERMARK = "\u672c\u6587\u7531 AI \u552c\u721b\u7522\u751f\uff0c\u5167\u5bb9\u7d14\u5c6c\u865b\u69cb";
const BODY_SECTIONS = ["introduction", "related_work", "method", "results", "conclusion"];
const PAPER_HEADINGS = {
  abstract: "\u6458\u8981",
  introduction: "\u4e00\u3001\u7dd2\u8ad6",
  related_work: "\u4e8c\u3001\u6587\u737b\u63a2\u8a0e",
  method: "\u4e09\u3001\u7814\u7a76\u65b9\u6cd5",
  results: "\u56db\u3001\u7814\u7a76\u7d50\u679c",
  conclusion: "\u4e94\u3001\u7d50\u8ad6",
  references: "\u53c3\u8003\u6587\u737b",
};
const KEYWORDS_LABEL = "\u95dc\u9375\u8a5e\uff1a";
const LIST_SEPARATOR = "\u3001";
const FIGURE_LABEL = "\u5716";
const TABLE_LABEL = "\u8868";
const CAPTION_GAP = "\u3000";
const STAGE_TEXT = { idle: "Waiting", running: "Running", review: "Needs review", done: "Done" };

const $ = (sel, root = document) => root.querySelector(sel);
const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};

let paper = null;  // latest Paper.to_dict() from the backend

// ---------- Progress ----------
function log(message) {
  const item = el("li");
  item.append(el("time", "", new Date().toLocaleTimeString("en-GB")), message);
  $("#log").append(item);
  item.scrollIntoView({ block: "nearest" });
}

function setStage(stage, value) {
  const node = $(`.stage[data-stage="${stage}"]`);
  if (!node) return;
  node.dataset.state = value;
  $(".status", node).textContent = STAGE_TEXT[value] ?? value;
}

function setAgent(agent, value) {
  const node = $(`.agent[data-agent="${agent}"]`);
  if (node) node.dataset.state = value;
  updateOverall();
}

// The bar at the top of Progress: how many agents are done.
function updateOverall() {
  const agents = document.querySelectorAll(".agent");
  const done = [...agents].filter((a) => a.dataset.state === "done").length;
  const bar = $("#overall");
  bar.style.setProperty("--done", done / agents.length);
  bar.setAttribute("aria-valuemax", agents.length);
  bar.setAttribute("aria-valuenow", done);
  $("#overall-text").textContent = `${done} / ${agents.length}`;
}

function renderChecks(checks) {
  $("#checks").replaceChildren(...checks.map(({ label, ok }) => {
    const item = el("li", "check", `${ok ? "✓" : "✗"} ${label}`);
    item.dataset.state = ok ? "pass" : "fail";
    return item;
  }));
}

// The backend explains a refusal in "detail" (for example, the pipeline is not merged yet).
async function failure(response, action) {
  const detail = await response.json().then((body) => body.detail, () => null);
  return `${action} (HTTP ${response.status})${typeof detail === "string" ? `: ${detail}` : ""}`;
}

function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove("show"), 3200);
}

// ---------- Paper preview ----------
function paragraphs(parent, text, revised) {
  for (const chunk of text.split(/\n+/)) if (chunk.trim()) parent.append(el("p", revised ? "revised" : "", chunk));
}

function skeleton(parent, lines = 3) {
  for (let i = 0; i < lines; i++) parent.append(el("span", i === lines - 1 ? "skeleton short" : "skeleton"));
}

function apaAuthors(authors) {
  return authors.length > 1 ? `${authors.slice(0, -1).join(", ")}, & ${authors.at(-1)}` : authors.join("");
}

// Figure captions go below the figure, table captions above the table, both numbered from 1.
function figureNode({ caption, path }, number) {
  const figure = el("figure");
  const image = el("img");
  image.src = `/${path}`;
  image.alt = caption;
  figure.append(image, el("figcaption", "", `${FIGURE_LABEL} ${number}${CAPTION_GAP}${caption}`));
  return figure;
}

function tableNode({ caption, headers, rows }, number) {
  const fragment = document.createDocumentFragment();
  const table = el("table");
  const headRow = el("tr");
  headers.forEach((h) => headRow.append(el("th", "", h)));
  const thead = el("thead");
  thead.append(headRow);
  const tbody = el("tbody");
  rows.forEach((row) => { const tr = el("tr"); row.forEach((c) => tr.append(el("td", "", c))); tbody.append(tr); });
  table.append(thead, tbody);
  fragment.append(el("div", "table-caption", `${TABLE_LABEL} ${number}${CAPTION_GAP}${caption}`), table);
  return fragment;
}

function renderPaper() {
  const p = paper;
  const revised = (name) => (p.retries?.[name] ?? 0) > 0;
  const root = $("#paper");
  root.replaceChildren();
  $("#empty").hidden = true;
  root.hidden = false;

  const title = el("h2", "paper-title");
  p.title ? (title.textContent = p.title) : skeleton(title, 1);
  root.append(title);

  const affiliations = [...new Set((p.authors ?? []).map((a) => a.affiliation))];
  const authors = el("p", "paper-authors");
  (p.authors ?? []).forEach((a, i) => {
    authors.append(`${i ? ", " : ""}${a.name}`);
    authors.append(el("sup", "", String(affiliations.indexOf(a.affiliation) + 1)));
  });
  root.append(authors, el("p", "paper-affiliations", affiliations.map((a, i) => `${i + 1} ${a}`).join("   ")));

  const abstractSection = el("section", "abstract");
  abstractSection.append(el("h3", "", PAPER_HEADINGS.abstract));
  if (p.abstract) {
    paragraphs(abstractSection, p.abstract, revised("abstract"));
    if (p.keywords?.length) {
      const line = el("p", "keywords");
      line.append(el("b", "", KEYWORDS_LABEL), p.keywords.join(LIST_SEPARATOR));
      abstractSection.append(line);
    }
  } else skeleton(abstractSection);
  root.append(abstractSection);

  for (const section of BODY_SECTIONS) {
    root.append(el("h3", "", PAPER_HEADINGS[section]));
    if (!p[section]) { skeleton(root, 4); continue; }
    paragraphs(root, p[section], revised(section));
    if (section === "results") {
      (p.figures ?? []).forEach((f, i) => root.append(figureNode(f, i + 1)));
      (p.tables ?? []).forEach((t, i) => root.append(tableNode(t, i + 1)));
    }
  }

  if (p.references?.length) {
    root.append(el("h3", "", PAPER_HEADINGS.references));
    for (const r of p.references) {
      const ref = el("li", "reference", `${apaAuthors(r.authors)} (${r.year}). ${r.title}. `);
      ref.append(el("i", "", [r.journal, r.volume].filter(Boolean).join(", ")));
      ref.append(`${r.issue ? `(${r.issue})` : ""}${r.pages ? `, ${r.pages}` : ""}.`);
      root.append(ref);
    }
  }
}

// ---------- Advisor (human-in-the-loop) ----------
function ask(title, body, buttons) {
  const dialog = $("#advisor");
  $("#advisor-title").textContent = title;
  $("#advisor-body").replaceChildren(...body);
  const foot = $("#advisor-foot");
  foot.replaceChildren();
  return new Promise((resolve) => {
    for (const { label, cls, disabled, value } of buttons) {
      const button = el("button", `button ${cls}`, label);
      button.type = "button";
      button.disabled = Boolean(disabled);
      button.addEventListener("click", () => { dialog.close(); resolve(value()); });
      foot.append(button);
    }
    dialog.showModal();
    foot.lastChild.focus();
  });
}

function feedbackField(placeholder) {
  const wrap = el("div", "field");
  const label = el("label", "", "Feedback for the agent (optional)");
  const box = el("textarea");
  box.id = "advisor-feedback";
  box.rows = 2;
  box.placeholder = placeholder;
  label.htmlFor = box.id;
  wrap.append(label, box);
  return wrap;
}

const used = (section) => paper?.retries?.[section] ?? 0;

function reviewOutline() {
  const left = MAX_RETRY - used("outline");
  return ask("Advisor review: outline", [
    el("p", "", `Title: ${paper?.title ?? ""}`),
    el("pre", "outline-box", paper?.outline ?? ""),
    feedbackField("e.g. Make it even more absurd"),
  ], [
    { label: `Send back (${left} left)`, cls: "button-warn", disabled: left <= 0,
      value: () => ({ action: "redo", section: "outline", feedback: $("#advisor-feedback").value }) },
    { label: "Approve outline", cls: "button-ok", value: () => ({ action: "approve" }) },
  ]);
}

function reviewPaper(reviews) {
  const cards = reviews.map(({ reviewer, verdict, text }) => {
    const card = el("article", "review-card");
    const head = el("header", "", reviewer);
    if (verdict) head.append(el("span", "verdict", verdict));
    card.append(head, el("p", "", text));
    return card;
  });
  const pick = el("div", "field");
  const label = el("label", "", "Which section should be rewritten?");
  const select = el("select");
  select.id = "redo-section";
  label.htmlFor = select.id;
  for (const s of REDO_SECTIONS) {
    const option = el("option", "", `${LABELS[s]} (sent back ${used(s)}/${MAX_RETRY})`);
    option.value = s;
    option.disabled = used(s) >= MAX_RETRY;
    select.append(option);
  }
  const firstOpen = [...select.options].find((o) => !o.disabled);
  if (firstOpen) select.value = firstOpen.value;
  pick.append(label, select);
  return ask("Advisor review: reviewer comments", [...cards, pick, feedbackField("e.g. Make the effect size smaller so nobody notices")], [
    { label: "Send this section back", cls: "button-warn", disabled: !firstOpen,
      value: () => ({ action: "redo", section: select.value, feedback: $("#advisor-feedback").value }) },
    { label: "Approve and export", cls: "button-ok", value: () => ({ action: "approve" }) },
  ]);
}

async function answer(id, request) {
  const decision = request.kind === "outline" ? await reviewOutline() : await reviewPaper(request.reviews ?? []);
  log(decision.action === "approve" ? "Advisor: approved" : `Advisor: sent back ${LABELS[decision.section]}`);
  const response = await fetch(`${API}/${encodeURIComponent(id)}/responses`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ request_id: request.request_id, ...decision }),
  });
  if (!response.ok) toast(await failure(response, "Failed to send the review decision"));
}

// ---------- Run ----------
function listen(id) {
  return new Promise((resolve, reject) => {
    const events = new EventSource(`${API}/${encodeURIComponent(id)}/events`);
    const on = (type, handler) => events.addEventListener(type, (e) => handler(JSON.parse(e.data)));
    on("stage", ({ stage, state }) => setStage(stage, state));
    on("agent", ({ agent, state }) => setAgent(agent, state));
    on("log", ({ message }) => log(message));
    on("paper", (data) => { paper = data; renderPaper(); });
    on("request", (request) => answer(id, request).catch((error) => toast(error.message)));
    on("checks", ({ checks }) => renderChecks(checks));
    on("done", () => { events.close(); resolve(); });
    on("failed", ({ message }) => { events.close(); reject(new Error(message)); });
    // EventSource would reconnect forever; a dropped stream ends this run instead.
    events.onerror = () => { events.close(); reject(new Error("Lost the connection to the backend")); };
  });
}

function reset() {
  paper = null;
  document.querySelectorAll(".stage").forEach((s) => setStage(s.dataset.stage, "idle"));
  document.querySelectorAll(".agent").forEach((a) => delete a.dataset.state);
  updateOverall();
  $("#log").replaceChildren();
  $("#paper").replaceChildren();
  $("#paper").hidden = true;
  $("#empty").hidden = false;
  $("#download-word").disabled = true;
  $("#download-pdf").disabled = true;
}

let currentId = null;

$("#compose").addEventListener("submit", async (event) => {
  event.preventDefault();
  const topic = $("#topic").value.trim();
  if (!topic) return;
  const button = $("#generate");
  button.disabled = true;
  button.textContent = "Generating…";
  reset();
  try {
    const form = new FormData();
    form.append("topic", topic);
    const figure = $("#figure").files[0];
    if (figure) form.append("figure", figure);
    const response = await fetch(API, { method: "POST", body: form });
    if (!response.ok) throw new Error(await failure(response, "Failed to create the paper"));
    currentId = (await response.json()).id;
    log(`Topic received: "${topic}"`);
    await listen(currentId);
    $("#download-word").disabled = false;
    $("#download-pdf").disabled = false;
    log("Done! The paper is ready to download");
    toast("Paper generated");
  } catch (error) {
    const message = error instanceof TypeError ? "Cannot reach the backend. Start it with: python app_web.py" : error.message;
    log(`Error: ${message}`);
    toast(message);
  } finally {
    button.disabled = false;
    button.textContent = "Generate another";
  }
});

const countTopic = () => { $("#topic-count").textContent = `${$("#topic").value.length} / 120`; };
$("#topic").addEventListener("input", countTopic);
document.querySelectorAll(".chip").forEach((chip) =>
  chip.addEventListener("click", () => { $("#topic").value = chip.textContent; countTopic(); $("#topic").focus(); }));

// The advisor must decide; Esc must not silently skip a review.
$("#advisor").addEventListener("cancel", (event) => event.preventDefault());

for (const format of ["word", "pdf"]) {
  $(`#download-${format}`).addEventListener("click", () => {
    const ext = format === "word" ? "docx" : "pdf";
    location.href = `${API}/${encodeURIComponent(currentId)}/download?format=${ext}`;
  });
}

$("#figure").addEventListener("change", (event) => {
  const file = event.target.files[0];
  $("#figure-name").textContent = file ? `Figure: ${file.name}` : "Add a figure (optional)";
});

// ---------- Control Panel ----------
// Look settings, saved in this browser only. Defaults are the options checked in index.html.
const SETTINGS_KEY = "bs-settings";
const controls = $("#controls");
const DEFAULTS = Object.fromEntries(new FormData(controls));
const saved = JSON.parse(localStorage.getItem(SETTINGS_KEY)) ?? {};
let settings = Object.fromEntries(Object.entries(DEFAULTS).map(([name, value]) => [name, saved[name] ?? value]));

function applySettings() {
  const root = document.documentElement;
  const { scale, ...options } = settings;  // every other option is a data-* attribute the CSS reads
  Object.assign(root.dataset, options);
  root.style.setProperty("--scale", scale);
}

for (const [name, value] of Object.entries(settings)) {
  const input = controls.querySelector(`input[name="${name}"][value="${value}"]`);
  if (input) input.checked = true;
  else settings[name] = DEFAULTS[name];  // a saved value this page no longer offers
}
applySettings();

controls.addEventListener("change", () => {
  settings = Object.fromEntries(new FormData(controls));
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  applySettings();
});
// The form puts the checked defaults back by itself.
controls.addEventListener("reset", () => {
  settings = { ...DEFAULTS };
  localStorage.removeItem(SETTINGS_KEY);
  applySettings();
});

$(".page-header").textContent = WATERMARK;
updateOverall();
