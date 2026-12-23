/* Oturum kaydı göstergesi (K95): kayıt açıksa herkes görür, herkes bütün masa için kapatabilir.
   Bir oyuncu kapattıysa kimsenin sözü yazılmaz; yalnız kapatan yeniden açar. Ses kaydı yoktur. */
(() => {
  const bar = document.querySelector(".hud-left");
  if (!bar) return;

  const el = (tag, text, props) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return Object.assign(node, props || {});
  };

  function button(id, className) {
    const node = el("button", undefined, { type: "button", id, className, hidden: true });
    const dot = el("span", "", { className: "record-dot" });
    dot.setAttribute("aria-hidden", "true");
    node.append(dot, el("span", "", { className: "sigil-text" }));
    return node;
  }
  // Lobide yazısıyla, masada yer dar olduğu için yalnız kırmızı noktayla durur.
  const chips = [button("record-chip", "sigil-button"), button("lobby-record", "record-lobby")];
  bar.append(chips[0]);
  document.getElementById("lobby-data")?.after(chips[1]);

  const dialog = el("dialog", undefined, { id: "record-dialog" });
  dialog.setAttribute("aria-labelledby", "record-title");
  const state = el("p");
  state.setAttribute("role", "status");
  const toggle = el("button", "", { type: "button", className: "button-primary" });
  const close = el("button", "Kapat", { type: "button" });
  dialog.append(el("h3", "Oturum kaydı", { id: "record-title" }),
    el("p", "Masada yazılan ve söylenen sözler ile zarlar, DM'i geliştirmek için oyunu açan bilgisayarda " +
      "yazılı olarak saklanır ve oyundan sonra incelenir. Sesin kaydedilmez. Secret'ına, lines/veils " +
      "notlarına değen ve herkesin duymadığı sözlerin metni yazılmaz. Kendi sözlerini Verilerim'den silebilirsin."),
    state, toggle, close);
  document.body.append(dialog);

  let view = null;

  function render() {
    const text = view.on ? "Oturum kaydı açık" : "Oturum kaydı kapalı";
    for (const chip of chips) {
      chip.hidden = !view.enabled;
      chip.classList.toggle("is-recording", view.on);
      chip.lastChild.textContent = text;
      chip.title = text;
      chip.setAttribute("aria-label", text + ". Ayrıntı ve seçim");
    }
    state.textContent = view.on ? "Kayıt şu an açık." :
      "Kayıt şu an kapalı. Kapatan: " + view.off_by.join(", ") + ".";
    toggle.hidden = !view.can_choose;
    toggle.textContent = view.mine ? "Kaydı kapat" : "Kaydı yeniden aç";
  }

  async function load() {
    try {
      const response = await fetch("/api/recording", { cache: "no-store" });
      if (!response.ok) return;
      view = await response.json();
      render();
    } catch { /* bağlantı yoksa sonraki yoklamada bakılır */ }
  }

  async function poll() {
    await load();
    // Kayıtsız sunucuda yoklama sürmez.
    if (view?.enabled !== false) setTimeout(poll, view ? 15000 : 4000);
  }
  setTimeout(poll, 1000);

  for (const chip of chips) {
    chip.addEventListener("click", async () => {
      await load();
      dialog.showModal();
    });
  }
  close.addEventListener("click", () => dialog.close());
  toggle.addEventListener("click", async () => {
    toggle.disabled = true;
    try {
      const response = await fetch("/api/recording", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Vaelthar-Seat": view.seat },
        body: JSON.stringify({ on: !view.mine }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Değiştirilemedi.");
      view = result;
      render();
    } catch (error) {
      state.textContent = error.message || "Değiştirilemedi.";
    } finally {
      toggle.disabled = false;
    }
  });
})();
