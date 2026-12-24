// Shared by the editor and the print page.

export const PROTECTION = { standard: "Standard", afci: "AFCI", gfci: "GFCI", dual: "AFCI + GFCI" };

/** Each breaker type: how many spaces it fills and what each of its circuits is called. */
export const KINDS = {
  "1-pole": { name: "1-pole", spaces: 1, parts: [""] },
  "2-pole": { name: "2-pole", spaces: 2, parts: [""] },
  tandem: { name: "Tandem", spaces: 1, parts: ["A", "B"] },
  quad: { name: "2-pole tandem", spaces: 2, parts: ["Outer", "Inner"] },
  triplex: { name: "Triplex", spaces: 2, parts: ["Top", "Middle", "Bottom"] },
};

/** What to print before a circuit's load: "A", "Outer:" or nothing. */
export const partText = (breaker, i) => {
  const part = KINDS[breaker.kind].parts[i];
  return part.length > 1 ? `${part}:` : part;
};

/** h("div", {class: "x", onclick: fn}, child, ...). Text is always inserted as text. */
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "style") for (const [k, v] of Object.entries(value)) el.style.setProperty(k, v);
    else if (key === "value") el.value = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw Object.assign(new Error("Can't reach the server. Check your network connection."), {
      errors: ["Can't reach the server. Check your network connection, then try again."],
    });
  }
  if (response.status === 204) return null;
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const errors = body?.errors ?? [`The server answered with error ${response.status}.`];
    throw Object.assign(new Error(errors.join(" ")), { status: response.status, errors });
  }
  return body;
}

/**
 * Every cell of the panel in physical order: one per breaker or open space.
 * `row` starts at 1, `span` is how many spaces it fills, `side` is "left" (odd) or "right" (even).
 */
export function cells(panel) {
  const at = new Map();
  for (const breaker of panel.breakers) {
    at.set(breaker.space, breaker);
    if (KINDS[breaker.kind].spaces === 2) at.set(breaker.space + 2, "covered");
  }
  const found = [];
  for (let space = 1; space <= panel.spaces; space++) {
    const breaker = at.get(space);
    if (breaker === "covered") continue;
    found.push({
      space,
      row: Math.ceil(space / 2),
      span: breaker ? KINDS[breaker.kind].spaces : 1,
      side: space % 2 ? "left" : "right",
      breaker: breaker ?? null,
    });
  }
  return found;
}

/** Rows alternate between the two hot legs: 1 and 2 on A, 3 and 4 on B, and so on. */
export const leg = (space) => (Math.ceil(space / 2) % 2 ? "a" : "b");

/** Circuit number, matching label() in rules.py. A and B are the two handles in one space. */
export const circuitLabel = ({ space: n, kind }, i) => ({
  "1-pole": [`${n}`],
  "2-pole": [`${n}/${n + 2}`],
  tandem: [`${n}A`, `${n}B`],
  quad: [`${n}A/${n + 2}B`, `${n}B/${n + 2}A`],
  triplex: [`${n}A`, `${n}B/${n + 2}A`, `${n + 2}B`],
})[kind][i];

export const wireText = (item) =>
  item.wire ? `${item.wire} AWG${item.material === "aluminum" ? " Al" : ""}` : "";

/** [["Upstairs", [room, ...]], ...] in the order given. Rooms without a floor are under "". */
export function byFloor(rooms) {
  const floors = new Map();
  for (const room of rooms) floors.set(room.floor, [...(floors.get(room.floor) ?? []), room]);
  return [...floors];
}

/** "First floor: Kitchen, Pantry; Outside: Patio" */
export const roomsText = (rooms) =>
  byFloor(rooms).map(([floor, list]) => (floor ? `${floor}: ` : "") + list.map((r) => r.name).join(", ")).join("; ");

/** Jacket colour of NM-B cable, used to colour the wire next to each breaker. */
export const jacket = (wire) =>
  ({ "": "none", 14: "white", 12: "yellow", 10: "orange" })[wire] ?? "black";

export const loadText = (circuit) => circuit.load || (circuit.spare ? "Spare" : "Not described");

export function dateText(iso) {
  return iso
    ? new Date(iso).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric" })
    : "";
}
