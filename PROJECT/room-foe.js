/* Düşmanın can çubuğu. Sunucudan yalnız kaba bir kademe gelir (foe_health.step / steps):
   sayı, yüzde ve gerçek can ekranda da yanıtta da yoktur. */
(() => {
  /** Kademeden görünüş: renk tonu, çatlak ve ekran okuyucuya söylenecek hâl. */
  function look(step, steps) {
    const share = step / steps;
    if (step <= 0) return { tone: "down", cracked: true, words: "yerde" };
    if (share > 0.6) return { tone: "strong", cracked: false, words: step === steps ? "yarasız" : "hafif yaralı" };
    if (share > 0.25) return { tone: "hurt", cracked: false, words: "yaralı" };
    return { tone: "grave", cracked: true, words: "ağır yaralı" };
  }

  /** Tek darbede çubuğun üçte birinden fazlası gittiyse büyük vuruştur. */
  const heavy = (from, to, steps) => from - to > steps / 3;

  const FALLEN_MS = 2600;
  const CRACKS = '<svg class="foe-cracks" viewBox="0 0 200 12" preserveAspectRatio="none" aria-hidden="true">'
    + '<path d="M14 0l4 5-6 3 5 4M18 5l9 2 3 5M43 0l-4 4 7 4-3 4M46 8l10-2 4-6M71 0l3 6-5 6M74 6l11 1 5 5"/>'
    + '<path d="M104 0l-5 5 6 7M99 5l-9-3M131 0l4 4-5 4 4 4M135 4l10 3 2 5M166 0l-4 6 6 6M162 6l-11-2M186 0l3 5-4 7"/></svg>';

  function build(node) {
    node.setAttribute("role", "img");
    node.innerHTML = '<p class="foe-name"></p><p class="foe-state"></p><div class="foe-track"><i class="foe-ghost"></i><i class="foe-fill"></i>' + CRACKS + "</div>";
  }

  function render(node, health) {
    if (!node) return;
    const last = node.foeState;
    if (!health) {
      clearTimeout(last?.timer);
      node.foeState = null;
      node.hidden = true;
      return;
    }
    const known = last?.id === health.id;
    if (known && last.step === health.step && last.hits === health.hits) return;
    // Sayfa, rakip zaten yerdeyken açıldıysa çubuk gösterilmez.
    if (!known && health.step === 0) return;
    clearTimeout(last?.timer);
    if (!node.firstElementChild) build(node);
    const { tone, cracked, words } = look(health.step, health.steps);
    const state = { id: health.id, step: health.step, hits: health.hits, timer: null };
    node.foeState = state;
    node.hidden = false;
    // Yeni rakipte beyaz iz eski rakibin canından erimesin.
    node.classList.toggle("is-still", !known);
    node.dataset.tone = tone;
    node.classList.toggle("is-cracked", cracked);
    node.querySelector(".foe-name").textContent = health.name;
    node.querySelector(".foe-state").textContent = words;
    node.setAttribute("aria-label", health.name + ": " + words);
    node.style.setProperty("--left", String(health.step / health.steps));
    node.classList.remove("is-struck", "is-heavy");
    if (known && (health.step < last.step || health.hits > last.hits)) {
      void node.offsetWidth; // aynı animasyon art arda vuruşta yeniden başlasın
      node.classList.add("is-struck");
      node.classList.toggle("is-heavy", heavy(last.step, health.step, health.steps));
    }
    if (health.step === 0) state.timer = setTimeout(() => { node.hidden = true; }, FALLEN_MS);
  }

  window.roomFoe = { render, look, heavy };
})();
