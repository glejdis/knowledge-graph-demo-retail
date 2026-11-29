// Chat UI. No framework and no build step; every piece of text is inserted with textContent (never innerHTML).

import { createGraphView } from "./graph.js";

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

// Tokens inside a line: **bold** and [file.md] citations (the server has already turned the service's markers into these).
const INLINE = /(\*\*[^*]+\*\*|\[[^\]\n]+\.md\])/g;

function appendInline(parent, text) {
  for (const part of text.split(INLINE)) {
    if (!part) continue;
    if (part.startsWith("**") && part.endsWith("**")) {
      const strong = document.createElement("strong");
      strong.textContent = part.slice(2, -2);
      parent.append(strong);
    } else if (part.startsWith("[") && part.endsWith("]")) {
      parent.append(citation(part.slice(1, -1)));
    } else {
      parent.append(part);
    }
  }
}

function citation(name) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "cite";
  button.textContent = name;
  button.addEventListener("click", () => highlightEvidence(name));
  return button;
}

// Minimal Markdown: headings, paragraphs, "-" / "*" bullet lists and "1." numbered lists.
function renderAnswer(text) {
  const fragment = document.createDocumentFragment();
  let list = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const heading = line.match(/^#{1,6}\s+(.*)/);
    const bullet = line.match(/^[-*]\s+(.*)/);
    const numbered = line.match(/^\d+[.)]\s+(.*)/);
    if (heading) {
      list = null;
      const title = document.createElement("h4");
      appendInline(title, heading[1]);
      fragment.append(title);
    } else if (bullet || numbered) {
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== tag) {
        list = document.createElement(tag);
        fragment.append(list);
      }
      const item = document.createElement("li");
      appendInline(item, (bullet || numbered)[1]);
      list.append(item);
    } else if (line) {
      list = null;
      const paragraph = document.createElement("p");
      appendInline(paragraph, line);
      fragment.append(paragraph);
    } else {
      list = null;
    }
  }
  return fragment;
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

function renderEvidence(evidence, toolCalls) {
  activityEl.replaceChildren();
  if (toolCalls.length) {
    activityEl.append(`Knowledge base calls: ${toolCalls.length}`);
    for (const call of toolCalls) {
      const code = document.createElement("code");
      code.textContent = `${call.name}${call.arguments ? " " + call.arguments : ""}`;
      activityEl.append(code);
    }
  }

  evidenceListEl.replaceChildren();
  evidenceHintEl.hidden = evidence.length > 0;
  for (const item of evidence) {
    const li = document.createElement("li");
    li.className = "evidence-item";
    li.dataset.title = item.title;
    const title = document.createElement("h3");
    title.textContent = item.title;
    const snippet = document.createElement("p");
    snippet.textContent = item.snippet;
    li.append(title, snippet);
    evidenceListEl.append(li);
  }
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
    addMessage("assistant", renderAnswer(body.answer));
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
