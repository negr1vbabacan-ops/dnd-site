const {test} = require("node:test");
const assert = require("node:assert/strict");
const {runInNewContext} = require("node:vm");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const source = readFileSync(join(__dirname,"../room.js"),"utf8");
const flush = () => new Promise(setImmediate);

async function room(occupied=false, answer=()=>undefined, kept=null) {
  const events = {}, sockets = [], paths = [], signals = [], scopes = [], turns = [], read = [], timers = new Map();
  const elements = new Map();
  const element = () => ({
    dataset:{}, selectedOptions:[], children:[], value:"", classList:{toggle(){}},
    append(){}, setAttribute(){}, addEventListener(){}, querySelector:element, querySelectorAll:()=>[],
    replaceChildren(...children) { this.children = children; },
  });
  const document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id,{...element(),elements:{action:element(),target:element(),spell:element()}});
      return elements.get(id);
    },
    querySelectorAll:()=>[], createElement:element, addEventListener(){},
  };
  let id = "A";
  const context = {
    window:{addEventListener(name,fn){events[name]=fn;}},
    document, location:{search:"?play=1",protocol:"https:",host:"localhost"},
    sessionStorage:kept ?? {getItem:()=>null}, URLSearchParams, AbortController,
    setTimeout(fn,ms){timers.set(ms,fn);return ms;}, clearTimeout(id){timers.delete(id);},
    crypto:require("node:crypto"),
    roomMic:{setRoom(){},alternativesFor(){return [];},clearDraft(){},
      dmOnly:false,holdDraft(){},privateFor:text=>text.startsWith("Gizli")},
    roomVoice:{block:lines=>(lines||[]).filter(line=>line.author==="dm").slice(-1),interrupt(){},setRoom(s){scopes.push(s);},readMessages(...told){read.push(told);},setWsConnected(){},
      onFloor(signal){signals.push(signal);}},
    WebSocket:class {
      constructor(url){this.url=url;sockets.push(this);}
      addEventListener(name,fn){this["on"+name]=fn;}
      close(){this.closed=true;}
    },
    async fetch(path,options) {
      const own = answer(path,options);
      if (own) return own;
      if (path === "/api/seat-live") return {ok:true,json:async()=>({occupied})};
      if (path.endsWith("/table")) {
        turns.push({key:JSON.parse(options.body).request_key,text:JSON.parse(options.body).text,
          dmOnly:JSON.parse(options.body).dm_only,
          seat:options.headers["X-Vaelthar-Seat"]});
        if (turns.length===1) return new Promise((_,reject)=>{
          options.signal?.addEventListener("abort",()=>reject(new Error("timeout")));
        });
      }
      paths.push(path);
      const roomId=id;
      return {ok:true,json:async()=>({
        player:"onur",ai_dm:true,local_room:{id:roomId},local_moves:[],
        scenes:[{id:"alley",events:[],messages:[{id:3,author:"dm"}]}],
      })};
    },
  };
  runInNewContext(source,context);
  await flush();
  return {events,sockets,signals,scopes,paths,document,timers,turns,read,
    mic:context.roomMic,
    async poll(){await runInNewContext("pollRoom()",context);await flush();},
    async switchRoom(){id="B";await runInNewContext("refresh()",context);await flush();}};
}

test("a changed room cookie invalidates playback and rejects old WS pushes", async()=>{
  const r=await room();
  const old=r.sockets[0];
  old.onopen();
  await flush();
  const scope=r.scopes.at(-1);
  await r.switchRoom();
  assert.notEqual(r.scopes.at(-1),scope);
  assert.equal(old.closed,true);
  old.onmessage({data:JSON.stringify({type:"voice_floor",scene_id:"alley",floor:{after:3}})});
  assert.equal(r.signals.length,0);
  assert.equal(r.sockets.length,2);
});

