// Chat UI. No framework and no build step; every piece of text is inserted with textContent (never innerHTML).

const messagesEl = document.getElementById("messages");
const samplesEl = document.getElementById("samples");
const composerEl = document.getElementById("composer");
const inputEl = document.getElementById("input");
const sendEl = document.getElementById("send");
const statusEl = document.getElementById("status");
const activityEl = document.getElementById("activity");
const evidenceListEl = document.getElementById("evidence-list");
const evidenceHintEl = document.getElementById("evidence-hint");

let conversationId = null;
let busy = false;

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
