/* Karakter sihirbazı (LB36): lobiden ayrı, adım adım bir ekran.

   Mekanik kâğıt (ad, halk, sınıf, puanlar, skill'ler) tek POST ile kaydedilir ve
   sunucu (srd52.py) doğrular; hikâye, hook, secret ve bağ /api/lobby/character'a
   gider. Seçimler gizli <select>'lerde durur, ekranda açıklamalı kartlar olarak
   çizilir: room.js'nin seçim mantığı aynen çalışır, oyuncu her seçeneğin ne işe
   yaradığını kalın ad + açıklama olarak görür. Boş bırakılan zorunlu alan kırmızı
   uyarıyla gösterilir ve ilk eksiğe gidilir. Taslak bu cihazda saklanır. */
(function () {
  const DATA = (typeof window !== "undefined" && window.VAELTHAR_CREATOR_DATA) || {};
  const ABILITY = DATA.ABILITY || {};
  const ABILITY_TR = DATA.ABILITY_TR || {};
  const ABILITY_KEYS = ["str", "dex", "con", "int", "wis", "cha"];
  /* Rastgele tuşa basılarak geçilen hook/secret/bond alanları DM'e anlamsız bağlam veriyordu.
     Bu bir dil denetimi değil, klavye yığınını eleyen kaba bir süzgeç: yeterince harf,
     ünlü, aşırı ünsüz öbeği ve tekrar yok. Gerçek cümleyi yanlış reddetmemek için gevşek. */
  const VOWELS = /[aeıioöuüâîû]/i;
  function plausible(text, minWords) {
    const value = String(text || "").trim();
    const words = value.split(/\s+/).filter(Boolean);
    if (words.length < minWords) return false;
    const letters = value.replace(/[^\p{L}]/gu, "");
    if (letters.length < Math.max(2, minWords * 2) || letters.length / value.replace(/\s/g, "").length < 0.7) return false;
    if (/(.)\1{3,}/iu.test(value)) return false;
    const long = words.map(word => word.replace(/[^\p{L}]/gu, "")).filter(word => word.length >= 3);
    if (long.some(word => !VOWELS.test(word))) return false;
    if (long.some(word => /[bcçdfgğhjklmnprsştvyz]{5,}/i.test(word))) return false;
    if (words.length >= 3 && new Set(words.map(word => word.toLowerCase())).size === 1) return false;
    return true;
  }

  /* Magic Initiate (SRD 5.2.1): Int, Wis ya da Cha oyuncunun SEÇİMİDİR, class'tan türemez.
     Kart yalnızca bir class'ın kendi büyü yeteneğini "öneri" olarak işaretler; hiçbiri
     kendiliğinden seçilmez. Büyücü olmayan class'larda öneri yoktur. */
  const CASTING_ABILITY = {bard: "cha", cleric: "wis", druid: "wis", paladin: "cha", ranger: "wis",
    sorcerer: "cha", warlock: "cha", wizard: "int"};
  function miAbilityTag(archetype, ability) {
    return CASTING_ABILITY[archetype] === ability ? "Class'ının büyü yeteneği" : "";
  }

  const gearList = DATA.gearList || (label => [[label, ""]]);

  // Önce hikâye yazılır; sonraki adımların önerileri ondan çıkar (LB48).
  const STEPS = ["hikaye", "kimlik", "sinif", "puan", "beceri", "kagit", "bag", "ozet"];
  const MECHANICAL = new Set(["kimlik", "sinif", "puan", "beceri"]);
  const STORY_MIN = 60;
  // "Neden yanındakiyle yola çıktın" sorulmaz: ekibin yolunun nasıl kesiştiğini DM seçer (LB49).
  const ANSWERS = ["origin", "joy", "unfinished", "hands_off"];
  const TRAITS = ["look", "personality", "ideal", "flaw", ...ANSWERS];
  const ANSWERS_MIN = 3;

  /* "Kardeşim Lenos. Onu benden iyi bilen yok." → "Kardeşim Lenos": bond adımında kendiliğinden çıkar. */
  function belovedOf(answer) {
    const who = String(answer || "").trim().split(/[.,;:!?\n(–—]/)[0].trim();
    return who.length <= 40 && who.split(/\s+/).length <= 4 && /^\p{L}/u.test(who) ? who : "";
  }
  /* Hikâyede geçen konu -> uyan class ve background'lar. Yalnız kartta "Hikâyene uygun" yazar, seçim oyuncunundur. */
  const STORY_FITS = [
    [/kaçakçı|hırsız|yankesici|korsan|soygun|çete|dolandır|(?:^|[^\p{L}])(?:çal(?:dım|ardım|ıyor|mak)|soyduk|kili[td])/u, ["rogue", "bard"], ["criminal", "muhur_sahtecisi"]],
    [/asker|ordu|muhafız|savaş|bölü[kğ]|komutan|cephe|nöbet/, ["fighter", "paladin", "barbarian"], ["soldier", "kapi_nobetcisi"]],
    [/tapına[kğ]|rahip|rahibe|tanrı|kilise|manastır|dua/, ["cleric", "paladin", "monk"], ["acolyte", "can_kulesi_inzivacisi"]],
    [/(?:^|[^\p{L}])büyü(?:cü|ler|lü|sü|yü|ye|nün|yle|müz|m(?![eü])|den|de|sel|(?=[^\p{L}]|$))|akademi|kitap|kütüphane|bilgin|kâtip|katip/u, ["wizard", "sorcerer"], ["sage", "defter_yamagi"]],
    [/orman|avcı|avlan|kurt(?!ar|ul)|çoban|iz sür/, ["ranger", "druid"], ["sazlik_rehberi"]],
    [/şarkı|ozan|müzik|tiyatro|sahne/, ["bard"], ["panayir_oyuncusu"]],
    [/denizci|gemi|liman|balıkçı|iskele/, [], ["iskele_tayfasi"]],
    [/demirci|örs|ocak/, ["fighter"], ["ocak_iscisi"]],
    [/çiftçi|tarla|hasat/, [], ["frelle_ciftcisi"]],
    [/soylu|lord|konak|hanedan/, [], ["dusmus_hane"]],
    [/anlaşma|lanet|fısılda|ses duy|rüya/, ["warlock", "sorcerer"], []],
  ];
  const LANDS = {veradan: /veradan|korvath|aurelion/, skarvheim: /skarvheim/, caerwen: /caerwen/, asterion: /asterion|astravel/,
    mirzahar: /mirzahar|marhaal/, drael: /drael|ashkeld/};
  function storyFits(story) {
    const text = String(story || "").toLocaleLowerCase("tr-TR");
    // Çalgı çalmak hırsızlık değildir.
    const topics = text.replace(/(saz|lavta|keman|flüt|ud|gitar|davul|bağlama|müzik)\s+çal/gu, "$1 ");
    const hits = STORY_FITS.filter(([pattern]) => pattern.test(topics));
    return {classes: new Set(hits.flatMap(hit => hit[1])), backgrounds: new Set(hits.flatMap(hit => hit[2])),
      homelands: new Set(Object.keys(LANDS).filter(key => LANDS[key].test(text)))};
  }
  const NAMES = ["Ysra", "Kaelen", "Mirela", "Doran", "Thessaly", "Varo", "Iselde", "Bram", "Corvin", "Ashka",
    "Lirien", "Odric", "Seren", "Tamsin", "Halvar", "Neve", "Rusk", "Elowen", "Garrick", "Vesna"];
  const SURNAMES = ["Tuzbilen", "Külgöz", "Sisdeler", "Çanoğlu", "Demirdil", "Karasu", "Ölmezer", "Bedelsiz",
    "Taşkıran", "Yelkovan", "Gölgeci", "Defterli"];

  // Point Buy, background bonuslarından önceki değerleri kullanır.
  function canRaise(scores, key, options) {
    if (!options || scores[key] >= 15) return false;
    const cost = ABILITY_KEYS.reduce((sum, ability) =>
      sum + options.costs[scores[ability] + (ability === key ? 1 : 0) - 8], 0);
    return cost <= options.budget;
  }

  function createCreator(doc = document, win = window, {request} = {}) {
    const byId = id => doc.getElementById(id);
    const root = byId("creator");
    if (!root) return null;
    const sheetForm = byId("character-create");
    const storyForm = byId("lobby-character");
    let state = null;
    let lobby = null;
    let current = "hikaye";
    const visited = new Set();
    let peopleMode = "srd";
    let scoresTouched = false;
    let autoScoring = false;
    let bondMode = "";
    let bondTarget = "";
    let draftKey = null;
    let restoring = false;
    let filledFor = null;
    let saving = false;

    const opts = () => (typeof win.creatorOptions === "function" ? win.creatorOptions() : null);
    const hasSheetForm = () => Boolean(opts());
    const visibleSteps = () => STEPS.filter(step => hasSheetForm() ? step !== "kagit" : !MECHANICAL.has(step));
    const el = (tag, cls, text) => {
      const node = doc.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    const mod = score => Math.floor((score - 10) / 2);
    const signed = value => (value >= 0 ? "+" : "−") + Math.abs(value);

    /* ----------------------------------------------------------- choice cards */
    function finalScores() {
      const o = opts();
      const f = sheetForm.elements;
      const scores = Object.fromEntries(ABILITY_KEYS.map(key => [key, Number(f[key]?.value) || 10]));
      const background = o?.backgrounds?.[f.background?.value];
      if (!background) return scores;
      if (f.bonus_mode?.value === "1-1-1") for (const key of background[1]) scores[key] += 1;
      else {
        if (f.boost?.value) scores[f.boost.value] += 2;
        if (f.minor?.value) scores[f.minor.value] += 1;
      }
      for (const key of ABILITY_KEYS) scores[key] = Math.min(20, scores[key]);
      return scores;
    }

    /* Does the background's +2/+1 land on what the class needs? (Barbarian + Acolyte does not.) */
    function backgroundFits(background) {
      const o = opts();
      const primary = o?.class_rules?.[sheetForm.elements.archetype?.value]?.primary || [];
      const wanted = new Set([...primary, ...(DATA.CLASSES?.[o?.classes?.[sheetForm.elements.archetype?.value]]?.[2] || [])]);
      return (o?.backgrounds?.[background]?.[1] || []).some(key => wanted.has(key));
    }
    function drawBackgroundAdvice() {
      const advice = byId("background-advice");
      const o = opts();
      const f = sheetForm.elements;
      if (!advice || !o || !f.background?.value || !f.archetype?.value) return;
      const fits = backgroundFits(f.background.value);
      advice.hidden = fits;
      if (fits) return;
      const klass = o.classes[f.archetype.value];
      const better = Object.keys(o.backgrounds).filter(backgroundFits).map(key => o.backgrounds[key][0]).slice(0, 4);
      advice.textContent = o.backgrounds[f.background.value][0] + " bonusu " + o.backgrounds[f.background.value][1].map(key => ABILITY[key]).join("/")
        + " puanlarına gider; " + klass + " ise en çok " + (o.class_rules[f.archetype.value].primary.map(key => ABILITY[key]).join(" ve ")) + " kullanır. "
        + "Hikâyen için bilerek seçtiysen sorun yok; daha güçlü bir başlangıç için: " + better.join(", ") + ".";
    }

    /* Seçilen background'ın verdikleri: ne olduğu adının yanında yazar. */
    function drawBackgroundGifts() {
      const box = byId("background-summary");
      const o = opts();
      const rules = o?.background_rules?.[sheetForm.elements.background?.value];
      if (!box || !rules) return;
      const feat = o.feats[rules.feat];
      const rows = [["Özel yetenek · origin feat", feat, DATA.FEATS?.[feat]], ["Alet · tool", rules.tool, DATA.TOOLS?.[rules.tool]],
        ...rules.skills.map(key => ["Skill", o.skills[key], DATA.SKILLS?.[o.skills[key]]?.[1]])];
      box.replaceChildren(...rows.flatMap(([term, name, use]) => {
        const value = el("dd", "", use ? " " + use : "");
        value.prepend(el("b", "", name));
        return [el("dt", "", term), value];
      }));
    }

    function describe(kind, value, label, select) {
      const o = opts();
      if (kind === "species") {
        const [tag, desc] = DATA.SPECIES?.[label] || ["", ""];
        const rules = o?.species_rules?.[value];
        return {title: label, tag, desc, extra: rules?.speed > 30 ? "Hızlı · " + rules.speed + " ft" : ""};
      }
      if (kind === "lineage") return {title: label, desc: DATA.LINEAGES?.[label] || ""};
      if (kind === "class") {
        const [usual, desc] = DATA.CLASSES?.[label] || ["", ""];
        const tag = storyFits(toldStory()).classes.has(value) ? "Hikâyene uygun" + (usual ? " · " + usual : "") : usual;
        const rules = o?.class_rules?.[value];
        return {title: label, tag, desc, extra: rules ? "Canı " + (rules.die >= 10 ? "çok" : rules.die === 8 ? "orta" : "az") : "",
          note: rules ? "En önemli puanı: " + rules.primary.map(key => ABILITY[key]).join(value === "fighter" ? " ya da " : " ve ") : ""};
      }
      if (kind === "background") {
        const rules = o?.background_rules?.[value];
        const raises = o?.backgrounds?.[value]?.[1] || [];
        const primary = o?.class_rules?.[sheetForm.elements.archetype?.value]?.primary || [];
        return {title: label, tag: [storyFits(toldStory()).backgrounds.has(value) && "Hikâyene uygun", primary.some(key => raises.includes(key)) && "Class'ına uygun"].filter(Boolean).join(" · "),
          desc: rules?.summary || DATA.BACKGROUNDS?.[label] || "",
          note: "Yükselttiği puanlar: " + raises.map(key => ABILITY[key]).join(", ")};
      }
      if (kind === "equipment") {
        const count = [...(sheetForm.elements.equipment?.options || [])].filter(option => option.value).length;
        const names = {heavy: "Ağır zırh paketi", light: "Hafif zırh ve yay paketi", staff: "Asa paketi", dagger: "Hançer paketi"};
        return {title: count === 1 ? "Class'ının verdiği eşyalar" : names[value] || "Başlangıç eşyaları", items: gearList(label)};
      }
      if (kind === "homeland") {
        const [, land, desc] = o?.homelands?.[value] || [];
        return {title: label, tag: (land || "Memleketi yok") + (storyFits(toldStory()).homelands.has(value) ? " · hikâyende geçiyor" : ""), desc: desc || ""};
      }
      if (kind === "rarity") return {title: label, desc: o?.species_rarity?.[value] || ""};
      if (kind === "skill") {
        const [ability, desc] = DATA.SKILLS?.[label] || ["", ""];
        const total = ability ? mod(finalScores()[ability]) + 2 : null;
        return {title: label, tag: ability ? ABILITY[ability] + " · " + ABILITY_TR[ability] : "", desc, extra: total === null ? "" : signed(total)};
      }
      if (kind === "feat") return {title: label, desc: DATA.FEATS?.[label] || ""};
      if (kind === "spell") return {title: label, desc: DATA.SPELLS?.[label] || ""};
      if (kind === "ability" && /^mi_/.test(select?.name || "")) {
        return {title: label, tag: miAbilityTag(sheetForm.elements.archetype?.value, value), desc: ""};
      }
      if (kind === "ability") {
        const primary = o?.class_rules?.[sheetForm.elements.archetype?.value]?.primary || [];
        return {title: label, tag: primary.includes(value) ? "Class'ın için önerilir" : "", desc: ""};
      }
      if (kind === "method") {
        return {title: label, desc: {point_buy: "27 puanın var. Yüksek puan daha pahalıdır; her biri 8 ile 15 arasında kalır.",
          standard_array: "Hazır altı sayı: 15, 14, 13, 12, 10, 8. Her birini bir puana ver. En kolayı.",
          rolled: "Şansına kalmış: her puan için dört zar atılır, en düşüğü sayılmaz."}[value] || ""};
      }
      if (kind === "bonus_mode") {
        return {title: label, desc: value === "2-1" ? "Bir puana +2, başka birine +1." : "Üç puanın her birine +1."};
      }
      return {title: label};
    }

    function card(info, checked, onPick, {disabled = false, role = "radio"} = {}) {
      const button = el("button", "choice" + (checked ? " selected" : ""));
      button.type = "button";
      button.setAttribute("role", role);
      button.setAttribute("aria-checked", String(checked));
      button.disabled = disabled;
      const head = el("span", "choice-head");
      head.append(el("strong", "choice-title", info.title));
      if (info.extra) head.append(el("span", "choice-extra", info.extra));
      button.append(head);
      if (info.tag) button.append(el("span", "choice-tag", info.tag));
      if (info.desc) button.append(el("span", "choice-desc", info.desc));
      for (const [name, use] of info.items || []) {
        const row = el("span", "choice-item");
        row.append(el("b", "", name), use ? " " + use : "");
        button.append(row);
      }
      if (info.note) button.append(el("span", "choice-note", info.note));
      button.addEventListener("click", onPick);
      return button;
    }

    /* Kartlar yalnız içerik değişince yeniden kurulur. Sayı kutusundan çıkan "change" kartları
       tıklamanın ortasında değiştirirse tarayıcı o tıklamayı yutar. */
    function fillGrid(grid, items, role) {
      const signature = JSON.stringify(items.map(({value, info}) => [value, info]));
      if (grid.dataset.signature !== signature) {
        grid.dataset.signature = signature;
        grid.replaceChildren(...items.map(({info}, index) => card(info, false, () => grid.picks[index](), {role})));
      }
      grid.picks = items.map(item => item.pick);
      items.forEach(({on, disabled}, index) => {
        const button = grid.children[index];
        button.classList.toggle("selected", on);
        button.setAttribute("aria-checked", String(on));
        button.disabled = Boolean(disabled);
      });
    }

    function fire(select) {
      select.dispatchEvent(new Event("change", {bubbles: true}));
    }

    /* One grid per single select. */
    function drawSelect(select) {
      let grid = select.nextElementSibling;
      if (!grid || !grid.classList.contains("choice-grid")) {
        grid = el("div", "choice-grid");
        grid.setAttribute("role", "radiogroup");
        select.after(grid);
      }
      select.hidden = true;
      select.tabIndex = -1;
      const kind = select.dataset.cards;
      grid.classList.toggle("choice-grid-tight", ["method", "bonus_mode", "size", "ability", "equipment", "rarity"].includes(kind));
      fillGrid(grid, [...select.options].filter(option => option.value).map(({value, text}) => ({
        value,
        info: describe(kind, value, text, select),
        on: select.value === value,
        disabled: kind === "skill" && select.value !== value && skillTaken(select).has(value),
        pick() {
          select.value = value;
          fire(select);
          clearError(select.closest(".field"));
          sync();
        },
      })));
    }

    /* Skills already held by the background, class picks, Skilled or the species pick:
       no card offers them a second time (SRD 5.2.1: proficiencies do not stack). */
    function skillTaken(except) {
      const taken = new Set(opts()?.background_rules?.[sheetForm.elements.background?.value]?.skills || []);
      for (const select of sheetForm.querySelectorAll("select[data-cards=skill]")) {
        if (select !== except && select.value) taken.add(select.value);
      }
      return taken;
    }

    /* Several selects of one pool (class skills, Skilled): one grid, N picks. */
    function drawPool(box) {
      const selects = [...box.querySelectorAll("select")];
      let grid = box.querySelector(":scope > .choice-grid");
      if (!grid) {
        grid = el("div", "choice-grid");
        box.append(grid);
      }
      const count = selects.length;
      if (!count) { fillGrid(grid, []); return; }
      const chosen = selects.map(select => select.value).filter(Boolean);
      const taken = new Set([...sheetForm.querySelectorAll("select[data-cards=skill]")]
        .filter(select => !selects.includes(select) && select.value).map(select => select.value));
      const fixed = new Set(opts()?.background_rules?.[sheetForm.elements.background.value]?.skills || []);
      const counter = box.querySelector(".pool-count") || el("p", "pool-count");
      counter.textContent = chosen.length + " / " + count + " seçildi";
      if (!counter.parentNode) box.prepend(counter);
      fillGrid(grid, [...selects[0].options].filter(option => option.value).map(option => {
        const on = chosen.includes(option.value);
        const blocked = !on && (taken.has(option.value) || fixed.has(option.value));
        const pick = () => {
          const values = selects.map(select => select.value).filter(Boolean);
          const index = values.indexOf(option.value);
          if (index >= 0) values.splice(index, 1);
          else if (values.length < count) values.push(option.value);
          else values[values.length - 1] = option.value;
          selects.forEach((select, i) => { select.value = values[i] || ""; });
          fire(selects[0]);
          clearError(box.closest(".field"));
          sync();
        };
        return {value: option.value, info: describe("skill", option.value, option.text), on, disabled: blocked, pick};
      }), "checkbox");
    }

    let observer = null;
    function sync() {
      observer?.disconnect();
      try {
        for (const select of sheetForm.querySelectorAll("select[data-cards]")) {
          if (select.closest(".skill-pool")) continue;
          drawSelect(select);
        }
        for (const box of sheetForm.querySelectorAll(".skill-pool")) drawPool(box);
        for (const label of sheetForm.querySelectorAll("#magic-initiate-lists label")) {
          label.hidden = false;
          label.classList.add("field");
        }
        drawScores();
        drawBackgroundGifts();
        drawBackgroundAdvice();
        drawFaces();
      } finally {
        observer?.observe(sheetForm, {childList: true, subtree: true});
      }
    }
    if (typeof MutationObserver === "function") {
      observer = new MutationObserver(() => { if (!restoring) queueMicrotask(sync); });
      observer.observe(sheetForm, {childList: true, subtree: true});
    }
    sheetForm.addEventListener("change", event => {
      if (!restoring && !autoScoring && event.target?.name === "method") scoresTouched = true;
      if (!restoring && !autoScoring && !scoresTouched && ["archetype", "background"].includes(event.target?.name)) {
        queueMicrotask(() => { autoScoring = true; try { suggestScores(); } finally { autoScoring = false; } });
      }
      queueMicrotask(sync);
    });
    sheetForm.addEventListener("input", event => {
      if (!autoScoring && ABILITY_KEYS.includes(event.target?.name) && event.isTrusted !== false) scoresTouched = true;
    });

    /* ----------------------------------------------------------- ability scores */
    function raiseAllowed(key) {
      const fields = sheetForm.elements;
      if (fields.method.value !== "point_buy") return true;
      const base = Object.fromEntries(ABILITY_KEYS.map(name => [name, Number(fields[name].value)]));
      return canRaise(base, key, opts());
    }

    function drawScores() {
      const scores = finalScores();
      for (const key of ABILITY_KEYS) {
        const input = sheetForm.elements[key];
        if (!input) continue;
        const box = input.closest(".ability");
        if (!box.querySelector(".stepper")) {
          const minus = el("button", "stepper", "−");
          const plus = el("button", "stepper increase", "+");
          minus.type = plus.type = "button";
          minus.setAttribute("aria-label", ABILITY[key] + " azalt");
          plus.setAttribute("aria-label", ABILITY[key] + " artır");
          const step = delta => {
            if (delta > 0 && !raiseAllowed(key)) return;
            scoresTouched = true;
            const next = Math.min(Number(input.max), Math.max(Number(input.min), (Number(input.value) || 8) + delta));
            input.value = String(next);
            input.dispatchEvent(new Event("input", {bubbles: true}));
            sync();
          };
          minus.addEventListener("click", () => step(-1));
          plus.addEventListener("click", () => step(1));
          input.before(minus);
          input.after(plus);
          box.append(el("span", "ability-final"));
        }
        box.querySelector(".increase").disabled = !raiseAllowed(key);
        const final = scores[key];
        box.querySelector(".ability-final").textContent = final + " → zarına " + signed(mod(final));
      }
      drawScoreStrip();
      const o = opts();
      const klass = o?.class_rules?.[sheetForm.elements.archetype?.value];
      const advice = byId("class-advice");
      if (klass && advice) {
        const name = o.classes[sheetForm.elements.archetype.value];
        const weak = klass.primary.filter(key => scores[key] < 13);
        advice.hidden = !weak.length;
        advice.textContent = weak.length ? name + " için " + klass.primary.map(key => ABILITY[key]).join(" ve ")
          + " önemli; şu an " + weak.map(key => ABILITY[key] + " " + scores[key]).join(", ")
          + ". \"Class'ıma göre öner\" düğmesi dengeli bir dağılım yapar." : "";
      }
    }

    /* Tek şerit: kalan puan ve background bonusu. Zara eklenen sayı her puanın kendi kutusunda durur. */
    function drawScoreStrip() {
      const bonus = byId("score-bonus");
      if (!bonus) return;
      const f = sheetForm.elements;
      const background = opts()?.backgrounds?.[f.background?.value];
      let parts = [];
      if (background) {
        if (f.bonus_mode?.value === "1-1-1") parts = background[1].map(key => "+1 " + ABILITY[key]);
        else {
          if (f.boost?.value) parts.push("+2 " + ABILITY[f.boost.value]);
          if (f.minor?.value) parts.push("+1 " + ABILITY[f.minor.value]);
        }
      }
      bonus.textContent = "Background bonusu: " + (parts.join(" · ") || "seçilmedi");
    }

    function suggestScores() {
      const o = opts();
      const f = sheetForm.elements;
      const klass = o?.class_rules?.[f.archetype.value];
      if (!klass) return;
      const order = [...new Set([...klass.primary, ...(DATA.CLASSES?.[o.classes[f.archetype.value]]?.[2] || []), "con", "dex", "wis", "str", "cha", "int"])];
      if (f.method.value === "rolled") return;
      f.method.value = "standard_array";
      fire(f.method);
      o.standard_array.forEach((score, index) => { f[order[index]].value = String(score); });
      const allowed = o.backgrounds[f.background.value][1];
      const best = order.filter(key => allowed.includes(key));
      if (f.bonus_mode.value !== "1-1-1" && best.length >= 2) {
        f.boost.value = best[0];
        fire(f.boost);
        f.minor.value = best[1];
      }
      f.str.dispatchEvent(new Event("input", {bubbles: true}));
      sync();
    }
    byId("creator-suggest-scores")?.addEventListener("click", suggestScores);
    win.addEventListener?.("creator-scores", () => queueMicrotask(sync));

    /* ----------------------------------------------------------- peoples (LB35) */
    function drawPeople() {
      const modes = [["srd", "Yaygın halklar", "Dokuz halktan birini seç. İlk karakterin için en kolayı."],
        ["nadir", "Nadir halklar", "Kedi halkı, minotor, yarı-elf ve benzeri " + (DATA.PEOPLES || []).length + " hazır fikir."],
        ["custom", "Kendi halkım", "Adını ve görünüşünü sen yazarsın, DM onu dünyaya katar."]];
      byId("people-mode").replaceChildren(...modes.map(([id, title, desc]) => card({title, desc}, peopleMode === id, () => {
        const presetName = (DATA.PEOPLES || []).some(people => people.name === sheetForm.elements.species_custom.value.trim());
        peopleMode = id;
        if (id === "srd" || (id === "custom" && presetName)) {
          sheetForm.elements.species_custom.value = "";
          sheetForm.elements.species_note.value = "";
        }
        clearError(byId("people-mode").closest(".field"));
        drawPeople();
        saveDraft();
      })));
      byId("people-custom").hidden = peopleMode === "srd";
      drawFaces();
      byId("people-presets").hidden = peopleMode !== "nadir";
      const lore = peopleMode === "nadir" ? opts()?.peoples_lore?.[sheetForm.elements.species_custom.value.trim()] : null;
      const rumor = byId("people-rumor");
      if (rumor) {
        rumor.hidden = !lore;
        rumor.textContent = lore ? "Halkın hakkında söylenen: " + lore.rumor + " Seni ilk gören esnaf: \u201c" + lore.esnaf + "\u201d" : "";
      }
      byId("people-presets-label").textContent = peopleMode === "nadir"
        ? "Nadir ve yabancı halklar · birini seç, adını istersen değiştir" : "Kendi halkın";
      byId("species-label").textContent = peopleMode === "srd" ? "Halk" : "Güçleri hangi halktan?";
      const name = sheetForm.elements.species_custom.value.trim();
      byId("people-presets").replaceChildren(...(DATA.PEOPLES || []).map(people => card(
        {title: people.name, tag: people.rarity + " · güçleri: " + (opts()?.species?.[people.base] || people.base)
          + (opts()?.peoples_lore?.[people.name]?.where ? " · " + opts().peoples_lore[people.name].where : ""), desc: people.about},
        name === people.name, () => {
          sheetForm.elements.species_custom.value = people.name;
          sheetForm.elements.species_note.value = people.about;
          sheetForm.elements.species_rarity.value = people.rarity.toLocaleLowerCase("tr-TR");
          sheetForm.elements.species.value = people.base;
          fire(sheetForm.elements.species);
          clearError(byId("people-presets").closest(".field"));
          drawPeople();
          sync();
          saveDraft();
        })));
    }
    sheetForm.elements.species_custom?.addEventListener("input", () => drawPeople());

    /* ----------------------------------------------------------- pregens (LB41) */
    function applyValues(values) {
      const order = ["species", "archetype", "background", "bonus_mode", "method", "boost", "minor", "lineage",
        "species_feat"];
      const setValue = (form, name, value) => {
        const node = form.elements[name];
        if (!node || node.length !== undefined && !node.tagName) return;
        if (node.type === "checkbox") node.checked = Boolean(value);
        else node.value = value;
      };
      for (const name of order) {
        if (values[name] === undefined || !sheetForm.elements[name]) continue;
        setValue(sheetForm, name, values[name]);
        fire(sheetForm.elements[name]);
      }
      // Class skills appear only after the class is set; species skill after the class skills.
      for (const [name, value] of Object.entries(values)) {
        if (order.includes(name) || name === "species_skill" || !sheetForm.elements[name]) continue;
        setValue(sheetForm, name, value);
      }
      if (values.species_skill !== undefined && sheetForm.elements.species_skill) {
        fire(sheetForm.elements.class_skill_1 || sheetForm.elements.species);
        setValue(sheetForm, "species_skill", values.species_skill);
      }
      fire(sheetForm.elements.species_skill);
      sheetForm.elements.str.dispatchEvent(new Event("input", {bubbles: true}));
    }
    function drawPregens() {
      const box = byId("pregens");
      if (!box) return;
      byId("pregen-box").hidden = !hasSheetForm();
      box.replaceChildren(...(DATA.PREGENS || []).map(pregen => card(
        {title: pregen.title, tag: pregen.tag, desc: pregen.desc},
        sheetForm.elements.name.value === pregen.values.name, () => usePregen(pregen))));
    }
    function usePregen(pregen) {
      restoring = true;
      try {
        peopleMode = "srd";
        sheetForm.elements.species_custom.value = "";
        sheetForm.elements.species_note.value = "";
        applyValues(pregen.values);
        // Hazır karakter yalnız kâğıdı doldurur; hikâyesi kutularda silik örnek olarak durur, oyuncunun sözü yerine geçmez.
        for (const [key, value] of Object.entries(pregen.story || {})) {
          const box = storyForm.elements[key];
          if (!box) continue;
          box.placeholder = "ör. " + value;
          if (box.value.trim() === value) box.value = "";
        }
      } finally {
        restoring = false;
      }
      scoresTouched = true;
      byId("pregen-box").open = false;
      drawPeople();
      sync();
      saveDraft();
      go("beceri");
      const note = byId("character-feedback");
      if (note) note.textContent = pregen.title + " yüklendi. Adımlara bakıp istediğini değiştir.";
    }

    byId("creator-random-name")?.addEventListener("click", () => {
      const pick = list => list[Math.floor(Math.random() * list.length)];
      sheetForm.elements.name.value = pick(NAMES) + " " + pick(SURNAMES);
      clearError(sheetForm.elements.name.closest(".field"));
      saveDraft();
    });

    /* ----------------------------------------------------------- bond (LB34) */
    function bondTargets() {
      const zero = lobby?.session_zero || {};
      const seats = (lobby?.seats || []).filter(seat => seat.taken && !seat.you).map(seat => ({
        id: "seat:" + seat.id, name: seat.has_sheet ? seat.name : seat.label,
        role: "Masadaki oyuncu karakteri" + (seat.has_sheet ? "" : " (henüz adı yok)"),
        about: "Bir yol arkadaşınla ortak geçmiş: ikiniz de sahnede olacaksınız."}));
      const npcs = (zero.npcs || []).filter(npc => npc.id !== "korvath" && npc.id !== "custom")
        .map(npc => ({id: npc.id, name: npc.name, role: npc.role, about: npc.about || "Hikâyede karşına çıkabilecek biri."}));
      return [...seats, ...npcs];
    }

    function drawBond() {
      const loved = belovedOf(storyForm.elements.joy.value);
      const name = storyForm.elements.bond_name;
      const near = Boolean(loved) && bondMode === "custom" && name.value.trim() === loved;
      const modes = [...(loved ? [["loved", loved, "Hikâyende adını verdiğin kişi."]] : []),
        ["none", "Bond yok", "Şimdilik kimse yok. Oyunda da kurabilirsin."],
        solo() ? ["target", "Hikâyeden biri", "DM'in oynattığı bir karakter (NPC)."]
          : ["target", "Listeden biri", "Arkadaşının karakteri ya da DM'in oynattığı biri (NPC)."],
        ["custom", "Kendi yazdığım biri", "Listede olmayan biri: aileden biri, eski bir usta, bir düşman."]];
      const chosen = id => near ? id === "loved" : bondMode === id;
      byId("bond-mode").replaceChildren(...modes.map(([id, title, desc]) => card({title, desc}, chosen(id), () => {
        if (id === "loved") name.value = loved;
        else if (id === "custom" && near) name.value = "";
        bondMode = id === "loved" ? "custom" : id;
        clearError(byId("bond-mode").closest(".field"));
        drawBond();
        saveDraft();
      })));
      byId("bond-target-box").hidden = bondMode !== "target";
      byId("bond-custom-box").hidden = bondMode !== "custom";
      byId("bond-detail-box").hidden = !bondMode || bondMode === "none";
      const targets = bondTargets();
      byId("bond-targets").replaceChildren(...targets.map(target => card(
        {title: target.name, tag: target.role, desc: target.about}, bondTarget === target.id, () => {
          bondTarget = target.id;
          clearError(byId("bond-target-box"));
          drawBond();
          saveDraft();
        })));
      const ideas = lobby?.session_zero?.relation_ideas || [];
      byId("bond-kind-ideas").replaceChildren(...ideas.map(text => {
        const chip = el("button", "chip", text);
        chip.type = "button";
        chip.addEventListener("click", () => {
          storyForm.elements.bond_kind.value = text;
          clearError(storyForm.elements.bond_kind.closest(".field"));
          saveDraft();
        });
        return chip;
      }));
    }

    /* ----------------------------------------------------------- hikâyeye göre öneriler (LB48) */
    const ideaBoxes = [...root.querySelectorAll("[data-ideas]")];
    const pool = {};       // alan -> ekrandaki öneriler
    const seen = {};       // alan -> gösterilmiş bütün öneriler; yenisi istenince geri gelmez
    const mine = {};       // alan -> öneriye dokunmadan önce oyuncunun kendi yazdığı
    const waitingFor = new Set();
    let ideasFor = null;
    const ideaText = idea => typeof idea === "string" ? idea : idea.text;
    const boxValue = field => storyForm.elements[field === "bond" ? "bond_text" : field].value.trim();

    /* Karakterin öneriyi etkileyen kısa özeti: ad, halk, class ve background. */
    function aboutMe() {
      if (!hasSheetForm()) return "";
      const f = sheetForm.elements;
      const label = select => select?.selectedOptions?.[0]?.text || "";
      return [f.name.value.trim(), f.species_custom.value.trim() || label(f.species), label(f.archetype), label(f.background)].filter(Boolean).join(", ").slice(0, 300);
    }

    async function fetchIdeas(field = null) {
      const story = toldStory();
      if (!field && ideasFor === story) return;
      if (waitingFor.has(field || "all")) return;
      if (!field) ideasFor = story;
      waitingFor.add(field || "all");
      drawIdeas();
      try {
        const {ideas} = await request("/api/lobby/ideas", {story: story.slice(0, 7000), about: aboutMe(), field,
          seen: (field ? seen[field] || [] : Object.values(seen).flat()).slice(-60)});
        for (const [key, list] of Object.entries(ideas || {})) {
          if (!list.length) continue;
          pool[key] = list;
          seen[key] = [...(seen[key] || []), ...list.map(ideaText)];
        }
      } catch {
        if (!field) ideasFor = null;   // bağlantı koptuysa adım yeniden açılınca bir daha sorulur
      } finally {
        waitingFor.delete(field || "all");
        drawIdeas();
      }
    }

    function takeIdea(field, idea) {
      const s = storyForm.elements;
      const before = boxValue(field);
      if (before && !(seen[field] || []).includes(before)) {
        mine[field] = field === "bond" ? {name: s.bond_name.value, kind: s.bond_kind.value, text: before} : before;
      }
      if (field === "bond") {
        bondMode = "custom";
        [s.bond_name.value, s.bond_kind.value, s.bond_text.value] = [idea.name, idea.kind, idea.text];
        clearError(byId("bond-mode").closest(".field"));
        for (const name of ["bond_name", "bond_kind", "bond_text"]) clearError(s[name].closest(".field"));
        drawBond();
      } else {
        s[field].value = idea;
        clearError(s[field].closest(".field"));
      }
      drawIdeas();
      saveDraft();
    }

    function drawIdeas() {
      for (const box of ideaBoxes) {
        const field = box.dataset.ideas;
        const busy = waitingFor.has(field) || (waitingFor.has("all") && !pool[field]);
        const list = [...(pool[field] || [])];
        // Oyuncunun kendi cümlesi kaybolmaz: öneriye dokununca burada durur, dokununca geri gelir.
        const own = mine[field] && ideaText(mine[field]) !== boxValue(field) ? mine[field] : null;
        box.hidden = !list.length && !busy && !own;
        const title = el("p", "idea-title", busy ? "Hikâyene bakıyorum…" : box.dataset.ideasLabel);
        const chosen = boxValue(field);
        const pick = (idea, note) => {
          const button = el("button", "idea" + (ideaText(idea) === chosen ? " is-chosen" : ""));
          button.type = "button";
          button.setAttribute("aria-pressed", String(ideaText(idea) === chosen));
          if (note) button.append(el("small", "", note));
          if (idea.name) button.append(el("strong", "", idea.name + " · " + idea.kind));
          button.append(el("span", "", ideaText(idea)));
          button.addEventListener("click", () => takeIdea(field, idea));
          return button;
        };
        const more = el("button", "idea-more", "Başka öner");
        more.type = "button";
        more.disabled = busy;
        more.addEventListener("click", () => fetchIdeas(field));
        box.replaceChildren(title, ...(own ? [pick(own, "Kendi yazdığın")] : []), ...list.map(idea => pick(idea)), ...(list.length ? [more] : []));
      }
    }

    function characterBody() {
      const f = storyForm.elements;
      const one = value => String(value || "").split(/\s+/).filter(Boolean).join(" ") || null;
      let npcBond = null;
      if (bondMode === "target" && bondTarget) {
        const target = bondTargets().find(item => item.id === bondTarget);
        npcBond = {npc: bondTarget, kind: one(f.bond_kind.value) || "", text: one(f.bond_text.value) || "",
          name: bondTarget.startsWith("seat:") ? (target?.name || null) : null, quest: one(f.bond_quest.value)};
      } else if (bondMode === "custom") {
        npcBond = {npc: "custom", kind: one(f.bond_kind.value) || "", text: one(f.bond_text.value) || "",
          name: one(f.bond_name.value), quest: one(f.bond_quest.value)};
      }
      return {
        hook: one(f.hook.value), secret: one(f.secret.value), npc_bond: npcBond,
        story: f.story.value.trim(),
        traits: Object.fromEntries(TRAITS.map(key => [key, one(f[key].value)])),
      };
    }

    /* ----------------------------------------------------------- story */
    function drawStoryMeta() {
      const text = storyForm.elements.story.value;
      const words = text.trim() ? text.trim().split(/\s+/).length : 0;
      byId("story-count").textContent = words + " kelime · " + text.length + " / 6000";
    }
    storyForm.elements.story?.addEventListener("input", () => {
      drawStoryMeta();
      if (storyTold()) clearError(root.querySelector("[data-field=story]"));
    });
    /* Öneriler ve uygun kartlar bu metne bakar. "Dokunulmasın" cevabı karışmaz: o konu açılmaz. */
    const toldStory = () => ["story", "origin", "joy", "unfinished"].map(key => storyForm.elements[key]?.value.trim()).filter(Boolean).join("\n");
    /* "Dokunulmasın" cevabı isteğe bağlıdır; öteki üç sorunun hepsi yazılınca hikâye anlatılmış sayılır. */
    const solo = () => Boolean(state?.solo);
    const answered = () => ANSWERS.filter(key => key !== "hands_off" && storyForm.elements[key].value.trim()).length;
    const storyTold = () => storyForm.elements.story_later.checked || answered() >= ANSWERS_MIN
      || storyForm.elements.story.value.trim().length >= STORY_MIN;

    /* ----------------------------------------------------------- validation */
    function setError(field, message) {
      if (!field) return;
      field.classList.add("invalid");
      let note = field.querySelector(":scope > .field-error");
      if (!note) {
        note = el("p", "field-error");
        note.setAttribute("role", "alert");
        field.append(note);
      }
      note.textContent = message;
    }
    function clearError(field, quiet = false) {
      if (!quiet) refreshAlert();
      if (!field) return;
      field.classList.remove("invalid");
      field.querySelector(":scope > .field-error")?.remove();
    }

    function problems(step) {
      const f = sheetForm.elements;
      const s = storyForm.elements;
      const list = [];
      const need = (ok, field, message) => { if (!ok) list.push({field, message}); };
      const fieldOf = node => node?.closest?.(".field") || node;
      if (step === "kimlik") {
        need(f.name.value.trim().length > 0, fieldOf(f.name), "Önce karakterinin adını yaz.");
        need(Boolean(peopleMode), byId("people-mode").closest(".field"), "Bir halk türü seç.");
        if (peopleMode !== "srd") {
          need(f.species_custom.value.trim().length > 0, fieldOf(f.species_custom),
            peopleMode === "nadir" ? "Listeden bir halk seç ya da adını yaz." : "Halkının adını yaz.");
        }
        need(Boolean(f.homeland.value), fieldOf(f.homeland), "Milliyetini seç (\"Yersiz yurtsuz\" da geçerli).");
        need(Boolean(f.species.value), fieldOf(f.species), "Bir halk seç.");
        if (!byId("lineage-field").hidden) need(Boolean(f.lineage.value), byId("lineage-field"), "Bir lineage seç.");
      }
      if (step === "sinif") {
        need(Boolean(f.archetype.value), fieldOf(f.archetype), "Bir class seç.");
        need(Boolean(f.background.value), fieldOf(f.background), "Bir background seç.");
        need(Boolean(f.equipment.value), fieldOf(f.equipment), "Başlangıç ekipmanını seç.");
      }
      if (step === "puan") {
        const budget = byId("point-budget");
        need(budget.dataset.valid === "true", sheetForm.querySelector("[data-field=scores]"),
          f.method.value === "point_buy" ? "Puanlar 27'yi aşmamalı ve her biri 8–15 arası olmalı."
            : f.method.value === "rolled" ? "Önce 4d6 zarlarını at ve her sonucu bir kez kullan."
              : "Standard Array değerlerini (15, 14, 13, 12, 10, 8) birer kez kullan.");
        if (f.bonus_mode.value !== "1-1-1") {
          need(Boolean(f.boost.value), fieldOf(f.boost), "+2 alacak yeteneği seç.");
          need(Boolean(f.minor.value) && f.minor.value !== f.boost.value, fieldOf(f.minor), "+1 alacak başka bir yetenek seç.");
        }
      }
      if (step === "beceri") {
        for (const box of [byId("class-skills"), byId("feat-skills")]) {
          const selects = [...box.querySelectorAll("select")];
          const missing = selects.filter(select => !select.value).length;
          need(!missing, box.closest(".field"), missing + " skill daha seçmelisin.");
        }
        if (!byId("species-skill-field").hidden) need(Boolean(f.species_skill.value), byId("species-skill-field"), "Halkının verdiği skill'i seç.");
        if (!byId("species-feat-field").hidden) need(Boolean(f.species_feat.value), byId("species-feat-field"), "Fazladan özel yeteneğini (origin feat) seç.");
        for (const select of byId("magic-initiate-lists").querySelectorAll("select")) {
          need(Boolean(select.value), select.closest("label"), "Magic Initiate için bir seçim yap.");
        }
        const cantrips = [...byId("magic-initiate-lists").querySelectorAll("select[name*=cantrip]")];
        for (let i = 0; i + 1 < cantrips.length; i += 2) {
          if (cantrips[i].value && cantrips[i].value === cantrips[i + 1].value) {
            list.push({field: cantrips[i + 1].closest("label"), message: "İki farklı cantrip seç."});
          }
        }
      }
      if (step === "hikaye") {
        need(storyTold(), root.querySelector("[data-field=story]"),
          "Hikâyeni birkaç cümleyle anlat, aşağıdaki ilk üç soruya birer cümle yaz ya da \"Hikâyemi sonra yazacağım\"ı işaretle.");
      }
      if (step === "bag") {
        need(Boolean(s.hook.value.trim()), fieldOf(s.hook), "Hook'unu yaz: seni yola çıkaran sebep.");
        need(!s.hook.value.trim() || plausible(s.hook.value, 3), fieldOf(s.hook), "Bu bir cümleye benzemiyor. Hook'u en az üç kelimeyle, anlaşılır yaz.");
        need(Boolean(s.secret.value.trim()), fieldOf(s.secret), "Secret'ını yaz: kimseye söylemediğin bir gerçek.");
        need(!s.secret.value.trim() || plausible(s.secret.value, 3), fieldOf(s.secret), "Bu bir cümleye benzemiyor. Secret'ı en az üç kelimeyle, anlaşılır yaz.");
        need(Boolean(bondMode), byId("bond-mode").closest(".field"), "Bir bond seçeneği seç (\"Bond yok\" da geçerli).");
        if (bondMode === "target") need(Boolean(bondTarget), byId("bond-target-box"), "Bond kuracağın kişiyi seç.");
        if (bondMode === "custom") need(Boolean(s.bond_name.value.trim()), fieldOf(s.bond_name), "Bond kurduğun kişinin adını yaz.");
        if (bondMode === "custom") need(!s.bond_name.value.trim() || plausible(s.bond_name.value, 1), fieldOf(s.bond_name), "Bu bir ada benzemiyor. Gerçek bir ad ve kim olduğunu yaz.");
        if (bondMode && bondMode !== "none") {
          need(Boolean(s.bond_kind.value.trim()), fieldOf(s.bond_kind), "Aranızda ne olduğunu yaz.");
          need(!s.bond_kind.value.trim() || plausible(s.bond_kind.value, 1), fieldOf(s.bond_kind), "Aranızda ne olduğu anlaşılmıyor. Kendi sözlerinle yaz ya da bir örneğe dokun; ilişki yoksa yukarıdan \"Bond yok\" seç.");
          need(Boolean(s.bond_text.value.trim()), fieldOf(s.bond_text), "Bond'u tek cümleyle anlat.");
          need(!s.bond_text.value.trim() || plausible(s.bond_text.value, 3), fieldOf(s.bond_text), "Bond cümlesi anlaşılmıyor. En az üç kelimeyle yaz ya da yukarıdan \"Bond yok\" seç.");
          need(!s.bond_quest.value.trim() || plausible(s.bond_quest.value, 2), fieldOf(s.bond_quest), "Quest anlaşılmıyor. Boş bırakabilir ya da gerçek bir cümle yazabilirsin.");
        }
      }
      return list;
    }

    // A fixed field drops off the list at once: a stale red box reads like a new error.
    function refreshAlert() {
      if (byId("creator-alert").hidden) return;
      queueMicrotask(() => showProblems(problems(current), false));
    }

    function showProblems(list, focus = true) {
      const alert = byId("creator-alert");
      for (const node of root.querySelectorAll(".field.invalid, label.invalid")) clearError(node, true);
      for (const item of list) setError(item.field, item.message);
      alert.hidden = !list.length;
      if (!list.length) return true;
      const title = el("strong", "", "Önce şunları tamamla:");
      const items = el("ul");
      for (const item of list) {
        const row = el("li");
        const go = el("button", "linkish", item.message);
        go.type = "button";
        go.addEventListener("click", () => focusField(item.field));
        row.append(go);
        items.append(row);
      }
      alert.replaceChildren(title, items);
      if (focus) focusField(list[0].field);
      return false;
    }

    function focusField(field) {
      if (!field) return;
      field.scrollIntoView?.({block: "center", behavior: "smooth"});
      const target = field.querySelector?.("input:not([type=hidden]):not([hidden]), textarea, button.choice");
      target?.focus?.({preventScroll: true});
    }

    /* ----------------------------------------------------------- navigation */
    function go(step) {
      const steps = visibleSteps();
      if (!steps.includes(step)) step = steps[0];
      visited.add(current);
      if (step === "ozet") steps.forEach(one => visited.add(one));  // son adımda bütün eksikler işaretlenir
      current = step;
      for (const pane of root.querySelectorAll(".creator-step")) pane.hidden = pane.dataset.step !== step;
      byId("creator-alert").hidden = true;
      // Önceki adımın bildirimi ("… yüklendi") yeni adımda anlamsız kalır.
      const note = byId("character-feedback");
      if (note && !saving) note.textContent = "";
      drawFoot();
      if (step === "ozet") drawSummary();
      if (step === "kagit") drawSavedSheet();
      if (step === "hikaye") drawStoryMeta();
      // Son mekanik adımda istenir ki "Hook, secret ve bond" açılınca öneriler hazır olsun.
      if (step === "beceri" || step === "bag") fetchIdeas();
      if (step === "bag") drawIdeas();
      root.querySelector(".creator-body")?.scrollTo?.({top: 0});
    }

    function drawFoot() {
      const steps = visibleSteps(), index = steps.indexOf(current);
      byId("creator-back").disabled = index === 0;
      byId("creator-next").hidden = index === steps.length - 1;
      byId("save-character").hidden = index !== steps.length - 1;
      drawNav();
    }

    function drawNav() {
      const steps = visibleSteps();
      byId("creator-nav").replaceChildren(...steps.map((step, index) => {
        const pane = root.querySelector('.creator-step[data-step="' + step + '"]');
        const item = el("li", step === current ? "current" : "");
        const button = el("button", "", (index + 1) + " · " + (pane?.dataset.title || step));
        button.type = "button";
        if (step !== current && visited.has(step) && problems(step).length) {
          button.classList.add("missing");
          button.title = "Bu adımda eksik var";
        }
        if (step === current) button.setAttribute("aria-current", "step");
        // Adımlar serbestçe gezilir; eksikler kaydederken sorulur (save).
        button.addEventListener("click", () => { saveDraft(); go(step); });
        item.append(button);
        return item;
      }));
      // Narrow screens scroll the step bar sideways: keep the current step in view.
      const nav = byId("creator-nav").parentElement;
      const active = byId("creator-nav").querySelector("li.current");
      if (nav && active && typeof nav.scrollTo === "function") {
        const shift = active.getBoundingClientRect().left - nav.getBoundingClientRect().left;
        nav.scrollTo({left: Math.max(0, nav.scrollLeft + shift - 16), behavior: "smooth"});
      }
    }

    byId("creator-next").addEventListener("click", () => {
      saveDraft();
      const steps = visibleSteps();
      go(steps[Math.min(steps.length - 1, steps.indexOf(current) + 1)]);
    });
    byId("creator-back").addEventListener("click", () => {
      const steps = visibleSteps();
      go(steps[Math.max(0, steps.indexOf(current) - 1)]);
    });
    byId("creator-close").addEventListener("click", () => close());

    const MISSING = "Eksik";
    function summaryRows() {
      const o = opts();
      const f = sheetForm.elements;
      const s = storyForm.elements;
      const label = select => select?.selectedOptions?.[0]?.text || "—";
      const rows = [];
      if (o) {
        const scores = finalScores();
        rows.push(["Ad", f.name.value.trim() || "—"],
          ["Halk", (peopleMode !== "srd" && f.species_custom.value.trim() ? f.species_custom.value.trim() + " (güçleri: " + label(f.species) + ")" : label(f.species))
            + (f.lineage.value ? " · " + label(f.lineage) : "")],
          ["Milliyet", f.homeland.value ? label(f.homeland) : "—"],
          ["Class", label(f.archetype)], ["Background", label(f.background)],
          ["Ability score'lar", ABILITY_KEYS.map(key => ABILITY[key] + " " + scores[key]).join(" · ")],
          ["Skill'ler", [...(o.background_rules[f.background.value]?.skills || []).map(key => o.skills[key]), ...[...sheetForm.querySelectorAll("select[data-cards=skill]")].map(label).filter(text => text !== "Seç…")].join(", ") || "—"]);
      }
      const body = characterBody();
      rows.push(["Hikâye", [answered() && answered() + " kısa cevap",
          body.story && body.story.split(/\s+/).length + " kelime"].filter(Boolean).join(" · ") || (s.story_later.checked ? "Sonra yazacaksın" : MISSING)],
        ["Hook", body.hook || MISSING], ["Secret", body.secret ? "Yazıldı (yalnız sen ve DM görür)" : MISSING],
        ["Bond", body.npc_bond ? (body.npc_bond.name || bondTargets().find(t => t.id === body.npc_bond.npc)?.name || "")
          + " · " + body.npc_bond.kind + (body.npc_bond.quest ? " · Quest: " + body.npc_bond.quest : "") : bondMode === "none" ? "Bond yok" : MISSING]);
      return rows;
    }
    function drawRows(node, rows) {
      node.replaceChildren(...rows.flatMap(([term, value]) => [el("dt", "", term), el("dd", value === MISSING ? "is-missing" : "", value)]));
    }
    function drawSummary() { drawRows(byId("creator-summary"), summaryRows()); }
    function drawSavedSheet() {
      const sheet = state?.scenes?.find(scene => scene.id === "alley")?.rules?.sheet;
      drawRows(byId("creator-sheet-stats"), sheet?.name ? [["Ad", sheet.name], ["Halk", sheet.species + (sheet.lineage ? " · " + sheet.lineage : "")],
        ...(sheet.homeland ? [["Milliyet", sheet.homeland]] : []),
        ["Class", sheet.archetype], ["Background", sheet.background], ["Skill'ler", (sheet.skills || []).join(", ")]]
        : [["Kâğıt", "Bu koltuk hazır karakterle oynar."]]);
    }

    /* ----------------------------------------------------------- saving */
    async function save() {
      if (saving) return;
      for (const step of visibleSteps()) {
        const list = problems(step);
        if (list.length) { go(step); showProblems(list); return; }
      }
      saving = true;
      const button = byId("save-character");
      button.disabled = true;
      const feedback = byId("character-feedback");
      feedback.textContent = "Kaydediliyor…";
      saveDraft();
      try {
        await request("/api/lobby/character", characterBody());
        if (hasSheetForm()) {
          // The sheet is a plain form post: the server validates it and answers with
          // a redirect (?character=saved or ?character=invalid&reason=...).
          try { win.sessionStorage?.setItem("vaelthar:creator-submitted", "1"); } catch { /* Private mode. */ }
          sheetForm.submit();
          return;
        }
        clearDraft();
        feedback.textContent = "Kaydedildi.";
        close();
        win.dispatchEvent(new Event("creator-saved"));
      } catch (error) {
        const text = String(error.message || "");
        feedback.textContent = text && !text.includes("[object") ? text
          : "Kaydedilemedi: bir alan çok uzun ya da geçersiz. Bağlantını kontrol edip yeniden dene.";
      } finally {
        saving = false;
        button.disabled = false;
      }
    }
    byId("save-character").addEventListener("click", save);
    sheetForm.addEventListener("submit", event => { if (!saving) { event.preventDefault(); save(); } });
    storyForm.addEventListener("submit", event => { event.preventDefault(); });

    /* ----------------------------------------------------------- yüz */
    const SPECIES_FACE = {orc: "pc-ork", dwarf: "pc-ocakci", elf: "img-11", tiefling: "img-06", goliath: "pc-kurklu"};
    const CLASS_FACE = {wizard: "pc-defterli", cleric: "pc-fenerli", druid: "pc-orman", ranger: "pc-gozluklu", barbarian: "pc-kurklu",
      bard: "pc-yuzuklu", sorcerer: "pc-yuzuklu", warlock: "pc-defterli", rogue: "img-04", monk: "pc-kisa-sac", fighter: "pc-kisa-sac", paladin: "pc-kisa-sac"};
    let suggestedFace = "";
    function drawFaces() {
      const box = byId("portrait-picker");
      const field = sheetForm.elements.portrait;
      const faces = opts()?.portraits;
      if (!box || !field || !faces) return;
      // Nadir ve uydurma halk, kural temeli ne olursa olsun insan yüzü alır (portraits.fits).
      const species = sheetForm.elements.species_custom?.value.trim() ? "human" : sheetForm.elements.species.value;
      const allowed = key => !species || (opts()?.portrait_species?.[key]?.includes(species) ?? true);
      const fits = [SPECIES_FACE[species], CLASS_FACE[sheetForm.elements.archetype.value], ...Object.keys(faces)]
        .find(key => key && allowed(key)) || "pc-kisa-sac";
      // Oyuncunun halkına uyan kendi seçimi kalır; öneri halk ve class değiştikçe yenilenir.
      if (!field.value || !allowed(field.value) || field.value === suggestedFace) field.value = fits;
      suggestedFace = fits;
      if (!box.children.length) {
        box.replaceChildren(...Object.entries(faces).map(([key, label]) => {
          const button = el("button", "portrait-choice");
          button.type = "button";
          button.dataset.face = key;
          button.setAttribute("role", "radio");
          button.setAttribute("aria-label", label);
          const image = doc.createElement("img");
          image.src = "/art/" + key + ".jpg";
          image.alt = "";
          image.loading = "lazy";
          button.append(image);
          button.addEventListener("click", () => { field.value = key; suggestedFace = ""; drawFaces(); saveDraft(); });
          return button;
        }));
      }
      for (const button of box.children) {
        button.hidden = !allowed(button.dataset.face);
        button.setAttribute("aria-checked", String(button.dataset.face === field.value));
      }
      const chosen = byId("portrait-chosen");
      const source = "/art/" + field.value + ".jpg";
      for (const image of [chosen, byId("creator-face")]) if (image && image.getAttribute("src") !== source) image.src = source;
    }

    /* ----------------------------------------------------------- draft */
    function storage() {
      try { return win.localStorage || null; } catch { return null; }
    }
    function collectDraft() {
      const values = {};
      for (const form of [sheetForm, storyForm]) {
        for (const node of form.querySelectorAll("input[name], select[name], textarea[name]")) {
          values[node.name] = node.type === "checkbox" ? node.checked : node.value;
        }
      }
      return {values, peopleMode, bondMode, bondTarget, scoresTouched, step: current};
    }
    let draftTimer = null;
    function saveDraft() {
      if (!draftKey || restoring) return;
      clearTimeout(draftTimer);
      draftTimer = setTimeout(() => {
        try {
          storage()?.setItem(draftKey, JSON.stringify(collectDraft()));
          const note = byId("story-saved");
          if (note) note.textContent = "Taslak kaydedildi " + new Date().toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit"});
        } catch { /* Quota or private mode: the form still works. */ }
      }, 400);
    }
    function clearDraft() {
      try { if (draftKey) storage()?.removeItem(draftKey); } catch { /* ignore */ }
    }
    function restoreDraft() {
      let draft = null;
      try { draft = JSON.parse(storage()?.getItem(draftKey) || "null"); } catch { draft = null; }
      if (!draft?.values) return false;
      restoring = true;
      try {
        // Order matters: the class, species and background rebuild the dependent selects.
        const order = ["species", "archetype", "background", "bonus_mode", "method", "boost", "minor", "lineage",
          "species_feat"];
        const setValue = (form, name, value) => {
          const node = form.elements[name];
          if (!node || node.length !== undefined && !node.tagName) return;
          if (node.type === "checkbox") node.checked = Boolean(value);
          else node.value = value;
        };
        if (hasSheetForm()) {
          for (const name of order) {
            if (draft.values[name] === undefined) continue;
            setValue(sheetForm, name, draft.values[name]);
            fire(sheetForm.elements[name]);
          }
          for (const [name, value] of Object.entries(draft.values)) {
            if (order.includes(name) || !sheetForm.elements[name]) continue;
            setValue(sheetForm, name, value);
          }
          fire(sheetForm.elements.species_skill);
          sheetForm.elements.str.dispatchEvent(new Event("input", {bubbles: true}));
        }
        // Eski taslakta hazır karakterin sözü oyuncununki gibi duruyor olabilir; kutu boş gelir.
        const borrowed = new Set((DATA.PREGENS || []).flatMap(pregen => Object.values(pregen.story || {})));
        for (const [name, value] of Object.entries(draft.values)) {
          if (storyForm.elements[name]) setValue(storyForm, name, borrowed.has(value) ? "" : value);
        }
        peopleMode = draft.peopleMode || peopleMode;
        scoresTouched = Boolean(draft.scoresTouched);
        bondMode = draft.bondMode || "";
        bondTarget = draft.bondTarget || "";
      } finally {
        restoring = false;
      }
      return true;
    }

    function fillFromServer(character) {
      const s = storyForm.elements;
      s.hook.value = character?.hook || "";
      s.secret.value = character?.secret || "";
      s.story.value = character?.story || "";
      for (const key of TRAITS) s[key].value = character?.traits?.[key] || "";
      const bond = character?.npc_bond;
      bondMode = !character ? "" : !bond ? (character.hook ? "none" : "") : (bond.npc === "custom" || bond.npc === "korvath") ? "custom" : "target";
      bondTarget = bondMode === "target" ? bond.npc : "";
      s.bond_name.value = bondMode === "custom" ? (bond.name || "") : "";
      s.bond_kind.value = bond ? ({"borçlu": "Ona borçluyum", "korkuyor": "Ondan korkuyorum", "seviyor": "Onu seviyorum",
        "yalan_söylüyor": "Ona yalan söylüyorum", "bağlı": "Ona bir sözle bağlıyım"}[bond.kind] || bond.kind) : "";
      s.bond_text.value = bond?.text || "";
      s.bond_quest.value = bond?.quest || "";
    }

    for (const form of [sheetForm, storyForm]) {
      form.addEventListener("input", event => {
        clearError(event.target.closest?.(".field"));
        saveDraft();
      });
      form.addEventListener("change", () => saveDraft());
    }

    /* ----------------------------------------------------------- open / close */
    function open(step) {
      if (!state || state.player === "dm") return;
      root.hidden = false;
      doc.body.classList.add("creating");
      drawPeople();
      drawPregens();
      drawBond();
      sync();
      go(step || (current && visibleSteps().includes(current) ? current : visibleSteps()[0]));
      byId("creator-title").focus?.();
    }
    function close() {
      root.hidden = true;
      doc.body.classList.remove("creating");
      saveDraft();
    }
    win.addEventListener?.("creator-open", event => open(event.detail?.step));
    win.addEventListener?.("creator-options", () => {
      fill();
      if (!root.hidden) { sync(); drawFoot(); }   // class ve puan adımları seçenekler gelince belirir
    });
    win.addEventListener?.("creator-result", event => {
      const {saved, reason} = event.detail || {};
      if (saved) {
        clearDraft();
        return;
      }
      // The sheet was refused: back into the wizard with the draft and the reason.
      queueMicrotask(() => {
        open("kimlik");
        byId("character-feedback").textContent = reason || "Karakter kaydedilemedi.";
        const alert = byId("creator-alert");
        alert.hidden = false;
        alert.replaceChildren(el("strong", "", "Karakter kaydedilemedi: "), el("span", "", reason || "bir şey ters gitti, yeniden dene."));
      });
    });
    byId("party-open-creator")?.addEventListener("click", () => open());

    /* Koltuğun kayıtlı hikâyesi ve taslağı bir kez dolar. Kâğıdın seçenekleri (class, puan) ilk çizimden
       sonra gelir; onlar gelmeden dolarsa taslağın kâğıt yarısı kaybolur. */
    function fill() {
      if (!lobby?.mine || !draftKey || filledFor === draftKey) return;
      const waiting = state.scenes?.some(scene => scene.id === "alley" && scene.rules?.creator);
      if (waiting && !opts()) return;
      filledFor = draftKey;
      fillFromServer(lobby.mine.character);
      restoreDraft();
      const custom = sheetForm.elements.species_custom.value.trim();
      if (custom) peopleMode = (DATA.PEOPLES || []).some(people => people.name === custom) ? "nadir" : "custom";
    }

    function render(next) {
      state = next;
      lobby = next?.lobby || null;
      if (!next || next.player === "dm") {
        if (!root.hidden) close();
        return;
      }
      const seat = (next.local_room?.id ?? "fixed") + "/" + next.player;
      if (draftKey !== "vaelthar:creator:" + seat) {
        draftKey = "vaelthar:creator:" + seat;
        filledFor = null;
      }
      fill();
      if (!root.hidden) {
        drawBond();
        if (current === "kagit") drawSavedSheet();
      }
    }

    return {render, open, close, problems, characterBody, go};
  }

  if (typeof window !== "undefined") {
    window.createCreator = createCreator;
    const start = () => {
      // room.js's request adds the seat header and the same-origin checks expect it.
      const request = (path, body) => window.vaelRequest(path, body);
      window.vaelCreator = createCreator(document, window, {request});
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
    else start();
  }
  if (typeof module !== "undefined") module.exports = {createCreator, miAbilityTag, belovedOf, storyFits, canRaise};
})();
