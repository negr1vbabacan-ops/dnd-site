/* Envanter: yalnız karakterin üzerinde olanlar. Solda yuvalar, altında seçilen eşyanın kartı.
   Keşfedilmemiş eşya yalnız görünüşüyle ve satıcının sözüyle durur; aslını sunucu, oyuncu öğrenince gönderir. */
(() => {
  const ICONS = {
    silah: "M5 19l3-3M4 16l4 4M8 16L19 5l1-1-1 5L10 18z",
    zırh: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z",
    iksir: "M10 3h4M11 3v5l-5 9a3 3 0 0 0 3 4h6a3 3 0 0 0 3-4l-5-9V3M8 15h8",
    kese: "M9 4h6l-1.5 4h-3zM10 8c-4 3-6 6-6 9 0 3 3 4 8 4s8-1 8-4c0-3-2-6-6-9M12 12v5",
    belge: "M7 3h8l4 4v14H7zM15 3v4h4M10 12h6M10 16h6",
    alet: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M15.5 8.5l-2 5-5 2 2-5z",
    çanta: "M6 9h12v11H6zM9 9V6a3 3 0 0 1 6 0v3M6 13h12M11 13v3h2v-3",
  };
  /* Sık görülen eşyanın kendi çizimi; anahtar, sunucudaki belirtme hâlidir. */
  const OWN_ICONS = {
    feneri: "M9 7V5a3 3 0 0 1 6 0v2M7 7h10M8 7l-1 11h10L16 7M6 21h12M7 18v3M17 18v3M12 10c-2 2-2 5 0 5s2-3 0-5",
    düdüğü: "M4 10h10a5 5 0 1 1-5 5v-2H4zM14 15h.01M17 6l1-2M20 8l2-1",
    kutuyu: "M4 9h16v10H4zM5 9l2-4h10l2 4M10 9v3h4V9",
    camı: "M15 9a5 5 0 1 0-10 0 5 5 0 0 0 10 0M14 13l6 7",
    eldiveni: "M8 21v-6l-3-3 1-2 3 2V5h2v5-6h2v6-5h2v6-4h2v8l-1 3v3z",
  };
  const KINDS = { silah: "Silah", zırh: "Zırh ve giysi", iksir: "İksir ve merhem", kese: "Para", belge: "Mühür ve belge", alet: "Alet", çanta: "Donanım" };
  const COLUMNS = 5;
  const MIN_SLOTS = 10;

  function gearKind(name) {
    if (/armor|mail|shirt|shield|leather|robe/i.test(name)) return "zırh";
    if (/pack|kit|symbol|focus|book|instrument|tools|arrow|bolt|quiver/i.test(name)) return "çanta";
    return "silah";
  }

  /** "8 Javelin" → 8 adet Javelin; silah hasarı ilk silahın kartında yazar. */
  function gear(sheet) {
    const [sides, fixed] = sheet.weapon;
    const damage = "Hasar " + (sheet.weapon_dice || 1) + "d" + sides + (fixed > 0 ? " + " + fixed : fixed < 0 ? " − " + Math.abs(fixed) : "");
    let armed = false;
    return (sheet.equipment || "Yol silahı").split(", ").map(part => {
      const [, count, name] = part.match(/^(?:(\d+) )?(.+)$/);
      const kind = gearKind(name);
      const main = kind === "silah" && !armed;
      armed ||= main;
      return { key: "gear:" + name, name, kind, count: Number(count || 1), look: main ? damage : "Başlangıç donanımın." };
    });
  }

  /** Yuvalara girecek her şey. Bitmiş iksir ve boş satır gösterilmez. */
  function contents(sheet, goods) {
    return [
      ...gear(sheet),
      ...(sheet.potions ? [{ key: "potion", name: "İyileştirme iksiri", kind: "iksir", count: sheet.potions, look: "Savaşta içen ya da içirilen can kazanır." }] : []),
      ...(goods?.items || []).map(item => ({ ...item, key: "found:" + item.look, count: 1, found: true })),
      ...(goods ? [{ key: "purse", name: "Kese", kind: "kese", count: 1, look: goods.purse }] : []),
    ];
  }

  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  function icon(item) {
    const holder = element("span", "pack-icon");
    holder.setAttribute("aria-hidden", "true");
    holder.innerHTML = '<svg viewBox="0 0 24 24"><path d="' + (OWN_ICONS[item.object] || ICONS[item.kind] || ICONS.alet) + '"/></svg>';
    return holder;
  }

  function card(item, say) {
    const box = element("article", "pack-card");
    box.append(element("h4", "", item.name), element("p", "pack-kind", KINDS[item.kind] || "Eşya"), element("p", "pack-look", item.look));
    const facts = element("dl");
    for (const [label, value] of [["Söylenen", item.claim], ["Gözüne çarpan", item.noticed], ["Öğrendiğin", item.known]]) {
      if (value) facts.append(element("dt", "", label), element("dd", "", value));
    }
    if (facts.children.length) box.append(facts);
    if (unknown(item)) {
      const row = element("div", "pack-moves");
      for (const [label, verb] of [["İncele", "inceliyorum"], ["Kullan", "kullanıyorum"]]) {
        const button = element("button", "", label);
        button.type = "button";
        button.addEventListener("click", () => say("Elimdeki " + item.object + " " + verb + "."));
        row.append(button);
      }
      box.append(row);
    }
    return box;
  }

  const unknown = item => Boolean(item.found && !item.known);
  const print = item => [item.name, item.count, item.look, item.noticed, item.known].join("|");

  function render(node, sheet, goods, say) {
    const items = contents(sheet, goods);
    const signature = JSON.stringify(items);
    const state = node.packState ||= { signature: null, chosen: null, seen: null };
    if (state.signature === signature) return; // odak ve seçim her tazelemede kaybolmasın
    state.signature = signature;
    // İlk çizimde her şey bilinir; sonradan gelen ya da değişen eşya bakılana kadar parlar.
    state.seen ||= new Map(items.map(item => [item.key, print(item)]));
    draw(node, state, items, say, node.contains(document.activeElement));
  }

  function draw(node, state, items, say, focus = false) {
    const chosen = items.find(item => item.key === state.chosen) || items.find(item => item.found) || items[0];
    if (state.chosen === chosen.key) state.seen.set(chosen.key, print(chosen));
    const grid = element("div", "pack-grid");
    for (const item of items) {
      const slot = element("button", "pack-slot");
      slot.type = "button";
      slot.title = item.name;
      slot.setAttribute("aria-label", item.name + (item.count > 1 ? ", " + item.count + " adet" : "") + (unknown(item) ? ", aslı bilinmiyor" : ""));
      slot.setAttribute("aria-pressed", String(item === chosen));
      slot.classList.toggle("is-new", item.key !== "purse" && state.seen.get(item.key) !== print(item));
      slot.append(icon(item));
      if (item.count > 1) slot.append(element("span", "pack-count", String(item.count)));
      if (unknown(item)) slot.append(element("span", "pack-unknown", "?"));
      slot.addEventListener("click", () => {
        state.chosen = item.key;
        state.seen.set(item.key, print(item));
        draw(node, state, items, say, true);
      });
      grid.append(slot);
    }
    const slots = Math.max(MIN_SLOTS, Math.ceil(items.length / COLUMNS) * COLUMNS);
    for (let empty = items.length; empty < slots; empty += 1) {
      const slot = element("span", "pack-slot is-empty");
      slot.setAttribute("aria-hidden", "true");
      grid.append(slot);
    }
    node.replaceChildren(grid, card(chosen, say));
    if (focus) grid.querySelector('[aria-pressed="true"]').focus();
  }

  window.roomPack = { render, contents };
})();
