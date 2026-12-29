"use strict";
const $ = (id) => document.getElementById(id),
  te = (tag, txt, cls) => {
    const e = document.createElement(tag);
    if (txt != null) e.textContent = txt;
    if (cls) e.className = cls;
    return e;
  };
const btn = (txt, fn, cls) => {
  const e = te("button", txt, cls);
  e.type = "button";
  e.onclick = fn;
  return e;
};
const token =
  location.hash.slice(1) || sessionStorage.getItem("folio.session") || "";
if (location.hash) {
  sessionStorage.setItem("folio.session", token);
  history.replaceState(null, "", location.pathname);
}
let openRow = null;
let state = null,
  selected = new Set(),
  page = 0,
  draft = [],
  section = "intake",
  visible = [],
  busy = false,
  dirty = false;
const size = 50,
  tabs = ["intake", "rules", "history"];
const labels = {
  ready: "Ready",
  blocked: "Blocked",
  left: "Unchanged",
  excluded: "Excluded",
};
function notice(msg, bad = false) {
  $("notice").textContent = msg;
  $("notice").className = bad ? "bad" : "";
}
async function api(path, data) {
  const opt = { headers: { "X-Folio-Session": token } };
  if (data !== undefined) {
    opt.method = "POST";
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(data);
  }
  const res = await fetch("/api/" + path, opt);
  const j = await res.json();
  if (!res.ok) throw Error(j.error || "Request failed.");
  return j;
}
async function run(fn) {
  if (busy) return;
  busy = true;
  try {
    await fn();
  } catch (e) {
    notice(e.message, true);
  } finally {
    busy = false;
  }
}
function view(t, focus = true) {
  section = t;
  for (const x of tabs) {
    $(x).hidden = x !== t;
    const b = $("go-" + x);
    if (x === t) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  if (t === "rules") drawRules();
  if (t === "history") drawHistory();
  if (focus) $("workspace").focus();
}
for (const t of tabs) $("go-" + t).onclick = () => state && view(t);
async function reload(note) {
  const x = await api("desk");
  state = x;
  selected.clear();
  page = 0;
  if (!dirty) draft = structuredClone(x.rules);
  const r = state.plan.root;
  $("folder").textContent = r.split(/[\\/]/).filter(Boolean).pop() || r;
  $("fullpath").textContent = r;
  $("detail").textContent = "Select a filename to inspect its route.";
  $("receipt").replaceChildren();
  draw();
  view(section, false);
  if (note) notice(note);
}
function sync() {
  const ready = visible.filter((x) => x.status === "ready"),
    chosen = ready.filter((x) => selected.has(x.name));
  $("all").disabled = !ready.length;
  $("all").checked = !!ready.length && ready.length === chosen.length;
  $("all").indeterminate = chosen.length > 0 && chosen.length < ready.length;
  $("review").disabled = !selected.size;
  $("selected").textContent = selected.size
    ? selected.size + " selected across this preview"
    : "No files selected";
}
function inspectRow(tr, b, x) {
  const same = openRow?.button === b;
  if (openRow) {
    openRow.button.setAttribute("aria-expanded", "false");
    openRow.tr.remove();
    openRow = null;
  }
  if (same) return;
  const msg =
    x.name +
    " → " +
    (x.destination || "stays in place") +
    ". " +
    x.reason +
    (x.shadow.length ? " Also matches: " + x.shadow.join(", ") + "." : "");
  const notes = te("tr"),
    cell = te("td", msg, "routeinfo");
  cell.colSpan = 4;
  cell.id = "route-details";
  notes.append(cell);
  tr.after(notes);
  b.setAttribute("aria-expanded", "true");
  openRow = { tr: notes, button: b };
}
function draw() {
  openRow = null;
  if (!state) return;
  const p = state.plan,
    q = $("search").value.trim().toLocaleLowerCase(),
    filter = $("filter").value;
  const rows = p.rows.filter(
    (x) =>
      (filter === "all" || x.status === filter) &&
      (!q || (x.name + " " + x.destination).toLocaleLowerCase().includes(q)),
  );
  const pages = Math.max(1, Math.ceil(rows.length / size));
  page = Math.min(Math.max(0, page), pages - 1);
  visible = rows.slice(page * size, (page + 1) * size);
  $("rows").replaceChildren();
  $("count").textContent =
    rows.length +
    " shown of " +
    p.rows.length +
    " files · " +
    p.folders +
    (p.folders === 1 ? " folder not scanned" : " folders not scanned") +
    " · " +
    p.hidden +
    " hidden entries skipped";
  for (const x of visible) {
    const tr = te("tr"),
      cd = te("td"),
      ch = te("input");
    ch.type = "checkbox";
    ch.disabled = x.status !== "ready";
    ch.checked = selected.has(x.name);
    ch.setAttribute("aria-label", "Select " + x.name);
    ch.onchange = () => {
      ch.checked ? selected.add(x.name) : selected.delete(x.name);
      sync();
    };
    cd.append(ch);
    const name = te("td"),
      b = btn(x.name, () => inspectRow(tr, b, x), "filename");
    b.setAttribute("aria-expanded", "false");
    b.onkeydown = (e) => {
      if (e.key === "Escape" && openRow?.button === b) inspectRow(tr, b, x);
    };
    name.append(b);
    const dest = te("td", null, "destination"),
      st = te("td");
    const bits = (x.destination || "—").split("/");
    bits.forEach((v, i) => {
      if (i) dest.append(te("wbr"));
      dest.append(
        document.createTextNode(v + (i < bits.length - 1 ? "/" : "")),
      );
    });
    st.append(
      te("span", labels[x.status], "state " + x.status),
      te("small", x.rule || (x.status === "blocked" ? x.reason : "")),
    );
    tr.append(cd, name, dest, st);
    $("rows").append(tr);
  }
  if (!visible.length) {
    const tr = te("tr"),
      td = te(
        "td",
        q || filter !== "all"
          ? "No files match these filters."
          : "This folder has no visible incoming files. Add a file, then refresh the preview.",
      );
    td.colSpan = 4;
    tr.append(td);
    $("rows").append(tr);
  }
  $("prev").disabled = !page;
  $("next").disabled = page >= pages - 1;
  $("page").textContent = "Page " + (page + 1) + " / " + pages;
  sync();
}
$("all").onchange = () => {
  for (const x of visible)
    if (x.status === "ready")
      $("all").checked ? selected.add(x.name) : selected.delete(x.name);
  draw();
};
$("all").setAttribute("aria-label", "Select all ready files on this page");
$("prev").onclick = () => {
  page--;
  draw();
};
$("next").onclick = () => {
  page++;
  draw();
};
$("search").oninput = $("filter").onchange = () => {
  page = 0;
  draw();
};
$("rescan").onclick = () =>
  run(() => reload("Preview refreshed. Review and reselect files."));
function confirmAction(title, body, lines, caption, fn) {
  if (busy) return;
  const d = $("confirm");
  $("ctitle").textContent = title;
  $("cbody").textContent = body;
  $("clist").replaceChildren(...lines.map((x) => te("li", x)));
  $("cyes").textContent = caption;
  d.returnValue = "";
  d.onclose = () => {
    if (d.returnValue === "yes") run(fn);
  };
  d.showModal();
}
$("review").onclick = () => {
  if (!state || !selected.size) return;
  const names = [...selected],
    wanted = state.plan.rows.filter((x) => selected.has(x.name)),
    id = state.plan.id;
  confirmAction(
    "Move " + names.length + " file" + (names.length === 1 ? "" : "s") + "?",
    "Only the paths below will change. The journal records the original names for undo.",
    wanted.map((x) => x.name + " → " + x.destination),
    "Move selected files",
    async () => {
      try {
        const b = await api("apply", { plan: id, names });
        section = "history";
        await reload(
          "Moved " +
            b.items.length +
            " files. Original paths are recorded below.",
        );
        renderReceipt(b);
      } catch (e) {
        await reload();
        throw e;
      }
    },
  );
};
function drawRules() {
  const box = $("rulelist");
  box.replaceChildren();
  draft.forEach((r, i) => {
    const set = te("fieldset", null, "rule");
    set.append(te("legend", "Route " + String(i + 1).padStart(2, "0")));
    const add = (title, value, key, change) => {
      const lab = te("label", title),
        inp = te("input");
      inp.value = value;
      inp.dataset.field = key;
      inp.oninput = () => {
        dirty = true;
        change(inp.value);
      };
      lab.append(inp);
      set.append(lab);
    };
    add("Rule name", r.title, "title", (v) => (r.title = v));
    add(
      "Match filenames (comma separated)",
      r.patterns.join(", "),
      "patterns",
      (v) =>
        (r.patterns = v
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean)),
    );
    add("Destination folder", r.folder, "folder", (v) => (r.folder = v));
    add("Filename template", r.filename, "filename", (v) => (r.filename = v));
    const actions = te("div", null, "row"),
      move = (delta) => {
        dirty = true;
        [draft[i], draft[i + delta]] = [draft[i + delta], draft[i]];
        drawRules();
        const input = $("rulelist").children[i + delta].querySelector("input");
        input.focus();
      };
    const up = btn("Move earlier", () => move(-1)),
      down = btn("Move later", () => move(1)),
      del = btn("Remove rule", () => {
        dirty = true;
        draft.splice(i, 1);
        drawRules();
        $("add").focus();
      });
    up.disabled = i === 0;
    down.disabled = i === draft.length - 1;
    actions.append(up, down, del);
    set.append(actions);
    box.append(set);
  });
  if (!draft.length)
    box.append(
      te(
        "p",
        "No routes. Files stay where they are until at least one rule matches.",
      ),
    );
}
$("add").onclick = () => {
  dirty = true;
  draft.push({
    title: "New rule " + (draft.length + 1),
    patterns: ["*.txt"],
    folder: "Notes",
    filename: "{name}",
  });
  drawRules();
  $("rulelist").lastElementChild.querySelector("input").focus();
};
$("save").onclick = () =>
  run(async () => {
    await api("rules", { rules: draft });
    dirty = false;
    section = "intake";
    await reload("Rules saved. Review the new preview.");
  });
