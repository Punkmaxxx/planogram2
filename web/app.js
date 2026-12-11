const MM_PER_IN = 25.4;
const G_PER_OZ = 28.349523125;
const state = { fixtureId: null, zoom: 1, shelfId: null, placementId: null, layout: null };
const el = (id) => document.getElementById(id);
const inch = (mm) => (mm == null ? "—" : `${(mm / MM_PER_IN).toFixed(1)}in`);
const oz = (g) => (g == null ? "—" : `${(g / G_PER_OZ).toFixed(1)}oz`);
const scale = () => 0.5 * state.zoom;
const say = (text) => { el("statusline").textContent = text; };
const hue = (text) => { let h = 0; for (const ch of text) h = (h * 31 + ch.charCodeAt(0)) % 360; return h; };

async function api(path, options) {
  const response = await fetch(path, { headers: { "content-type": "application/json" }, ...options });
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail ?? detail; } catch {}
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

async function loadFixtures() {
  const rows = await api("/api/v1/fixtures");
  const select = el("fixture-select");
  select.innerHTML = '<option value="">— layout —</option>';
  for (const row of rows) {
    const option = document.createElement("option");
    option.value = row.id;
    option.textContent = `${row.name} · ${inch(row.width_mm)} × ${inch(row.height_mm)}`;
    select.append(option);
  }
  if (state.fixtureId) select.value = String(state.fixtureId);
}

async function loadFacets() {
  const facets = await api("/api/v1/facets");
  const pairs = [["filter-brand", facets.brands], ["filter-category", facets.categories]];
  for (const [id, values] of pairs) {
    const select = el(id);
    const head = select.firstElementChild.outerHTML;
    select.innerHTML = head;
    for (const value of values) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      select.append(option);
    }
  }
}

async function loadCatalogue() {
  const params = new URLSearchParams({ limit: "40" });
  const brand = el("filter-brand").value;
  const category = el("filter-category").value;
  const text = el("filter-text").value.trim();
  if (brand) params.set("brand", brand);
  if (category) params.set("category", category);
  if (text) params.set("q", text);
  const page = await api(`/api/v1/catalogue?${params}`);
  el("catalogue-total").textContent = page.total;
  const host = el("catalogue");
  host.innerHTML = "";
  for (const item of page.items) {
    const card = document.createElement("div");
    card.className = `card${item.placeable ? "" : " unplaceable"}`;
    card.draggable = item.placeable;
    card.ondragstart = (event) => event.dataTransfer.setData("text/plain", item.code);
    card.onclick = () => say(`${item.code} ${item.brand} — ${inch(item.width_mm)} × ${inch(item.height_mm)} × ${inch(item.depth_mm)}, ${oz(item.weight_g)}`);
    const thumb = document.createElement("div");
    thumb.className = "thumb";
    thumb.style.background = `hsl(${hue(item.brand)} 65% 84%)`;
    thumb.textContent = item.brand.slice(0, 2).toUpperCase();
    const body = document.createElement("div");
    body.innerHTML = '<div class="brand"></div><div class="desc"></div><div class="dims"></div>';
    body.querySelector(".brand").textContent = item.brand;
    body.querySelector(".desc").textContent = item.description;
    body.querySelector(".dims").textContent =
      `${inch(item.width_mm)} × ${inch(item.height_mm)} × ${inch(item.depth_mm)} · ${oz(item.weight_g)}`;
    card.append(thumb, body);
    host.append(card);
  }
}

async function load() {
  if (!state.fixtureId) return;
  state.layout = await api(`/api/v1/fixtures/${state.fixtureId}`);
  render();
}

