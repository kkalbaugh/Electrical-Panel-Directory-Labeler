import { PROTECTION, api, cells, circuitLabel, dateText, h, jacket, leg, loadText, wireText } from "./common.js";

const $ = (id) => document.getElementById(id);
const AMPS = [15, 20, 25, 30, 35, 40, 45, 50, 60, 70, 80, 90, 100, 125, 150, 175, 200];
const WIRES = ["14", "12", "10", "8", "6", "4", "3", "2", "1", "1/0", "2/0", "3/0", "4/0"];
const BLANK = {
  load: "", amps: null, protection: "standard", zone: "", wire: "",
  material: "copper", feeder: null, spare: false, notes: "",
};

let panel = null;
let summary = null;
let view = "directory";
let editing = null; // { type: "breaker", space } or { type: "feeder", number }
let dirty = false;

// ---------------------------------------------------------------- loading and saving

function remembered() {
  try { return localStorage.getItem("panel"); } catch { return null; }
}

async function start() {
  const wanted = location.hash.slice(1) || remembered();
  const list = await listPanels();
  if (!list.length) return newPanelDialog(true);
  await open(list.some((p) => p.id === wanted) ? wanted : list[0].id);
}

async function listPanels() {
  const list = await api("/api/panels");
  $("panel-switch").replaceChildren(
    ...list.map((p) => h("option", { value: p.id }, p.location ? `${p.name} (${p.location})` : p.name)),
  );
  return list;
}

async function open(id) {
  accept(await api(`/api/panels/${id}`));
  try { localStorage.setItem("panel", id); } catch { /* private browsing */ }
  history.replaceState(null, "", `#${id}`);
  closeEditor();
}

function accept(body) {
  ({ panel, summary } = body);
  render();
}