$("export").onclick = () => {
  const a = te("a");
  const u = URL.createObjectURL(
    new Blob([JSON.stringify(draft, null, 2)], { type: "application/json" }),
  );
  a.href = u;
  a.download = "folioferry-rules.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(u), 1000);
};
$("import").onchange = (e) =>
  run(async () => {
    const f = e.target.files[0];
    if (!f) return;
    if (f.size > 1024 * 1024) throw Error("Rule file is too large.");
    const arr = JSON.parse(await f.text());
    if (
      !Array.isArray(arr) ||
      arr.length > 100 ||
      arr.some(
        (r) =>
          !r ||
          typeof r.title !== "string" ||
          typeof r.folder !== "string" ||
          typeof r.filename !== "string" ||
          !Array.isArray(r.patterns) ||
          r.patterns.some((x) => typeof x !== "string"),
      )
    )
      throw Error("Expected a FolioFerry rule list.");
    draft = arr;
    dirty = true;
    drawRules();
    e.target.value = "";
    notice("Loaded into editor. Review then save to use these rules.");
  });
// After a write attempt, use the ledger's current receipt, not a pre-write copy.
// A failed request can still have moved some files, or completed before its
// response was lost. Never invite another write against unverified UI state.
async function refreshReceipt(batch, outcome, failed) {
  section = "history";
  try {
    await reload();
    const current = await api("batch/" + batch);
    renderReceipt(current);
    notice(
      outcome +
        (failed
          ? " Current receipt refreshed. Review the remaining confirmed moves before retrying."
          : ""),
      failed,
    );
    $("receipt").querySelector("h2").focus();
  } catch (refreshError) {
    state = null;
    selected.clear();
    visible = [];
    view("history", false);
    const box = $("receipt");
    const heading = te("h2", "Receipt unavailable");
    heading.tabIndex = -1;
    box.replaceChildren(
      heading,
      te(
        "p",
        "The operation may already have changed files. Review actions are suspended until the current journal is available.",
      ),
      btn("Refresh receipt", () =>
        run(() => refreshReceipt(batch, outcome, failed)),
      ),
    );
    notice(
      outcome +
        " Could not refresh the journal: " +
        refreshError.message +
        ". Retry the receipt, not the file operation.",
      true,
    );
    heading.focus();
  }
}
function renderReceipt(b) {
  const box = $("receipt");
  const heading = te("h2", "Batch receipt");
  heading.tabIndex = -1;
  box.replaceChildren(heading, te("code", b.id));
  for (const i of b.items)
    box.append(
      te(
        "div",
        i.src +
          " → " +
          i.dst +
          " · " +
          i.status +
          (i.note ? " · " + i.note : ""),
        "receiptline",
      ),
    );
  if (b.items.some((i) => i.status === "moved"))
    box.append(
      btn("Undo confirmed moves…", () =>
        confirmAction(
          "Return files to intake?",
          "The entire batch is checked for edits and occupied paths before undo starts.",
          b.items
            .filter((i) => i.status === "moved")
            .map((i) => i.dst + " → " + i.src),
          "Return files",
          async () => {
            try {
              await api("undo", { batch: b.id });
            } catch (error) {
              await refreshReceipt(b.id, error.message, true);
              return;
            }
            await refreshReceipt(
              b.id,
              "Original paths restored. Empty destination folders are kept.",
              false,
            );
          },
        ),
      ),
    );
}
function drawHistory() {
  const box = $("batches");
  box.replaceChildren();
  if (!state) return;
  if (!state.history.length) {
    box.append(
      te(
        "p",
        "No batches yet. After your first move, its receipt and undo action appear here.",
      ),
    );
    return;
  }
  for (const b of state.history) {
    const div = te("div", null, "batch");
    div.append(
      te("p", b.started.replace("T", " · ")),
      te(
        "p",
        b.total +
          " planned · " +
          b.moved +
          " moved · " +
          b.undone +
          " returned · " +
          b.skipped +
          " skipped · " +
          b.inspect +
          " to inspect",
      ),
      btn("Open receipt " + b.id, () =>
        run(async () => {
          renderReceipt(await api("batch/" + b.id));
          $("receipt").scrollIntoView({ block: "nearest" });
        }),
      ),
    );
    box.append(div);
  }
}
$("reconcile").onclick = () =>
  run(async () => {
    await api("reconcile", {});
    await reload("Journal reconciled from file identity. No files moved.");
  });
run(() => reload());
