"use strict";

const { graph, ontology, source } = JSON.parse(document.getElementById("graph-data").textContent);

const $ = (id) => document.getElementById(id);
const panel = $("panel");
const nodesById = new Map(graph.nodes.map((node) => [node.id, node]));

let graphCy = null;
let ontologyCy = null;

// --- data helpers ------------------------------------------------------------------------------------------------

// One colour per entity type, in the order of the ontology.
const PALETTE = ["#2563eb", "#d97706", "#059669", "#7c3aed", "#dc2626", "#0891b2", "#be185d", "#4d7c0f"];
const types = [...new Set([...ontology.classes.map((c) => c.name), ...graph.nodes.map((n) => n.type)])];
const colourOf = (type) => PALETTE[types.indexOf(type) % PALETTE.length];
const entitiesOfType = (type) => graph.nodes.filter((node) => node.type === type);
const edgesOfPredicate = (predicate) => graph.edges.filter((edge) => edge.predicate === predicate);

// --- DOM helpers (text is always set as text, never as HTML) -----------------------------------------------------

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const link = (text, onclick) => el("button", { className: "link", textContent: text, onclick });
const badge = (type) => el("span", { className: "badge", textContent: type, style: `background:${colourOf(type)}` });
const predicateLabel = (name) => el("span", { className: "predicate", textContent: name });

