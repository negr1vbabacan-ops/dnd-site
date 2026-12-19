/* Oturum sonu anketi (YH13 + B6). Kendi panelini ve gezinme düğmesini ekler.
   room.js'ten önce yüklenir: room.js gezinme düğmelerini bağlarken bu düğme de hazırdır.
   Yanıtlar yalnız sunucu kaydına gider; tarayıcı deposuna veya konsola yazılmaz. */
(() => {
  const nav = document.getElementById("cap-nav");
  const anchor = document.getElementById("session-log");
  if (!nav || !anchor) return;

  const element = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };

  const chip = element("button", "Anket");
  chip.type = "button";
  chip.dataset.panel = "survey-panel";
  chip.id = "survey-chip";
  nav.append(chip);

  const panel = element("details");
  panel.id = "survey-panel";
  const summary = element("summary", "Oturum sonu anketi");
  const content = element("div", undefined, "panel-content");
  const intro = element("p", "Oturum bitince bir dakikanı ayır. Yanıtların yalnız masayı kuran kişinin " +
    "kaydına gider; diğer oyuncular görmez.", "panel-note");
  const form = element("form", undefined, "lobby-private survey-form");
  const feedback = element("p", "", "hint");
  feedback.setAttribute("role", "status");
  content.append(intro, form, feedback);
  panel.append(summary, content);
  anchor.after(panel);

  // Stil burada: görsel dil PR'ı room.css'i yeniden yazarken çakışma olmasın.
  function options() {
    const row = element("div", undefined, "survey-options");
    row.style.cssText = "display:flex;flex-wrap:wrap;gap:.75rem;margin:.25rem 0 .75rem";
    return row;
  }

  let view = null, seat = null, timer = null;

  function scale(question, current) {
    const box = element("fieldset", undefined, "survey-scale");
    const legend = element("legend", question.title);
    box.append(legend, element("p", question.hint, "hint"));
    const row = options();
    for (let value = 1; value <= 5; value++) {
      const label = element("label");
      const input = element("input");
      input.type = "radio";
      input.name = question.id;
      input.value = String(value);
      input.required = true;
      input.checked = current === value;
      label.append(input, document.createTextNode(" " + value));
      row.append(label);
    }
    box.append(row);
    return box;
  }

  function textField(name, title, value) {
    const label = element("label", title);
    const input = element("textarea");
    input.name = name;
    input.maxLength = 400;
    input.rows = 2;
    input.value = value || "";
    label.append(input);
    return label;
  }

  function render() {
    const answer = view.answer || {};
    const scores = answer.scores || {};
    form.replaceChildren();
    if (!view.can_answer) {
      form.append(element("p", "Anketi oyuncular doldurur. Özet DM ekranında.", "hint"));
      return;
    }
    form.append(element("p", "1 = hiç, 5 = tam istediğim gibi.", "hint"));
    for (const question of view.questions) form.append(scale(question, scores[question.id]));
    const back = element("fieldset", undefined, "survey-scale");
    back.append(element("legend", "Bir sonraki oturuma gelir misin?"));
    const row = options();
    for (const [key, text] of Object.entries(view.come_back)) {
      const label = element("label");
      const input = element("input");
      input.type = "radio";
      input.name = "come_back";
      input.value = key;
      input.required = true;
      input.checked = answer.come_back === key;
      label.append(input, document.createTextNode(" " + text));
      row.append(label);
    }
    back.append(row);
    form.append(back,
      textField("favorite_moment", "En sevdiğin an (isteğe bağlı)", answer.favorite_moment),
      textField("note", "Eklemek istediğin (isteğe bağlı)", answer.note));
    const submit = element("button", view.answer ? "Yanıtımı güncelle" : "Anketi gönder");
    submit.type = "submit";
    form.append(submit);
    chip.textContent = view.answer ? "Anket ✓" : (view.ending ? "Anket •" : "Anket");
    chip.setAttribute("aria-label", view.answer ? "Anket gönderildi" :
      (view.ending ? "Oturum bitti, anket bekliyor" : "Oturum sonu anketi"));
  }

  async function load() {
    try {
      const response = await fetch("/api/survey", { cache: "no-store" });
      if (!response.ok) return false;
      view = await response.json();
      seat = view.seat;
      render();
      return true;
    } catch {
      return false;
    }
  }

  // Masa açılmadan 401 döner; masaya oturunca ve oturum bitince yeniden bakılır.
  async function poll() {
    const ok = await load();
    const done = ok && (view.answer || !view.can_answer);
    if (!done) timer = setTimeout(poll, ok && view.ending ? 60000 : 20000);
  }
  panel.addEventListener("toggle", () => { if (panel.open) load(); });
  setTimeout(poll, 1500);

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const data = new FormData(form);
    const scores = {};
    for (const question of view.questions) scores[question.id] = Number(data.get(question.id));
    const body = {
      scores,
      come_back: data.get("come_back"),
      favorite_moment: (data.get("favorite_moment") || "").trim() || null,
      note: (data.get("note") || "").trim() || null,
    };
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    feedback.textContent = "Gönderiliyor…";
    try {
      const response = await fetch("/api/survey", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Vaelthar-Seat": seat },
        body: JSON.stringify(body),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Anket kaydedilemedi.");
      clearTimeout(timer);
      await load();
      feedback.textContent = "Teşekkürler, yanıtın kaydedildi.";
    } catch (error) {
      feedback.textContent = error.message || "Anket kaydedilemedi.";
    } finally {
      button.disabled = false;
    }
  });

  window.vaeltharSurvey = { reload: load };
})();
