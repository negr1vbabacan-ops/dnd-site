/* Ana menüdeki "Kayıtlı dünyaların" listesi ve lobideki açılış kartı. Veri sunucudan gelir:
   koltuk kodları listede yoktur, "devam et" yalnız masanın kimliğini gönderir. Dönüş kodu yalnız istenince gelir. */
(() => {
  const element = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };

  /** "3 kişilik oyun · Skarvheim toprakları" */
  const worldName = world => world.party + " · " + world.land;

  /** Koltuk bu tarayıcıya ve bu adrese bağlıdır; dönüş kodu aynı koltuğu başka adreste ya da cihazda açar. */
  function returnCode(world) {
    const box = element("div", undefined, "world-return");
    const button = element("button", "Başka cihazdan devam et");
    button.type = "button";
    const note = element("p", "");
    note.setAttribute("role", "status");
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const answer = await fetch("/api/worlds/return-code", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ world: world.id }),
        });
        if (!answer.ok) throw new Error("return-code");
        const { code } = await answer.json();
        const field = element("input");
        field.readOnly = true;
        field.value = code;
        field.setAttribute("aria-label", "Dönüş kodun");
        button.replaceWith(field);
        field.focus();
        field.select();
        const copied = await navigator.clipboard.writeText(code).then(() => true, () => false);
        note.textContent = (copied ? "Kopyalandı. " : "Kodu kopyala. ")
          + "Başka cihazda bu kodu Oda kodu kutusuna yaz, kaldığın yerden devam et. Kimseye verme; senin yerine oynayabilir.";
      } catch {
        button.disabled = false;
        note.textContent = "Dönüş kodu alınamadı. Yeniden dene.";
      }
    });
    box.append(button, note);
    return box;
  }

  function worldRow(world) {
    const row = element("li");
    const form = element("form");
    form.method = "post";
    form.action = "/?menu=resume";
    const id = element("input");
    id.type = "hidden";
    id.name = "world";
    id.value = world.id;
    const button = element("button", undefined, "world-card");
    button.type = "submit";
    button.dataset.world = world.id;
    const art = element("img", undefined, "world-art");
    art.src = "/art/scene-" + world.art + ".jpg?w=640";
    art.alt = "";
    art.loading = "lazy";
    const text = element("span", undefined, "world-text");
    text.append(
      element("strong", worldName(world)),
      element("span", world.title + " · " + world.place),
    );
    if (world.characters.length) text.append(element("small", world.characters.join(", ")));
    const state = element("span", world.current ? "Son oynadığın" : world.status_label, "world-state is-" + world.status);
    button.append(art, text, state);
    form.append(id, button);
    row.append(form, returnCode(world));
    return row;
  }

  function renderWorlds(worlds) {
    document.getElementById("saved-tables").hidden = worlds.length === 0;
    const list = document.getElementById("saved-table-list");
    list.replaceChildren(...worlds.map(worldRow));
    // Dar ekranda ilk üç dünya görünür; kalanı bu düğme açar (kutu içinde kaydırma yok).
    const more = document.getElementById("saved-tables-more");
    more.hidden = worlds.length <= 3;
    more.textContent = "Hepsini göster (" + worlds.length + ")";
    more.onclick = () => { list.classList.add("is-all"); more.hidden = true; };
  }

  let shownOpening = null;
  function renderOpening(opening) {
    const box = document.getElementById("lobby-opening");
    if (!box) return;
    box.hidden = !opening;
    if (!opening || shownOpening === opening.id) return;
    shownOpening = opening.id;
    document.getElementById("lobby-opening-land").textContent = opening.place + " · " + opening.land;
    document.getElementById("lobby-opening-title").textContent = opening.title;
    document.getElementById("lobby-opening-text").replaceChildren(
      ...opening.prologue.map(paragraph => element("p", paragraph)),
    );
    document.getElementById("creator-destination").textContent = opening.destination;
  }

  window.roomWorlds = { renderWorlds, renderOpening, worldName };
})();
