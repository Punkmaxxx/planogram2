const SCALE = 0.5;
const state = { fixtureId: null, selected: null, layout: null };
const el = (id) => document.getElementById(id);

async function api(path, options) {
  const response = await fetch(path, { headers: { "content-type": "application/json" }, ...options });
  if (!response.ok) {
    let detail = response.statusText;
    try { detail = (await response.json()).detail ?? detail; } catch {}
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

async function newFixture() {
  const name = prompt("Fixture name", "Fixture 1");
  if (!name) return;
  const width = Number(prompt("Width mm", "1200"));
  const height = Number(prompt("Height mm", "1800"));
  const fixture = await api("/api/v1/fixtures", {
    method: "POST",
    body: JSON.stringify({ name, width_mm: width, height_mm: height }),
  });
  state.fixtureId = fixture.id;
  await load();
}

async function load() {
  if (!state.fixtureId) return;
  state.layout = await api(`/api/v1/fixtures/${state.fixtureId}`);
  render();
}

function render() {
  const layout = state.layout;
  const host = el("elevation");
  host.innerHTML = "";
  el("findings").innerHTML = "";
  if (!layout) return;
  el("status").textContent = layout.fixture.status;
  el("status").className = `badge ${layout.fixture.status}`;
  for (const shelf of layout.shelves) {
    const row = document.createElement("div");
    row.className = "shelf";
    row.style.height = "140px";
    row.style.width = `${layout.fixture.width_mm * SCALE}px`;
    const label = document.createElement("span");
    label.className = "shelf-label";
    label.textContent = `shelf ${shelf.id} @ ${shelf.elevation_mm}mm · ${shelf.used_mm}/${layout.fixture.width_mm}mm · ${shelf.load_used_g}/${shelf.load_g}g`;
    const fill = document.createElement("button");
    fill.textContent = "autofill";
    fill.style.position = "absolute";
    fill.style.right = "2px";
    fill.style.top = "-1.4rem";
    fill.onclick = () => autofillShelf(shelf.id).catch((error) => alert(error.message));
    row.append(label, fill);
    for (const placement of shelf.placements) {
      const box = document.createElement("div");
      box.className = `slot${state.selected === placement.id ? " sel" : ""}`;
      box.style.left = `${placement.x_mm * SCALE}px`;
      box.style.width = `${placement.extent_mm * SCALE}px`;
      box.style.height = `${Math.min(130, 40 + placement.stack * 18)}px`;
      box.textContent = `${placement.product_code} ${placement.facings}f`;
      box.onclick = () => { state.selected = placement.id; render(); inspect(shelf, placement); };
      row.append(box);
    }
    for (const finding of shelf.findings) {
      const line = document.createElement("div");
      line.className = `finding ${finding.severity}`;
      line.textContent = `${finding.severity}: ${finding.message}`;
      el("findings").append(line);
    }
    host.append(row);
  }
}

function inspect(shelf, placement) {
  const host = el("inspector");
  host.innerHTML = "";
  const info = document.createElement("div");
  info.textContent = `${placement.product_code} · ${placement.facings} facings × ${placement.stack} high = ${placement.total_units} units`;
  host.append(info);
  const row = document.createElement("div");
  const nudges = [["◀", "x_mm", -5], ["▶", "x_mm", 5], ["−f", "facings", -1], ["+f", "facings", 1]];
  for (const [text, field, delta] of nudges) {
    const button = document.createElement("button");
    button.textContent = text;
    button.onclick = async () => {
      try {
        await api(`/api/v1/placements/${placement.id}`, {
          method: "PATCH",
          body: JSON.stringify({ [field]: Math.max(field === "facings" ? 1 : 0, placement[field] + delta) }),
        });
        await load();
        const fresh = state.layout.shelves.find((s) => s.id === shelf.id);
        const moved = fresh?.placements.find((p) => p.id === placement.id);
        if (moved) inspect(fresh, moved);
      } catch (error) { alert(error.message); }
    };
    row.append(button);
  }
  const remove = document.createElement("button");
  remove.textContent = "Remove";
  remove.onclick = async () => {
    await api(`/api/v1/placements/${placement.id}`, { method: "DELETE" });
    state.selected = null;
    el("inspector").textContent = "select a placement";
    await load();
  };
  row.append(remove);
  host.append(row);
}

async function addShelf(event) {
  event.preventDefault();
  try {
    await api(`/api/v1/fixtures/${state.fixtureId}/shelves`, {
      method: "POST",
      body: JSON.stringify({ elevation_mm: Number(el("shelf-elevation").value) }),
    });
    await load();
  } catch (error) { alert(error.message); }
}

async function autofillShelf(shelfId) {
  const proposal = await api(`/api/v1/shelves/${shelfId}/autofill`, { method: "POST", body: "{}" });
  await api(`/api/v1/proposals/${proposal.proposal_id}/apply`, {
    method: "POST",
    body: JSON.stringify({ accept: proposal.items.map((item) => item.code) }),
  });
  await load();
}

async function approve() {
  try {
    await api(`/api/v1/fixtures/${state.fixtureId}/approve`, { method: "POST" });
    await load();
  } catch (error) { alert(error.message); }
}

async function loadQueue() {
  const rows = await api("/api/v1/products/pending-measurements?limit=10");
  const host = el("queue");
  host.innerHTML = "";
  for (const row of rows) {
    const item = document.createElement("div");
    item.className = "finding";
    item.textContent = `${row.code} ${row.brand} ${row.description}`;
    const form = document.createElement("form");
    for (const field of ["width_mm", "height_mm", "depth_mm", "weight_g"]) {
      const input = document.createElement("input");
      input.type = "number";
      input.name = field;
      input.placeholder = field.replace("_mm", "");
      input.value = row[field] ?? "";
      form.append(input);
    }
    const save = document.createElement("button");
    save.textContent = "Save";
    form.append(save);
    form.onsubmit = async (event) => {
      event.preventDefault();
      const payload = {};
      for (const field of ["width_mm", "height_mm", "depth_mm", "weight_g"]) {
        payload[field] = Number(form.elements[field].value);
      }
      await api(`/api/v1/products/${row.code}/measurements`, { method: "PATCH", body: JSON.stringify(payload) });
      await loadQueue();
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
    }).then(loadRules);
    const param = document.createElement("input");
    param.type = "number";
    param.value = rule.param;
    param.onchange = () => api(`/api/v1/rules/${rule.id}`, {
      method: "PATCH", body: JSON.stringify({ param: Number(param.value) }),
    }).then(loadRules).catch((error) => alert(error.message));
    row.append(toggle, ` ${rule.kind} (${rule.severity}) `, param);
    host.append(row);
  }
}

el("new-fixture").onclick = newFixture;
el("approve").onclick = approve;
el("shelf-form").onsubmit = addShelf;
el("load-queue").onclick = loadQueue;
loadRules();
