/* Karakterin kendi izi: rengi ve sembolü class'ından, kısa ezgisi adından doğar. Kimse seçmez, herkes aynısını
   görür. Aynı class'tan iki kişi varsa ikincisi komşu tonu alır. Ezgi yalnız level atlayınca ve doğal 20'de çalar. */
(function () {
  // [ton, sembolün çizgisi, ezginin kök notası (Hz)]
  const CLASSES = {
    barbarian: [12, "M5 20L15 10M13 4c4 0 7 3 7 7l-4-1-2-2z", 147],
    bard: [330, "M9 18V6l10-2v11M9 18a2.5 2.5 0 1 1-2.5-2.5A2.5 2.5 0 0 1 9 18zM19 15a2.5 2.5 0 1 1-2.5-2.5A2.5 2.5 0 0 1 19 15z", 262],
    cleric: [48, "M12 3v18M7 8h10M5 21h14", 220],
    druid: [108, "M12 21V11M12 14C6 14 4 9 5 4c6 0 8 4 7 10zM12 12c0-4 2-7 7-7 0 5-2 8-7 7z", 196],
    fighter: [210, "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6zM12 7v9", 165],
    monk: [32, "M12 4a8 8 0 1 0 8 8M12 8a4 4 0 1 0 4 4", 247],
    paladin: [52, "M12 2v16M7 7h10M9 21h6M12 18v3", 175],
    ranger: [140, "M5 19C5 11 11 5 19 5M5 19L19 5M19 5h-5M19 5v5M5 5c5 0 14 9 14 14", 185],
    rogue: [262, "M12 2l3 11h-6zM8 13h8M12 13v8", 233],
    sorcerer: [355, "M12 3c1 4 5 6 5 11a5 5 0 0 1-10 0c0-3 2-4 2-7 1 1 2 2 2 4 1-2 1-5 1-8", 277],
    warlock: [285, "M2 12c5-7 15-7 20 0-5 7-15 7-20 0zM12 9v6", 156],
    wizard: [192, "M12 2l2.5 7.5H22l-6 4.5 2.3 7.5L12 17l-6.3 4.5L8 14 2 9.5h7.5z", 294],
  };
  const SEATS = { onur: 28, guest: 205, p3: 120, p4: 300 };
  const PLAIN = "M12 3l9 9-9 9-9-9z";
  const SCALE = [0, 3, 5, 7, 10, 12];  // minör pentatonik: hangi harf gelirse gelsin kulağı tırmalamaz

  /* Addan dört nota: harfler gamda birer basamaktır, sonuncusu köke döner. */
  function motif(name, root) {
    const letters = [...String(name || "").toLocaleLowerCase("tr")].filter(letter => /\p{L}/u.test(letter));
    const steps = [0, 1, 2].map(index => SCALE[(letters[index % Math.max(1, letters.length)]?.codePointAt(0) || index) % SCALE.length]);
    return [...steps, 12].map(step => Math.round(root * 2 ** (step / 12)));
  }

  /* Parti sırasıyla temalar; aynı ton ikinci kez gelirse kayar. */
  function themes(party) {
    const used = [];
    return Object.fromEntries((party || []).map(member => {
      const own = CLASSES[member.archetype];
      let hue = own ? own[0] : SEATS[member.id] ?? 40;
      const near = other => Math.min(Math.abs(other - hue), 360 - Math.abs(other - hue)) < 24;
      for (let turn = 0; turn < 12 && used.some(near); turn++) hue = (hue + 34) % 360;
      used.push(hue);
      return [member.id, { hue, color: "hsl(" + hue + " 58% 72%)", sigil: own ? own[1] : PLAIN, notes: motif(member.name, own ? own[2] : 196) }];
    }));
  }

  window.roomThemeMath = { themes, motif, CLASSES };
  if (typeof document === "undefined") return;

  let now = {};
  function sigil(theme) {
    const mark = document.createElement("span");
    mark.className = "sigil";
    mark.setAttribute("aria-hidden", "true");
    mark.innerHTML = '<svg viewBox="0 0 24 24"><path d="' + theme.sigil + '"/></svg>';
    return mark;
  }
  window.roomTheme = {
    /* Portre kartlarına ve kâğıda rengi ve sembolü koyar. */
    dress(party, player) {
      now = themes(party);
      for (const [id, theme] of Object.entries(now)) {
        const card = document.querySelector('#party [data-player="' + id + '"]');
        document.body.style.setProperty("--theme-" + id, theme.color);
        if (!card || card.classList.contains("waiting")) continue;
        card.style.setProperty("--theme", theme.color);
        card.querySelector(".avatar")?.append(sigil(theme));
      }
      const mine = now[player], face = document.getElementById("sheet-face");
      if (!mine || !face) return;
      face.style.setProperty("--theme", mine.color);
      face.querySelector(".sigil")?.remove();
      face.append(sigil(mine));
    },
    sound(player) { if (now[player]) window.roomAmbience?.motif(now[player].notes); },
    of: id => now[id],
  };
})();
