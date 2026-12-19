/* DM screen: every seat's Session 0 package on one board, and the personal clocks.
   Only the DM desk credential opens it; the server refuses everyone else
   (/api/dm/session-zero, /api/dm/clock). Nothing drawn here is ever sent to a seat:
   a clock change reaches players as a content-free "lobby" frame, and each seat
   re-reads its own view, which carries the clock's name and filled slices only. */
(function () {
  const STATUS = {free: "Boş koltuk", seated: "Masada", ready: "Hazır"};
  const MISSING = {hook: "hook", secret: "secret", npc_bond: "NPC bond", clock: "clock"};

  function seatState(seat) {
    if (!seat.taken) return "free";
    return seat.ready ? "ready" : "seated";
  }

  function missingText(seat) {
    if (!seat.taken) return "";
    const items = (seat.missing || []).map(key => MISSING[key] || key);
    return items.length ? "eksik: " + items.join(", ") : "Session 0 tamam";
  }

  function secretNote(seat) {
    if (!seat.secret) return "";
    if (seat.secret_revealed) return "masada açıldı";
    return "baskı hakkı " + (seat.secret_pressure_left ?? 0) + "/2";
  }

  /* Blades-style clock: a circle in four quadrants, filled clockwise from 12 o'clock. */
  function clockDial(doc, clock, size) {
    const dial = doc.createElement("span");
    const total = clock?.size || size || 4;
    const filled = clock?.filled || 0;
    dial.className = "dm-clock-dial" + (clock && filled >= total ? " full" : "") + (clock ? "" : " empty");
    dial.setAttribute("role", "img");
    dial.setAttribute("aria-label", clock ? `${filled}/${total} dilim dolu` : "Clock kurulmadı");
    const slices = [];
    for (let index = 0; index < total; index += 1) {
      const slice = doc.createElement("span");
      slice.className = "slice s" + index + (index < filled ? " filled" : "");
      slices.push(slice);
    }
    dial.replaceChildren(...slices);
    return dial;
  }

  function text(doc, tag, value, className) {
    const node = doc.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function createDmBoard(request, onChange, doc = document) {
    const byId = id => doc.getElementById(id);
    let loading = null;
    let again = false;
    let drawn = "";
    let board = null;
    const drafts = new Map();
    const pending = new Set();
    const confirming = new Set();

    function feedback(message) { byId("dm-board-feedback").textContent = message || ""; }

    async function clock(seat, op, extra = {}, okText = "") {
      const key = seat + "/" + op;
      if (pending.has(key)) return false;
      pending.add(key);
      try {
        await request("/api/dm/clock", {seat, op, ...extra});
        feedback(okText);
        if (op === "set") drafts.delete(seat);
        await load();
        await onChange?.();
        return true;
      } catch (error) {
        feedback(error.message || "Clock güncellenemedi.");
        return false;
      } finally {
        pending.delete(key);
      }
    }

    function field(row, label, value, note) {
      const item = doc.createElement("div");
      item.className = "dm-field" + (value ? "" : " missing");
      const head = text(doc, "dt", label);
      const body = text(doc, "dd", value || "Henüz yazılmadı.");
      if (note) body.append(" ", text(doc, "small", "· " + note, "dm-note"));
      item.replaceChildren(head, body);
      row.push(item);
    }

    function clockBlock(seat) {
      const box = doc.createElement("section");
      box.className = "dm-clock";
      const size = board?.clock_size || 4;
      const head = doc.createElement("div");
      head.className = "dm-clock-head";
      const title = doc.createElement("div");
      title.className = "dm-clock-title";
      if (seat.clock) {
        title.replaceChildren(text(doc, "strong", seat.clock.name),
          text(doc, "span", seat.clock.filled + "/" + seat.clock.size + " dilim", "dm-note"));
        if (seat.clock.detail) title.append(text(doc, "span", "Neden (yalnız sen): " + seat.clock.detail, "dm-reason"));
        if (seat.clock.filled >= seat.clock.size) {
          title.append(text(doc, "span", "Clock doldu: hook sahnede patlar. Sonucu garanti değil.", "dm-full"));
        }
      } else {
        title.replaceChildren(text(doc, "strong", "Kişisel clock yok"),
          text(doc, "span", seat.hook ? "Hook'tan kur: oyuncu adını ve dilimleri görür, nedeni görmez."
            : "Oyuncu hook'unu yazınca clock kurabilirsin.", "dm-note"));
      }
      head.replaceChildren(clockDial(doc, seat.clock, size), title);
      box.append(head);

      if (seat.clock) {
        const actions = doc.createElement("div");
        actions.className = "dm-clock-actions";
        const tick = text(doc, "button", "Tick · +1 dilim");
        tick.type = "button";
        tick.disabled = seat.clock.filled >= seat.clock.size;
        tick.addEventListener("click", () => clock(seat.id, "tick", {}, seat.name + ": clock ilerledi."));
        const back = text(doc, "button", "Intervene · −1 dilim");
        back.type = "button";
        back.disabled = seat.clock.filled <= 0;
        back.addEventListener("click", () => clock(seat.id, "intervene", {}, seat.name + ": clock geri alındı."));
        // Clearing is two clicks: the first only asks.
        const asking = confirming.has(seat.id);
        const clear = text(doc, "button", asking ? "Emin misin? Kaldır" : "Clock'u kaldır", asking ? "danger" : "");
        clear.type = "button";
        clear.addEventListener("click", async () => {
          if (!confirming.has(seat.id)) {
            confirming.add(seat.id);
            draw(true);
            return;
          }
          confirming.delete(seat.id);
          await clock(seat.id, "clear", {}, seat.name + ": clock kaldırıldı.");
        });
        actions.replaceChildren(tick, back, clear);
        box.append(actions);
      }

      const form = doc.createElement("form");
      form.className = "dm-clock-form";
      const draft = drafts.get(seat.id) || {};
      const name = doc.createElement("input");
      name.name = "name";
      name.maxLength = board?.limits?.name || 60;
      name.value = draft.name ?? (seat.clock?.name || seat.clock_suggestion || "");
      name.placeholder = "Ör. Alacaklı yaklaşıyor";
      const detail = doc.createElement("textarea");
      detail.name = "detail";
      detail.rows = 2;
      detail.maxLength = board?.limits?.detail || 240;
      detail.value = draft.detail ?? (seat.clock?.detail || "");
      detail.placeholder = "Ne olunca ilerler, dolunca ne olur? Oyuncu bunu görmez.";
      const remember = () => drafts.set(seat.id, {name: name.value, detail: detail.value});
      name.addEventListener("input", remember);
      detail.addEventListener("input", remember);
      const nameLabel = text(doc, "label", "Clock adı · oyuncu görür");
      nameLabel.append(name);
      const detailLabel = text(doc, "label", "Neden · yalnız sen");
      detailLabel.append(detail);
      const submit = text(doc, "button", seat.clock ? "Yeniden kur (dilimler sıfırlanır)" : "Clock'u kur", "button-primary");
      submit.type = "submit";
      submit.disabled = !seat.hook;
      form.replaceChildren(nameLabel, detailLabel, submit);
      form.addEventListener("submit", event => {
        event.preventDefault?.();
        clock(seat.id, "set", {name: name.value, detail: detail.value || null},
          seat.name + ": clock kuruldu. Oyuncu adını ve dilimleri görüyor.");
      });
      if (seat.hook) box.append(form);
      return box;
    }

    function seatCard(seat) {
      const card = doc.createElement("article");
      const kind = seatState(seat);
      card.className = "dm-seat " + kind;
      card.dataset.seat = seat.id;
      const header = doc.createElement("header");
      header.replaceChildren(text(doc, "h3", seat.name),
        text(doc, "span", (seat.name === seat.label ? "" : seat.label + " · ") + STATUS[kind], "dm-chip"),
        text(doc, "span", missingText(seat), "dm-note"));
      card.append(header);
      if (!seat.taken) return card;
      const fields = [];
      field(fields, "Hook", seat.hook);
      field(fields, "Secret", seat.secret, secretNote(seat));
      const bond = seat.npc_bond;
      field(fields, "NPC bond", bond ? bond.npc_name + " · " + bond.kind_label + ": " + bond.text : "");
      const list = doc.createElement("dl");
      list.replaceChildren(...fields);
      card.append(list, clockBlock(seat));
      return card;
    }

    function draw(force = false) {
      if (!board) return;
      const key = JSON.stringify(board) + "|" + [...confirming].join(",");
      if (!force && key === drawn) return;
      drawn = key;
      byId("dm-board-phase").textContent = board.phase === "lobby"
        ? "Masa toplanıyor · Session 0 sürüyor" : "Masa oynuyor · clock'ları oturum sonunda ilerlet";
      byId("dm-board-seats").replaceChildren(...board.seats.map(seatCard));
      byId("dm-board-bonds").replaceChildren(...(board.bonds.length ? board.bonds.map(bond => {
        const item = doc.createElement("li");
        item.replaceChildren(text(doc, "q", bond.question),
          text(doc, "span", bond.names[0] + " → " + bond.names[1] + ": " + bond.answer));
        return item;
      }) : [text(doc, "li", "Henüz bond yok.", "dm-note")]));
      const safety = board.safety || {};
      const rules = [];
      for (const [key, title] of [["lines", "Lines"], ["veils", "Veils"]]) {
        for (const value of safety[key] || []) rules.push(text(doc, "li", title + ": " + value));
      }
      byId("dm-board-safety").replaceChildren(...(rules.length ? rules
        : [text(doc, "li", "Kimse lines veya veils yazmadı.", "dm-note")]));
    }

    async function load() {
      if (loading) { again = true; return loading; }
      loading = (async () => {
        try {
          board = await request("/api/dm/session-zero");
          draw();
        } catch (error) {
          feedback(error.message || "DM ekranı yüklenemedi.");
        }
      })();
      try { await loading; } finally { loading = null; }
      if (again) { again = false; await load(); }
    }

    function render(state) {
      const panel = byId("dm-board");
      const open = state?.player === "dm";
      panel.hidden = !open;
      if (!open) { board = null; drawn = ""; return false; }
      load();
      return true;
    }

    return {render, load};
  }

  if (typeof window !== "undefined") window.createDmBoard = createDmBoard;
  if (typeof module !== "undefined") module.exports = {createDmBoard, seatState, missingText, secretNote};
})();