/** Sends a changed copy of the panel. The server checks it and recounts. */
async function save(change) {
  const next = structuredClone(panel);
  change(next);
  try {
    accept(await api(`/api/panels/${panel.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(next),
    }));
  } catch (error) {
    if (error.status === 409) {
      accept(await api(`/api/panels/${panel.id}`));
      error.errors = [
        "Someone changed this panel on another device, so nothing was saved. The latest version is now loaded. Check your entry and save again.",
      ];
    }
    throw error;
  }
}

function toast(message) {
  $("toast").textContent = message;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { $("toast").textContent = ""; }, 4000);
}

const okToLeave = () => !dirty || confirm("Discard the changes you haven't saved?");

// ---------------------------------------------------------------- page

function render() {
  document.title = `${panel.name} - Electrical Panel Directory`;
  $("panel-name").textContent = panel.name;
  $("panel-sub").textContent = [
    `${panel.main_amps} A main`,
    `${panel.spaces} spaces, up to ${panel.max_circuits} circuits`,
    panel.maker, panel.location,
  ].filter(Boolean).join(", ") + `. Updated ${dateText(panel.updated_at)}.`;
  $("panel-switch").value = panel.id;
  $("print").href = `/print/${panel.id}`;
  renderKpis();
  renderZones();
  renderView();
  if (!editing) renderChecks();
}

function meter(used, total) {
  return h("span", { class: "meter", "aria-hidden": "true" },
    Array.from({ length: total }, (_, i) => h("i", { class: i < used ? "on" : null })));
}

function kpi(value, total, name, detail, bar) {
  return h("div", { class: "kpi" },
    h("p", { class: "figure" }, h("strong", {}, value), total !== null && h("span", {}, ` of ${total}`)),
    h("p", { class: "name" }, name), bar, h("p", { class: "detail" }, detail));
}

function renderKpis() {
  const s = summary;
  const spare = s.spare_circuits ? `, plus ${s.spare_circuits} spare` : "";
  const kinds = [[s.one_pole, "one-pole"], [s.two_pole, "two-pole"], [s.tandem, "tandem"]]
    .filter(([n]) => n).map(([n, k]) => `${n} ${k}`).join(", ");
  const guards = [[s.afci, "AFCI"], [s.gfci, "GFCI"], [s.dual, "both"]]
    .filter(([n]) => n).map(([n, k]) => `${n} ${k}`).join(", ");
  $("kpis").replaceChildren(
    kpi(s.active_circuits, null, "Active circuits", kinds ? kinds + spare : "No breakers entered yet"),
    kpi(s.spaces_open, s.spaces_total, "Spaces remaining",
      `${s.spaces_used} filled; a 2-pole fills two`, meter(s.spaces_used, s.spaces_total)),
    kpi(s.positions_open, s.positions_max, "Circuit positions remaining",
      `${s.positions_used} used; a tandem uses two`, meter(s.positions_used, s.positions_max)),
    kpi(s.protected, s.active_circuits, "AFCI/GFCI protected", guards || "None yet",
      meter(s.protected, s.active_circuits)),
  );
}

function renderZones() {
  const zones = [...new Set(panel.breakers.flatMap((b) => b.circuits.map((c) => c.zone)).filter(Boolean))].sort();
  const chosen = $("zone").value;
  $("zone").replaceChildren(h("option", { value: "" }, "All"), ...zones.map((z) => h("option", { value: z }, z)));
  $("zone").value = zones.includes(chosen) ? chosen : "";
}

function renderView() {
  for (const tab of document.querySelectorAll("[data-view]"))
    tab.setAttribute("aria-pressed", String(tab.dataset.view === view));
  document.querySelector(".zone").hidden = view !== "directory";
  $("view").replaceChildren(view === "directory" ? directory() : feederTable());
  applyFilter();
  markSelected();
}

// ---------------------------------------------------------------- panel directory

function describe(cell) {
  if (!cell.breaker) return `Space ${cell.space}, open. Add a breaker`;
  const parts = cell.breaker.circuits.map((c, i) =>
    [`Circuit ${circuitLabel(cell.breaker, i)}`, loadText(c), c.amps && `${c.amps} amps`].filter(Boolean).join(", "));
  return `${parts.join(". ")}. Edit`;
}

function circuitLine(breaker, circuit, i) {
  const tags = [
    circuit.protection !== "standard" && h("span", { class: `tag ${circuit.protection}` }, PROTECTION[circuit.protection]),
    circuit.feeder !== null && h("button", {
      type: "button", class: "tag link", title: `Show feeder line ${circuit.feeder}`,
      onclick: () => showFeeder(circuit.feeder),
    }, `Feeder ${circuit.feeder}`),
  ];
  return h("div", { class: `circuit${circuit.spare ? " spare" : ""}` },
    h("div", { class: "words" },
      h("span", { class: `load${circuit.load || circuit.spare ? "" : " missing"}` },
        breaker.kind === "tandem" && h("b", {}, "AB"[i]), loadText(circuit)),
      h("span", { class: "meta" }, circuit.zone && h("span", {}, circuit.zone), tags)),
    h("span", { class: `wire ${jacket(circuit.wire)}` }, h("span", {}, wireText(circuit))),
    h("span", { class: "handle" }, circuit.amps ?? "?"));
}

function directory() {
  const flagged = new Set(summary.warnings.map((w) => w.space));
  return h("div", { class: "enclosure" },
    h("p", { class: "main-breaker" }, h("span", { class: "handle" }, panel.main_amps), "Main breaker"),
    h("div", { class: "slots" }, cells(panel).map((cell) => {
      const numbers = cell.span === 2 ? [cell.space, cell.space + 2] : [cell.space];
      const text = (cell.breaker?.circuits ?? []).flatMap((c, i) =>
        [circuitLabel(cell.breaker, i), c.load, c.zone, c.notes, wireText(c), c.spare ? "spare" : "",
          PROTECTION[c.protection], c.amps ? `${c.amps}a` : ""]).join(" ").toLowerCase();
      return h("div", {
        class: `slot ${cell.side} ${cell.breaker ? cell.breaker.kind : "open"}`,
        style: { "grid-row": `${cell.row} / span ${cell.span}` },
        "data-space": cell.space, "data-text": text,
        "data-zones": JSON.stringify(cell.breaker?.circuits.map((c) => c.zone) ?? []),
      },
        h("button", { type: "button", class: "cover", "aria-label": describe(cell), onclick: () => editBreaker(cell.space) }),
        h("div", { class: "lines" }, cell.breaker
          ? cell.breaker.circuits.map((c, i) => circuitLine(cell.breaker, c, i))
          : h("div", { class: "circuit" }, h("div", { class: "words" }, h("span", { class: "load" }, "Open")),
              h("span", { class: "knockout" }))),
        h("div", { class: "numbers" }, numbers.map((n) => h("span", { class: `leg-${leg(n)}` }, n))),
        flagged.has(cell.space) && h("span", { class: "flag", title: "See Things to check" }, "!"));
    })));
}

function applyFilter() {
  const words = $("search").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const zone = view === "directory" ? $("zone").value : "";
  let hits = 0;
  for (const item of document.querySelectorAll("[data-text]")) {
    const match = words.every((w) => item.dataset.text.includes(w)) &&
      (!zone || JSON.parse(item.dataset.zones).includes(zone));
    item.classList.toggle("dim", !match);
    hits += match;
  }
  $("match").textContent = words.length || zone ? (hits ? `${hits} found` : "Nothing matches") : "";
}

function markSelected() {
  for (const item of document.querySelectorAll("[data-space], [data-feeder]")) {
    item.classList.toggle("selected",
      editing?.type === "breaker" ? Number(item.dataset.space) === editing.space
      : editing?.type === "feeder" && Number(item.dataset.feeder) === editing.number);
  }
}

// ---------------------------------------------------------------- feeder lines

function feederTable() {
  const columns = ["Line", "Name", "Cable", "Wire", "From", "To", "Length", "Circuits", "Notes"];
  return h("div", { class: "schedule" },
    h("table", {},
      h("thead", {}, h("tr", {}, columns.map((c) => h("th", { scope: "col" }, c)))),
      h("tbody", {}, panel.feeders.map((f) => {
        const links = summary.circuits_by_feeder[f.number] ?? [];
        const cell = (name, value) => h("td", { "data-label": name, class: value ? null : "empty" }, value);
        return h("tr", {
          "data-feeder": f.number,
          "data-text": [f.number, f.name, f.cable, wireText(f), f.origin, f.destination, f.notes,
            ...links.flatMap((l) => [l.label, l.load])].join(" ").toLowerCase(),
        },
          h("th", { scope: "row" }, h("button", {
            type: "button", "aria-label": `Edit feeder line ${f.number}`, onclick: () => editFeeder(f.number),
          }, f.number)),
          cell("Name", f.name), cell("Cable", f.cable),
          h("td", { "data-label": "Wire", class: f.wire ? null : "empty" },
            f.wire && h("span", { class: `swatch ${jacket(f.wire)}` }), wireText(f)),
          cell("From", f.origin), cell("To", f.destination),
          cell("Length", f.length_ft === null ? "" : `${f.length_ft} ft`),
          h("td", { "data-label": "Circuits", class: links.length ? null : "empty" }, links.map((l) => h("button", {
            type: "button", class: "tag link", title: l.load || "Not described", onclick: () => showSpace(l.space),
          }, l.label))),
          cell("Notes", f.notes));
      }))),
    h("button", { type: "button", onclick: addFeeder }, "Add a feeder line"));
}

async function addFeeder() {
  const taken = new Set(panel.feeders.map((f) => f.number));
  let number = 1;
  while (taken.has(number)) number++;
  try {
    await save((p) => p.feeders.push({ number }));
    editFeeder(number);
  } catch (error) { toast(error.errors.join(" ")); }
}

function reveal(selector) {
  const item = document.querySelector(selector);
  item?.scrollIntoView({ block: "center" });
  item?.classList.add("flash");
  setTimeout(() => item?.classList.remove("flash"), 1600);
}

function clearFilter() {
  $("search").value = "";
  $("zone").value = "";
}

function showFeeder(number) {
  if (!okToLeave()) return;
  closeEditor();
  clearFilter();
  view = "feeders";
  renderView();
  reveal(`[data-feeder="${number}"]`);
}

function showSpace(space) {
  if (!okToLeave()) return;
  closeEditor();
  clearFilter();
  view = "directory";
  renderView();
  reveal(`[data-space="${space}"]`);
}

// ---------------------------------------------------------------- side panel

function renderChecks() {
  const list = summary.warnings;
  $("side").className = "";
  $("side").replaceChildren(
    h("section", {},
      h("h2", {}, "Things to check"),
      list.length
        ? h("ul", { class: "checks" }, list.map((w) => h("li", {},
            w.space || w.feeder
              ? h("button", { type: "button", onclick: () => (w.space ? showSpace(w.space) : showFeeder(w.feeder)) }, w.message)
              : w.message)))
        : h("p", {}, panel.breakers.length ? "Nothing stands out." : "Choose a space to enter its breaker."),
      h("p", { class: "note" }, "Wire checks compare common copper and aluminum limits. They are a reminder, not a code ruling.")),
    h("section", {},
      h("h2", {}, "Wire colors"),
      h("ul", { class: "legend" },
        [["white", "14 AWG"], ["yellow", "12 AWG"], ["orange", "10 AWG"], ["black", "8 AWG and larger"]].map(([c, t]) =>
          h("li", {}, h("span", { class: `swatch ${c}` }), t))),
      h("p", { class: "note" }, "These match modern NM-B cable jackets. Older cable is often white in every size. The black and red bars by the space numbers show which hot leg feeds each row.")));
}

function closeEditor() {
  editing = null;
  dirty = false;
  document.body.classList.remove("editing");
  renderChecks();
  markSelected();
}

function field(label, control, hint) {
  return h("label", { class: "field" }, h("span", {}, label), control, hint && h("small", {}, hint));
}

const select = (name, value, options) => {
  const el = h("select", { name }, options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value;
  return el;
};

const wireFields = (item) => h("div", { class: "pair" },
  field("Wire size", select("wire", item.wire, [["", "Not recorded"], ...WIRES.map((w) => [w, `${w} AWG`])])),
  field("Material", select("material", item.material, [["copper", "Copper"], ["aluminum", "Aluminum"]])));

/** Shows a form beside the panel (full screen on a phone). `onsave` may throw to keep it open. */
function showForm(title, body, onsave, remove) {
  const errors = h("div", { class: "errors", role: "alert" });
  const submit = h("button", { type: "submit", class: "primary" }, "Save");
  const run = async (action) => {
    submit.disabled = true;
    errors.replaceChildren();
    try {
      await action();
      closeEditor();
    } catch (error) {
      errors.replaceChildren(...(error.errors ?? [error.message]).map((m) => h("p", {}, m)));
      errors.scrollIntoView({ block: "nearest" });
    } finally {
      submit.disabled = false;
    }
  };
  const form = h("form", {
    oninput: () => { dirty = true; },
    onsubmit: (event) => { event.preventDefault(); run(() => onsave(form)); },
  },
    h("h2", {}, title), body, errors,
    h("div", { class: "buttons" }, submit,
      h("button", { type: "button", onclick: () => okToLeave() && closeEditor() }, "Cancel"),
      remove && h("button", { type: "button", class: "danger", onclick: () => confirm(remove.ask) && run(remove.action) }, remove.label)));
  dirty = false;
  $("side").className = "form";
  $("side").replaceChildren(form);
  $("side").scrollTop = 0;
  document.body.classList.add("editing");
  markSelected();
  return form;
}

function circuitFields(circuit, half) {
  const zones = [...$("zone").options].map((o) => o.value).filter(Boolean);
  return h("fieldset", { class: "circuit-fields" },
    half && h("legend", {}, `Circuit ${half}`),
    field("Load", h("input", { name: "load", value: circuit.load, maxlength: 80, placeholder: "Kitchen counter outlets" })),
    h("div", { class: "pair" },
      field("Breaker size (amps)", h("input", { name: "amps", type: "number", min: 1, max: 400, list: "amps", inputmode: "numeric", value: circuit.amps ?? "" })),
      field("Protection", select("protection", circuit.protection, Object.entries(PROTECTION)))),
    wireFields(circuit),
    h("div", { class: "pair" },
      field("Zone or location", h("input", { name: "zone", value: circuit.zone, maxlength: 40, list: "zones" })),
      field("Feeder line", select("feeder", circuit.feeder ?? "",
        [["", "None"], ...panel.feeders.map((f) => [f.number, f.name ? `${f.number}: ${f.name}` : f.number])]))),
    field("Notes", h("textarea", { name: "notes", rows: 2, maxlength: 500 }, circuit.notes)),
    h("label", { class: "tick" }, h("input", { type: "checkbox", name: "spare", ...(circuit.spare ? { checked: true } : {}) }),
      "Spare: breaker installed but not feeding anything"),
    h("datalist", { id: "amps" }, AMPS.map((a) => h("option", { value: a }))),
    h("datalist", { id: "zones" }, zones.map((z) => h("option", { value: z }))));
}

function readFields(root) {
  const get = (name) => root.querySelector(`[name="${name}"]`);
  const number = (name) => (get(name).value === "" ? null : Number(get(name).value));
  return {
    load: get("load").value, amps: number("amps"), protection: get("protection").value,
    zone: get("zone").value, wire: get("wire").value, material: get("material").value,
    feeder: number("feeder"), spare: get("spare").checked, notes: get("notes").value,
  };
}

function editBreaker(space) {
  if (!okToLeave()) return;
  const existing = panel.breakers.find((b) => b.space === space);
  editing = { type: "breaker", space };
  let kind = existing?.kind ?? "1-pole";
  let circuits = structuredClone(existing?.circuits ?? [BLANK]);
  const area = h("div", {});
  const spaceInput = h("input", { name: "space", type: "number", min: 1, max: panel.spaces, required: true, value: space, oninput: () => explain() });
  const hint = h("p", { class: "note" });

  const read = () => { circuits = [...area.querySelectorAll(".circuit-fields")].map(readFields).concat(circuits.slice(area.children.length)); };
  const explain = () => {
    const n = Number(spaceInput.value) || space;
    hint.textContent = {
      "1-pole": `120 V. Fills space ${n}.`,
      "2-pole": `240 V. Fills spaces ${n} and ${n + 2}.`,
      tandem: `Two 120 V circuits, ${n}A and ${n}B, sharing space ${n}.`,
    }[kind];
  };
  const draw = () => {
    const count = kind === "tandem" ? 2 : 1;
    while (circuits.length < count) circuits.push({ ...BLANK });
    area.replaceChildren(...circuits.slice(0, count).map((c, i) => circuitFields(c, count === 2 ? "AB"[i] : "")));
    explain();
  };
  const kinds = h("fieldset", { class: "kinds" }, h("legend", {}, "Breaker type"),
    ["1-pole", "2-pole", "tandem"].map((k) => h("label", {},
      h("input", { type: "radio", name: "kind", value: k, ...(k === kind ? { checked: true } : {}),
        onchange: () => { read(); kind = k; draw(); } }),
      k === "tandem" ? "Tandem" : k)));
  draw();

  const form = showForm(existing ? `Space ${space}` : `Add a breaker at space ${space}`,
    [kinds, field("Space", spaceInput, existing && "Change this to move the breaker."), hint, area],
    async () => {
      read();
      const target = Number(spaceInput.value);
      const count = kind === "tandem" ? 2 : 1;
      await save((p) => {
        // Only drop the entry being edited; a clash with another breaker is reported.
        if (existing) p.breakers = p.breakers.filter((b) => b.space !== space);
        p.breakers.push({ space: target, kind, circuits: circuits.slice(0, count) });
      });
      toast(`Space ${target} saved`);
    },
    existing && {
      label: "Remove breaker", ask: `Remove the breaker at space ${space}?`,
      action: async () => {
        await save((p) => { p.breakers = p.breakers.filter((b) => b.space !== space); });
        toast(`Space ${space} is open`);
      },
    });
  form.querySelector('[name="load"]').focus();
}

function editFeeder(number) {
  if (!okToLeave()) return;
  editing = { type: "feeder", number };
  const f = panel.feeders.find((x) => x.number === number);
  const linked = summary.circuits_by_feeder[number] ?? [];
  const form = showForm(`Feeder line ${number}`, [
    field("Name", h("input", { name: "name", value: f.name, maxlength: 80, placeholder: "Garage subpanel" })),
    field("Cable type", h("input", { name: "cable", value: f.cable, maxlength: 40, placeholder: "NM-B 12/2 with ground" })),
    wireFields(f),
    h("div", { class: "pair" },
      field("From", h("input", { name: "origin", value: f.origin, maxlength: 60 })),
      field("To", h("input", { name: "destination", value: f.destination, maxlength: 60 }))),
    field("Length (feet)", h("input", { name: "length", type: "number", min: 0, max: 5000, step: "any", value: f.length_ft ?? "" })),
    field("Notes", h("textarea", { name: "notes", rows: 3, maxlength: 500 }, f.notes)),
    h("p", { class: "note" }, linked.length
      ? `Feeds circuit ${linked.map((l) => l.label).join(", ")}. To change that, edit the breaker.`
      : "No circuit uses this line yet. Link it from the breaker's Feeder line box."),
  ], async (el) => {
    const get = (name) => el.querySelector(`[name="${name}"]`).value;
    await save((p) => {
      const at = p.feeders.findIndex((x) => x.number === number);
      p.feeders.splice(at, at < 0 ? 0 : 1, {
        number, name: get("name"), cable: get("cable"), wire: get("wire"), material: get("material"),
        origin: get("origin"), destination: get("destination"),
        length_ft: get("length") === "" ? null : Number(get("length")), notes: get("notes"),
      });
    });
    toast(`Feeder line ${number} saved`);
  }, linked.length ? null : {
    label: "Delete line", ask: `Delete feeder line ${number} from the schedule?`,
    action: () => save((p) => { p.feeders = p.feeders.filter((x) => x.number !== number); }),
  });
  form.querySelector('[name="name"]').focus();
}

// ---------------------------------------------------------------- dialogs

function dialog(title, body, onsubmit, submitLabel, { required = false, extra = null } = {}) {
  const errors = h("div", { class: "errors", role: "alert" });
  const form = h("form", {
    onsubmit: async (event) => {
      event.preventDefault();
      errors.replaceChildren();
      try {
        await onsubmit(new FormData(form));
        $("dialog").close();
      } catch (error) {
        errors.replaceChildren(...(error.errors ?? [error.message]).map((m) => h("p", {}, m)));
      }
    },
  }, h("h2", {}, title), body, errors, h("div", { class: "buttons" },
    submitLabel && h("button", { type: "submit", class: "primary" }, submitLabel),
    !required && h("button", { type: "button", onclick: () => $("dialog").close() }, submitLabel ? "Cancel" : "Close"),
    extra));
  $("dialog").replaceChildren(form);
  $("dialog").oncancel = (event) => { if (required) event.preventDefault(); };
  if (!$("dialog").open) $("dialog").showModal();
}

const sizeFields = (p) => h("div", { class: "pair three" },
  field("Main breaker (amps)", h("input", { name: "main_amps", type: "number", min: 30, max: 1200, required: true, value: p.main_amps })),
  field("Spaces", h("input", { name: "spaces", type: "number", min: 2, max: 84, step: 2, required: true, value: p.spaces })),
  field("Most circuits allowed", h("input", { name: "max_circuits", type: "number", min: 2, max: 168, required: true, value: p.max_circuits })));

const SIZE_HINT = "A panel labeled 30/40 has 30 spaces and allows 40 circuits. The label is inside the door.";

function newPanelDialog(required = false) {
  dialog("New panel", [
    field("Name", h("input", { name: "name", required: true, maxlength: 60, placeholder: "Garage subpanel" })),
    panel && !required && field("Start from", select("copy_from", "", [["", "A blank panel"], [panel.id, `A copy of ${panel.name}`]]),
      "A copy keeps the size, breakers and feeder lines of the original."),
    sizeFields({ main_amps: 200, spaces: 30, max_circuits: 40 }),
    h("p", { class: "note" }, SIZE_HINT),
    field("Feeder lines", h("input", { name: "feeder_lines", type: "number", min: 0, max: 99, required: true, value: 14 })),
  ], async (data) => {
    const body = { name: data.get("name"), copy_from: data.get("copy_from") || null };
    for (const key of ["main_amps", "spaces", "max_circuits", "feeder_lines"]) body[key] = Number(data.get(key));
    const made = await api("/api/panels", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    await listPanels();
    await open(made.panel.id);
  }, "Create panel", { required });
  const copy = $("dialog").querySelector('[name="copy_from"]');
  copy?.addEventListener("change", () => {
    for (const name of ["main_amps", "spaces", "max_circuits", "feeder_lines"])
      $("dialog").querySelector(`[name="${name}"]`).disabled = Boolean(copy.value);
  });
}

function detailsDialog() {
  dialog("Panel details", [
    field("Name", h("input", { name: "name", required: true, maxlength: 60, value: panel.name })),
    h("div", { class: "pair" },
      field("Location", h("input", { name: "location", maxlength: 80, value: panel.location, placeholder: "Basement, north wall" })),
      field("Make and model", h("input", { name: "maker", maxlength: 80, value: panel.maker }))),
    sizeFields(panel),
    h("p", { class: "note" }, SIZE_HINT),
    field("Notes", h("textarea", { name: "notes", rows: 3, maxlength: 1000 }, panel.notes), "Printed on the letter sheet."),
  ], async (data) => {
    await save((p) => {
      for (const key of ["name", "location", "maker", "notes"]) p[key] = data.get(key);
      for (const key of ["main_amps", "spaces", "max_circuits"]) p[key] = Number(data.get(key));
    });
    await listPanels();
    $("panel-switch").value = panel.id;
    toast("Panel details saved");
  }, "Save", {
    extra: h("button", {
      type: "button", class: "danger",
      onclick: async () => {
        if (!confirm(`Delete "${panel.name}" and everything in it?`)) return;
        await api(`/api/panels/${panel.id}`, { method: "DELETE" });
        $("dialog").close();
        history.replaceState(null, "", "#");
        panel = null;
        start();
      },
    }, "Delete panel"),
  });
}

function filesDialog() {
  const link = (kind, text) => h("li", {}, h("a", { href: `/api/panels/${panel.id}/export.${kind}`, download: true }, text));
  dialog("Import or export", [
    h("h3", {}, "Export"),
    h("ul", {}, link("xlsx", "Excel workbook: directory and feeder lines"),
      link("csv", "CSV: directory only"), link("json", "JSON: complete backup of this panel")),
    h("h3", {}, "Import"),
    h("p", {}, `This replaces what is in "${panel.name}". JSON replaces everything, Excel replaces the directory and feeder lines, and CSV replaces only the directory.`),
    field("File", h("input", { type: "file", name: "file", accept: ".json,.csv,.xlsx", required: true }),
      "For a spreadsheet, export one first and fill in its columns."),
  ], async (data) => {
    data.append("revision", panel.revision);
    accept(await api(`/api/panels/${panel.id}/import`, { method: "POST", body: data }));
    await listPanels();
    $("panel-switch").value = panel.id;
    toast("File imported");
  }, "Replace with this file");
}

// ---------------------------------------------------------------- events

$("panel-switch").addEventListener("change", (event) => {
  if (!okToLeave()) { event.target.value = panel.id; return; }
  clearFilter();
  open(event.target.value).catch((error) => toast(error.message));
});
$("details").addEventListener("click", () => okToLeave() && (closeEditor(), detailsDialog()));
$("new-panel").addEventListener("click", () => okToLeave() && (closeEditor(), newPanelDialog()));
$("files").addEventListener("click", () => okToLeave() && (closeEditor(), filesDialog()));
$("search").addEventListener("input", applyFilter);
$("zone").addEventListener("change", applyFilter);
for (const tab of document.querySelectorAll("[data-view]")) {
  tab.addEventListener("click", () => {
    if (!okToLeave()) return;
    closeEditor();
    clearFilter();
    view = tab.dataset.view;
    renderView();
  });
}
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && editing && !$("dialog").open && okToLeave()) closeEditor();
});
window.addEventListener("beforeunload", (event) => { if (dirty) event.preventDefault(); });

start().catch((error) => {
  $("panel-name").textContent = "The panel didn't load";
  $("panel-sub").textContent = error.message;
});
