// Chat UI. No framework and no build step; every piece of text is inserted with textContent (never innerHTML).

import { createGraphView } from "./graph.js";
import { renderMarkdown } from "./markdown.js";

const messagesEl = document.getElementById("messages");
const samplesEl = document.getElementById("samples");
const composerEl = document.getElementById("composer");
const inputEl = document.getElementById("input");
const sendEl = document.getElementById("send");
const statusEl = document.getElementById("status");
const activityEl = document.getElementById("activity");
const evidenceListEl = document.getElementById("evidence-list");
const evidenceHintEl = document.getElementById("evidence-hint");
const layoutEl = document.getElementById("layout");
const tabEvidenceEl = document.getElementById("tab-evidence");
const tabGraphEl = document.getElementById("tab-graph");
const graphBadgeEl = document.getElementById("graph-badge");
const evidenceViewEl = document.getElementById("evidence-view");
const graphViewEl = document.getElementById("graph-view");

const graphView = createGraphView();
let conversationId = null;
let busy = false;
let graphOpen = false;

// --- Tabs --------------------------------------------------------------------------------------------------

function selectTab(name) {
  graphOpen = name === "graph";
  tabEvidenceEl.setAttribute("aria-selected", String(!graphOpen));
  tabGraphEl.setAttribute("aria-selected", String(graphOpen));
  evidenceViewEl.hidden = graphOpen;
  graphViewEl.hidden = !graphOpen;
  layoutEl.classList.toggle("graph-open", graphOpen); // the graph gets the wider column
  if (graphOpen) {
    graphBadgeEl.hidden = true;
    graphView.show();
  } else {
    graphView.hide();
  }
  // The address follows the open tab, so the Graph tab has a link of its own: the app's address plus #graph.
  history.replaceState(null, "", graphOpen ? "#graph" : location.pathname + location.search);
}

// A link that ends in #graph opens the Graph tab. The tab exists only when the app can read the graph.
function openTabFromAddress() {
  const graph = location.hash === "#graph" && !tabGraphEl.hidden;
  selectTab(graph ? "graph" : "evidence");
  if (graph) tabGraphEl.scrollIntoView(); // on a narrow screen the tabs sit below the chat
}

// Tell the Graph tab which entities the latest answer is built on; the tab shows how many while it is closed.
function markGraphEntities(names) {
  const count = graphView.highlight(names);
  graphBadgeEl.textContent = String(count);
  graphBadgeEl.hidden = graphOpen || count === 0;
}

// --- Rendering ---------------------------------------------------------------------------------------------

// In an answer, a file name in brackets is a citation (the server has already turned the service's markers into these).
// It is a button that jumps to the passage in the Evidence tab.
function citation(name) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "cite";
  button.textContent = name;
  button.addEventListener("click", () => highlightEvidence(name));
  return button;
}

// The model now and then cites a file that the knowledge base returned no passage of. There is nothing to jump to, so
// the citation says so instead of looking like a link.
function unverifiedCitation(name) {
  const mark = document.createElement("span");
  mark.className = "cite-unverified";
  mark.textContent = `${name} · not in the evidence`;
  mark.title = "The answer cites this file, but the knowledge base returned no passage of it.";
  return mark;
}

function citationRenderer(unverified) {
  const names = new Set(unverified);
  return (name) => (names.has(name) ? unverifiedCitation(name) : citation(name));
}

function addMessage(kind, content) {
  const el = document.createElement("div");
  el.className = `message ${kind}`;
  if (typeof content === "string") el.textContent = content;
  else el.append(content);
  messagesEl.append(el);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return el;
}

const DEFAULT_HINT = evidenceHintEl.textContent;

// What the agent asked the knowledge base. A call whose arguments hold no questions shows them as they are.
function renderActivity(toolCalls) {
  activityEl.replaceChildren();
  if (!toolCalls.length) return;
  const list = document.createElement("ol");
  for (const call of toolCalls) {
    const questions = call.queries?.length ? call.queries : [call.arguments || call.name];
    for (const question of questions) {
      const item = document.createElement("li");
      item.textContent = question;
      item.classList.toggle("raw", !call.queries?.length);
      item.classList.toggle("failed", call.status === "failed");
      list.append(item);
    }
  }
  const title = document.createElement("strong");
  title.textContent = "Asked the knowledge base";
  activityEl.append(title, list);
}

