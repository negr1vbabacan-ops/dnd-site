/* Tek ipucu bileşeni. Üstüne gelince ya da klavyeyle odaklanınca kısa açıklama çıkar.
   - data-tip="metin": öğenin kendi ipucu. data-tip-title: üstteki koyu ad (yoksa yalnız metin).
   - SCREEN: ekran düğmeleri seçiciyle bulunur; sayfa yeniden çizilse de bağlamak gerekmez.
   Kutu body'dedir, taşan panellerin içinde kesilmez. Metin hep textContent ile yazılır. */
(() => {
  const WAIT = 260;
  const GAP = 9;
  const EDGE = 10;
  const glossary = () => window.roomGlossary;
  const said = (title, text) => (text ? { title, text } : null);

  /** [seçici, metin ya da öğeden {title, text} üreten işlev]. İlk uyan kazanır. */
  const SCREEN = [
    ["#turn-actions [data-action]", node => said("", glossary().MOVES[node.dataset.action])],
    ["#roll-keys [data-roll]", node => (node.dataset.roll === "more" ? said("", "Öteki skill'lerin zarları. Tuş kullanmak zorunda değilsin: ne yapacağını söylemen de yeter.") : said("", glossary().find(node.querySelector("b").textContent)))],
    ["#dice-dc", "Zorluk (DC). Zarın ve bonuslarının toplamı bu sayıya ulaşırsa başarırsın. Soru işaretiyse DM sayıyı saklıyor."],
    ["#dice-parts > *", node => { const name = node.textContent.match(/STR|DEX|CON|INT|WIS|CHA|Proficiency/)?.[0]; return name ? said(name, glossary().find(name)) : null; }],
    [".whisper > b", node => { const name = node.textContent.split("·").pop().trim(); return said(node.textContent, "Yalnız senin duyduğun iç ses. " + glossary().find(name)); }],
    [".foe-bar", "Rakibin ne kadar dayandığı. Kesin sayıyı bilemezsin, yalnız hâlini görürsün."],
    ["#turn-order", "Savaş sırası. Dövüş başında atılan zar belirler; sıra sana gelince hamle yaparsın."],
    [".sigil-nav [data-panel=\"party-panel\"]", "Karakterin kim, neyi iyi yapar ve canı ne kadar."],
    [".sigil-nav [data-panel=\"inventory\"]", "Üzerinde taşıdıkların ve karakterinin onlar hakkında bildikleri."],
    [".sigil-nav [data-panel=\"journal-panel\"]", "Olanların kaydı: gittiğin yerler, tanıştıkların, öğrendiklerin."],
    [".sigil-nav [data-panel=\"ooc-panel\"]", "Arkadaşınla oyun dışı yazışma. DM bunları hikâyeye katmaz."],
    ["#channel", "Karakter içi: sözün hikâyede geçer. Masa dışı: yalnız arkadaşınla konuşursun, hikâyeye girmez."],
    ["#lobby-ready", "Karakterin tamamsa işaretle. Beklerken yine her şeye bakabilirsin."],
    ["#lobby-map", "Yol haritası baştan mı açık olsun, oyunda mı bulunsun, hiç mi olmasın."],
    ["#lobby-private label:has([name=\"lines\"])", "Oyunda hiç geçmesini istemediğin konular. DM bunlara dokunmaz, kimin yazdığı söylenmez."],
    ["#lobby-private label:has([name=\"veils\"])", "Olabilir ama ayrıntısı anlatılmasın dediğin konular. Sahne kararır, hikâye sonrasından sürer."],
    [".creator .ability > span", node => { const name = node.textContent.trim().slice(0, 3); return said(name, glossary().find(name)); }],
    ["[data-field=\"archetype\"] > .field-label", "Class, karakterinin mesleği ve dövüş tarzıdır. Oyunu en çok bu seçim değiştirir."],
    ["[data-field=\"background\"] > .field-label", "Background, maceradan önceki hayatın. Sana iki skill, bir tool ve bir origin feat verir."],
    ["#lineage-label", "Lineage, halkının içindeki soyun. Küçük bir güç ya da büyü verir."],
    ["#size-field > .field-label", "Boyun. Small karakter daha ufaktır; dar yerlerden geçer, çok ağır silahlarda zorlanır."],
    ["[data-field=\"method\"] > .field-label", "Altı özelliğinin puanlarını nasıl belirleyeceğin. Kararsızsan Standard Array en kolayıdır."],
    ["[data-field=\"bonus_mode\"] > .field-label", "Geçmişinin puanlarına kattığı artı. Class'ının en çok kullandığı özelliğe vermek iyi olur."],
    ["#class-skills-label", "Skill, iyi yaptığın iş. O işte zar atarken Proficiency Bonus'unu eklersin."],
    ["#species-feat-field > .field-label", "Origin feat, geçmişinden gelen özel yetenek. Human bir tane fazladan alır."],
    ["#magic-initiate > legend", "Bu feat sana birkaç küçük büyü öğretir. Class'ın büyücü olmasa da kullanırsın."],
    ["label[for=\"creator-hook\"]", node => said("Hook", glossary().find("Hook"))],
    ["label[for=\"creator-secret\"]", node => said("Secret", glossary().find("Secret"))],
    ["[data-field=\"bond_mode\"] > .field-label", node => said("Bond", glossary().find("Bond"))],
  ];

  /** Öğenin ya da onu saran en yakın ipuçlu öğenin sözü: {anchor, title, text} ya da null. */
  function tipFor(node) {
    if (!node?.closest) return null;
    const own = node.closest("[data-tip]");
    if (own?.dataset.tip) return { anchor: own, title: own.dataset.tipTitle || "", text: own.dataset.tip };
    for (const [selector, what] of SCREEN) {
      const anchor = node.closest(selector);
      if (!anchor) continue;
      const found = typeof what === "string" ? { title: "", text: what } : what(anchor);
      return found ? { anchor, ...found } : null;
    }
    return null;
  }

  /** Kutunun yeri: önce üst, sığmazsa alt; ekranın kenarından taşmaz. */
  function place(anchor, box, view) {
    const above = anchor.top - box.height - GAP;
    const top = above >= EDGE ? above : Math.min(anchor.bottom + GAP, view.height - box.height - EDGE);
    const left = anchor.left + anchor.width / 2 - box.width / 2;
    return { top: Math.max(EDGE, top), left: Math.max(EDGE, Math.min(left, view.width - box.width - EDGE)) };
  }

  /** Bir öğeye ipucu verir. Düğme değilse klavyeyle de gezilir ve altı noktalı çizilir. */
  function mark(node, text, title = "") {
    if (!text) return node;
    node.dataset.tip = text;
    if (title) node.dataset.tipTitle = title;
    if (!node.matches("button, a, input, select, textarea, summary")) {
      node.tabIndex = 0;
      node.classList.add("has-tip");
    }
    return node;
  }

  const span = (text, tip, title) => {
    const node = document.createElement("span");
    node.textContent = text;
    return mark(node, tip, title);
  };

  /** Terim: açıklaması varsa ipuçlu span, yoksa düz yazı. */
  const word = name => span(name, glossary().find(name), name);

  /** Cümle: içindeki kural sözleri ve zarlar ipucu taşır. */
  const prose = text => glossary().split(text).map(([part, tip]) => (tip ? span(part, tip, part) : document.createTextNode(part)));

  /** "Darkvision, Trance" gibi bir liste; her parçası bilinen terimse ayrı ayrı ipuçlanır, değilse cümle sayılır. */
  function terms(text) {
    const names = String(text).split(", ");
    if (!names.every(name => glossary().find(name))) return prose(text);
    return names.flatMap((name, index) => (index ? [document.createTextNode(", "), word(name)] : [word(name)]));
  }

  function start() {
    const box = document.createElement("div");
    box.id = "tip";
    box.className = "tip";
    box.setAttribute("role", "tooltip");
    box.popover = "manual"; // açılan pencerelerin de üstünde kalsın
    const title = document.createElement("b");
    const text = document.createElement("span");
    box.append(title, text);
    document.body.append(box);
    let anchor = null;
    let timer = 0;
    // Öğe yeniden çizilip sayfadan kalkarsa ipucu boşlukta asılı kalmasın.
    const watch = new MutationObserver(() => { if (anchor && !anchor.isConnected) hide(); });

    function hide() {
      clearTimeout(timer);
      if (!anchor) return;
      if (anchor.getAttribute("aria-describedby") === box.id) anchor.removeAttribute("aria-describedby");
      anchor = null;
      watch.disconnect();
      box.hidePopover?.();
    }

    function show(tip) {
      hide();
      if (!tip.anchor.isConnected) return;
      anchor = tip.anchor;
      title.textContent = tip.title;
      title.hidden = !tip.title;
      text.textContent = tip.text;
      box.showPopover?.();
      const spot = place(anchor.getBoundingClientRect(), box.getBoundingClientRect(), { width: innerWidth, height: innerHeight });
      box.style.top = spot.top + "px";
      box.style.left = spot.left + "px";
      if (!anchor.hasAttribute("aria-describedby")) anchor.setAttribute("aria-describedby", box.id);
      watch.observe(document.body, { childList: true, subtree: true });
    }

    let hovered = null;
    document.addEventListener("pointerover", event => {
      if (event.pointerType === "touch") return;
      const tip = tipFor(event.target);
      if (tip?.anchor === hovered) return;
      hovered = tip?.anchor || null;
      hide();
      if (tip) timer = setTimeout(() => show(tip), WAIT);
    });
    document.documentElement.addEventListener("pointerleave", () => { hovered = null; hide(); });
    document.addEventListener("focusin", event => {
      const tip = event.target.matches?.(":focus-visible") && tipFor(event.target);
      // Yazı kutusuna ya da seçime girince ipucu yazılanın üstünü örtmesin.
      if (tip && tip.anchor === event.target && !event.target.matches("input, textarea, select")) show(tip);
    });
    document.addEventListener("focusout", hide);
    // Tıklama işi yapar, ipucu çekilir; düğme olmayan terim dokunmatikte dokununca açılır.
    document.addEventListener("click", event => {
      hide();
      const tip = tipFor(event.target);
      if (tip?.anchor.classList.contains("has-tip")) show(tip);
    }, true);
    document.addEventListener("keydown", event => { if (event.key === "Escape") hide(); }, true);
    document.addEventListener("scroll", event => { if (anchor && event.target.contains?.(anchor)) hide(); }, true);
  }

  window.roomTips = { mark, word, prose, terms, tipFor, place, SCREEN };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else if (document.body) start();
})();
