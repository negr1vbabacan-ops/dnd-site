/* V9 drawer. No private data in storage, markup strings, console or voice callbacks. */
window.createJournal = (request, currentSeat) => {
  const panel = document.getElementById("journal-panel");
  const body = document.getElementById("journal-body");
  const label = document.getElementById("journal-label");
  let seat = null, generation = 0, selected = "", clock = "";
  const element = (tag, text) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  function choice(name, values, initial) {
    const el = element("select");
    el.setAttribute("aria-label", name);
    for (const [key,text] of Object.entries(values)) {
      const option = element("option", text);
      option.value = key;
      option.selected = initial === key;
      el.append(option);
    }
    return el;
  }
  function button(text, click) {
    const btn = element("button", text);
    btn.type = "button";
    btn.addEventListener("click", click);
    return btn;
  }
  function field(parent, title, node) {
    const tag = element("label",title);
    tag.append(node);
    parent.append(tag);
    return tag;
  }
  function clear() {
    generation++;
    body.replaceChildren();
  }
  const wait = ms => new Promise(done => setTimeout(done, ms));
  function trouble(text) {
    const line = element("p", text);
    line.className = "journal-error";
    return line;
  }
  /* Masa cevap veriyor ama defter gelmiyorsa sorun sunucuda değil, isteği durduran tarayıcı ya da güvenlik programındadır. */
  async function whyUnreachable(error) {
    try { await request("/api/seat-live"); } catch { return error.message; }
    return "Oyun açık ama tarayıcın defteri getiremedi. Birkaç saniyede bir yeniden deneniyor. Açılmazsa bu sayfada reklam engelleyiciyi kapat ve sayfayı yenile.";
  }
  async function load(action = {}) {
    // Kaydedilemeyen yazı silinmesin: form, hatanın altında olduğu gibi durur.
    const kept = action.op ? [...body.children].filter(node => node.className !== "journal-error") : [];
    clear();
    if (!seat || !panel.open || seat !== currentSeat()) return;
    const revision = generation;
    const dm = seat.endsWith("/dm");
    const stale = () => revision !== generation || seat !== currentSeat() || !panel.open;
    body.append(element("p","Defter açılıyor…"));
    let data;
    for (let failures = 0; !data;) {
      try {
        data = await request("/api/journal", {panel: dm ? "dm" : "player", ...action});
      } catch (error) {
        if (stale()) return;
        if (action.op) {
          body.replaceChildren(trouble(error.message), ...kept);
          return;
        }
        // Bir anlık kopma oyuncuya hiç gösterilmez; uzarsa neden yazılır ve bağlantı gelince defter kendiliğinden açılır.
        if (!error.offline || failures++) {
          const text = error.offline ? await whyUnreachable(error) : error.message;
          if (stale()) return;
          if (body.children[0]?.textContent !== text) body.replaceChildren(trouble(text), button("Yeniden dene", () => load()));
        }
        if (!error.offline) return;
        await wait(failures > 1 ? 4000 : 500);
      }
      if (stale()) return;
    }
    // Oyuncunun defteri her açılışta tazelenir; "Yenile" yalnız DM masasında kalır.
    body.replaceChildren(...(dm ? [button("Yenile", () => load())] : []));
    if (dm) renderDesk(data);
    else renderPlayer(data);
  }
  function calendarText(data) {
    return "Bugün · " + data.calendar_date + (data.calendar_era ? " · " + data.calendar_era : "");
  }
  // Takvimin kısaltması ve ay adı yanında açıklanır; ilk kez oynayan "KS" nedir diye sormaz.
  function calendarNote() {
    return element("small", "KS, Büyük Kırılma’dan sonra geçen yıldır. En sondaki ad, bulunduğunuz ay ve günüdür.");
  }
  function renderPlayer(data) {
    if (data.calendar_date) body.append(element("p", calendarText(data)), calendarNote());
    let cardForm = null;
    const card = data.card;
    if (!card) {
      const form = element("form");
      const name = element("input");
      name.required = true;
      name.maxLength = 36;
      field(form,"Karakter adı",name);
      const inputs = {};
      for (const [key,title] of Object.entries({archetype:"Class",background:"Background",
          local:"Draskeld’deki geçmişin",witness:"Aile kayıtlarında adın var mı?",people:"Halkın"})) {
        inputs[key] = choice(title,Object.fromEntries(data.options[key].map(v => [v,v])));
        field(form,title,inputs[key]);
      }
      const prompt = element("p",data.questions[inputs.people.value]);
      inputs.people.addEventListener("change", () => {prompt.textContent = data.questions[inputs.people.value];});
      const answer = element("textarea");
      answer.required = true;
      answer.maxLength = 240;
      const save = element("button","Kaydet");
      save.type = "submit";
      form.append(prompt);
      field(form,"Geçmişine ekle",answer);
      form.append(element("small","Geçmişine ayrıntı ekler. Karakterinin adını, puanlarını ve gücünü değiştirmez."),save);
      form.addEventListener("submit", event => {
        event.preventDefault();
        const fields = {name:name.value.trim(),answer:answer.value.trim()};
        for (const [k,input] of Object.entries(inputs)) fields[k]=input.value;
        load({op:"create",fields});
      });
      // İsteğe bağlı kart defterin başını kaplamasın: önce duydukları, kart açılınca form.
      const fold = element("details");
      fold.append(element("summary","Geçmişine ayrıntı ekle (isteğe bağlı)"),form);
      cardForm = fold;
    } else {
      const coins=card.chime;
      body.append(element("h3",card.name+" · "+card.archetype),
        element("p",[card.people,card.background,card.local].join(" / ")),
        element("p",data.questions[card.people]+" "+card.answer),
        element("p","Aile kayıtları · "+card.witness),
        element("p",Math.floor(coins/100)+" sovrel · "+Math.floor(coins%100/10)+" mark · "+coins%10+" chime"),
        element("small","1 sovrel = 10 mark = 100 chime"),
        element("p",[card.equipment,card.seal && "Lonca mührü",card.rented && "Kiralık ateşli silah"].filter(Boolean).join(" · ") || "Özel belgen yok."));
      if (card.bond) body.append(element("p","İnancın · "+card.bond.result));
    }
    body.append(element("h3","Duydukların"));
    for (const rumor of data.rumors) body.append(element("p",rumor));
    for (const clue of data.clues) {
      if (clue.visibility === "player" && clue.revealed === true)
        body.append(element("p",clue.kind.replace("_"," ")+" · "+clue.text));
    }
    if (!data.rumors.length && !data.clues.length) body.append(element("p","Duydukların ve bulduğun ipuçları oynadıkça buraya yazılır."));
    if (cardForm) body.append(cardForm);
    if (Array.isArray(data.recent_economy) && data.recent_economy.length) {
      body.append(element("h3", "Son işlemler"));
      const eco = element("div");
      eco.className = "journal-economy";
      for (const item of data.recent_economy) eco.append(element("p", "Gün " + (item.day + 1) + " · " + item.summary));
      body.append(eco);
    }
  }
  function renderDesk(data) {
    const change = (op,key,value="") => load({op,key,value,version:data.version});
    if (data.calendar_date) body.append(element("p", calendarText(data)), button("Gün +1", () => change("day", "world", "1")), button("Gün +7", () => change("day", "world", "7")));
    if (!data.cast.length) {
      body.append(element("p","Yerel karakter kitabı bulunamadı."));
      return;
    }
    const actors = Object.fromEntries(data.cast.map(p => [p.id,p.name]));
    const pick = choice("Kişi",actors,selected);
    selected = pick.value;
    const person = data.cast.find(p => p.id === selected);
    function focus(key) {
      selected = key;
      body.replaceChildren(button("Yenile", () => load()));
      renderDesk(data);
    }
    pick.addEventListener("change", () => focus(pick.value));
    field(body,"Draskeld · "+data.cast.length+" kişi",pick);
    body.append(element("p",person.title),element("h3","Bağ ağı · "+person.name));
    const net=element("div");
    net.className="journal-network";
    for (const edge of person.links) {
      const prefix = edge.basis === "draft" ? "Taslak · "+actors[edge.via]+" üzerinden " :
                     edge.basis === "incoming" ? "← " : "→ ";
      const key=selected+"/"+edge.target;
      const approved=data.links[key];
      const caption=(approved ? "DM → " : prefix)+(approved || edge.kind).replace("_"," ")+" · "+actors[edge.target];
      net.append(button(caption,() => focus(edge.target)));
      const types=choice("İlişki · "+actors[edge.target],
          Object.fromEntries(data.relations.map(v=>[v,v.replace("_"," ")])),approved || edge.kind);
      net.append(types,button("Bu yönü onayla",()=>change("link",key,types.value)));
    }
    body.append(net,element("p",person.connections),element("h3","Özel geçmiş"),element("p",person.past),
                element("h3","Söyleyebilecekleri"),element("p",person.disclosures));
    const note=element("textarea");
    note.maxLength=1000;
    note.value=data.notes[selected] || "";
    field(body,"Özel not",note);
    body.append(button("Notu kaydet",() => change("note",selected,note.value)));
    if (!data.closed.includes(selected))
      body.append(button("Bu sahnede konuşmayı kapat",() => change("close",selected)));
    else body.append(element("p","Konuşma kapandı."));
    body.append(element("h3","İpuçları · türler taslak"));
    for (const clue of person.clues) {
      body.append(element("p",clue.kind.replace("_"," ")+" · "+clue.text));
      body.append(data.revealed.includes(clue.id) ? element("small","Paylaşıldı") :
                  button("Masaya aç",() => change("reveal",clue.id)));
    }
    body.append(element("h3","Söylentiler"));
    for (const [id,line] of Object.entries(data.rumors)) {
      body.append(element("p",line));
      if (!data.known.includes(id)) body.append(button("Masaya duyur", () => change("rumor",id)));
      if (!data.beliefs[selected]) body.append(button("Bu NPC buna inanıyor",() => change("belief",selected,id)));
      else if (data.beliefs[selected]===id) body.append(element("small","İnandığı duyum"));
    }
    const clocks=choice("Saat",Object.fromEntries(data.clocks.map(c=>[c.id,actors[c.owner]+" · "+c.size])),clock);
    const face=element("div");
    function showClock() {
      clock=clocks.value;
      const c=data.clocks.find(v=>v.id===clock);
      const meter=element("div");
      meter.className="journal-clock";
      meter.setAttribute("aria-label",c.filled+" / "+c.size);
      for (let i=0;i<c.size;i++) {
        const seg = element("span", i<c.filled ? "◆" : "◇");
        seg.className = "journal-clock-seg " + (i<c.filled ? "filled" : "empty");
        meter.append(seg);
      }
      face.replaceChildren(element("p",c.label),meter,
        button("İlerlet +1",()=>change("tick",clock)),button("Müdahale −1",()=>change("intervene",clock)));
      if (c.scope==="campaign" && !data.ended) face.append(button("Oturumu bitir · bu saati ilerlet",()=>{
        if (window.confirm("Bu oturum kapatılsın mı?")) change("end",clock);
      }));
      if (data.ended) face.append(element("p","Oturum sonu kaydedildi."));
    }
    clocks.addEventListener("change",showClock);
    field(body,"Saatler",clocks);
    showClock();
    body.append(face,element("h3","Dinlenme ve kasa"));
    const site=choice("Konaklama",data.sites,data.site);
    body.append(site,button("Konaklamayı kaydet",()=>change("site",site.value)));
    for (const [key,card] of Object.entries(data.cards)) {
      const amount=element("input");
      amount.type="number";amount.min="0";amount.max="9999999";amount.value=card.chime;
      field(body,card.name+" · toplam chime",amount);
      body.append(button("Bakiyeyi kaydet",()=>change("fund",key,amount.value)),
                  button(card.seal?"Mührü geri al":"Mührü ver",()=>change("seal",key)));
      if (card.rented) body.append(button("Kirayı kapat",()=>change("return",key)));
    }
    if (Array.isArray(data.recent_economy) && data.recent_economy.length) {
      body.append(element("h3", "Son işlemler"));
      const eco = element("div");
      eco.className = "journal-economy";
      for (const item of data.recent_economy) eco.append(element("p", "Gün " + (item.day + 1) + " (" + item.player + ") · " + item.summary));
      body.append(eco);
    }
  }
  panel.addEventListener("toggle", () => panel.open ? load() : clear());
  function closeJournal() { panel.open=false; clear(); }
  window.addEventListener("pagehide",closeJournal);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && seat?.endsWith("/dm")) closeJournal();
  });
  return {sync(next) {
    if (seat===next) return;
    clear();
    seat=next;
    panel.open=false;
    selected=clock="";
    label.textContent=seat?.endsWith("/dm") ? "DM · Özel defter" : "Defter";
  }};
};
