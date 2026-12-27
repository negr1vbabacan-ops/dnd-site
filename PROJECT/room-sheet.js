/* Karakter ekranı: önce kim olduğu, sonra gücü, ustalıkları ve hikâyesi. Form değildir; yalnız gösterir.
   Hikâye paketi (hook, bond, secret) sunucudan yalnız sahibine gelir. Metin hep textContent ile yazılır. */
(() => {
  const ABILITIES = [["str", "STR", "Güç"], ["dex", "DEX", "Çeviklik"], ["con", "CON", "Dayanıklılık"],
    ["int", "INT", "Zekâ"], ["wis", "WIS", "Bilgelik"], ["cha", "CHA", "Karizma"]];
  const byId = id => document.getElementById(id);
  const signed = value => (value < 0 ? "−" + -value : "+" + value);

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /** Bond bir cümledir: kiminle, nasıl. Kişi adı kendi yazdığı ad, listedeki NPC ya da masadaki arkadaştır. */
  function bondLine(bond, lobby) {
    if (!bond) return "";
    const zero = lobby?.session_zero || {};
    const seat = (lobby?.seats || []).find(item => "seat:" + item.id === bond.npc);
    const who = bond.name || zero.npcs?.find(item => item.id === bond.npc)?.name || seat?.name || seat?.label || "";
    const kind = zero.npc_bond_kinds?.find(item => item.id === bond.kind)?.label || "";
    return [[who, kind].filter(Boolean).join(": "), bond.text, bond.quest && "Quest: " + bond.quest].filter(Boolean).join(". ");
  }

  /** Ekrandaki bütün satırlar; boş olan gelmez. Saf işlev: çizimden ayrı denenir. */
  function facts(sheet, story, lobby) {
    const filled = rows => rows.filter(([, value]) => value);
    return {
      line: [sheet.level && "Level " + sheet.level, sheet.species && sheet.species + (sheet.lineage ? " (" + sheet.lineage + ")" : ""), (sheet.archetype || "Hazır karakter") + (sheet.subclass ? " (" + sheet.subclass + ")" : "")]
        .filter(Boolean).join(" · "),
      vitals: filled([["Armor Class", String(sheet.armor)], ["Speed", sheet.speed && sheet.speed + " ft"],
        ["Proficiency", sheet.proficiency && "+" + sheet.proficiency], ["Spell slot", sheet.slots && String(sheet.slots)]]),
      abilities: ABILITIES.map(([key, short, name], index) => ({
        short, name, modifier: signed(sheet.modifiers[index]), score: sheet.scores?.[index], save: Boolean(sheet.saves?.includes(key)),
      })),
      skills: (sheet.skills || []).map(name => [name, sheet.skill_bonuses?.[name]]),
      gifts: filled([["Origin feat", sheet.feats?.join(", ")], ["Tool", sheet.tool], ["Traits", sheet.traits?.join(", ")],
        ["Breath Weapon", sheet.breath_type && sheet.breath_type + " · " + sheet.breath + " kullanım"],
        ["Relentless Endurance", sheet.relentless && "hazır"], ...(sheet.gains || [])]),
      // Büyünün yanındaki söz SRD'den: cantrip sınırsızdır, seçilen büyü uzun dinlenmeye kadar bir kez ücretsizdir.
      spells: (sheet.magic_initiate || []).flatMap(choice => [...choice.cantrips.map(name => [name, "cantrip"]),
        [choice.spell, sheet.free_casts?.[choice.spell.toLowerCase().replaceAll(" ", "_")] ? "1 ücretsiz" : "spell slot ile"]]),
      look: story?.traits?.look || "",
      story: story?.story || "",
      own: filled([["Kişilik", story?.traits?.personality], ["Ideal", story?.traits?.ideal], ["Flaw", story?.traits?.flaw],
        ["Geldiğin yer", story?.traits?.origin], ["Yüzünü güldüren", story?.traits?.joy], ["Yarım kalan iş", story?.traits?.unfinished],
        ["Neden birlikte", story?.traits?.together], ["Dokunulmasın", story?.traits?.hands_off],
        ["Hook", story?.hook],
        ["Bond", story?.npc_bond && bondLine(story.npc_bond, lobby)],
        ["Secret", story?.secret]]),
    };
  }

  /** Level atlayınca ne değişti; ``seen`` oyuncunun son gördüğü hâl. İlk bakışta ve yeni karakterde haber yoktur. */
  function risen(seen, sheet) {
    if (!seen || seen.name !== (sheet.name || "") || !(sheet.level > seen.level)) return null;
    const known = new Set((seen.gains || []).map(([name]) => name));
    return {
      title: "Level " + sheet.level,
      text: [
        sheet.max_hp > seen.max_hp && "Can " + seen.max_hp + " → " + sheet.max_hp,
        sheet.slots_max > seen.slots_max && "Spell slot " + seen.slots_max + " → " + sheet.slots_max,
        sheet.subclass && sheet.subclass !== seen.subclass && "Subclass: " + sheet.subclass,
        ...(sheet.gains || []).filter(([name]) => !known.has(name)).map(([name]) => name),
      ].filter(Boolean).join(" · "),
    };
  }

  /** "Elf (High Elf)", "Kedi halkı (temel: Elf)", "Level 2": ad ve parantez içi birlikte anlatılır. */
  function titled(part) {
    const [, name, inner] = part.match(/^(.+?)(?: \((?:temel: )?(.+)\))?$/);
    const what = [name.startsWith("Level ") ? "Level" : name, inner].map(roomGlossary.find).filter(Boolean).join(" ");
    return roomTips.mark(element("span", "", part), what, part);
  }

  /** Terimleri ipuçlu satırlar (room-tips.js); ``fill`` değeri düğümlere çevirir. */
  function list(rows, fill) {
    return rows.flatMap(([label, value]) => {
      const name = element("dt"), text = element("dd");
      name.append(roomTips.word(label));
      text.append(...fill(value));
      return [name, text];
    });
  }

  let drawn = "";

  function render(sheet, name, lobby, face, keep = []) {
    const all = facts(sheet, lobby?.mine?.character, lobby);
    if (face) byId("sheet-face").style.backgroundImage = face;
    // Masa her yenilenişte burayı çağırır. Değişmeyen kâğıt yeniden çizilmez: odak ve açık ipucu yerinde kalır.
    const now = JSON.stringify([sheet, name, all, keep]);
    if (now === drawn) return;
    drawn = now;
    byId("sheet-name").textContent = sheet.name || name || "";
    byId("sheet-line").replaceChildren(...all.line.split(" · ").flatMap((part, index) => [index ? " · " : "", titled(part)]));
    byId("sheet-background").replaceChildren(...[sheet.background && roomTips.mark(element("span", "", sheet.background), sheet.background_about || roomGlossary.find(sheet.background), sheet.background), all.look]
      .filter(Boolean).flatMap((part, index) => [index ? ". " : "", part]));

    const health = byId("sheet-health");
    health.style.setProperty("--left", String(sheet.max_hp ? sheet.hp / sheet.max_hp : 0));
    health.dataset.tone = sheet.hp > sheet.max_hp * .6 ? "strong" : sheet.hp > sheet.max_hp * .25 ? "hurt" : "grave";
    health.replaceChildren(roomTips.word("Can"), element("b", "", sheet.hp + "/" + sheet.max_hp), element("i"));
    byId("sheet-vitals").replaceChildren(...all.vitals.map(([label, value]) => {
      const tile = element("p");
      tile.append(element("b", "", value), roomTips.word(label));
      return tile;
    }));
    byId("sheet-abilities").replaceChildren(...all.abilities.map(item => {
      const tile = element("p", item.save ? "is-saved" : "");
      tile.append(element("span", "", item.short), element("b", "", item.modifier), element("small", "", item.name));
      if (item.score) tile.append(element("em", "", String(item.score)));
      if (item.save) tile.append(element("i", "", "Save"));
      const what = roomGlossary.find(item.short) + (item.save ? " " + roomGlossary.find("Save") : "");
      return roomTips.mark(tile, what, item.name);
    }));
    byId("sheet-skills").replaceChildren(...all.skills.map(([skill, bonus]) => {
      const item = element("li");
      item.append(roomTips.word(skill));
      if (bonus !== undefined) item.append(" ", element("b", "", signed(bonus)));
      return item;
    }));
    byId("sheet-spells").replaceChildren(...all.spells.map(([name, note]) => {
      const item = element("li"), how = element("small");
      how.append(...roomTips.prose(note));
      item.append(roomTips.word(name), how);
      return item;
    }));
    byId("sheet-magic").hidden = !all.spells.length;
    byId("sheet-gifts").replaceChildren(...list(all.gifts, roomTips.terms));
    byId("sheet-craft").hidden = !all.skills.length && !all.gifts.length;
    byId("sheet-tale").textContent = all.story;
    byId("sheet-tale").hidden = !all.story;
    byId("sheet-own").replaceChildren(...list(all.own, value => [value]));
    byId("sheet-story").hidden = !all.story && !all.own.length;
    // Söylenirse ileride sorun çıkaracak sözler (cues.py).
    byId("sheet-keep-list").replaceChildren(...keep.map(row => {
      const item = element("li", "", row.text);
      item.append(element("small", "", row.why));
      return item;
    }));
    byId("sheet-keep").hidden = !keep.length;
  }

  window.roomSheet = { render, facts, risen };
})();
