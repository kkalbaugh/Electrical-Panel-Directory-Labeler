import { api, cells, dateText, h, loadText, byFloor, partText, roomsText, wireText } from "./common.js";

const id = decodeURIComponent(location.pathname.split("/").pop());
const query = new URLSearchParams(location.search);
const controls = document.getElementById("controls");
const hint = document.getElementById("hint");
const SHORT = { standard: "", afci: "AFCI", gfci: "GFCI", dual: "AFCI+GFCI" };
const SMALLEST = 6.5; // CSS pixels, about 5 points
let panel;
let summary;

// ---------------------------------------------------------------- shared pieces

const amps = (c) => (c.amps ? `${c.amps} A` : "");

/** The directory grid: load, amps, space number | space number, amps, load. */
function grid(compact) {
  const rows = panel.spaces / 2;
  return h("div", { class: `grid${compact ? " compact" : ""}`, style: { "--rows": rows } },
    cells(panel).map((cell) => {
      const left = cell.side === "left";
      const place = (column) => ({ "grid-column": column, "grid-row": `${cell.row} / span ${cell.span}` });
      const numbers = cell.span === 2 ? [cell.space, cell.space + 2] : [cell.space];
      const circuits = cell.breaker?.circuits ?? [];
      const last = cell.row + cell.span - 1 === rows ? " last" : "";
      return [
        h("div", { class: `what ${cell.side}${cell.breaker ? "" : " open"}${last}`, style: place(left ? 1 : 4) },
          circuits.map((c, i) => {
            const details = compact
              ? [SHORT[c.protection]]
              : [wireText(c), SHORT[c.protection], c.feeder !== null && `Feeder ${c.feeder}`];
            const places = roomsText(c.rooms);
            return h("div", { class: `line${c.spare ? " spare" : ""}` },
              h("div", { class: "fit" },
                h("span", { class: "load" }, partText(cell.breaker, i) && h("b", {}, `${partText(cell.breaker, i)} `), loadText(c)),
                details.some(Boolean) && h("span", { class: "more" }, details.filter(Boolean).join(", ")),
                places && h("span", { class: "places" }, places)),
              h("span", { class: "amps" }, amps(c)));
          })),
        numbers.map((n, i) => h("div", {
          class: `number ${cell.side}${cell.span === 2 ? (i ? "" : " tie") : ""}${cell.row + i === rows ? " last" : ""}`,
          style: { "grid-column": left ? 2 : 3, "grid-row": cell.row + i },
        }, n)),
      ];
    }));
}

const revision = () => `Revised ${dateText(panel.updated_at)}`;

// ---------------------------------------------------------------- letter sheet

function letterPages() {
  const s = summary;
  const facts = [
    `${panel.main_amps} A main breaker`, `${panel.spaces} spaces, up to ${panel.max_circuits} circuits`,
    panel.maker, panel.location,
  ].filter(Boolean).join(", ");
  const has = (kind) => panel.breakers.some((b) => b.kind === kind);
  const key = ["Blank rows are open spaces.",
    has("tandem") && "A and B mark the two halves of a tandem breaker.",
    has("quad") && "Outer is a 2-pole tandem's top and bottom handles; Inner is the two between them.",
    has("triplex") && "Middle is a triplex's 240 V circuit.",
    "Turn off and test a circuit before working on it."].filter(Boolean).join(" ");
  const first = h("section", { class: "page letter" },
    h("header", {}, h("div", {}, h("h1", {}, panel.name), h("p", {}, facts)), h("p", { class: "rev" }, revision())),
    h("dl", { class: "counts" },
      [["Active circuits", s.active_circuits], ["Spaces remaining", `${s.spaces_open} of ${s.spaces_total}`],
        ["Circuit positions remaining", `${s.positions_open} of ${s.positions_max}`],
        ["AFCI/GFCI protected", `${s.protected} of ${s.active_circuits}`]]
        .map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value)))),
    grid(false),
    h("footer", {}, key));

  const table = (name, columns, rows) => h("table", { class: name },
    h("thead", {}, h("tr", {}, columns.map((c) => h("th", {}, c)))), h("tbody", {}, rows));
  const cell = (value) => h("td", {}, value);
  const parts = [];
  if (panel.feeders.length) parts.push(["Feeder lines", table("feeders",
    ["Line", "Name", "Cable", "Wire", "From", "To", "Length", "Circuits", "Notes"],
    panel.feeders.map((f) => h("tr", {}, h("th", {}, f.number),
      [f.name, f.cable, wireText(f), f.origin, f.destination, f.length_ft === null ? "" : `${f.length_ft} ft`,
        s.circuits_by_feeder[f.number].map((c) => c.label).join(", "), f.notes].map(cell))))]);
  if (panel.rooms.length) parts.push(["Breakers by location", table("rooms", ["Floor", "Location", "Breakers"],
    byFloor(s.locations).flatMap(([floor, rooms]) => rooms.map((r) => h("tr", {}, cell(floor), h("th", {}, r.name),
      cell(r.circuits.map((c) => `${c.label} ${c.load || "Not described"}`).join(", "))))))]);
  if (panel.notes) parts.push(["Panel notes", h("p", { class: "notes" }, panel.notes)]);
  if (!parts.length) return [first];

  const [[title, body], ...rest] = parts;
  return [first, h("section", { class: "page letter flow" },
    h("header", {}, h("div", {}, h("h1", {}, title), h("p", {}, panel.name)), h("p", { class: "rev" }, revision())),
    body, rest.map(([name, content]) => h("div", { class: "part" }, h("h2", {}, name), content)))];
}