function section(title, rows) {
  if (!rows.length) return [];
  return [el("h3", { textContent: title }), el("ul", {}, ...rows.map((row) => el("li", {}, ...row)))];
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

function passageCard(passage, names) {
  return el("article", { className: "passage" }, el("h4", { textContent: passage.file }), el("pre", {}, ...highlighted(passage.text, names)));
}

// --- side panel --------------------------------------------------------------------------------------------------

function showIntro() {
  const inGraph = !$("graph").hidden;
  panel.replaceChildren(
    el("h2", { textContent: inGraph ? "Entity graph" : "Ontology" }),
    el("p", {
      textContent: inGraph
        ? "Each box is an entity that Foundry IQ extracted from the documents; each arrow is a relationship between two entities. Click a box to see how it connects, or an arrow to read the passages that state it."
        : "The ontology is the schema that the extraction follows: the kinds of entities and relationships to look for. The numbers show how many of each ended up in the graph. Click a box or an arrow for details.",
    }),
  );
}

function relationRow(arrow, edge, otherId) {
  return [
    el("span", { className: "muted", textContent: `${arrow} ` }),
    predicateLabel(edge.predicate),
    " ",
    link(nodesById.get(otherId).name, () => selectEntity(otherId)),
  ];
}

function showEntity(id) {
  const node = nodesById.get(id);
  const outgoing = graph.edges.filter((edge) => edge.source === id);
  const incoming = graph.edges.filter((edge) => edge.target === id);
  const files = [...new Set([...outgoing, ...incoming].flatMap((edge) => edge.passages.map((p) => graph.passages[p].file)))];
  panel.replaceChildren(
    el("h2", { textContent: node.name }),
    badge(node.type),
    ...section("Relationships", [
      ...outgoing.map((edge) => relationRow("→", edge, edge.target)),
      ...incoming.map((edge) => relationRow("←", edge, edge.source)),
    ]),
    ...section("Stated in", files.sort().map((file) => [el("span", { className: "muted", textContent: file })])),
  );
}

function showRelationship(id) {
  const edge = graph.edges.find((candidate) => candidate.id === id);
  const from = nodesById.get(edge.source);
  const to = nodesById.get(edge.target);
  const count = edge.passages.length;
  panel.replaceChildren(
    el("h2", {}, link(from.name, () => selectEntity(from.id)), " ", predicateLabel(edge.predicate), " ", link(to.name, () => selectEntity(to.id))),
    el("p", { className: "muted", textContent: `Stated in ${count} ${count === 1 ? "passage" : "passages"}` }),
    ...edge.passages.map((passageId) => passageCard(graph.passages[passageId], [from.name, to.name])),
  );
}

function showClass(name) {
  const entities = entitiesOfType(name);
  panel.replaceChildren(
    el("h2", { textContent: name }),
    el("p", { textContent: ontology.classes.find((c) => c.name === name).comment }),
    ...section(`In the graph (${entities.length})`, entities.map((node) => [link(node.name, () => showEntityInGraph(node.id))])),
  );
}

function showRelation(name) {
  const relation = ontology.relations.find((r) => r.name === name);
  const edges = edgesOfPredicate(name);
  panel.replaceChildren(
    el("h2", {}, predicateLabel(name)),
    el("p", { className: "muted", textContent: `${relation.domain} → ${relation.range}` }),
    el("p", { textContent: relation.comment }),
    ...section(`In the graph (${edges.length})`, edges.map((edge) => [`${nodesById.get(edge.source).name} → ${nodesById.get(edge.target).name}`])),
  );
}

// --- graphs ------------------------------------------------------------------------------------------------------

const STYLE = [
  {
    selector: "node",
    style: {
      "background-color": "data(colour)", label: "data(label)", color: "#fff", "font-size": 12, shape: "round-rectangle",
      "text-valign": "center", "text-halign": "center", "text-wrap": "wrap", "text-max-width": 140, width: "label", height: "label", padding: 8,
    },
  },
  {
    selector: "edge",
    style: {
      width: 1.5, "line-color": "#94a3b8", "target-arrow-color": "#94a3b8", "target-arrow-shape": "triangle", "curve-style": "bezier",
      "font-size": 10, color: "#334155", "text-rotation": "autorotate",
      "text-background-color": "#fff", "text-background-opacity": 1, "text-background-padding": 2,
    },
  },
  // Predicate names are shown for the selected neighbourhood and under the pointer, so the overview stays readable.
  { selector: "edge.labelled, edge.schema, edge:selected", style: { label: "data(label)" } },
  { selector: "node:selected", style: { "border-width": 3, "border-color": "#0f172a" } },
  { selector: "edge:selected", style: { width: 3, "line-color": "#0f172a", "target-arrow-color": "#0f172a" } },
  { selector: ".dim", style: { opacity: 0.15 } },
  { selector: ".hidden", style: { display: "none" } },
];

const LAYOUT = { name: "dagre", rankDir: "TB", nodeSep: 14, rankSep: 100, edgeSep: 10, fit: true, padding: 20 };

const createCy = (container, elements) => cytoscape({ container, elements, style: STYLE, layout: LAYOUT, minZoom: 0.2, maxZoom: 2.5, wheelSensitivity: 0.3 });

function highlight(cy, element) {
  // An arrow keeps its two end boxes visible; a box keeps its neighbours and the arrows between them.
  const near = element.isEdge() ? element.union(element.connectedNodes()) : element.closedNeighborhood();
  cy.elements().addClass("dim").removeClass("labelled");
  near.removeClass("dim");
  near.edges().addClass("labelled");
}

function clearHighlight(cy) {
  cy.elements().removeClass("dim").removeClass("labelled");
}

function clearSelection(cy) {
  clearHighlight(cy);
  cy.elements().unselect();
  showIntro();
}

// Label an arrow while the pointer is on it, unless it is already labelled because its neighbourhood is selected.
function labelOnHover(cy) {
  cy.on("mouseover", "edge", (event) => event.target.addClass("labelled"));
  cy.on("mouseout", "edge", (event) => event.target.removeClass("labelled"));
}

// Pan only when the box is out of sight, for example after zooming in and then searching.
function reveal(cy, node) {
  const view = cy.extent();
  const { x, y } = node.position();
  if (x < view.x1 || x > view.x2 || y < view.y1 || y > view.y2) cy.animate({ center: { eles: node }, duration: 200 });
}

function selectEntity(id) {
  const node = graphCy.$id(id);
  graphCy.elements().unselect();
  node.select();
  highlight(graphCy, node);
  reveal(graphCy, node);
  showEntity(id);
}

function showEntityInGraph(id) {
  showTab("graph");
  selectEntity(id);
}

function createGraph() {
  const cy = createCy($("graph"), [
    ...graph.nodes.map((n) => ({ data: { id: n.id, label: n.name, type: n.type, colour: colourOf(n.type) } })),
    ...graph.edges.map((e) => ({ data: { id: e.id, source: e.source, target: e.target, label: e.predicate } })),
  ]);
  cy.on("tap", "node", (event) => selectEntity(event.target.id()));
  cy.on("tap", "edge", (event) => {
    highlight(cy, event.target);
    showRelationship(event.target.id());
  });
  cy.on("tap", (event) => event.target === cy && clearSelection(cy));
  labelOnHover(cy);
  return cy;
}

function createOntology() {
  const cy = createCy($("ontology"), [
    ...ontology.classes.map((c) => ({ data: { id: c.name, label: `${c.name} (${entitiesOfType(c.name).length})`, colour: colourOf(c.name) } })),
    // In the schema every arrow keeps its name: there are only a handful.
    ...ontology.relations.map((r) => ({
      data: { id: r.name, source: r.domain, target: r.range, label: `${r.name} (${edgesOfPredicate(r.name).length})` },
      classes: "schema",
    })),
  ]);
  cy.on("tap", "node", (event) => {
    highlight(cy, event.target);
    showClass(event.target.id());
  });
  cy.on("tap", "edge", (event) => {
    highlight(cy, event.target);
    showRelation(event.target.id());
  });
  cy.on("tap", (event) => event.target === cy && clearSelection(cy));
  return cy;
}

// --- controls ----------------------------------------------------------------------------------------------------

function showTab(name) {
  const inGraph = name === "graph";
  $("tab-graph").setAttribute("aria-selected", inGraph);
  $("tab-ontology").setAttribute("aria-selected", !inGraph);
  $("graph").hidden = !inGraph;
  $("ontology").hidden = inGraph;
  $("legend").hidden = !inGraph;
  $("search").hidden = !inGraph;
  // The ontology is drawn the first time it is shown: a hidden container has no size to lay out in.
  const cy = inGraph ? graphCy : (ontologyCy ??= createOntology());
  cy.resize();
  cy.fit(undefined, 20);
  showIntro();
}

function createLegend() {
  const present = types.filter((type) => entitiesOfType(type).length);
  $("legend").replaceChildren(
    ...present.map((type) => {
      const chip = el("button", { className: "chip" }, el("span", { className: "dot", style: `background:${colourOf(type)}` }), `${type} ${entitiesOfType(type).length}`);
      chip.onclick = () => {
        chip.classList.toggle("off");
        graphCy.nodes(`[type = "${type}"]`).toggleClass("hidden");
      };
      return chip;
    }),
  );
}

function matches(query) {
  return graphCy.nodes().filter((node) => node.data("label").toLowerCase().includes(query));
}

$("search").addEventListener("input", (event) => {
  const query = event.target.value.trim().toLowerCase();
  clearHighlight(graphCy);
  if (!query) return;
  graphCy.elements().addClass("dim");
  matches(query).removeClass("dim");
});

$("search").addEventListener("keydown", (event) => {
  const query = event.target.value.trim().toLowerCase();
  const hits = query ? matches(query) : [];
  if (event.key === "Enter" && hits.length) selectEntity(hits[0].id());
});

// --- start -------------------------------------------------------------------------------------------------------

if (typeof cytoscape === "undefined" || typeof cytoscapeDagre === "undefined") {
  $("notice").textContent = "The graph library could not be loaded from cdn.jsdelivr.net. Check your internet connection and reload the page.";
  $("notice").hidden = false;
} else {
  cytoscape.use(cytoscapeDagre);
  graphCy = createGraph();
  createLegend();
  $("tab-graph").onclick = () => showTab("graph");
  $("tab-ontology").onclick = () => showTab("ontology");
  $("status").textContent = `${graph.nodes.length} entities · ${graph.edges.length} relationships · ${Object.keys(graph.passages).length} passages · from the graph index ${source.graphIndex}`;
  showIntro();
}
