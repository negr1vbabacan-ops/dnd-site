/* DM reference: searchable SRD 5.2.1 rules summary (DCs, conditions, death saves, monsters...).
   Only the DM desk credential gets the data (/api/dm/reference); for every seat the panel stays
   hidden and nothing is fetched. The script carries no rules text itself. */
(function () {
  function text(doc, tag, value, className) {
    const node = doc.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function matches(entry, section, terms) {
    if (!terms.length) return true;
    const parts = [entry.title, section.title, ...(entry.lines || [])];
    for (const row of entry.table?.rows || []) parts.push(...row.map(String));
    parts.push(...Object.values(entry.stats || {}).map(String), ...(entry.names || []));
    const hay = parts.join(" ").toLocaleLowerCase("tr");
    return terms.every(term => hay.includes(term));
  }

  const terms = query => (query || "").toLocaleLowerCase("tr").split(/\s+/).filter(Boolean);

  function createDmReference(request, doc = document, random = Math.random) {
    const byId = id => doc.getElementById(id);
    let data = null;
    let loading = null;
    let tab = null;
    let query = "";

    function entryCard(entry) {
      const card = doc.createElement("article");
      card.className = "dm-ref-entry";
      card.dataset.entry = entry.id;
      card.append(text(doc, "h4", entry.title));
      if (entry.stats) {
        const s = entry.stats;
        card.append(text(doc, "p", `${s.type} · CR ${s.cr} (${s.xp} XP) · AC ${s.ac} · HP ${s.hp} · Speed ${s.speed}`, "dm-ref-stats"));
      }
      if (entry.table) {
        const table = doc.createElement("table");
        const head = doc.createElement("tr");
        head.replaceChildren(...entry.table.head.map(cell => text(doc, "th", cell)));
        const rows = entry.table.rows.map(row => {
          const tr = doc.createElement("tr");
          tr.replaceChildren(...row.map(cell => text(doc, "td", String(cell))));
          return tr;
        });
        table.replaceChildren(head, ...rows);
        card.append(table);
      }
      if (entry.lines?.length) {
        const list = doc.createElement("ul");
        list.replaceChildren(...entry.lines.map(line => text(doc, "li", line)));
        card.append(list);
      }
      if (entry.names) {
        const out = text(doc, "p", "", "dm-ref-roll");
        const button = text(doc, "button", "Rastgele seç");
        button.type = "button";
        button.addEventListener("click", () => {
          out.textContent = entry.names[Math.min(entry.names.length - 1, Math.floor(random() * entry.names.length))];
        });
        card.append(text(doc, "p", entry.names.join(" · "), "dm-note"), button, out);
      }
      return card;
    }

    function draw() {
      if (!data) return;
      const found = terms(query);
      const searching = found.length > 0;
      const tabs = data.sections.map(section => {
        const button = text(doc, "button", section.title);
        button.type = "button";
        button.setAttribute("role", "tab");
        button.setAttribute("aria-selected", String(!searching && section.id === tab));
        button.addEventListener("click", () => { tab = section.id; query = ""; byId("dm-ref-search").value = ""; draw(); });
        return button;
      });
      byId("dm-ref-tabs").replaceChildren(...tabs);
      const cards = [];
      for (const section of data.sections) {
        if (!searching && section.id !== tab) continue;
        const hits = section.entries.filter(entry => matches(entry, section, found));
        if (!hits.length) continue;
        if (!searching) cards.push(text(doc, "p", section.intro, "dm-ref-intro"));
        for (const entry of hits) cards.push(entryCard(entry));
      }
      if (searching && !cards.length) cards.push(text(doc, "p", "Eşleşme yok.", "dm-note"));
      byId("dm-ref-body").replaceChildren(...cards);
      byId("dm-ref-attribution").textContent = data.attribution;
    }

    async function load() {
      if (data || loading) return loading;
      loading = (async () => {
        try {
          data = await request("/api/dm/reference");
          tab = data.sections[0]?.id || null;
          draw();
        } catch (error) {
          byId("dm-ref-feedback").textContent = error.message || "Başvuru yüklenemedi.";
        }
      })();
      try { await loading; } finally { loading = null; }
    }

    byId("dm-ref-search")?.addEventListener("input", event => { query = event.target?.value || ""; draw(); });

    function render(state) {
      const panel = byId("dm-reference");
      const open = state?.player === "dm";
      panel.hidden = !open;
      if (!open) { data = null; return false; }
      load();
      return true;
    }

    return {render, load, draw, setQuery(value) { query = value; draw(); }};
  }

  if (typeof window !== "undefined") window.createDmReference = createDmReference;
  if (typeof module !== "undefined") module.exports = {createDmReference, matches};
})();
