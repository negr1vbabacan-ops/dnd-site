/* Karakterler kendini tanıtır (selves.py): DM'in açılış konuşmasından sonra, ilk sahneden önce.
   Söz masadaki sırayla gezer ama kimse beklemez: herkes kendi sözünü aynı anda hazırlar, isteyen geçer.
   Herkes bitirince ilk sahne gelir; son sözler okunacak kadar kısa bir süre ekranda kalır. */
(function () {
  const READING = 6000;
  const EMPTY = "Kutu boş. Birkaç cümle yaz ya da mikrofonla anlat; istemiyorsan “Geç” ile ilerle.";

  /* Ekran ne zaman gösterilir: tanıtım bitmemiş, masa açık, kimse oyuna söz söylememiş. */
  const due = (state, scene) => Boolean(scene?.selves?.turn) && state.player !== "dm" && state.lobby?.phase === "playing"
    && (scene.messages || []).every(message => message.author === "dm");

  /* Ekrandaki durum satırı: sıra kimde, oyuncu şimdi ne yapabilir. */
  function line(selves, me) {
    const now = selves.people.find(person => person.seat === selves.turn);
    if (!now) return "Hikâye başlıyor…";
    if (now.seat === me) return selves.people.length > 1 ? "Söz sende." : "";
    const mine = selves.people.find(person => person.seat === me);
    if (now.away) return now.name + " şu an bağlı değil.";
    return mine && !mine.done ? "Söz " + now.name + " karakterinde. Beklemeden sen de hazırlayabilirsin."
      : now.name + " kendini tanıtıyor…";
  }

  function create(doc, win) {
    const byId = id => doc.getElementById(id);
    const box = byId("selves"), field = byId("selves-text");
    let open = null;     // {seat, selves, send, done}
    let timer = 0;
    let busy = false;
    let note = "";       // bu ekranın uyarısı; yenileme silmesin
    let pressed = false; // mikrofon tuşuna basıldı: açılmıyorsa nedeni görünsün
    let listed = "";     // çizilmiş öneriler; ağ yenilemesi listeyi ve odağı bozmasın

    async function tell(body) {
      if (!open || busy) return;
      busy = true;
      note = "";
      try {
        await open.send("/api/introduction", body);
        if (!body.seat) field.value = "";
      } catch (error) {
        say(error.message || "Söz iletilemedi, yeniden dene.");
      } finally {
        busy = false;
      }
    }

    const say = text => { byId("selves-status").textContent = note = text; };

    function close(start) {
      if (!open) return;
      const {done} = open;
      open = null;
      note = "";
      pressed = false;
      clearTimeout(timer);
      timer = 0;
      // Sayfadaki son söz çözülüp maceranın yerine giden yol olur.
      const mine = [...byId("selves-faces").querySelectorAll("q")];
      win.roomAsh?.keep(mine.length ? mine : [byId("selves-title")]);
      box.hidden = true;
      byId("table").inert = false;
      if (start) done();
    }

    const add = text => {
      field.value = (field.value.trim() + " " + text).trim().slice(0, 600);
      if (note) say("");
    };

    /* Sürekli dinlemede sessize alınan mikrofonda da mic-start gizli kalır; asıl durum mic-mute'tadır. */
    const micOn = () => byId("mic-start").hidden ? byId("mic-mute").getAttribute("data-state") !== "off"
      : Boolean(win.roomMic?.recording);

    /* Solda backstory'den anlatılabilecekler, sağda söylenmemesi gerekenler. İkisi de yalnız bu oyuncuya gelir. */
    function advise(cues, talking) {
      const tell = cues?.tell || [], keep = cues?.keep || [];
      byId("selves-tell").hidden = !talking || !tell.length;
      byId("selves-keep").hidden = !talking || !keep.length;
      const now = JSON.stringify([tell, keep]);
      if (now === listed) return;
      listed = now;
      const part = (tag, text) => {
        const node = doc.createElement(tag);
        node.textContent = text;
        return node;
      };
      byId("selves-tell-list").replaceChildren(...tell.map(row => {
        const item = doc.createElement("li"), pick = doc.createElement("button");
        pick.type = "button";
        pick.append(part("small", row.topic + (row.told ? " · DM söyledi" : "")), part("span", row.text));
        item.classList.toggle("is-told", row.told);
        pick.addEventListener("click", () => {
          add(/[.!?…]$/.test(row.text) ? row.text : row.text + ".");
          field.focus();
        });
        item.append(pick);
        return item;
      }));
      byId("selves-keep-list").replaceChildren(...keep.map(row => {
        const item = doc.createElement("li");
        item.append(part("span", row.text), part("small", row.why));
        return item;
      }));
    }

    function draw() {
      const {selves, seat} = open;
      const mine = selves.people.find(person => person.seat === seat);
      byId("selves-faces").replaceChildren(...selves.people.map(person => {
        const item = doc.createElement("li");
        item.classList.toggle("is-now", person.seat === selves.turn || (!selves.turn && Boolean(person.text)));
        const art = doc.createElement("span");
        art.className = "avatar " + person.art;
        if (person.portrait) art.style.backgroundImage = "url('/art/" + person.portrait + "')";
        const name = doc.createElement("span");
        name.textContent = person.name;
        item.append(art, name);
        if (person.done) {
          const said = doc.createElement("q");
          said.textContent = person.text;
          if (person.text) item.append(said);
          else {
            const passed = doc.createElement("small");
            passed.textContent = "Kendini sonra tanıtacak";
            item.append(passed);
          }
        }
        return item;
      }));
      byId("selves-now").textContent = line(selves, seat);
      const talking = Boolean(mine && !mine.done);
      byId("selves-form").hidden = !talking;
      // Uyarı formun içinde durur: uzun öneri sütunlarının altında, ekran dışında kalmasın.
      const status = byId("selves-status"), host = byId(talking ? "selves-form" : "selves-now");
      const home = talking ? host : host.parentElement;
      if (home && status.parentElement !== home) home.append(status);
      advise(selves.cues, talking);
      // Sözünü bitiren ancak bağlantısı kopanı ya da son bekleyişi geçebilir; konuşan arkadaşının sözünü kesemez.
      const absent = selves.people.find(person => person.seat === selves.turn && person.away);
      byId("selves-skip").hidden = !talking && !absent && Boolean(selves.turn);
      byId("selves-skip").textContent = !talking && absent ? absent.name + " gelmeden sürdür" : "Geç";
      const on = micOn();
      byId("selves-mic").textContent = on ? "Mikrofonu kapat" : "Mikrofonla anlat";
      byId("selves-status").textContent = note
        || (talking && (on || pressed || byId("mic-start").hidden) ? byId("mic-status").textContent : "");
    }

    byId("selves-form").addEventListener("submit", event => {
      event.preventDefault();
      if (field.value.trim()) tell({text: field.value.trim()});
      else {
        say(EMPTY);
        field.focus();
        byId("selves-status").scrollIntoView?.({block: "nearest"});
      }
    });
    byId("selves-skip").addEventListener("click", () => {
      if (!open) return;
      const {selves, seat} = open;
      if (!selves.turn) return close(true);
      const mine = selves.people.find(person => person.seat === seat);
      tell(mine && !mine.done ? {} : {seat: selves.turn});
    });
    field.addEventListener?.("input", () => { if (note) say(""); });
    byId("selves-mic").addEventListener("click", () => {
      pressed = true;
      note = "";
      byId(byId("mic-start").hidden ? "mic-mute" : win.roomMic?.recording ? "mic-stop" : "mic-start").click();
    });
    box.addEventListener("keydown", event => event.stopPropagation());   // masanın kısayolları arkada çalışmaz

    return {
      /* Her çizimde çağrılır; tanıtım ekrandaysa true döner. */
      render(state, scene, send, done) {
        if (due(state, scene)) {
          const fresh = !open;
          open = {seat: state.player, selves: scene.selves, send, done};
          draw();
          byId("table").inert = true;
          if (fresh) {
            box.hidden = false;
            if (!byId("selves-form").hidden) field.focus({preventScroll: true});
          }
          return true;
        }
        if (!open) return false;
        if (!scene?.selves || scene.selves.turn || state.lobby?.phase !== "playing") {
          close(false);
          return false;
        }
        open = {...open, selves: scene.selves, done};
        draw();
        byId("table").inert = true;
        const others = scene.selves.people.some(person => person.seat !== state.player && person.text);
        if (!timer) timer = setTimeout(() => close(true), others ? READING : 0);
        return true;
      },
      /* Mikrofonda biten cümle oyuna hamle olarak gitmez, tanıtıma eklenir. */
      hear(text) {
        if (!open) return false;
        if (!byId("selves-form").hidden) add(text);
        return true;
      },
    };
  }

  if (typeof window !== "undefined" && typeof document !== "undefined" && document.getElementById?.("selves")) {
    window.roomSelves = create(document, window);
  }
  if (typeof module !== "undefined") module.exports = {create, due, line};
})();