function render() {
  const layout = state.layout;
  el("bands").innerHTML = "";
  el("ticks").innerHTML = "";
  el("ruler").innerHTML = "";
  el("placements").textContent = "none selected";
  el("load-bar").style.width = "0%";
  el("load-text").textContent = "no shelf selected";
  if (!layout) return;
  el("status").textContent = layout.fixture.status;
  el("status").className = `badge ${layout.fixture.status}`;
  const px = scale();
  el("elevation").style.width = `${layout.fixture.width_mm * px}px`;

  for (let mm = 0; mm <= layout.fixture.height_mm; mm += 152.4) {
    const tick = document.createElement("div");
    tick.className = "tick";
    tick.style.bottom = `${mm * px}px`;
    tick.textContent = inch(mm);
    el("ticks").append(tick);
  }
  for (let mm = 0; mm <= layout.fixture.width_mm; mm += 254) {
    const mark = document.createElement("span");
    mark.style.left = `${mm * px}px`;
    mark.textContent = inch(mm);
    el("ruler").append(mark);
  }

  for (const shelf of layout.shelves) {
    const band = document.createElement("div");
    band.className = `band${state.shelfId === shelf.id ? " sel" : ""}`;
    band.style.height = "150px";
    band.style.width = `${layout.fixture.width_mm * px}px`;
    band.style.marginBottom = "1.5rem";
    band.onclick = () => selectShelf(shelf);
    band.ondragover = (event) => event.preventDefault();
    band.ondrop = (event) => {
      event.preventDefault();
      const code = event.dataTransfer.getData("text/plain");
      const x = Math.max(0, Math.round((event.offsetX / px) / 5) * 5);
      place(shelf, code, x);
    };
    for (const placement of shelf.placements) {
      const box = document.createElement("div");
      box.className = `slot${state.placementId === placement.id ? " sel" : ""}`;
      box.style.left = `${placement.x_mm * px}px`;
      box.style.width = `${placement.extent_mm * px}px`;
      box.style.height = `${Math.min(140, 46 + placement.stack * 16)}px`;
      box.style.background = `hsl(${hue(placement.product_code)} 60% 88%)`;
      box.textContent = `${placement.facings}f`;
      box.title = `${placement.product_code} · ${placement.facings} facings × ${placement.stack} high = ${placement.total_units} units`;
      box.onclick = (event) => { event.stopPropagation(); selectPlacement(shelf, placement); };
      band.append(box);
    }
    let offset = 4;
    for (const finding of shelf.findings) {
      const line = document.createElement("div");
      line.className = `violation ${finding.severity}`;
      line.style.bottom = `${offset}px`;
      band.append(line);
      offset += 4;
    }
    el("bands").append(band);
  }
}

function selectShelf(shelf) {
  state.shelfId = shelf.id;
  state.placementId = null;
  el("load-bar").style.width = `${Math.min(100, (shelf.load_used_g / shelf.load_g) * 100)}%`;
  el("load-text").textContent =
    `${shelf.load_used_g} / ${shelf.load_g} g · ${shelf.used_mm} / ${state.layout.fixture.width_mm} mm`;
  const host = el("placements");
  host.innerHTML = "";
  for (const finding of shelf.findings) {
    const line = document.createElement("div");
    line.className = `finding ${finding.severity}`;
    line.textContent = `${finding.severity}: ${finding.message}`;
    host.append(line);
  }
  say(`shelf ${shelf.id} @ ${inch(shelf.elevation_mm)}`);
  render();
}

function selectPlacement(shelf, placement) {
  state.shelfId = shelf.id;
  state.placementId = placement.id;
  const host = el("placements");
  host.innerHTML = "";
  const info = document.createElement("div");
  info.className = "finding";
  info.textContent =
    `${placement.product_code} · ${placement.facings}f × ${placement.stack} = ${placement.total_units} units`;
  host.append(info);
  const row = document.createElement("div");
  const actions = [
    ["◀", "x_mm", -5], ["▶", "x_mm", 5],
    ["−f", "facings", -1], ["+f", "facings", 1],
    ["−s", "stack", -1], ["+s", "stack", 1],
  ];
  for (const [label, field, delta] of actions) {
    const button = document.createElement("button");
    button.textContent = label;
    button.onclick = async () => {
      try {
        const floor = field === "x_mm" ? 0 : 1;
        await api(`/api/v1/placements/${placement.id}`, {
          method: "PATCH",
          body: JSON.stringify({ [field]: Math.max(floor, placement[field] + delta) }),
        });
        await load();
        const fresh = state.layout.shelves.find((s) => s.id === shelf.id);
        const moved = fresh?.placements.find((p) => p.id === placement.id);
        if (moved) selectPlacement(fresh, moved);
      } catch (error) { say(`rejected: ${error.message}`); }
    };
    row.append(button);
  }
  const remove = document.createElement("button");
  remove.textContent = "Remove";
  remove.onclick = async () => {
    await api(`/api/v1/placements/${placement.id}`, { method: "DELETE" });
    state.placementId = null;
    await load();
  };
  row.append(remove);
  host.append(row);
  render();
}

async function place(shelf, code, x) {
  try {
    await api(`/api/v1/shelves/${shelf.id}/placements`, {
      method: "POST",
      body: JSON.stringify({ product_code: code, x_mm: x, orientation: el("orientation").value }),
    });
    await load();
  } catch (error) { say(`rejected: ${error.message}`); }
}

async function newFixture() {
  const name = prompt("Layout name", "Gondola");
  if (!name) return;
  const width = Number(prompt("Width mm", "1220"));
  const height = Number(prompt("Height mm", "1830"));
  const fixture = await api("/api/v1/fixtures", {
    method: "POST",
    body: JSON.stringify({ name, width_mm: width, height_mm: height }),
  });
  state.fixtureId = fixture.id;
  await loadFixtures();
  await load();
}

async function addShelf() {
  if (!state.fixtureId) return say("create a layout first");
  const answer = prompt("Elevation mm", "600");
  if (answer === null) return;
  try {
    await api(`/api/v1/fixtures/${state.fixtureId}/shelves`, {
      method: "POST",
      body: JSON.stringify({ elevation_mm: Number(answer) }),
    });
    say("shelf added");
    await load();
  } catch (error) { say(`add shelf failed: ${error.message}`); }
}

