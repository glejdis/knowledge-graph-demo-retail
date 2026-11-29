// Graph tab: draws the entity graph that /api/graph reads from the search service, keeps it fresh, and lights up the
// entities behind the latest answer. Text is always inserted as text, never as HTML.

// The graph library is loaded the first time the tab opens, so the chat does not depend on a CDN.
const LIBRARIES = [
  {
    src: "https://cdn.jsdelivr.net/npm/cytoscape@3.34.4/dist/cytoscape.min.js",
    integrity: "sha384-lyd1lDWZ623YSUJ/wMQH50y+T81dWKJk7ZoFdYWXQS83b0+QpW0pgdfXEnQnXL/X",
    loaded: () => typeof cytoscape !== "undefined",
  },
  {
    src: "https://cdn.jsdelivr.net/npm/cytoscape-dagre@4.0.1/dist/cytoscape-dagre.min.js",
    integrity: "sha384-CIu9EFddQ0GplFvevqHZ1sIPo1IRXFvxHd0A6jaJ3m052fy+mDfer/ItnvIS5uY3",
    loaded: () => typeof cytoscapeDagre !== "undefined",
  },
];

const REFRESH_MS = 30_000;
// Neighbouring colours in this list are far apart, because the types are coloured in alphabetical order.
const PALETTE = ["#0f6cbd", "#c2570c", "#12805c", "#7c3aed", "#0e7490", "#c4314b", "#8a6d00", "#475569"];
const ACCENT = "#0f6cbd";

const STYLE = [
  {
    selector: "node",
    style: {
      "background-color": "data(colour)", label: "data(label)", color: "#fff", "font-size": 11, shape: "round-rectangle",
      "text-valign": "center", "text-halign": "center", "text-wrap": "wrap", "text-max-width": 120, width: "label", height: "label", padding: 7,
    },
  },
  {
    selector: "edge",
    style: {
      width: 1.4, "line-color": "#a3b1c6", "target-arrow-color": "#a3b1c6", "target-arrow-shape": "triangle", "curve-style": "bezier",
      "font-size": 9, color: "#334155", "text-rotation": "autorotate",
      "text-background-color": "#fff", "text-background-opacity": 1, "text-background-padding": 2,
    },
  },
  // Predicate names are shown for the focused neighbourhood, the lit arrows and the arrow under the pointer, so the
  // overview stays readable.
  { selector: "edge.labelled, edge.hover, edge:selected", style: { label: "data(label)" } },
  { selector: "node.lit", style: { "border-width": 3, "border-color": "#111827" } },
  { selector: "edge.lit", style: { width: 2.6, "line-color": ACCENT, "target-arrow-color": ACCENT } },
  { selector: "node:selected", style: { "border-width": 4, "border-color": ACCENT } },
  { selector: "edge:selected", style: { width: 3, "line-color": ACCENT, "target-arrow-color": ACCENT } },
  { selector: ".dim", style: { opacity: 0.16 } },
  { selector: ".hidden", style: { display: "none" } },
];

const LAYOUT = { name: "dagre", rankDir: "TB", nodeSep: 14, rankSep: 90, edgeSep: 10, fit: true, padding: 20 };

// --- DOM helpers ---------------------------------------------------------------------------------------------

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function loadScript({ src, integrity }) {
  return new Promise((resolve, reject) => {
    const failed = () => reject(new Error("The graph library could not be loaded. Check the connection and refresh."));
    document.head.append(Object.assign(document.createElement("script"), { src, integrity, crossOrigin: "anonymous", onload: resolve, onerror: failed }));
  });
}

// Wrap the names of the two entities in <mark> so the sentence that states the relationship stands out.
function highlighted(text, names) {
  const escaped = names.filter(Boolean).map((name) => name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!escaped.length) return [text];
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(new RegExp(escaped.join("|"), "gi"))) {
    parts.push(text.slice(last, match.index), el("mark", { textContent: match[0] }));
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  return parts;
}

// --- the view ------------------------------------------------------------------------------------------------

