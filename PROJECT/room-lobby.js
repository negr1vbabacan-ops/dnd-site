/* Lobby: the waiting room in front of the shared table.
   Every value drawn here comes from the server's own projection of the lobby for
   this seat (state.lobby). The private notes form shows only this seat's notes;
   other seats appear as label + status, never their text. */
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

  function createLobby(request, onChange, doc = document) {
    const byId = id => doc.getElementById(id);
    let current = null;
    const pending = new Set();
    let notesSeat = null;

    async function send(path, body, okText) {
      // One request per action at a time; other lobby buttons stay usable.
      if (pending.has(path)) return;
      pending.add(path);
      const feedback = byId("lobby-feedback");
      try {
        await request(path, body);
        feedback.textContent = okText || "";
        await onChange?.();
      } catch (error) {
        feedback.textContent = error.message || "İşlem tamamlanamadı.";
      } finally {
        pending.delete(path);
      }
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
        secret: form.elements.secret.value,
        lines: form.elements.lines.value,
        veils: form.elements.veils.value,
      }, "Notların kaydedildi. Yalnız sen ve DM görebilir.");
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

    function render(state) {
      const panel = byId("lobby-panel");
      const lobby = state?.lobby;
      current = lobby || null;
      const open = Boolean(lobby) && lobby.phase === "lobby" && state.player !== "dm";
      panel.hidden = !open;
      if (!open) return false;

      const code = state.local_room?.room_code;
      byId("lobby-code-row").hidden = !code;
      byId("lobby-code").value = code || "";

      const list = byId("lobby-seats");
      list.replaceChildren(...lobby.seats.map(seat => {
        const item = doc.createElement("li");
        const kind = seatStatus(seat);
        item.className = "lobby-seat " + kind + (seat.you ? " you" : "");
        item.dataset.seat = seat.id;
        item.textContent = seat.label + (seat.you ? " · sen" : "")
          + " — " + STATUS[kind];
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

      // Fill the notes form once per seat, so typing is never overwritten by a refresh.
      const form = byId("lobby-private");
      const seatKey = (state.local_room?.id || "fixed") + "/" + state.player;
      if (notesSeat !== seatKey && lobby.mine) {
        notesSeat = seatKey;
        form.elements.secret.value = lobby.mine.secret || "";
        form.elements.lines.value = lobby.mine.lines || "";
        form.elements.veils.value = lobby.mine.veils || "";
      }
      return true;
    }

    return {render, seatStatus};
  }

  if (typeof window !== "undefined") window.createLobby = createLobby;
  if (typeof module !== "undefined") module.exports = {createLobby, seatStatus};
})();