test("DM dur öbür cihazlara ekrandaki son sözle sınırlı gider, masa dışı seçiliyken de", async()=>{
  const r=await room();
  r.events["room-mic-floor"]();
  assert.equal(r.paths.at(-1),"/api/scenes/alley/voice-floor?through=3");
  const count=r.paths.length;
  r.document.getElementById("channel").value="table";
  r.events["room-mic-floor"]();
  assert.equal(r.paths.length,count+1);
});

test("stalled turn unlocks, retries once with the same key and original seat", async()=>{
  const r=await room();
  const submit=()=>r.events["room-mic-final"]({detail:"Test"});
  submit();
  assert.equal(r.turns.length,1);
  r.timers.get(95000)();
  await flush();
  assert.match(r.document.getElementById("turn-status").textContent,/yeniden/i);
  submit();
  await flush();
  assert.equal(r.turns.length,2);
  assert.equal(r.turns[0].seat,"A/onur");
  assert.equal(r.turns[0].key,r.turns[1].key);
});

test("DM meşgulken söylenen cümleler kaybolmaz, tek hamle olarak sırayla gider", async()=>{
  const r=await room();
  const say=text=>r.events["room-mic-final"]({detail:text});
  say("Bir.");                       // ilk tur bu sahte sunucuda zaman aşımına kadar bekler
  r.timers.get(95000)();
  await flush();
  say("Bir.");                       // yeniden deneme: DM yanıtı yolda
  say("İki.");
  say("Üç.");
  assert.equal(r.turns.length,2,"DM meşgulken yeni istek çıkmaz");
  await flush(); await flush();
  assert.deepEqual(r.turns.map(turn=>turn.text),["Bir.","Bir.","İki. Üç."]);
});

test("4409 reports duplicate seat and suppresses background reconnect", async()=>{
  const r=await room();
  r.sockets[0].onclose({code:4409});
  const alert=r.document.getElementById("seat-conflict");
  assert.equal(alert.hidden,false);
  assert.match(alert.textContent,/başka sekmede.*açık/);
  assert.equal(r.timers.has(1000),false);
  assert.equal(r.document.getElementById("table").inert,true);
  await r.timers.get(800)();
  assert.equal(r.sockets.length,1);
});

test("pre-upgrade 1006 probes the seat, ordinary disconnect still retries", async()=>{
  for (const occupied of [false,true]) {
    const r=await room(occupied);
    await r.sockets[0].onclose({code:1006});
    assert.equal(r.timers.has(1000),!occupied);
    assert.equal(r.document.getElementById("table").inert,occupied);
  }
  const r=await room(true);
  r.sockets[0].onopen();
  await r.sockets[0].onclose({code:1006});
  assert.ok(r.timers.has(1000));
});

test("an unchanged table (304) keeps the screen; a changed one is drawn again", async()=>{
  let status = 200, asked = [];
  const reply = version => ({ok:true,status:200,headers:{get:name=>name==="ETag"?'"'+version+'"':null},json:async()=>({
    player:"onur",ai_dm:true,local_room:{id:"A"},local_moves:[],
    scenes:[{id:"alley",events:[],messages:[{id:3,author:"dm"}]}],
  })});
  const r=await room(false,(path,options)=>{
    if (path !== "/api/state") return undefined;
    asked.push(options.headers?.["If-None-Match"] ?? null);
    return status === 304 ? {ok:false,status:304,json:async()=>{throw new Error("empty body");}} : reply("v"+asked.length);
  });
  status = 304;
  const drawn = r.scopes.length;
  await r.poll();
  assert.equal(asked.at(-1), '"v1"');
  assert.equal(r.scopes.length, drawn);
  status = 200;
  await r.poll();
  assert.equal(r.scopes.length, drawn + 1);
});