export function createGraphView() {
  const $ = (id) => document.getElementById(id);
  const canvasEl = $("graph-canvas");
  const legendEl = $("graph-legend");
  const detailEl = $("graph-detail");
  const statusEl = $("graph-status");
  const clearEl = $("graph-clear");
  const refreshEl = $("graph-refresh");

  let cy = null;
  let graph = null;
  let signature = "";
  let visible = false;
  let timer = null;
  let registered = false;
  let answerNames = new Set(); // names of the entities behind the latest answer
  let selected = null; // id of the selected box or arrow
  let types = [];

  const colourOf = (type) => PALETTE[types.indexOf(type) % PALETTE.length];
  const nodeById = (id) => graph.nodes.find((node) => node.id === id);

  // --- loading ---------------------------------------------------------------------------------------------

  async function ensureLibraries() {
    for (const library of LIBRARIES) if (!library.loaded()) await loadScript(library);
    if (!registered) {
      cytoscape.use(cytoscapeDagre);
      registered = true;
    }
  }

  async function load() {
    refreshEl.disabled = true;
    try {
      await ensureLibraries();
      const response = await fetch("/api/graph");
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
      update(body);
    } catch (error) {
      statusEl.textContent = "The graph could not be loaded.";
      detailEl.replaceChildren(el("p", { className: "graph-error", textContent: error.message }));
    } finally {
      refreshEl.disabled = false;
    }
  }

  function update(next) {
    const nextSignature = JSON.stringify([next.nodes.map((n) => [n.id, n.name, n.type]), next.edges.map((e) => [e.id, e.source, e.target, e.predicate])]);
    const changed = nextSignature !== signature;
    graph = next;
    if (changed || !cy) {
      signature = nextSignature;
      types = [...new Set(graph.nodes.map((node) => node.type))].sort();
      draw();
    }
    applyHighlight();
    updateBar();
  }

  function updateBar() {
    const lit = cy ? cy.nodes(".lit").length : 0;
    const time = new Date(graph.loaded_at).toLocaleTimeString();
    const base = `${graph.nodes.length} entities · ${graph.edges.length} relationships · updated ${time}`;
    statusEl.textContent = lit ? `${base} · ${lit} lit by the latest answer` : base;
    statusEl.title = `Read from ${graph.index}`;
    clearEl.hidden = !lit;
  }

  // --- drawing ---------------------------------------------------------------------------------------------

  function draw() {
    cy?.destroy();
    cy = null;
    selected = null;
    if (!graph.nodes.length) {
      legendEl.replaceChildren();
      detailEl.replaceChildren(el("p", { textContent: "The graph is empty. Ingestion may still be running." }));
      return;
    }
    cy = cytoscape({
      container: canvasEl,
      elements: [
        ...graph.nodes.map((n) => ({ data: { id: n.id, label: n.name, name: n.name, type: n.type, colour: colourOf(n.type) } })),
        ...graph.edges.map((e) => ({ data: { id: e.id, source: e.source, target: e.target, label: e.predicate } })),
      ],
      style: STYLE,
      layout: LAYOUT,
      minZoom: 0.2,
      maxZoom: 2.5,
      wheelSensitivity: 0.3,
    });
    cy.on("tap", "node", (event) => select(event.target.id()));
    cy.on("tap", "edge", (event) => select(event.target.id()));
    cy.on("tap", (event) => event.target === cy && select(null));
    cy.on("mouseover", "edge", (event) => event.target.addClass("hover"));
    cy.on("mouseout", "edge", (event) => event.target.removeClass("hover"));
    createLegend();
    showIntro();
  }

  function createLegend() {
    legendEl.replaceChildren(
      ...types.map((type) => {
        const count = graph.nodes.filter((node) => node.type === type).length;
        const chip = el("button", { type: "button", className: "chip" }, el("span", { className: "dot", style: `background:${colourOf(type)}` }), `${type} ${count}`);
        chip.onclick = () => {
          chip.classList.toggle("off");
          cy.nodes(`[type = "${type}"]`).toggleClass("hidden");
        };
        return chip;
      }),
    );
  }

  // --- highlight -------------------------------------------------------------------------------------------

  // A selection focuses its neighbourhood. Without one, the entities behind the latest answer are lit.
  function applyHighlight() {
    if (!cy) return;
    cy.elements().removeClass("dim labelled lit").unselect();
    const focus = selected ? cy.getElementById(selected) : null;
    if (focus && focus.nonempty()) {
      focus.select();
      const near = focus.isEdge() ? focus.union(focus.connectedNodes()) : focus.closedNeighborhood();
      cy.elements().addClass("dim");
      near.removeClass("dim");
      near.edges().addClass("labelled");
      return;
    }
    selected = null;
    const lit = cy.nodes().filter((node) => answerNames.has(node.data("name")));
    if (lit.empty()) return;
    const links = lit.edgesWith(lit);
    cy.elements().addClass("dim");
    lit.union(links).removeClass("dim").addClass("lit");
    links.addClass("labelled");
  }

  function select(id) {
    selected = id;
    applyHighlight();
    if (!id) showIntro();
    else if (graph.edges.some((edge) => edge.id === id)) showRelationship(id);
    else showEntity(id);
  }

  // --- details ---------------------------------------------------------------------------------------------

  const link = (text, onclick) => el("button", { type: "button", className: "link-button", textContent: text, onclick });
  const predicate = (name) => el("span", { className: "predicate", textContent: name });

  function section(title, rows) {
    if (!rows.length) return [];
    return [el("h4", { textContent: title }), el("ul", {}, ...rows.map((row) => el("li", {}, ...row)))];
  }

  function showIntro() {
    detailEl.replaceChildren(
      el("p", {
        className: "hint",
        textContent: "Each box is an entity that Foundry IQ extracted from the documents; each arrow is a relationship. Select a box to see how it connects, or an arrow to read the passages that state it. Boxes with a dark outline are the ones behind the latest answer.",
      }),
    );
  }

  function relationRow(arrow, edge, otherId) {
    return [el("span", { className: "muted", textContent: `${arrow} ` }), predicate(edge.predicate), " ", link(nodeById(otherId).name, () => focusEntity(otherId))];
  }

  function showEntity(id) {
    const node = nodeById(id);
    const outgoing = graph.edges.filter((edge) => edge.source === id);
    const incoming = graph.edges.filter((edge) => edge.target === id);
    const files = [...new Set([...outgoing, ...incoming].flatMap((edge) => edge.passages.map((p) => graph.passages[p].file)))].sort();
    detailEl.replaceChildren(
      el("h3", {}, node.name, " ", el("span", { className: "type-badge", textContent: node.type, style: `background:${colourOf(node.type)}` })),
      ...section("Relationships", [
        ...outgoing.map((edge) => relationRow("→", edge, edge.target)),
        ...incoming.map((edge) => relationRow("←", edge, edge.source)),
      ]),
      ...section("Stated in", files.map((file) => [el("span", { className: "muted", textContent: file })])),
    );
  }

  function showRelationship(id) {
    const edge = graph.edges.find((candidate) => candidate.id === id);
    const from = nodeById(edge.source);
    const to = nodeById(edge.target);
    const count = edge.passages.length;
    detailEl.replaceChildren(
      el("h3", {}, link(from.name, () => focusEntity(from.id)), " ", predicate(edge.predicate), " ", link(to.name, () => focusEntity(to.id))),
      el("p", { className: "muted", textContent: `Stated in ${count} ${count === 1 ? "passage" : "passages"}` }),
      ...edge.passages.map((passageId) => {
        const passage = graph.passages[passageId];
        return el("article", { className: "passage" }, el("h5", { textContent: passage.file }), el("pre", {}, ...highlighted(passage.text, [from.name, to.name])));
      }),
    );
  }

  // Move to a box from a link in the details, and bring it into view if the user has zoomed away from it.
  function focusEntity(id) {
    select(id);
    const node = cy.getElementById(id);
    const view = cy.extent();
    const { x, y } = node.position();
    if (x < view.x1 || x > view.x2 || y < view.y1 || y > view.y2) cy.animate({ center: { eles: node }, duration: 200 });
  }

  // --- public ----------------------------------------------------------------------------------------------

  function startRefreshing() {
    clearInterval(timer);
    timer = setInterval(() => visible && !document.hidden && load(), REFRESH_MS);
  }

  clearEl.onclick = () => {
    answerNames = new Set();
    applyHighlight();
    updateBar();
  };
  refreshEl.onclick = load;

  // Keep the picture fitted to its container: when the tab opens, the column widens, or the window changes size.
  new ResizeObserver(() => {
    if (!cy || !visible) return;
    cy.resize();
    cy.fit(undefined, 20);
  }).observe(canvasEl);

  return {
    /** The tab was opened: read the graph (again), and keep reading it while the tab is open. */
    show() {
      visible = true;
      startRefreshing();
      load();
    },
    hide() {
      visible = false;
      clearInterval(timer);
    },
    /** A new answer arrived with the names of its graph entities. Returns how many there are. */
    highlight(names) {
      answerNames = new Set(names);
      selected = null;
      if (cy) {
        applyHighlight();
        updateBar();
        showIntro();
      }
      return answerNames.size;
    },
  };
}
