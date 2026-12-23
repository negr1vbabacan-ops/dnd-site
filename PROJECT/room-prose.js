/* Epik anlatı metni: DM satırını paragraflara böler, konuşma ve vurguyu yumuşakça ayırır,
   kelimeleri CSS ile sırayla belirtir. Metin DOM'da baştan yerindedir (okuyucu, ses ve
   arama bozulmaz); belirme yalnız görseldir (daktilo gibi kelime kelime), en geç ~9 sn'de biter ve tıklayınca ya da
   tuşa basınca hemen tamamlanır. Metin yalnız textContent ile yazılır. */
(function () {
  const CHUNK = 230;      // uzun, satır sonsuz metni bu uzunlukta cümle sınırında böler
  const BUDGET_MS = 9000; // belirmenin toplam üst sınırı
  const STEP_MS = 75;     // kelime başına en çok gecikme artışı
  const PARAGRAPH_GAP_MS = 260;

  const ROLL = /Zar atıyorum… \S+(?: \S+)?\.$/;  // DM'in araya girip attığı zar (interludes.opening)

  /* Satır sonlarında böler; tek parça uzun metni cümle sınırlarında 2-3 cümlelik paragraflara ayırır. */
  function paragraphs(text) {
    const blocks = String(text || "").split(/\n+/).map(part => part.trim()).filter(Boolean);
    const out = [];
    for (const block of blocks) {
      if (block.length <= CHUNK * 1.5) { out.push(block); continue; }
      const sentences = block.split(/(?<=[.!?…])\s+/);
      let current = "";
      for (const sentence of sentences) {
        const quoting = current.lastIndexOf("“") > current.lastIndexOf("”");  // tırnak açıkken paragraf bölünmez
        if (current && !quoting && (current + " " + sentence).length > CHUNK) { out.push(current); current = sentence; }
        else current = current ? current + " " + sentence : sentence;
      }
      if (current) out.push(current);
    }
    return out;
  }

  /* *vurgu* -> em, “konuşma” veya "konuşma" -> say, kalanı düz. İşaretler vurguda silinir. */
  function segments(paragraph) {
    const out = [];
    const pattern = /\*([^*\n]+)\*|(“[^”\n]+”|"[^"\n]+")/g;
    let index = 0;
    for (let match; (match = pattern.exec(paragraph));) {
      if (match.index > index) out.push({ kind: "plain", text: paragraph.slice(index, match.index) });
      out.push(match[1] !== undefined ? { kind: "em", text: match[1] } : { kind: "say", text: match[2] });
      index = pattern.lastIndex;
    }
    if (index < paragraph.length) out.push({ kind: "plain", text: paragraph.slice(index) });
    return out;
  }

  /* Paragrafın görsel türü: konuşma (diyalog), aksiyon (kısa vuruş ya da vurgu ağırlıklı)
     veya sahne (çevre betimi). Yalnız sunum; metin değişmez. */
  function kindOf(segs) {
    const total = segs.reduce((sum, seg) => sum + seg.text.length, 0);
    if (!total) return "scene";
    if (ROLL.test(segs.map(seg => seg.text).join(""))) return "roll";
    const sum = kind => segs.filter(seg => seg.kind === kind).reduce((n, seg) => n + seg.text.length, 0);
    const say = sum("say");
    const first = segs[0];
    if (say / total >= .5 || (first.kind === "say" && say / total >= .3) || /^\s*[—–-]\s*\S/.test(first.text) && first.kind === "plain") return "dialogue";
    if (sum("em") / total >= .6 || (total <= 110 && !say)) return "action";
    return "scene";
  }

  /* Her kelimenin gecikmesi (ms). Toplam süre BUDGET_MS'i geçmez; kısa metin hızlı, uzun metin sıkışık. */
  function delays(counts) {
    const words = counts.reduce((sum, count) => sum + count, 0);
    const gaps = Math.max(0, counts.length - 1) * PARAGRAPH_GAP_MS;
    const step = words > 1 ? Math.min(STEP_MS, Math.max(0, (BUDGET_MS - gaps) / words)) : 0;
    const out = [];
    let at = 0;
    counts.forEach((count, paragraph) => {
      if (paragraph) at += PARAGRAPH_GAP_MS;
      const list = [];
      for (let i = 0; i < count; i += 1) { list.push(Math.round(at)); at += step; }
      out.push(list);
    });
    return out;
  }

  const pending = new WeakMap();   // container -> { timer, onDone }

  function finishReveal(container) {
    const entry = pending.get(container);
    if (!entry) return false;
    clearTimeout(entry.timer);
    pending.delete(container);
    container.classList.remove("revealing");
    entry.onDone?.();
    return true;
  }

  /* Belirme sürüyor mu (kelimeler hâlâ geliyor)? */
  function isRevealing(container) { return pending.has(container); }

  function render(container, text, options = {}) {
    finishReveal(container);
    const doc = container.ownerDocument;
    const parts = paragraphs(text).map(segments);
    const counts = parts.map(list => list.reduce((sum, seg) => sum + seg.text.split(/\s+/).filter(Boolean).length, 0));
    const plan = delays(counts);
    const animate = options.animate !== false;
    container.dataset.raw = String(text || "");
    container.classList.remove("skip");
    container.classList.toggle("animate", animate);
    const nodes = parts.map((list, paragraphIndex) => {
      const p = doc.createElement("p");
      p.className = "prose-p is-" + kindOf(list);
      let word = 0;
      for (const seg of list) {
        const holder = seg.kind === "plain" ? p : doc.createElement("span");
        if (seg.kind !== "plain") { holder.className = "prose-" + seg.kind; p.append(holder); }
        const pieces = seg.text.split(/(\s+)/);
        for (const piece of pieces) {
          if (!piece) continue;
          if (/^\s+$/.test(piece)) { holder.append(doc.createTextNode(" ")); continue; }
          const span = doc.createElement("span");
          span.className = "w";
          span.textContent = piece;
          span.style.setProperty("--d", (plan[paragraphIndex][word] || 0) + "ms");
          word += 1;
          holder.append(span);
        }
      }
      return p;
    });
    container.replaceChildren(...nodes);
    // Animasyon yeniden başlasın.
    container.classList.remove("reveal");
    void container.offsetWidth;
    container.classList.add("reveal");
    if (animate && nodes.length) {
      const lastWord = plan.flat().at(-1) || 0;
      container.classList.add("revealing");
      const timer = setTimeout(() => finishReveal(container), lastWord + 360);
      pending.set(container, { timer, onDone: options.onDone });
      options.onStart?.();
    } else {
      container.classList.remove("revealing");
      options.onDone?.();
    }
  }

  /* Kalan belirmeyi hemen tamamlar. Belirme sürmüyorsa hiçbir şey yapmaz ve false döner. */
  function skip(container) {
    if (!isRevealing(container)) return false;
    container.classList.add("skip");
    finishReveal(container);
    return true;
  }

  window.roomProse = { paragraphs, segments, kindOf, delays, render, skip, isRevealing, BUDGET_MS };
})();
