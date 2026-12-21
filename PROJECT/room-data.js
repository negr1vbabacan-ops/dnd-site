/* Oyuncu verisi (dışa aktar / sil). "Verilerim" düğmeleri (lobi ve masa) bu penceyi açar.
   Silme iki adımlıdır: neyin silineceği yazılır, onay sözcüğü elle yazılmadan düğme açılmaz.
   Sunucu ayrıca yedek alır ve yetkiyi kontrol eder; buradaki kontrol yalnız kolaylıktır. */
(() => {
  const normalizePhrase = value => String(value || "").trim()
    .replace(/İ/g, "I").replace(/ı/g, "I").replace(/i/g, "I").toUpperCase().split(/\s+/).join(" ");
  if (typeof window !== "undefined") window.vaeltharData = { normalizePhrase };
  if (typeof document === "undefined" || !document.getElementById) return;

  const el = (tag, text, props) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return Object.assign(node, props || {});
  };
  let info = null;

  const dialog = el("dialog", undefined, { id: "data-dialog" });
  dialog.setAttribute("aria-labelledby", "data-title");
  dialog.style.cssText = "max-width:34rem;width:calc(100vw - 2rem);padding:1.25rem;border-radius:8px;" +
    "background:#17141a;color:#eee;border:1px solid #6b5b3a";
  const title = el("h3", "Verilerim", { id: "data-title" });
  const intro = el("p", "Karakterini, hook ve background kayıtlarını, bond'larını, mesajlarını ve anket " +
    "yanıtlarını indirebilir ya da silebilirsin. DM'e özel notlar ve başkalarının sırları hiçbir dosyada olmaz.");
  const links = el("p");
  const status = el("p", "", { id: "data-status" });
  status.setAttribute("role", "status");
  const close = el("button", "Kapat", { type: "button" });
  const sections = el("div");
  dialog.append(title, intro, links, sections, status, close);
  document.body.append(dialog);

  function danger(label, phrase, url, warning) {
    const box = el("div");
    box.style.cssText = "margin-top:1rem;padding:.75rem;border:1px solid #c0554a;border-radius:6px";
    const warn = el("p", warning);
    const input = el("input", undefined, { type: "text", autocomplete: "off", placeholder: "“" + phrase + "” yaz" });
    input.setAttribute("aria-label", "Onay sözcüğü");
    const go = el("button", label, { type: "button", disabled: true });
    input.addEventListener("input", () => { go.disabled = normalizePhrase(input.value) !== normalizePhrase(phrase); });
    go.addEventListener("click", async () => {
      go.disabled = true;
      status.textContent = "Siliniyor…";
      try {
        const response = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Vaelthar-Seat": info.seat_key },
          body: JSON.stringify({ confirm: input.value }),
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Silinemedi.");
        status.textContent = url.includes("campaign") ? "Kampanya silindi." : "Verin silindi.";
        input.value = "";
        if (url.includes("campaign")) {
          try { localStorage.removeItem("vaelthar:return-code"); } catch { /* Private mode. */ }
          setTimeout(() => { location.href = "/"; }, 600);
        }
      } catch (error) {
        status.textContent = error.message || "Silinemedi.";
        go.disabled = false;
      }
    });
    box.append(warn, input, go);
    return box;
  }

  function render() {
    links.replaceChildren();
    for (const [text, format] of [["JSON indir", "json"], ["Okunabilir özet (Markdown)", "md"]]) {
      const a = el("a", text, { href: "/api/me/export?format=" + format, download: "" });
      a.className = "data-download";
      a.dataset.format = format;
      a.style.marginRight = "1rem";
      links.append(a);
    }
    sections.replaceChildren(danger("Verimi kalıcı olarak sil", info.seat_phrase, "/api/me/delete",
      "Karakterin, hook/secret/bond kayıtların, mesajların ve anket yanıtların silinir. Bu geri alınamaz; " +
      "silmeden önce sunucuda yedek alınır. Savaş sürerken silinemez."));
    if (info.owner) {
      const a = el("a", "Kampanyayı indir (JSON)", { href: "/api/campaign/export", download: "" });
      a.className = "data-download";
      links.append(a);
      sections.append(danger("Kampanyayı ve odayı sil", info.campaign_phrase, "/api/campaign/delete",
        "Masanın bütün kampanyası ve oda kodu silinir; herkes masadan atılır. Bu geri alınamaz."));
    }
  }

  async function open() {
    status.textContent = "";
    try {
      const response = await fetch("/api/me/data", { cache: "no-store" });
      if (!response.ok) throw new Error();
      info = await response.json();
    } catch {
      status.textContent = "Önce masaya oturmalısın.";
      if (!info) { dialog.showModal?.(); return; }
    }
    render();
    dialog.showModal?.();
  }

  close.addEventListener("click", () => dialog.close?.());
  for (const button of document.querySelectorAll("[data-open-data]")) button.addEventListener("click", open);
})();