test("a quiet poll that overtakes an owed drawing still draws an unchanged table", async()=>{
  let hold=false, release;
  const table={ok:true,status:200,headers:{get:name=>name==="ETag"?'"v1"':null},json:async()=>({
    player:"onur",ai_dm:true,local_room:{id:"A"},local_moves:[],
    scenes:[{id:"alley",events:[],messages:[{id:3,author:"dm"}]}],
  })};
  let same=false;
  const r=await room(false,path=>{
    if (path !== "/api/state") return undefined;
    if (hold) { hold=false; return new Promise(resolve=>{release=()=>resolve(table);}); }
    return same ? {ok:false,status:304,json:async()=>{throw new Error("empty body");}} : table;
  });
  r.sockets[0].onopen();
  await flush();
  same=true;
  const drawn=r.scopes.length;
  hold=true;
  r.sockets[0].onmessage({data:JSON.stringify({type:"refresh"})});  // çizilmesi gereken okuma yolda kalır
  await r.poll();                                                    // sessiz okuma onu geçer, tablo aynıdır
  release();
  await flush();
  assert.ok(r.scopes.length>drawn);
});

const tabStorage = () => {
  const kept = new Map();
  return {kept, getItem:key=>kept.get(key)??null, setItem(key,value){kept.set(key,String(value));}, removeItem(key){kept.delete(key);}};
};

test("the same tab names itself so it can take its own chair back", async()=>{
  const storage = tabStorage();
  const first = await room(false,undefined,storage), again = await room(false,undefined,storage);
  assert.match(first.sockets[0].url,/\?tab=[0-9a-f-]{36}$/);
  assert.equal(again.sockets[0].url,first.sockets[0].url);
});

test("a chair held elsewhere is watched and taken back without a reload", async()=>{
  let busy = true;
  const r = await room(false,path=>path === "/api/seat-live" ? {ok:true,json:async()=>({occupied:busy})} : undefined);
  await r.sockets[0].onclose({code:4409});
  await r.timers.get(5000)();
  assert.equal(r.sockets.length,1);
  busy = false;
  await r.timers.get(5000)();
  await flush();
  assert.equal(r.sockets.length,2);
  assert.equal(r.document.getElementById("seat-conflict").hidden,true);
  assert.equal(r.document.getElementById("table").inert,false);
});

test("a line whose answer was lost is asked again with the same key after a reload", async()=>{
  const storage = tabStorage();
  const before = await room(false,undefined,storage);
  before.events["room-mic-final"]({detail:"Kapıyı açıyorum."});
  await flush();
  const after = await room(false,undefined,storage);
  assert.deepEqual(after.turns.map(turn=>[turn.text,turn.key]),before.turns.map(turn=>[turn.text,turn.key]));
  assert.equal(after.turns.length,1);
  const key = [...storage.kept.keys()].find(name=>name.startsWith("vaelthar:turn:"));
  storage.setItem(key,JSON.stringify({...JSON.parse(storage.getItem(key)),at:Date.now()-600000}));
  const later = await room(false,undefined,storage);
  assert.equal(later.turns.length,0,"eski söz kendiliğinden gitmez");
});

test("while the DM is awaited the friend's news still reaches the screen", async()=>{
  const r = await room();
  r.sockets[0].onopen();
  await flush();
  r.events["room-mic-final"]({detail:"Kapıyı açıyorum."});
  await flush();
  const read = r.paths.filter(path=>path==="/api/state").length;
  r.sockets[0].onmessage({data:JSON.stringify({type:"refresh",scene_id:"alley"})});
  await flush();
  assert.equal(r.paths.filter(path=>path==="/api/state").length,read+1);
});

test("the opening rewritten in place reaches the voice with its new part count", async()=>{
  let text = "Eski açılış.", parts = 5;
  const r=await room(false,path=>path !== "/api/state" ? undefined : {ok:true,status:200,headers:{get:()=>null},json:async()=>({
    player:"onur",ai_dm:true,local_room:{id:"A"},local_moves:[],
    scenes:[{id:"alley",events:[],messages:[{id:1,author:"dm",text}],narration_parts:{1:parts}}],
  })});
  const before = r.read.length;
  await r.poll();
  assert.equal(r.read.length, before);
  text = "Buluşma yeri."; parts = 4;
  await r.poll();
  assert.equal(r.read.length, before + 1);
  assert.equal(r.read.at(-1)[3][1], 4);
});

