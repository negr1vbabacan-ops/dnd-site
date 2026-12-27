/* Envanter: yalnız karakterin üzerinde olanlar. Resimli yuvalar ve seçilen eşyanın büyük resmi.
   Keşfedilmemiş eşya yalnız görünüşüyle ve satıcının sözüyle durur; aslını sunucu, oyuncu öğrenince gönderir.
   Yuvasında "?" gibi bir işaret de yoktur: işaret, özel bir eşya olduğunu ele verirdi. */
(() => {
  /* Resim adı: başlangıç donanımında SRD adından, bulunan eşyada sunucudaki belirtme hâlinden (yalnız görünüş). */
  const GEAR = [
    [/greatsword/i, "greatsword", "İki elle kalkar. Kınından çıkarken herkes bir adım geri çekilir."],
    [/longsword/i, "sword", "Kabzasındaki deri avucunun izini almış."],
    [/shortsword/i, "shortsword", "Dar yerde uzun olandan önce konuşur."],
    [/scimitar/i, "scimitar", "Eğri namlu, savrulduğu yönü unutmaz."],
    [/dagger/i, "dagger", "Çizmenin içine sığar. Son söz için saklanır."],
    [/sickle/i, "sickle", "Ot biçmek için dövülmüş, yalnız ot biçmemiş."],
    [/greataxe/i, "greataxe", "Kapıya da kalkana da aynı şekilde iner."],
    [/axe/i, "handaxe", "Odun da yarar, fırlatınca yol da açar."],
    [/mace/i, "mace", "Zırhın üstünden de duyulur."],
    [/flail/i, "flail", "Zincir kalkanın kenarından dolanır."],
    [/javelin/i, "javelin", "Elden çıkana kadar mızrak, çıktıktan sonra uzaklık."],
    [/spear/i, "spear", "Bir boy öteden konuşmayı sever."],
    [/bow/i, "bow", "Kirişi kuru tut; gerisini o bilir."],
    [/staff/i, "staff", "Yürürken destek, durunca eşik."],
    [/shield/i, "shield", "Üstündeki her çentik, sana gelmemiş bir darbe."],
    [/studded/i, "studded", "Perçinler deriyi tutar, deri seni."],
    [/chain/i, "chain", "Halkalar her adımda alçak sesle sayar."],
    [/leather/i, "leather", "Yağmurda ağırlaşır, bıçakta direnir."],
    [/robe/i, "robe", "Kollarında eski mumların kokusu kalmış."],
    [/tools/i, "tools", "Altı ince demir. Kilit hangisini isterse."],
    [/holy symbol/i, "symbol", "Avucunda ısınır; sıcaklığın kimin olduğunu sorma."],
    [/focus/i, "focus", "Söz ile olan arasındaki en kısa yol."],
    [/book/i, "book", "Kenarları notla dolu. Bazı notlar senin değil."],
    [/instrument/i, "instrument", "Akordu biraz kaçık, sesi hâlâ kapı açar."],
    [/pack/i, "pack", "Battaniye, ip, kav, üç günlük ekmek."],
  ];
  const gearOf = name => GEAR.find(([pattern]) => pattern.test(name)) || [null, null, "Yolda işini görmüş, bakımlı bir silah."];
  const FOUND_ART = {
    kutuyu: "brass_box", bıçağı: "rusty_knife", pusulayı: "compass", merhemi: "clay_jar", feneri: "lantern", düdüğü: "bone_whistle",
    mührü: "lead_seal", tabanlığı: "felt_soles", camı: "smoked_glass", eldiveni: "tarred_glove", peçeyi: "ash_veil", zarları: "bone_dice",
    haritayı: "road_map",
  };
  const KIND_ART = { silah: "sword", zırh: "leather", iksir: "potion", kese: "purse", belge: "book", alet: "pack", çanta: "pack" };
  const KINDS = { silah: "Silah", zırh: "Zırh ve giysi", iksir: "İksir ve merhem", kese: "Para", belge: "Mühür ve belge", alet: "Alet", çanta: "Donanım" };
  const COLUMNS = 3;
  const MIN_SLOTS = 12;

  function gearKind(name) {
    if (/staff/i.test(name)) return "silah"; // "Quarterstaff (Arcane Focus)"
    if (/armor|mail|shirt|shield|leather|robe/i.test(name)) return "zırh";
    if (/pack|kit|symbol|focus|book|instrument|tools|arrow|bolt|quiver/i.test(name)) return "çanta";
    return "silah";
  }

  /** "8 Javelin" → 8 adet Javelin; hasar ilk silahın kartında yazar. */
  function gear(sheet) {
    const [sides, fixed] = sheet.weapon;
    const damage = (sheet.weapon_dice || 1) + "d" + sides + (fixed > 0 ? " + " + fixed : fixed < 0 ? " − " + Math.abs(fixed) : "");
    let armed = false;
    return (sheet.equipment || "Yol silahı").split(", ").map(part => {
      const [, count, name] = part.match(/^(?:(\d+) )?(.+)$/);
      const kind = gearKind(name);
      const main = kind === "silah" && !armed;
      armed ||= main;
      return { key: "gear:" + name, name, kind, count: Number(count || 1), look: gearOf(name)[2], use: glossary.useOf(name), damage: main ? damage : "" };
    });
  }

  const glossary = window.roomGlossary;
  const tips = window.roomTips;

  /** Yuvalara girecek her şey. Bitmiş iksir ve boş satır gösterilmez. */
  function contents(sheet, goods) {
    return [
      ...gear(sheet),
      ...(sheet.potions ? [{ key: "potion", name: "İyileştirme iksiri", kind: "iksir", count: sheet.potions, look: "Tadı pas ve nane; ikisi de hayatta olduğunu hatırlatır.", use: glossary.THINGS.potion }] : []),
      ...(goods?.items || []).map(item => ({ ...item, key: "found:" + item.look, count: 1, found: true, use: item.known ? "" : glossary.THINGS.found })),
      ...(goods ? [{ key: "purse", name: "Kese", kind: "kese", count: 1, look: goods.purse, use: glossary.THINGS.purse }] : []),
    ];
  }

  const element = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  function artName(item) {
    if (item.key === "purse") return "purse";
    const own = item.found ? FOUND_ART[item.object] : gearOf(item.name)[1];
    return own || KIND_ART[item.kind] || "pack";
  }

  function picture(item) {
    const image = element("img");
    image.src = "/art/item-" + artName(item) + ".jpg";
    image.alt = "";
    return image;
  }

  function card(item, say) {
    const box = element("article", "pack-card");
    const frame = element("figure", "pack-picture");
    frame.append(picture(item));
    const words = element("div", "pack-words");
    words.append(element("h4", "", item.name), element("p", "pack-kind", KINDS[item.kind] || "Eşya"), element("p", "pack-look", item.look));
    if (item.use) {
      const use = element("p", "pack-use");
      use.append(...tips.prose(item.use));
      words.append(use);
    }
    const facts = element("dl");
    for (const [label, value] of [["Hasar", item.damage], ["Söylenen", item.claim], ["Gözüne çarpan", item.noticed], ["Öğrendiğin", item.known]]) {
      if (!value) continue;
      const name = element("dt"), told = element("dd");
      name.append(tips.word(label));
      told.append(...(label === "Hasar" ? tips.prose(value) : [value]));
      facts.append(name, told);
    }
    if (facts.children.length) words.append(facts);
    if (unknown(item)) {
      const row = element("div", "pack-moves");
      for (const [label, verb] of [["İncele", "inceliyorum"], ["Kullan", "kullanıyorum"]]) {
        const button = element("button", "", label);
        button.type = "button";
        button.addEventListener("click", () => say("Elimdeki " + item.object + " " + verb + "."));
        row.append(button);
      }
      words.append(row);
    }
    box.append(frame, words);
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
      if (item !== chosen) tips.mark(slot, item.use || item.known || item.look, item.name); // seçilenin kartı açık zaten
      slot.setAttribute("aria-label", item.name + (item.count > 1 ? ", " + item.count + " adet" : ""));
      slot.setAttribute("aria-pressed", String(item === chosen));
      slot.classList.toggle("is-new", item.key !== "purse" && !item.key.startsWith("gear:") && state.seen.get(item.key) !== print(item));
      const plate = element("span", "pack-plate");
      plate.append(picture(item));
      slot.append(plate, element("span", "pack-name", item.name));
      if (item.count > 1) plate.append(element("span", "pack-count", String(item.count)));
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
      slot.append(element("span", "pack-plate"));
      slot.setAttribute("aria-hidden", "true");
      grid.append(slot);
    }
    node.replaceChildren(grid, card(chosen, say));
    if (focus) grid.querySelector('[aria-pressed="true"]').focus();
  }

  window.roomPack = { render, contents, artName };
})();
