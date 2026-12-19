/* Lobby: the waiting room in front of the shared table, and Session 0.
   Every value drawn here comes from the server's own projection of the lobby for
   this seat (state.lobby). The character form shows only this seat's own hook,
   secret and NPC bond; other seats appear as label + status ("has a hook"), never
   their text. Player bonds are open to the table and everybody sees them. */
(function () {
  const STATUS = {
    free: "Boş koltuk",
    away: "Bağlantı koptu · koltuk seni bekliyor",
    waiting: "Masada · hazır değil",
    ready: "Hazır",
  };

  function seatStatus(seat) {
    if (!seat.taken) return "free";
    if (seat.ready) return "ready";
    if (seat.present && !seat.connected) return "away";
    return "waiting";
  }

  /* Session 0 homework a seat still owes, as the table may know it. */
  function homework(seat) {
    if (!seat.taken) return "";
    const missing = [];
    if (!seat.has_hook) missing.push("hook");
    if (!seat.has_secret) missing.push("secret");
    return missing.length ? "eksik: " + missing.join(", ") : "Session 0 tamam";
  }

  /* Textareas may carry newlines; the server keeps one sentence. Empty clears. */
  function field(value) {
    const text = String(value || "").split(/\s+/).filter(Boolean).join(" ");
    return text || null;
  }

  function characterBody(form) {
    const npc = form.elements.npc.value;
    return {
      hook: field(form.elements.hook.value),
      secret: field(form.elements.secret.value),
      npc_bond: npc ? {npc, kind: form.elements.npc_kind.value, text: field(form.elements.npc_text.value) || ""} : null,
    };
  }

  function createLobby(request, onChange, doc = document) {
    const byId = id => doc.getElementById(id);
    let current = null;
    const pending = new Set();
    let notesSeat = null;
    let optionsDrawn = false;

    async function send(path, body, okText) {
      // One request per action at a time; other lobby buttons stay usable.
      if (pending.has(path)) return false;
      pending.add(path);
      const feedback = byId("lobby-feedback");
      try {
        await request(path, body);
        feedback.textContent = okText || "";
        await onChange?.();
        return true;
      } catch (error) {
        feedback.textContent = error.message || "İşlem tamamlanamadı.";
        return false;
      } finally {
        pending.delete(path);
      }
    }

    function option(value, text) {
      const item = doc.createElement("option");
      item.value = value;
      item.textContent = text;
      return item;
    }

    function drawSuggestions(background) {
      const box = byId("lobby-hook-suggestions");
      const ideas = current?.session_zero?.hook_suggestions?.[background] || [];
      box.replaceChildren(...ideas.map(text => {
        const button = doc.createElement("button");
        button.type = "button";
        button.textContent = text;
        // A suggestion is a starting point the player may edit (RC18, RC19).
        button.addEventListener("click", () => { byId("lobby-character").elements.hook.value = text; });
        return button;
      }));
    }

    byId("lobby-ready").addEventListener("click", () => {
      const ready = !current?.mine?.ready;
      send("/api/lobby/ready", {ready}, ready ? "Hazır olarak işaretlendin." : "Hazır işaretin kaldırıldı.");
    });
    byId("lobby-start").addEventListener("click", () => send("/api/lobby/start", {}, "Masa açıldı."));
    byId("lobby-private").addEventListener("submit", event => {
      event.preventDefault();
      const form = event.target;
      send("/api/lobby/private", {
        lines: form.elements.lines.value,
        veils: form.elements.veils.value,
      }, "Lines ve veils kaydedildi. Yalnız sen ve DM görebilir.");
    });
    byId("lobby-character").addEventListener("submit", event => {
      event.preventDefault();
      send("/api/lobby/character", characterBody(event.target),
        "Karakterin kaydedildi. Hook, secret ve NPC bond yalnız sende ve DM'de.");
    });
    byId("lobby-character").elements.background.addEventListener("change", event => drawSuggestions(event.target.value));
    byId("lobby-bond").addEventListener("submit", async event => {
      event.preventDefault();
      const form = event.target;
      const saved = await send("/api/lobby/bond", {
        asker: form.elements.asker.value,
        question: Number(form.elements.question.value),
        answer: field(form.elements.answer.value) || "",
      }, "Bond masaya yazıldı.");
      if (saved) form.elements.answer.value = "";
    });
    byId("lobby-code-copy").addEventListener("click", async () => {
      const value = byId("lobby-code").value;
      try {
        await navigator.clipboard.writeText(value);
        byId("lobby-feedback").textContent = "Oda kodu kopyalandı.";
      } catch {
        byId("lobby-code").select?.();
        byId("lobby-feedback").textContent = "Kodu seçtim. Kopyalamak için Ctrl+C kullan.";
      }
    });

    function drawOptions(zero) {
      if (optionsDrawn || !zero) return;
      optionsDrawn = true;
      const form = byId("lobby-character");
      form.elements.background.replaceChildren(option("", "Seç…"),
        ...Object.keys(zero.hook_suggestions || {}).map(name => option(name, name)));
      form.elements.npc.replaceChildren(option("", "Bağ yok"),
        ...(zero.npcs || []).map(npc => option(npc.id, npc.name + " · " + npc.role)));
      form.elements.npc_kind.replaceChildren(...(zero.npc_bond_kinds || []).map(kind => option(kind.id, kind.label)));
      byId("lobby-bond").elements.question.replaceChildren(
        ...(zero.bond_questions || []).map((text, index) => option(String(index), text)));
    }

    function drawBonds(lobby, state) {
      const form = byId("lobby-bond");
      const others = lobby.seats.filter(seat => seat.taken && !seat.you);
      const chosen = form.elements.asker.value;
      form.elements.asker.replaceChildren(...others.map(seat => option(seat.id, seat.name || seat.label)));
      const askedBy = lobby.mine?.asked_by;
      form.elements.asker.value = others.some(seat => seat.id === chosen) ? chosen : (askedBy || others[0]?.id || "");
      form.hidden = others.length === 0;
      const asker = others.find(seat => seat.id === askedBy);
      byId("lobby-bond-hint").textContent = asker
        ? "Bond turunda sana " + (asker.name || asker.label) + " soruyor. Bir soru seç ve cevabını yaz."
        : "Masaya biri oturunca bond turu açılır.";
      byId("lobby-bonds").replaceChildren(...(lobby.bonds || []).map(bond => {
        const item = doc.createElement("li");
        const ask = doc.createElement("q");
        ask.textContent = bond.question;
        const answer = doc.createElement("span");
        answer.textContent = bond.names[0] + " → " + bond.names[1] + ": " + bond.answer;
        item.replaceChildren(ask, answer);
        return item;
      }));
    }

    function render(state) {
      const panel = byId("lobby-panel");
      const lobby = state?.lobby;
      current = lobby || null;
      const open = Boolean(lobby) && lobby.phase === "lobby" && state.player !== "dm";
      panel.hidden = !open;
      if (!open) return false;

      const zero = lobby.session_zero;
      if (zero?.first_line) byId("lobby-first-line").textContent = zero.first_line;
      drawOptions(zero);

      const code = state.local_room?.room_code;
      byId("lobby-code-row").hidden = !code;
      byId("lobby-code").value = code || "";

      const list = byId("lobby-seats");
      list.replaceChildren(...lobby.seats.map(seat => {
        const item = doc.createElement("li");
        const kind = seatStatus(seat);
        item.className = "lobby-seat " + kind + (seat.you ? " you" : "");
        item.dataset.seat = seat.id;
        const work = homework(seat);
        item.textContent = (seat.name || seat.label) + (seat.you ? " · sen" : "")
          + " — " + STATUS[kind] + (work ? " · " + work : "");
        return item;
      }));
      byId("lobby-count").textContent = lobby.free
        ? lobby.free + " koltuk boş. En çok " + lobby.max + " oyuncu."
        : "Masa dolu (" + lobby.max + "/" + lobby.max + ").";

      const ready = Boolean(lobby.mine?.ready);
      const readyButton = byId("lobby-ready");
      readyButton.textContent = ready ? "Hazır değilim" : "Hazırım";
      readyButton.setAttribute("aria-pressed", String(ready));

      const host = lobby.can_start !== undefined;
      const start = byId("lobby-start");
      start.hidden = !host;
      start.disabled = !lobby.can_start;
      byId("lobby-blocker").textContent = host
        ? (lobby.start_blocker || "Herkes hazır. Masayı açabilirsin.")
        : "Masayı Öncü açacak.";

      drawBonds(lobby, state);

      const character = lobby.mine?.character;
      const clock = byId("lobby-clock");
      clock.hidden = !character?.clock;
      if (character?.clock) {
        // Only the clock's name and filled slices: the reason stays with the DM.
        const {name, filled, size} = character.clock;
        clock.textContent = "Kişisel clock: " + name + " " + "●".repeat(filled) + "○".repeat(size - filled);
      }

      // Fill the forms once per seat, so typing is never overwritten by a refresh.
      const seatKey = (state.local_room?.id || "fixed") + "/" + state.player;
      if (notesSeat !== seatKey && lobby.mine) {
        notesSeat = seatKey;
        const notes = byId("lobby-private");
        notes.elements.lines.value = lobby.mine.lines || "";
        notes.elements.veils.value = lobby.mine.veils || "";
        const form = byId("lobby-character");
        form.elements.hook.value = character?.hook || "";
        form.elements.secret.value = character?.secret || "";
        form.elements.npc.value = character?.npc_bond?.npc || "";
        form.elements.npc_kind.value = character?.npc_bond?.kind || (zero?.npc_bond_kinds?.[0]?.id ?? "");
        form.elements.npc_text.value = character?.npc_bond?.text || "";
      }
      return true;
    }

    return {render, seatStatus};
  }

  if (typeof window !== "undefined") window.createLobby = createLobby;
  if (typeof module !== "undefined") module.exports = {createLobby, seatStatus, homework, characterBody};
})();