test("Yalnız DM: bekleyen özel ve açık sözler birleşmez, yeniden gönderme işareti taşır", async()=>{
  const r=await room();
  const say=text=>r.events["room-mic-final"]({detail:text});
  say("Gizli bir.");
  r.timers.get(95000)();
  await flush();
  say("Gizli bir.");
  say("Açık iki."); say("Gizli üç."); say("Gizli dört."); say("Açık beş.");
  for (let i=0;i<12;i++) await flush();
  assert.deepEqual(r.turns.map(turn=>[turn.text,turn.dmOnly]),[
    ["Gizli bir.",true],["Gizli bir.",true],["Açık iki.",false],["Gizli üç. Gizli dört.",true],["Açık beş.",false]]);
  assert.equal(r.turns[0].key,r.turns[1].key);
});

test("Yalnız DM: düğme açıkken sırada bekleyen açık söz özel gider", async()=>{
  const r=await room();
  const say=text=>r.events["room-mic-final"]({detail:text});
  say("Açık bir."); say("Açık iki.");
  r.mic.dmOnly=true;
  r.timers.get(95000)();
  await flush();
  say("Açık bir.");
  for (let i=0;i<6;i++) await flush();
  assert.deepEqual(r.turns.map(turn=>[turn.text,turn.dmOnly]),[["Açık bir.",false],["Açık iki. Açık bir.",true]]);
});

test("Yalnız DM: yanıtsız açık söz aynı anahtarla döner, ekran kayda göre konuşur", async()=>{
  for (const kept of [true,false]) {
    const bodies=[];
    const r=await room(false,(path,options)=>{
      if (!path.endsWith("/table")) return undefined;
      bodies.push(JSON.parse(options.body));
      if (bodies.length===1) return Promise.resolve({ok:false,status:503,json:async()=>({detail:"DM yanıt vermedi."})});
      return Promise.resolve({ok:true,json:async()=>({kind:"action",...(kept?{dm_only:true}:{})})});
    });
    r.events["room-mic-final"]({detail:"Açık söz."});
    for (let i=0;i<4;i++) await flush();
    r.mic.dmOnly=true;
    r.events["room-mic-final"]({detail:"Açık söz."});
    for (let i=0;i<6;i++) await flush();
    assert.deepEqual(bodies.map(body=>body.dm_only),[false,true]);
    assert.equal(bodies[0].request_key,bodies[1].request_key);
    const told=r.document.getElementById("turn-status").textContent;
    assert.match(told,kept ? /yalnız DM/i : /yanındakiler de gördü/);
  }
});

test("Yalnız DM açıkken DM dur yalnız kendi sesini keser", async()=>{
  const r=await room();
  r.mic.dmOnly=true;
  r.events["room-mic-floor"]();
  assert.equal(r.paths.at(-1),"/api/scenes/alley/voice-floor?through=3&dm_only=true");
});

test("Yalnız DM: yenilenen sayfa yarım kalan sözü ilk işaretiyle yollar", async()=>{
  for (const first of [true,false]) {
    const store=new Map();
    const kept={getItem:key=>store.get(key)??null,setItem:(key,value)=>store.set(key,value),
      removeItem:key=>store.delete(key)};
    const r=await room(false,()=>undefined,kept);
    r.events["room-mic-final"]({detail:first ? "Gizli yarım." : "Açık yarım."});
    const again=await room(false,()=>undefined,kept);
    for (let i=0;i<4;i++) await flush();
    assert.equal(again.turns[0]?.dmOnly,first);
    assert.equal(again.turns[0].key,r.turns[0].key);
  }
});
