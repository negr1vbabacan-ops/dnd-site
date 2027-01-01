/* Lobby: the waiting room in front of the shared table, and Session 0.
   Every value drawn here comes from the server's own projection of the lobby for
   this seat (state.lobby). The character form shows only this seat's own hook,
   secret and NPC bond; other seats appear as label + status ("has a hook"), never
   their text. Player bonds are open to the table and everybody sees them. */
(function () {
  const STATUS = {
    free: "Boş koltuk",
    away: "Bağlantı koptu · koltuk seni bekliyor",
    waiting: "Karakterini hazırlıyor",
    ready: "Hazır",
  };
  /* Şamdanlı odada, hazır verenin gözünden öteki koltuklar. */
  const WAITING = {away: "bağlantısı koptu", waiting: "karakterini hazırlıyor", ready: "hazır"};

  function seatStatus(seat) {
    if (!seat.taken) return "free";
    if (seat.ready) return "ready";
    if (seat.present && !seat.connected) return "away";
    return "waiting";
  }

  /* What leaving deletes. Before play the whole character goes; after it the sheet
     stays in the story. The host's chair is never freed. */
  function leaveWarning(lobby, player) {
    if (player === "onur") return "Bu cihazdan çıkarsın. Öncü koltuğu ve notların yerinde kalır.";
    const sheet = lobby?.phase === "lobby" ? "karakter kâğıdın, " : "";
    return "Koltuğun boşalır ve " + sheet + "hook, secret, NPC bond, bond'ların ve lines/veils kalıcı olarak silinir."
      + (sheet ? "" : " Karakter kâğıdı hikâyede kalır.") + " Bu geri alınamaz.";
  }

  /* Session 0 homework a seat still owes, as the table may know it. */
  function homework(seat) {
    if (!seat.taken) return "";
    const missing = [];
    if (seat.has_sheet === false) missing.push("karakter");
    if (!seat.has_hook) missing.push("hook");
    if (!seat.has_secret) missing.push("secret");
    return missing.length ? "henüz yazılmadı: " + missing.join(", ") : "Karakteri tamam";
  }

  /* Textareas may carry newlines; the server keeps one sentence. Empty clears. */
  function field(value) {
    const text = String(value || "").split(/\s+/).filter(Boolean).join(" ");
    return text || null;
  }

  /* What a seat still owes, as a list the player can click through (LB36). ``why``: hiç oynamamış biri için. */
  function todo(seat, mine) {
    if (!seat?.taken) return [];
    const items = [];
    if (!mine?.character?.story) items.push({step: "hikaye", text: "Hikâyen", why: "DM seni buradan tanır, öneriler de buradan çıkar.", soft: true});
    if (seat.has_sheet === false) items.push({step: "kimlik", text: "Karakter kâğıdı", why: "Adın, halkın, class'ın. Oynamak için gerekli."});
    if (!seat.has_hook) items.push({step: "bag", text: "Hook", why: "Karakterini yola çıkaran neden."});
    if (!seat.has_secret) items.push({step: "bag", text: "Secret", why: "Arkadaşlarından sakladığın bir gerçek. Yalnız sen ve DM görür."});
    return items;
  }

  /* Şamdanlı odadaki satırlar: masada kimler var, kim hazır, kim hâlâ hazırlanıyor. */
  const gateLines = seats => seats.map(seat => seat.taken ? {
    name: (seat.name || seat.label) + (seat.you ? " (sen)" : ""), state: WAITING[seatStatus(seat)], ready: Boolean(seat.ready)}
    : {name: "Boş koltuk", state: "arkadaşını bekliyor", ready: false});

  function createLobby(request, onChange, doc = document, {onLeft} = {}) {
    const byId = id => doc.getElementById(id);
    let current = null;
    let currentPlayer = null;
    const pending = new Set();
    let notesSeat = null;
    let optionsDrawn = false;
    const openCreator = step => {
      if (typeof window !== "undefined" && typeof CustomEvent === "function") {
        window.dispatchEvent(new CustomEvent("creator-open", {detail: {step}}));
      }
    };

    /* Şamdanlı oda bekleme ekranıdır: "Hazırım" diyen oraya geçer ve ötekileri bekler. Herkes aynı anda hazırlanır,
       kimse kimseyi beklemez; hazır veren isterse karakterine döner (LB47). Tek kişilik oyunda beklenecek kimse yoktur:
       oda ve şamdan hiç görünmez, oyun karakter ekranından başlar (LB50). */
    let waiting = false, alone = false;
    function drawGate(gate) {
      byId("lobby-panel").classList?.toggle("at-gate", gate);
      doc.body?.classList?.toggle("at-gate", gate);
      if (gate === waiting) return;
      waiting = gate;
      byId("table").scrollTop = 0;
    }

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

    byId("lobby-ready").addEventListener("click", () => send("/api/lobby/ready", {ready: true}));
    byId("lobby-gate-back").addEventListener("click", () => send("/api/lobby/ready", {ready: false}));
    byId("lobby-start").addEventListener("click", async () => {
      byId("lobby-feedback").textContent = "Oyun başlıyor, DM söze hazırlanıyor…";
      if (alone && !await send("/api/lobby/ready", {ready: true}, "Oyun başlıyor, DM söze hazırlanıyor…")) return;
      send("/api/lobby/start", {map: byId("lobby-map").querySelector("select").value});
    });
    byId("lobby-private").addEventListener("submit", event => {
      event.preventDefault();
      const form = event.target;
      send("/api/lobby/private", {
        lines: form.elements.lines.value,
        veils: form.elements.veils.value,
      }, "Lines ve veils kaydedildi. Yalnız sen ve DM görebilir.");
    });
    byId("open-creator").addEventListener("click", () => openCreator());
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
    /* Leaving is two clicks: the first only says what will be deleted. The same
       flow serves the lobby and, once the table plays, the Karakter panel. */
    function bindLeave(prefix) {
      const ids = name => byId(prefix + name);
      const close = () => { ids("-confirm").hidden = true; ids("").hidden = false; };
      ids("").addEventListener("click", () => {
        ids("-text").textContent = leaveWarning(current, currentPlayer);
        ids("-confirm").hidden = false;
        ids("").hidden = true;
        ids("-no").focus?.();
      });
      ids("-no").addEventListener("click", close);
      ids("-yes").addEventListener("click", async () => {
        const left = await send("/api/leave", {}, "Masadan ayrıldın.");
        if (!left) {
          // The lobby's feedback line is hidden during play: say it where the click was.
          ids("-text").textContent = byId("lobby-feedback").textContent;
          return;
        }
        close();
        (onLeft || (() => { location.href = "/"; }))();
      });
    }
    bindLeave("lobby-leave");
    bindLeave("party-leave");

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
      // Bond iki kurulmuş karakter arasındadır: kâğıdı olmayan önce karakterini hazırlar.
      const able = others.length > 0 && lobby.seats.find(seat => seat.you)?.has_sheet !== false;
      form.hidden = !able;
      byId("lobby-bond-round").hidden = !able && !(lobby.bonds || []).length;
      byId("lobby-bond-asker").hidden = others.length === 1;
      const asker = others.find(seat => seat.id === form.elements.asker.value);
      byId("lobby-bond-hint").textContent = asker
        ? "Boş bırakırsan yollarınızın nasıl kesiştiğini oyunun başında DM anlatır. Karakterin ile " + (asker.name || asker.label) + " önceden tanışıyorsa bir soru seç, cevabını sen yaz. Cevabı masadaki herkes görür."
        : "";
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

    /* The seat's personal clock: the same four-quadrant dial as the DM screen,
       filled clockwise from 12 o'clock. Only its name and slices: the reason stays
       with the DM. */
    function drawClock(node, clock) {
      if (!node) return;
      node.hidden = !clock;
      if (!clock) { node.replaceChildren?.(); return; }
      const {name, filled, size} = clock;
      const dial = doc.createElement("span");
      dial.className = "dm-clock-dial" + (filled >= size ? " full" : "");
      dial.setAttribute("role", "img");
      dial.setAttribute("aria-label", filled + "/" + size + " dilim dolu");
      const slices = [];
      for (let index = 0; index < size; index += 1) {
        const slice = doc.createElement("span");
        slice.className = "slice s" + index + (index < filled ? " filled" : "");
        slices.push(slice);
      }
      dial.replaceChildren(...slices);
      const label = doc.createElement("span");
      label.textContent = "Kişisel clock: " + name + " · " + filled + "/" + size;
      node.replaceChildren(dial, label);
    }

    /* DX15/LB31/LB32 downtime: between sessions the seat chooses one activity.
       Only the outcome sentence is shown, never the roll or the difficulty (K31). */
    let pursuing = false;
    let downtimeDrawn = false;
    function drawDowntime(lobby, player) {
      const box = byId("play-downtime");
      if (!box) return;
      const downtime = lobby?.mine?.downtime;
      const open = player !== "dm" && Boolean(downtime?.open);
      box.hidden = !open;
      if (!open) return;
      const form = byId("play-downtime-form");
      const result = byId("play-downtime-result");
      const choice = downtime.choice;
      if (choice) {
        form.hidden = true;
        result.textContent = choice.detail || "Oturum arası etkinliğini seçtin.";
        return;
      }
      form.hidden = false;
      const clock = lobby.mine.character?.clock;
      if (!downtimeDrawn && downtime.options) {
        downtimeDrawn = true;
        const activities = downtime.options.activities
          .filter(item => item.id !== "pursue_hook" || (clock && clock.filled > 0));
        byId("play-downtime-activity").replaceChildren(...activities.map(item => option(item.id, item.label)));
        byId("play-downtime-npc").replaceChildren(...downtime.options.npcs.map(npc => option(npc.id, npc.name)));
      }
      byId("play-downtime-npc-row").hidden = byId("play-downtime-activity").value !== "bond";
      byId("play-downtime-go").disabled = pursuing;
      result.textContent = "Oturum arası: bir etkinlik seç. Başaramazsan hiçbir şey kaybetmezsin; DM bir sonraki oturumun açılışında anlatır.";
    }

    byId("play-downtime-activity")?.addEventListener("change", event => {
      byId("play-downtime-npc-row").hidden = event.target.value !== "bond";
    });
    byId("play-downtime-go")?.addEventListener("click", async () => {
      if (pursuing) return;
      pursuing = true;
      byId("play-downtime-go").disabled = true;
      const activity = byId("play-downtime-activity").value;
      const body = {activity};
      if (activity === "bond") body.npc = byId("play-downtime-npc").value;
      try {
        await request("/api/downtime", body);
        await onChange?.();
      } catch (error) {
        byId("play-downtime-result").textContent = error.message || "Etkinlik kaydedilemedi.";
      } finally {
        pursuing = false;
      }
    });

    function render(state) {
      const panel = byId("lobby-panel");
      const lobby = state?.lobby;
      current = lobby || null;
      currentPlayer = state?.player || null;
      const open = Boolean(lobby) && lobby.phase === "lobby" && state.player !== "dm";
      panel.hidden = !open;
      // During play the clock lives in the Karakter panel: it may tick at session end.
      drawClock(byId("play-clock"), state?.player !== "dm" ? lobby?.mine?.character?.clock : null);
      drawDowntime(lobby, state?.player);
      alone = Boolean(state?.solo);
      doc.body?.classList?.toggle("is-solo", alone);
      drawGate(open && Boolean(lobby.mine?.ready) && !alone);
      if (!open) return false;
      // Masadaki her kişi için bir mum yanar (room-candle.js).
      if (doc.body?.dataset) doc.body.dataset.lit = String(lobby.seats.filter(seat => seat.taken).length);

      const you = lobby.seats.find(seat => seat.you);
      const creator = state.scenes?.find(scene => scene.id === "alley")?.rules?.creator;
      byId("lobby-sheet-summary").textContent = you?.has_sheet
        ? "✓ " + you.name + " kayıtlı. Hikâyeni, bond'unu, hook'unu ve secret'ını istediğin zaman düzenleyebilirsin."
        : creator ? "Oynayacağın kişiyi burada kurarsın. Her adımda ne seçtiğin açıklanır."
        : "Bu koltuk hazır karakterle oynar.";
      const items = todo(you, lobby.mine);
      byId("lobby-todo").replaceChildren(...items.map(item => {
        const row = doc.createElement("li");
        row.className = item.step === "kimlik" ? "" : "soft";
        const go = doc.createElement("button");
        go.type = "button";
        go.textContent = item.step === "kimlik" ? "Oluştur" : "Yaz";
        go.addEventListener("click", () => openCreator(item.step));
        const text = doc.createElement("span");
        const name = doc.createElement("strong");
        name.textContent = item.text;
        const why = doc.createElement("small");
        why.textContent = item.why;
        text.replaceChildren(name, why);
        row.replaceChildren(text, go);
        return row;
      }));
      byId("open-creator").textContent = you?.has_sheet ? "Karakterini düzenle" : "Hikâyeni yaz";
      // Başlangıç yeri ve amaç, karakter kurulunca belli olur (LB49).
      byId("lobby-opening").classList?.toggle("is-secret", you?.has_sheet === false);
      const told = {...state.opening, ...(state.solo && state.opening?.solo)};
      byId("lobby-aim").hidden = !you?.has_sheet || !told.aim;
      byId("lobby-aim-where").textContent = told.where || "";
      byId("lobby-aim-why").textContent = [told.aim, lobby.mine?.character?.hook && "Senin nedenin: " + lobby.mine.character.hook,
        !state.solo && "Ekibin yollarının nasıl kesiştiğini oyun başlayınca DM anlatır."].filter(Boolean).join(" ");
      // Ekranda tek altın düğme: önce karakter, karakter varsa masayı açmak.
      byId("open-creator").classList?.toggle("button-primary", you?.has_sheet === false);

      const zero = lobby.session_zero;
      if (zero?.first_line) byId("lobby-first-line").textContent = zero.first_line;
      drawOptions(zero);

      const code = state.local_room?.room_code;
      // Tek kişilik masada arkadaş yeri ve oda kodu görünmez; kod ayarlardaki "kodlar" bölümünde durur.
      const solo = Boolean(state.solo);
      byId("lobby-title").textContent = you?.has_sheet === false ? "Önce hikâyeni yaz" : solo ? "Yol seni bekliyor"
        : !waiting ? "Yola hazırlan" : lobby.free ? "Arkadaşların bekleniyor" : "Herkes hazır olunca başlıyoruz";
      byId("lobby-gate-seats").replaceChildren(...(solo ? [] : gateLines(lobby.seats)).map(line => {
        const item = doc.createElement("li");
        item.className = line.ready ? "is-ready" : "";
        const name = doc.createElement("strong");
        name.textContent = line.name;
        const said = doc.createElement("span");
        said.textContent = line.state;
        item.replaceChildren(name, said);
        return item;
      }));
      byId("lobby-code-row").hidden = !code || solo;
      byId("lobby-code").value = code || "";

      const list = byId("lobby-seats");
      const shown = solo ? lobby.seats.filter(seat => seat.taken) : lobby.seats;
      if (list.dataset) list.dataset.count = String(shown.length);
      list.replaceChildren(...shown.map(seat => {
        const item = doc.createElement("li");
        const kind = solo && seat.has_sheet ? "ready" : seatStatus(seat);
        item.className = "lobby-seat " + kind + (seat.you ? " you" : "");
        item.dataset.seat = seat.id;
        const work = homework(seat);
        const summary = (seat.name || seat.label) + (seat.you ? " · sen" : "")
          + " — " + STATUS[kind] + (work ? " · " + work : "");
        item.setAttribute("aria-label", summary);
        // Portrait card: the seat's art, who sits there, the character, the state.
        const portrait = doc.createElement("span");
        portrait.className = "avatar " + (seat.art || seat.id);
        if (seat.portrait) portrait.style.backgroundImage = "url('/art/" + seat.portrait + "')";
        portrait.setAttribute("aria-hidden", "true");
        const who = doc.createElement("small");
        who.className = "seat-player";
        who.textContent = seat.label + (seat.you ? " · sen" : "");
        const name = doc.createElement("strong");
        name.className = "seat-name";
        name.textContent = seat.taken ? (seat.name || seat.label) : "Boş koltuk";
        const state = doc.createElement("span");
        state.className = "seat-state";
        state.textContent = seat.taken ? STATUS[kind] : "Oda koduyla gelen oturur";
        if (work) {
          const owed = doc.createElement("small");
          owed.className = "seat-owed" + (work.startsWith("henüz") ? " is-missing" : "");
          owed.textContent = work;
          state.replaceChildren(state.textContent, owed);
        }
        item.replaceChildren(portrait, who, name, state);
        return item;
      }));
      byId("lobby-count").textContent = solo ? "Tek kişilik oyun. Karakterin hazır olunca oyunu başlat."
        : lobby.free
        ? lobby.free + " koltuk boş. En çok " + lobby.max + " oyuncu."
        : "Masa dolu (" + lobby.max + "/" + lobby.max + ").";

      byId("lobby-ready").classList?.toggle("button-primary", you?.has_sheet !== false);
      byId("lobby-ready").hidden = solo;

      const host = lobby.can_start !== undefined;
      const start = byId("lobby-start");
      start.hidden = !host;
      byId("lobby-map").hidden = !host;
      start.disabled = !solo && !lobby.can_start;
      start.classList?.toggle("button-primary", you?.has_sheet !== false);
      const home = byId(solo ? "lobby-solo" : "lobby-gate-actions");
      if (start.parentElement !== home) home.append?.(byId("lobby-map"), start);
      byId("lobby-blocker").textContent = host
        ? (solo ? "" : lobby.start_blocker ? "Herkes Hazırım deyince oyunu başlatabilirsin." : "Herkes hazır. Oyunu başlatabilirsin.")
        : "Oyunu masayı kuran başlatacak.";

      drawBonds(lobby, state);

      const character = lobby.mine?.character;
      drawClock(byId("lobby-clock"), character?.clock);
      byId("lobby-mine").classList?.toggle("done", !items.some(item => !item.soft));

      // Fill the forms once per seat, so typing is never overwritten by a refresh.
      const seatKey = (state.local_room?.id || "fixed") + "/" + state.player;
      if (notesSeat !== seatKey && lobby.mine) {
        notesSeat = seatKey;
        const notes = byId("lobby-private");
        notes.elements.lines.value = lobby.mine.lines || "";
        notes.elements.veils.value = lobby.mine.veils || "";
      }
      return true;
    }

    return {render, seatStatus};
  }

  if (typeof window !== "undefined") window.createLobby = createLobby;
  if (typeof module !== "undefined") module.exports = {createLobby, gateLines, seatStatus, homework, todo, leaveWarning};
})();