async function deleteShelf() {
  if (!state.shelfId) return say("select a shelf first");
  await api(`/api/v1/shelves/${state.shelfId}`, { method: "DELETE" });
  state.shelfId = null;
  await load();
}

async function autofill() {
  if (!state.shelfId) return say("select a shelf first");
  try {
    const proposal = await api(`/api/v1/shelves/${state.shelfId}/autofill`, {
      method: "POST",
      body: JSON.stringify({ randomness: Number(el("randomness").value) }),
    });
    await api(`/api/v1/proposals/${proposal.proposal_id}/apply`, {
      method: "POST",
      body: JSON.stringify({ accept: proposal.items.map((item) => item.code) }),
    });
    say(`autofill: ${proposal.items.length} placed, ${proposal.rejected.length} rejected`);
    await load();
  } catch (error) { say(`autofill failed: ${error.message}`); }
}

async function clearShelf() {
  if (!state.shelfId) return say("select a shelf first");
  const shelf = state.layout.shelves.find((s) => s.id === state.shelfId);
  for (const placement of shelf.placements) {
    await api(`/api/v1/placements/${placement.id}`, { method: "DELETE" });
  }
  await load();
}

async function approve() {
  try {
    await api(`/api/v1/fixtures/${state.fixtureId}/approve`, { method: "POST" });
    await load();
  } catch (error) { say(`approve blocked: ${error.message}`); }
}

async function loadQueue() {
  const rows = await api("/api/v1/products/pending-measurements?limit=8");
  el("pending-count").textContent = rows.length ? `${rows.length}+` : "0";
  const host = el("queue");
  host.innerHTML = "";
  for (const row of rows) {
    const item = document.createElement("div");
    item.className = "pending";
    item.textContent =
      `${row.code} ${row.brand} ${row.description} — ${inch(row.width_mm)} × ${inch(row.height_mm)} × ${inch(row.depth_mm)} ${oz(row.weight_g)}`;
    const form = document.createElement("form");
    for (const field of ["width_mm", "height_mm", "depth_mm", "weight_g"]) {
      const input = document.createElement("input");
      input.type = "number";
      input.name = field;
      input.placeholder = field.replace("_mm", "").replace("_g", "");
      input.value = row[field] ?? "";
      form.append(input);
    }
    const save = document.createElement("button");
    save.textContent = "✓";
    form.append(save);
    form.onsubmit = async (event) => {
      event.preventDefault();
      const payload = {};
      for (const field of ["width_mm", "height_mm", "depth_mm", "weight_g"]) {
        payload[field] = Number(form.elements[field].value);
      }
      await api(`/api/v1/products/${row.code}/measurements`, {
        method: "PATCH", body: JSON.stringify(payload),
      });
      await loadQueue();
      await load();
    };
    host.append(item, form);
  }
}

async function loadRules() {
  const rules = await api("/api/v1/rules");
  const host = el("rules");
  host.innerHTML = "";
  for (const rule of rules) {
    const row = document.createElement("div");
    row.className = "finding";
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.checked = rule.enabled;
    toggle.onchange = () => api(`/api/v1/rules/${rule.id}`, {
      method: "PATCH", body: JSON.stringify({ enabled: toggle.checked }),
    }).then(() => { loadRules(); if (state.fixtureId) load(); });
    const param = document.createElement("input");
    param.type = "number";
    param.value = rule.param;
    param.style.width = "3.4rem";
    param.onchange = () => api(`/api/v1/rules/${rule.id}`, {
      method: "PATCH", body: JSON.stringify({ param: Number(param.value) }),
    }).then(() => { loadRules(); if (state.fixtureId) load(); })
      .catch((error) => say(error.message));
    row.append(toggle, ` ${rule.kind} `, param);
    host.append(row);
  }
}

el("fixture-select").onchange = async (event) => {
  state.fixtureId = event.target.value ? Number(event.target.value) : null;
  state.shelfId = null;
  state.placementId = null;
  await load();
};
el("zoom-in").onclick = () => { state.zoom = Math.min(3, state.zoom * 1.25); render(); };
el("zoom-out").onclick = () => { state.zoom = Math.max(0.4, state.zoom / 1.25); render(); };
el("new-fixture").onclick = newFixture;
el("add-shelf").onclick = addShelf;
el("delete-shelf").onclick = deleteShelf;
el("autofill").onclick = autofill;
el("clear-shelf").onclick = clearShelf;
el("approve").onclick = approve;
el("load-queue").onclick = loadQueue;
for (const id of ["filter-brand", "filter-category"]) el(id).onchange = loadCatalogue;
el("filter-text").oninput = () => { clearTimeout(window._t); window._t = setTimeout(loadCatalogue, 250); };

loadFixtures();
loadFacets();
loadCatalogue();
loadRules();
loadQueue();