// ---------------------------------------------------------------- door insert

function insertPage({ width, height }) {
  return [h("section", { class: "page insert-page" },
    h("div", { class: "insert-frame", style: { width: `${width}in`, height: `${height}in` } },
      ["tl", "tr", "bl", "br"].map((c) => h("i", { class: `cut ${c}` })),
      h("div", { class: "insert" },
        h("header", {}, h("h1", {}, panel.name), h("p", {}, `${panel.main_amps} A main. ${revision()}`)),
        grid(true))))];
}

/**
 * Shrinks any entry that is too tall for its row. If the smallest text still doesn't fit, the
 * locations are left off so the load stays whole. Reports both kinds of entry by name.
 */
function fitText() {
  const tight = [];
  const unplaced = [];
  for (const box of document.querySelectorAll(".fit")) {
    const row = box.parentElement;
    const full = parseFloat(getComputedStyle(box).fontSize);
    let px = full;
    // Leave a little air above and below, except where even the smallest text needs it all.
    const over = () => box.scrollHeight > row.clientHeight - (px > SMALLEST ? 4 : 0) || box.scrollWidth > box.clientWidth + 0.5;
    const shrink = () => {
      while (over() && px > SMALLEST) {
        px = Math.max(px - 0.5, SMALLEST);
        box.style.fontSize = `${px}px`;
      }
    };
    shrink();
    const name = box.querySelector(".load").textContent;
    const places = box.querySelector(".places");
    if (places && over()) {
      places.remove();
      unplaced.push(name);
      px = full;
      box.style.fontSize = "";
      shrink();
    }
    if (over()) tight.push(name);
  }
  return { tight, unplaced };
}

// ---------------------------------------------------------------- page

function size() {
  const read = (name) => {
    const input = controls.elements[name];
    return input.checkValidity() ? Number(input.value) : panel.insert[name];
  };
  return { width: read("width"), height: read("height") };
}

async function draw() {
  const insert = controls.elements.format.value === "insert";
  document.getElementById("size").hidden = !insert;
  document.getElementById("pages").replaceChildren(...(insert ? insertPage(size()) : letterPages()));
  await document.fonts.ready;
  const { tight, unplaced } = fitText();
  const problem = [...controls.elements].find((e) => insert && e.name && !e.checkValidity());
  hint.className = tight.length || unplaced.length || problem ? "warn" : "";
  hint.textContent = problem ? `${problem.name === "width" ? "Width can be 3.5 to 7.5" : "Height can be 5 to 10"} inches.`
    : tight.length ? `Too long to fit fully: ${tight.join("; ")}. Shorten the text or use a larger size.`
    : unplaced.length ? `No room for the locations of: ${unplaced.join("; ")}.`
    : insert ? "Print at 100% (Actual size) and cut along the corner marks."
    : "Prints on letter paper, portrait.";
  document.body.dataset.ready = "true";
}

async function start() {
  ({ panel, summary } = await api(`/api/panels/${id}`));
  document.title = `${panel.name} - panel directory`;
  document.getElementById("back").href = `/#${panel.id}`;
  controls.elements.format.value = query.get("format") === "insert" ? "insert" : "letter";
  controls.elements.width.value = query.get("width") ?? panel.insert.width;
  controls.elements.height.value = query.get("height") ?? panel.insert.height;
  controls.addEventListener("input", draw);
  controls.addEventListener("submit", (event) => event.preventDefault());
  document.getElementById("go").addEventListener("click", () => print());
  document.getElementById("keep").addEventListener("click", async () => {
    if (!controls.reportValidity()) return;
    try {
      ({ panel, summary } = await api(`/api/panels/${id}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...panel, insert: size() }),
      }));
      await draw();
      hint.textContent = "Size saved for this panel.";
    } catch (error) {
      hint.className = "warn";
      hint.textContent = error.status === 409 ? "The panel changed on another device. Reload this page first." : error.message;
    }
  });
  await draw();
}

start().catch((error) => { hint.className = "warn"; hint.textContent = error.message; });
