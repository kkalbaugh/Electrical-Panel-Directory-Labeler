import { api, cells, dateText, h, loadText, wireText } from "./common.js";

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
              : [c.zone, wireText(c), SHORT[c.protection], c.feeder !== null && `Feeder ${c.feeder}`];
            return h("div", { class: `line${c.spare ? " spare" : ""}` },
              h("div", { class: "fit" },
                h("span", { class: "load" }, cell.breaker.kind === "tandem" && h("b", {}, `${"AB"[i]} `), loadText(c)),
                h("span", { class: "more" }, details.filter(Boolean).join(", "))),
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
  const first = h("section", { class: "page letter" },
    h("header", {}, h("div", {}, h("h1", {}, panel.name), h("p", {}, facts)), h("p", { class: "rev" }, revision())),
    h("dl", { class: "counts" },
      [["Active circuits", s.active_circuits], ["Spaces remaining", `${s.spaces_open} of ${s.spaces_total}`],
        ["Circuit positions remaining", `${s.positions_open} of ${s.positions_max}`],
        ["AFCI/GFCI protected", `${s.protected} of ${s.active_circuits}`]]
        .map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value)))),
    grid(false),
    h("footer", {}, "Blank rows are open spaces. A and B mark the two halves of a tandem breaker. Turn off and test a circuit before working on it."));

  const second = h("section", { class: "page letter flow" },
    h("header", {}, h("div", {}, h("h1", {}, panel.feeders.length ? "Feeder lines" : "Panel notes"), h("p", {}, panel.name)), h("p", { class: "rev" }, revision())),
    panel.feeders.length > 0 && h("table", {},
      h("thead", {}, h("tr", {}, ["Line", "Name", "Cable", "Wire", "From", "To", "Length", "Circuits", "Notes"].map((c) => h("th", {}, c)))),
      h("tbody", {}, panel.feeders.map((f) => h("tr", {},
        h("th", {}, f.number), h("td", {}, f.name), h("td", {}, f.cable), h("td", {}, wireText(f)),
        h("td", {}, f.origin), h("td", {}, f.destination),
        h("td", {}, f.length_ft === null ? "" : `${f.length_ft} ft`),
        h("td", {}, (summary.circuits_by_feeder[f.number] ?? []).map((c) => c.label).join(", ")),
        h("td", {}, f.notes))))),
    panel.notes && h("div", { class: "notes" }, panel.feeders.length > 0 && h("h2", {}, "Panel notes"), h("p", {}, panel.notes)));
  return panel.feeders.length || panel.notes ? [first, second] : [first];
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

/** Shrinks any entry that is too tall for its row, and reports ones that still don't fit. */
function fitText() {
  const tight = [];
  for (const box of document.querySelectorAll(".fit")) {
    const row = box.parentElement;
    const full = parseFloat(getComputedStyle(box).fontSize);
    let px = full;
    // Leave a little air above and below, except where even the smallest text needs it all.
    const over = () => box.scrollHeight > row.clientHeight - (px > SMALLEST ? 4 : 0) || box.scrollWidth > box.clientWidth + 0.5;
    while (over() && px > SMALLEST) {
      px = Math.max(px - 0.5, SMALLEST);
      box.style.fontSize = `${px}px`;
    }
    if (over()) tight.push(box.querySelector(".load").textContent);
  }
  return tight;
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
  const tight = fitText();
  const problem = [...controls.elements].find((e) => insert && e.name && !e.checkValidity());
  hint.className = tight.length || problem ? "warn" : "";
  hint.textContent = problem ? `${problem.name === "width" ? "Width can be 3.5 to 7.5" : "Height can be 5 to 10"} inches.`
    : tight.length ? `Too long to fit fully: ${tight.join("; ")}. Shorten the text or use a larger size.`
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
