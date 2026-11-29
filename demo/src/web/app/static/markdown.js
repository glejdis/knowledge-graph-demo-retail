// A small Markdown renderer for the answer and for the evidence passages. It builds DOM nodes from text and never uses
// innerHTML, so nothing in an answer or a document can inject markup.
//
// Blocks: headings, paragraphs, "-" / "*" bullet lists, "1." numbered lists and pipe tables.
// Inline: **bold**, *italic* and `code`. A [file.md] token becomes whatever the caller's `citation` function returns
// (the answer turns it into a button); without that function it stays text.

// One capturing group: split() keeps the tokens, and they end up at the odd positions.
const INLINE = /(\*\*[^*]+\*\*|\*[^*\s](?:[^*]*[^*\s])?\*|`[^`]+`|\[[^\]\n]+\.md\])/;
const SEPARATOR_ROW = /^\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?$/;
const UNESCAPED_PIPE = /(?<!\\)\|/;

function element(tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function appendInline(parent, text, citation) {
  text.split(INLINE).forEach((part, index) => {
    if (!part) return;
    if (index % 2 === 0) parent.append(part);
    else if (part.startsWith("**")) parent.append(element("strong", part.slice(2, -2)));
    else if (part.startsWith("*")) parent.append(element("em", part.slice(1, -1)));
    else if (part.startsWith("`")) parent.append(element("code", part.slice(1, -1)));
    else parent.append(citation ? citation(part.slice(1, -1)) : part);
  });
}

// --- Tables ------------------------------------------------------------------------------------------------

function tableCells(line) {
  return line
    .replace(/^\|/, "")
    .replace(/(?<!\\)\|$/, "")
    .split(UNESCAPED_PIPE)
    .map((cell) => cell.trim().replace(/\\\|/g, "|"));
}

function appendRow(section, cells, tag, citation) {
  const row = section.insertRow();
  for (const text of cells) {
    const cell = document.createElement(tag);
    if (!/\s/.test(text)) cell.className = "token"; // an ID, a time or a number stays in one piece
    appendInline(cell, text, citation);
    row.append(cell);
  }
}

// `lines` are consecutive lines that start with "|". The row after the first one is the "| --- | --- |" separator
// when the first one is a header; a passage that starts in the middle of a table has no header.
function renderTable(lines, citation) {
  const header = lines.length > 1 && SEPARATOR_ROW.test(lines[1]) ? tableCells(lines[0]) : null;
  const rows = lines.filter((line, index) => !SEPARATOR_ROW.test(line) && !(header && index === 0)).map(tableCells);

  const table = document.createElement("table");
  // The documents describe a record as a Field | Value table, which reads better without that header.
  const isRecord = header?.length === 2 && header[0].toLowerCase() === "field" && header[1].toLowerCase() === "value";
  if (isRecord) table.className = "record";
  else if (header) appendRow(table.createTHead(), header, "th", citation);
  const body = table.createTBody();
  for (const cells of rows) appendRow(body, cells, "td", citation);

  const wrapper = document.createElement("div");
  wrapper.className = "table-wrap";
  wrapper.append(table);
  return wrapper;
}

// --- Blocks ------------------------------------------------------------------------------------------------

export function renderMarkdown(text, { citation = null } = {}) {
  const fragment = document.createDocumentFragment();
  const lines = text.split("\n").map((line) => line.trim());
  let list = null;
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    const heading = line.match(/^#{1,6}\s+(.*)/);
    const bullet = line.match(/^[-*]\s+(.*)/);
    const numbered = line.match(/^\d+[.)]\s+(.*)/);
    if (line.startsWith("|")) {
      const first = index;
      while (lines[index + 1]?.startsWith("|")) index++;
      list = null;
      fragment.append(renderTable(lines.slice(first, index + 1), citation));
    } else if (heading) {
      list = null;
      const title = document.createElement("h4");
      appendInline(title, heading[1], citation);
      fragment.append(title);
    } else if (bullet || numbered) {
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tagName.toLowerCase() !== tag) {
        list = document.createElement(tag);
        fragment.append(list);
      }
      const item = document.createElement("li");
      appendInline(item, (bullet || numbered)[1], citation);
      list.append(item);
    } else if (line) {
      list = null;
      const paragraph = document.createElement("p");
      appendInline(paragraph, line, citation);
      fragment.append(paragraph);
    } else {
      list = null;
    }
  }
  return fragment;
}