function evidenceCard(item) {
  const li = document.createElement("li");
  li.className = "evidence-item";
  li.classList.toggle("cited", item.cited);
  li.dataset.title = item.title;
  const title = document.createElement("h3");
  title.textContent = item.title;
  if (item.cited) {
    const pill = document.createElement("span");
    pill.className = "pill";
    pill.textContent = "cited";
    title.append(pill);
  }
  const body = document.createElement("div");
  body.className = "evidence-body";
  body.append(renderMarkdown(item.snippet));
  li.append(title, body);
  return li;
}

function evidenceSummary(evidence) {
  if (!evidence.length) return DEFAULT_HINT;
  const cited = new Set(evidence.filter((item) => item.cited).map((item) => item.title)).size;
  const passages = `${evidence.length} ${evidence.length === 1 ? "passage" : "passages"} retrieved`;
  const documents = cited ? `${cited} ${cited === 1 ? "document" : "documents"}` : "no document";
  return `${passages}; the answer cites ${documents}. Select a citation to jump to its source.`;
}

// The server lists the passages of the cited documents right after the graph result and marks them.
function renderEvidence(evidence, toolCalls) {
  renderActivity(toolCalls);

  evidenceListEl.replaceChildren();
  let seenCited = false;
  let dividerShown = false;
  for (const item of evidence) {
    seenCited ||= item.cited;
    if (seenCited && !item.cited && !dividerShown) {
      dividerShown = true;
      const divider = document.createElement("li");
      divider.className = "evidence-divider";
      divider.textContent = "Also retrieved";
      evidenceListEl.append(divider);
    }
    evidenceListEl.append(evidenceCard(item));
  }
  evidenceHintEl.textContent = evidenceSummary(evidence);
}

function highlightEvidence(name) {
  selectTab("evidence"); // a citation points at the evidence, wherever the user is looking
  let found = null;
  for (const li of evidenceListEl.children) {
    const match = li.dataset.title === name;
    li.classList.toggle("highlight", match);
    if (match && !found) found = li;
  }
  found?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// --- Talking to the API ------------------------------------------------------------------------------------

async function send(message) {
  if (busy || !message.trim()) return;
  busy = true;
  sendEl.disabled = true;
  samplesEl.replaceChildren();
  addMessage("user", message);
  const pending = addMessage("assistant pending", "Searching the knowledge base and writing an answer…");

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, conversation_id: conversationId }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);

    conversationId = body.conversation_id;
    pending.remove();
    addMessage("assistant", renderMarkdown(body.answer, { citation: citationRenderer(body.unverified_citations || []) }));
    renderEvidence(body.evidence, body.tool_calls);
    markGraphEntities(body.graph_entities || []);
  } catch (error) {
    pending.remove();
    addMessage("error", error.message);
  } finally {
    busy = false;
    sendEl.disabled = false;
    inputEl.focus();
  }
}

function showStatus(config) {
  statusEl.hidden = false;
  if (config.offline) {
    statusEl.textContent = "Offline preview";
    statusEl.classList.add("warn");
  } else if (!config.configured) {
    statusEl.textContent = "Not configured";
    statusEl.classList.add("warn");
  } else {
    statusEl.textContent = `Agent: ${config.agent_name}`;
  }
}

async function init() {
  const config = await fetch("/api/config").then((r) => r.json());
  showStatus(config);
  tabGraphEl.hidden = !config.graph;
  if (location.hash === "#graph") openTabFromAddress();
  for (const question of config.samples) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sample";
    button.textContent = question;
    button.addEventListener("click", () => send(question));
    samplesEl.append(button);
  }
  if (!config.configured) {
    addMessage("error", "The app is not configured. Set FOUNDRY_PROJECT_ENDPOINT and AGENT_NAME, or start it with APP_MODE=offline.");
  }
}

tabEvidenceEl.addEventListener("click", () => selectTab("evidence"));
tabGraphEl.addEventListener("click", () => selectTab("graph"));
window.addEventListener("hashchange", openTabFromAddress);

composerEl.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = inputEl.value;
  inputEl.value = "";
  send(message);
});

inputEl.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    composerEl.requestSubmit();
  }
});

init();
