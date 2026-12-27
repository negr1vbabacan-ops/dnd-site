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
  // Hikâyesini yazan oyuncu, yazarken de kaydın açık olduğunu görür.
  chips.push(button("creator-record", "record-lobby"));
  document.getElementById("creator-close")?.before(chips[2]);

  function points(rows) {
    const list = el("ul");
    for (const [name, text] of rows) {
      const row = el("li");
      row.append(el("strong", name + ": "), text);
      list.append(row);
    }
    return list;
  }

  const dialog = el("dialog", undefined, { id: "record-dialog" });
  dialog.setAttribute("aria-labelledby", "record-title");
  const state = el("p");
  state.setAttribute("role", "status");
  const toggle = el("button", "", { type: "button", className: "button-primary" });
  const mine = el("details", undefined, { className: "record-mine" });
  const mineBody = el("div");
  mine.append(el("summary", "Karakterinden ne kaydedildi?"), mineBody);
  const wipe = el("button", "Kayıttaki her şeyimi sil", { type: "button" });
  const close = el("button", "Kapat", { type: "button" });
  dialog.append(el("h3", "Oturum kaydı", { id: "record-title" }),
    el("p", "Oyundan sonra DM'i geliştirmek için, oyunu açan bilgisayarda yazılı bir kayıt tutulur."),
    points([
      ["Saklanan", "Yazdığın ve söylediğin sözler, mikrofonun yazıya çevirdiği hâli, zarların, hikâyen, hook'un, bond'un ve kişilik notların."],
      ["Saklanmayan", "Sesin ve secret'ın."],
      ["Kim okuyabilir", "Kaydın raporunu açan arkadaşın. Secret'ını ya da istemediğin konuları anlatan cümleler "
        + "çıkarılır, ama biri gözden kaçabilir; aşağıdan kontrol et."],
    ]),
    state, mine, toggle, wipe, close);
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

  function renderMine(story) {
    const fields = Object.entries(story || {});
    mineBody.replaceChildren(...(fields.length ? fields.flatMap(([name, text]) =>
      [el("strong", name), el("p", text)]) : [el("p", "Henüz bir şey kaydedilmedi.")]));
  }

  async function loadMine() {
    try {
      const response = await fetch("/api/recording/mine", { cache: "no-store" });
      if (response.ok) renderMine((await response.json()).story);
    } catch { mineBody.textContent = "Şu an okunamadı."; }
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
      await Promise.all([load(), loadMine()]);
      dialog.showModal();
    });
  }
  wipe.addEventListener("click", async () => {
    wipe.disabled = true;
    try {
      const response = await fetch("/api/recording/forget", {
        method: "POST", headers: { "X-Vaelthar-Seat": view.seat },
      });
      if (!response.ok) throw new Error();
      renderMine((await response.json()).story);
      state.textContent = "Kayıttaki sözlerin, zarların ve hikâyen silindi. Oyundaki karakterin duruyor." +
        (view.on ? " Kayıt açık kaldığı için bundan sonrası yazılır." : "");
    } catch {
      state.textContent = "Silinemedi. Birazdan yeniden dene.";
    } finally {
      wipe.disabled = false;
    }
  });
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
      state.textContent = error instanceof TypeError ? window.vaelNetworkText(error) : error.message || "Değiştirilemedi.";
    } finally {
      toggle.disabled = false;
    }
  });
})();
