/* Karakter sihirbazının açıklama metinleri (LB36). Kurallar sunucudadır (srd52.py);
   burada yalnız oyuncuya gösterilen kısa Türkçe açıklamalar durur. Metinler SRD 5.2.1
   adlarını anahtar olarak kullanır ama açıklamalar Vaelthar'ın kendi sözleridir.
   D&D terimleri İngilizce kalır (proje kuralı), açıklaması Türkçedir. */
(function () {
  const ABILITY = {str: "STR", dex: "DEX", con: "CON", int: "INT", wis: "WIS", cha: "CHA"};
  const ABILITY_TR = {str: "Güç", dex: "Çeviklik", con: "Dayanıklılık", int: "Zekâ", wis: "Bilgelik", cha: "Karizma"};

  const SKILLS = {
    "Acrobatics": ["dex", "Denge, takla, dar kirişte yürüme, düşerken toparlanma ve tutuştan sıyrılma."],
    "Animal Handling": ["wis", "Hayvanı sakinleştirme, binek sürme, ürken atın ya da köpeğin niyetini sezme."],
    "Arcana": ["int", "Büyü, rün, büyülü eşya ve düzlemler hakkında bilgi; bir büyünün izini tanıma."],
    "Athletics": ["str", "Tırmanma, yüzme, zıplama, itme, yakalama ve kaba kuvvet gerektiren engelleri aşma."],
    "Deception": ["cha", "İkna edici yalan, kılık değiştirme, blöf ve dikkati başka yere çekme."],
    "History": ["int", "Krallıklar, savaşlar, eski hanedanlar ve unutulmuş olaylar hakkında bilgi."],
    "Insight": ["wis", "Birinin yalan söyleyip söylemediğini, gerçek niyetini ve ruh hâlini okuma."],
    "Intimidation": ["cha", "Tehdit, sert bakış ve varlığınla karşındakini geri adım atmaya zorlama."],
    "Investigation": ["int", "İpucu toplama, gizli bölmeyi bulma, belgeden ve izden sonuç çıkarma."],
    "Medicine": ["wis", "Yarayı sarma, ölmek üzere olanı dengeleme, hastalık ve zehir belirtilerini tanıma."],
    "Nature": ["int", "Bitkiler, hayvanlar, hava ve arazi hakkında bilgi; zehirli otu yenilebilirden ayırma."],
    "Perception": ["wis", "Görme, duyma ve koklamayla tehlikeyi, saklananı ya da tuzağı fark etme."],
    "Performance": ["cha", "Şarkı, hikâye, dans ya da oyunla kalabalığı etkileme ve oyalama."],
    "Persuasion": ["cha", "Nezaket, mantık ve dürüst pazarlıkla birini kendi tarafına çekme."],
    "Religion": ["int", "Tanrılar, ayinler, tarikatlar, kutsal semboller ve ölümsüzler hakkında bilgi."],
    "Sleight of Hand": ["dex", "Yankesicilik, el çabukluğu, bir şeyi gizlice yerleştirme ya da alma."],
    "Stealth": ["dex", "Sessizce gizlenme, fark edilmeden yaklaşma, gölgelerde kalma."],
    "Survival": ["wis", "İz sürme, yön bulma, av ve barınak bulma, vahşi doğada hayatta kalma."],
  };

  const CLASSES = {
    "Barbarian": ["Öfkeyle savaşan", "Öfkelenince (Rage) daha sert vurur, daha az hasar alır. Oynaması en kolaylardan.", ["str", "con"]],
    "Bard": ["Müzikle ve sözle büyü yapan", "Arkadaşlarına cesaret verir, insanları ikna eder, her işten biraz anlar.", ["cha", "dex"]],
    "Cleric": ["Tanrısının gücünü taşıyan rahip", "İyileştirir, korur, ölümsüzleri kovar. Büyü yaparken zırh da giyer.", ["wis", "con"]],
    "Druid": ["Doğanın büyücüsü", "Hayvana dönüşür; bitkilere, havaya ve hayvanlara söz geçirir.", ["wis", "con"]],
    "Fighter": ["Her silahın ustası", "Her zırhı giyer, dövüşte kendi canını toplar (Second Wind). Oynaması en kolaylardan.", ["str", "con"]],
    "Monk": ["Bedeni silahı olan keşiş", "Zırhsız ve hızlıdır, yumruk ve tekmeyle dövüşür.", ["dex", "wis"]],
    "Paladin": ["Yemin etmiş şövalye", "Ağır zırh giyer, sert vurur, dokunarak iyileştirir.", ["str", "cha"]],
    "Ranger": ["İz süren avcı", "Yay ve kılıç kullanır, doğada yolunu bulur, biraz büyü bilir.", ["dex", "wis"]],
    "Rogue": ["Hırsız, casus, kaçak", "Saklanır, fırsat bulunca tek darbede çok hasar verir (Sneak Attack). En çok skill onda.", ["dex", "int"]],
    "Sorcerer": ["Büyüyle doğmuş", "Az büyü bilir ama onları güçlendirip değiştirebilir.", ["cha", "con"]],
    "Warlock": ["Bir varlıkla anlaşma yapmış", "Büyüsünü güçlü bir varlıktan alır, uzaktan büyü atar (Eldritch Blast). Kısa molada gücü geri gelir.", ["cha", "con"]],
    "Wizard": ["Büyüyü kitaptan öğrenmiş", "En çok büyü onda. Bedeni zayıftır, geride durur.", ["int", "con"]],
  };

  const SPECIES = {
    "Dragonborn": ["Ejder soyundan gelen pullu halk", "Ağzından ateş, buz, asit gibi bir şey püskürtür (Breath Weapon) ve ondan az hasar alır."],
    "Dwarf": ["Taşın ve demirin halkı", "Zehre dayanıklıdır, karanlıkta görür, canı biraz fazladır."],
    "Elf": ["Uzun ömürlü, keskin duyulu halk", "Karanlıkta görür, uyuması gerekmez, soyuna göre küçük büyüler bilir."],
    "Gnome": ["Küçük, meraklı ve kurnaz halk", "Karanlıkta görür, aklını etkileyen büyülere iyi direnir."],
    "Goliath": ["Dağların iri, dev kanlı halkı", "Hızlı ve güçlüdür. Dev atasından bir güç alır; hangisi, aşağıda seçersin."],
    "Halfling": ["Küçük, cesur ve şanslı halk", "Zarda 1 gelirse yeniden atar (Luck)."],
    "Human": ["Her yerde yaşayan, hırslı halk", "Fazladan bir skill ve bir özel yetenek (origin feat) alır. Her class'a uyar."],
    "Orc": ["Dayanıklı ve kararlı halk", "Canı bitince bir kez ayakta kalır (Relentless Endurance)."],
    "Tiefling": ["Boynuzlu, kuyruklu halk", "Kanında başka bir âlemin izi var. Soyuna göre büyü bilir ve bir hasar türünden az etkilenir."],
  };

  const LINEAGES = {
    "Drow": "Karanlıkta en uzağı gören elfler. Havada ışıklar oynatır (Dancing Lights).",
    "High Elf": "Büyüyle büyümüş elfler. Bir küçük büyü (cantrip) bilir, sonra büyüyü sezer (Detect Magic).",
    "Wood Elf": "Orman elfleri. Daha hızlı yürür, küçük doğa büyüleri yapar (Druidcraft).",
    "Forest Gnome": "Küçük hayvanlarla konuşur, küçük bir görüntü ya da ses yaratır (Minor Illusion).",
    "Rock Gnome": "Mucit. Kurmalı oyuncaklar yapar, kırığı büyüyle onarır (Mending).",
    "Abyssal": "Zehirden az hasar alır, zehirli buhar püskürtür (Poison Spray).",
    "Chthonic": "Çürütücü büyüden az hasar alır, ölüm soğuğuyla dokunur (Chill Touch).",
    "Infernal": "Ateşten az hasar alır, ateş oku atar (Fire Bolt).",
    "Cloud's Jaunt": "Bulut devi soyu: kısa mesafe ışınlanma.",
    "Fire's Burn": "Ateş devi soyu: vuruşuna ateş hasarı ekler.",
    "Frost's Chill": "Buz devi soyu: vuruşuna soğuk hasar ekler, hedefi yavaşlatır.",
    "Hill's Tumble": "Tepe devi soyu: vurduğunu yere devirir.",
    "Stone's Endurance": "Taş devi soyu: gelen hasarı azaltır.",
    "Storm's Thunder": "Fırtına devi soyu: sana vurana gök gürültüsü hasarı.",
  };
  for (const [color, element] of [["Black", "Acid"], ["Blue", "Lightning"], ["Brass", "Fire"], ["Bronze", "Lightning"],
    ["Copper", "Acid"], ["Gold", "Fire"], ["Green", "Poison"], ["Red", "Fire"], ["Silver", "Cold"], ["White", "Cold"]]) {
    const tr = {Acid: "asit", Lightning: "şimşek", Fire: "ateş", Poison: "zehir", Cold: "soğuk"}[element];
    LINEAGES[color + " (" + element + ")"] = color + " ejder soyu: Breath Weapon " + tr + " püskürtür, " + tr + " hasarına dirençlisin.";
  }

  const FEATS = {
    "Alert": "Dövüşte sıran daha erken gelir; istersen sıranı bir yol arkadaşınla değişirsin.",
    "Magic Initiate (Cleric)": "Rahip büyülerinden iki küçük (cantrip), bir de güçlü büyü bilirsin.",
    "Magic Initiate (Druid)": "Doğa büyülerinden iki küçük (cantrip), bir de güçlü büyü bilirsin.",
    "Magic Initiate (Wizard)": "Büyücü büyülerinden iki küçük (cantrip), bir de güçlü büyü bilirsin.",
    "Savage Attacker": "Silahla vurunca hasar zarını iki kez atar, yükseğini alırsın. Her sırada bir kez.",
    "Skilled": "Fazladan üç skill seçersin.",
  };

  /* Background'ın verdiği alet ve class'ın verdiği eşya: adı kuraldan gelir, yanındaki söz ne olduğunu söyler. */
  const TOOLS = {
    "Calligrapher's Supplies": "kalem, mürekkep ve parşömen; düzgün belge yazarsın",
    "Thieves' Tools": "kilit açma ve tuzak bozma aletleri",
    "Gaming Set": "zar ve kart takımı",
    "Navigator's Tools": "denizde yön bulma aletleri",
    "Cartographer's Tools": "harita çizme aletleri",
    "Smith's Tools": "demir dövme ve onarma aletleri",
    "Musical Instrument": "çalmayı bildiğin bir çalgı",
    "Forgery Kit": "sahte belge ve mühür yapma takımı",
    "Carpenter's Tools": "marangoz aletleri",
    "Herbalism Kit": "ot toplama ve ilaç yapma takımı",
  };
  const GEAR = {
    "Leather Armor": "hafif deri zırh", "Studded Leather Armor": "çivili deri zırh", "Chain Shirt": "zincir örgü gömlek",
    "Chain Mail": "ağır zincir zırh", "Shield": "kalkan", "Robe": "cübbe",
    "Greataxe": "iki elli büyük balta", "Handaxe": "fırlatılabilen el baltası", "Dagger": "hançer", "Mace": "topuz",
    "Sickle": "orak", "Greatsword": "iki elli büyük kılıç", "Flail": "zincirli topuz", "Javelin": "atma mızrağı",
    "Scimitar": "eğri kılıç", "Shortsword": "kısa kılıç", "Longsword": "uzun kılıç", "Longbow": "uzun yay",
    "Shortbow": "kısa yay", "Spear": "mızrak", "Quarterstaff (Arcane Focus)": "büyü yaparken de kullandığın asa",
    "Arcane Focus": "büyü yaparken elinde tuttuğun kristal, asa ya da küre", "Druidic Focus": "doğa büyüsü yaparken tuttuğun dal ya da asa",
    "Holy Symbol": "tanrının simgesi; büyü yaparken tutarsın", "Spellbook": "büyülerinin yazılı olduğu kitap",
    "Explorer's Pack": "yol çantası: yatak, ip, meşale, yiyecek", "Musical Instrument": "çalmayı bildiğin bir çalgı",
    "Thieves' Tools": "kilit açma ve tuzak bozma aletleri",
  };
  /* "Leather Armor, 2 Dagger" → [["Leather Armor", "hafif deri zırh"], ["2 Dagger", "hançer"]] */
  const gearList = label => String(label || "").split(", ").map(name => [name, GEAR[name.replace(/^\d+ /, "")] || ""]);

  const BACKGROUNDS = {
    "Acolyte": "Bir tapınakta hizmet ettin; ayinleri, kutsal metinleri ve inananların dertlerini bilirsin.",
    "Criminal": "Yasaların dışında yaşadın; kilitleri, kaçış yollarını ve kimin susacağını bilirsin.",
    "Sage": "Yıllarını kitaplar ve hocalar arasında geçirdin; bilmediğini nerede arayacağını bilirsin.",
    "Soldier": "Bir orduda ya da muhafızlıkta savaştın; emir almayı, vermeyi ve korkuyu tanırsın.",
  };

  const SPELLS = {
    // Cantrips
    "Guidance": "Yol arkadaşının sıradaki denemesine 1d4 ekler.",
    "Light": "Bir nesne bir saat boyunca meşale gibi parlar.",
    "Mending": "Kırık bir nesneyi, yırtığı ya da kopuk zinciri onarır.",
    "Resistance": "Bir müttefik bir kez gelen hasardan 1d4 düşer.",
    "Sacred Flame": "Hedefin üstüne kutsal ateş iner; hedef kaçmaya çalışır (DEX save), 1d8 ışık hasarı.",
    "Spare the Dying": "Can çekişen birini uzaktan ölümden kurtarır; baygın kalır.",
    "Thaumaturgy": "Sesini gürleştirir, alevleri titretir, kapıları çarpar: küçük ilahi işaretler.",
    "Control Flames": "Küçük bir ateşi büyütür, söndürür ya da şekil verir.",
    "Druidcraft": "Havayı tahmin eder, çiçek açtırır, küçük doğa etkileri yaratır.",
    "Message": "Uzaktaki birine fısıltı gönderir, o da fısıltıyla cevap verir.",
    "Poison Spray": "Zehirli bir buhar püskürtür, 1d12 zehir hasarı.",
    "Produce Flame": "Avucunda ışık veren bir alev; fırlatınca 1d8 ateş hasarı.",
    "Shillelagh": "Sopan ya da asan büyüyle sertleşir, kas gücü yerine büyü gücünle vurursun.",
    "Starry Wisp": "Bir yıldız kıvılcımı fırlatır, 1d8 ışık hasarı; hedef görünmez kalamaz.",
    "Acid Splash": "Bir ya da iki yakın hedefe asit damlası, 1d6 asit hasarı.",
    "Chill Touch": "Mezar soğuğu bir el, 1d10 çürütme hasarı; hedef iyileşemez.",
    "Dancing Lights": "Havada dolaşan dört ışık ya da parlayan bir figür.",
    "Elementalism": "Rüzgâr, su, toprak ya da ateşle küçük etkiler yaratır.",
    "Fire Bolt": "Uzağa ateş oku, 1d10 ateş hasarı. Büyücünün temel saldırısı.",
    "Mage Hand": "Uzaktaki küçük nesneleri tutan hayalet bir el.",
    "Minor Illusion": "Kısa süreli bir ses ya da küçük bir görüntü yanılsaması.",
    "Prestidigitation": "Küçük numaralar: temizler, ısıtır, tat verir, işaret bırakır.",
    "Ray of Frost": "Soğuk ışın, 1d8 soğuk hasarı; hedefin hızı düşer.",
    "Shocking Grasp": "Dokunuşla şimşek, 1d8 şimşek hasarı; hedef karşılık veremez.",
    "True Strike": "Silah vuruşunu büyü gücünle yaparsın, ışıltılı bir isabet.",
    // Level 1
    "Bane": "Üç düşmanın saldırı ve kurtulma (save) zarlarından 1d4 düşer.",
    "Bless": "Üç yol arkadaşının saldırı ve kurtulma (save) zarlarına 1d4 eklenir.",
    "Command": "Tek kelimelik bir emir: dur, kaç, düş, yaklaş.",
    "Create or Destroy Water": "Su yaratır ya da yok eder; yangın söndürür, susuzluğa çare olur.",
    "Cure Wounds": "Dokunduğun birini 2d8 + yetenek kadar iyileştirir.",
    "Detect Evil and Good": "Yakındaki ölümsüz, şeytan, kutsal ya da kirletilmiş şeyleri sezer.",
    "Detect Magic": "Yakındaki büyüyü ve türünü görürsün.",
    "Detect Poison and Disease": "Zehri, hastalığı ve zehirli yaratıkları sezer.",
    "Guiding Bolt": "Işık oku, 4d6 ışık hasarı; sonraki saldırı avantajlı.",
    "Healing Word": "Uzaktan tek kelimeyle 2d4 + yetenek iyileştirme.",
    "Inflict Wounds": "Dokunuşla çürütücü güç, 2d10 çürütme hasarı.",
    "Protection from Evil and Good": "Birini ölümsüzlere, şeytanlara ve perilere karşı korur.",
    "Purify Food and Drink": "Yiyecek ve içeceği zehirden ve hastalıktan arındırır.",
    "Sanctuary": "Koruduğun kişiye saldırmak isteyen önce kendi iradesini yenmeli (WIS save).",
    "Shield of Faith": "Yol arkadaşını vurmak zorlaşır (Armor Class +2).",
    "Animal Friendship": "Bir hayvanı dost yapar.",
    "Charm Person": "Bir insansıyı sana karşı dostça davranmaya iter.",
    "Entangle": "Bitkiler bir alanı sarar, içindekileri yakalar.",
    "Faerie Fire": "Bir alandaki yaratıkları ışıkla boyar; görünmez kalamazlar, saldırılar avantajlı.",
    "Fog Cloud": "Görüşü kapatan kalın bir sis bulutu.",
    "Goodberry": "On büyülü meyve; her biri doyurur ve 1 can verir.",
    "Ice Knife": "Buz hançeri fırlatır, sonra patlayıp çevreye soğuk hasar saçar.",
    "Jump": "Bir yaratığın zıplama mesafesi üç katına çıkar.",
    "Longstrider": "Bir yaratığın hızı bir saat boyunca 10 fit artar.",
    "Speak with Animals": "Hayvanlarla konuşur, onları anlarsın.",
    "Thunderwave": "Gök gürültüsü dalgası, 2d8 gök gürültüsü hasarı; yakındakileri geri iter.",
    "Alarm": "Bir alana biri girerse seni uyaran görünmez bir alarm.",
    "Burning Hands": "Ellerinden alev yelpazesi, 3d6 ateş hasarı.",
    "Chromatic Orb": "Seçtiğin elementte bir küre, 3d8 hasar.",
    "Color Spray": "Göz kamaştıran renkler; yakındakiler kör olur.",
    "Comprehend Languages": "Bir saat boyunca her dili anlarsın.",
    "Disguise Self": "Kendini başka biri gibi gösterirsin.",
    "Expeditious Retreat": "Her sıranda fazladan koşarsın: hızla kaç ya da yetiş.",
    "False Life": "Kendine geçici can verirsin.",
    "Feather Fall": "Düşen yaratıklar tüy gibi yavaşlar.",
    "Find Familiar": "Sana yardım eden ruhani bir hayvan yoldaş çağırırsın.",
    "Floating Disk": "Yük taşıyan, seni izleyen yüzen bir disk.",
    "Grease": "Zemini kaygan yapar, üstündekiler düşer.",
    "Hideous Laughter": "Hedef kahkahalarla yere yığılır, bir süre bir şey yapamaz.",
    "Identify": "Büyülü bir eşyanın ne yaptığını öğrenirsin.",
    "Illusory Script": "Yalnız seçtiğin kişilerin okuyabildiği gizli yazı.",
    "Mage Armor": "Zırhsız birini görünmez bir zırh korur, vurmak zorlaşır.",
    "Magic Missile": "Asla ıskalamayan üç büyülü ok, her biri 1d4 + 1.",
    "Ray of Sickness": "Mide bulandırıcı ışın, 2d8 zehir hasarı; hedef zehirlenebilir.",
    "Shield": "Vuruşu son anda savuşturursun (o anlık Armor Class +5).",
    "Silent Image": "Sessiz, hareket ettirebildiğin bir görüntü yanılsaması.",
    "Sleep": "Yakındaki yaratıkları uykuya daldırır.",
    "Unseen Servant": "Basit işleri yapan görünmez bir hizmetkâr.",
  };

  /* LB35: no limit on peoples. SRD peoples are pickable as they are; every other
     people of the world is written by the player and borrows the rules of an SRD
     base (balance stays SRD 5.2.1, no third-party text). The presets are Vaelthar's
     own wording for familiar fantasy peoples. */
  const PEOPLES = [
    {name: "Yarı-elf", base: "elf", rarity: "Yaygın", about: "İki dünyanın çocuğu; ne insan sofrası ne elf ormanı tam yuvası."},
    {name: "Yarı-ork", base: "orc", rarity: "Yaygın", about: "Ork gücü ve insan hırsı; Korvath iskelelerinde sık görülür."},
    {name: "Kedi halkı", base: "elf", rarity: "Nadir", about: "Meraklı, çevik, kedi yüzlü gezginler; hikâye ve parlak şey toplarlar."},
    {name: "Kurt halkı", base: "orc", rarity: "Nadir", about: "Sürü sadakatiyle yaşayan, keskin burunlu avcılar."},
    {name: "Kuş halkı", base: "elf", rarity: "Nadir", about: "İnce kemikli, tüylü dağ insanları; yükseklerin rüzgârını bilirler."},
    {name: "Kertenkele halkı", base: "dragonborn", rarity: "Nadir", about: "Bataklıkların soğukkanlı, pratik avcıları; duygu yerine fayda konuşur."},
    {name: "Kaplumbağa halkı", base: "dwarf", rarity: "Nadir", about: "Sırtında evini taşıyan, sabırlı kıyı göçebeleri."},
    {name: "Goblin", base: "halfling", rarity: "Yaygın", about: "Küçük, hızlı ve kurnaz; büyük şehirlerin dar sokaklarının ustaları."},
    {name: "Kobold", base: "gnome", rarity: "Yaygın", about: "Küçük, pullu, tuzak ve tünel ustası ejder hayranları."},
    {name: "Hobgoblin", base: "human", rarity: "Yaygın", about: "Disiplinli, düzen seven savaşçı halk; söz ve rütbe onlar için kutsaldır."},
    {name: "İri goblin", base: "goliath", rarity: "Nadir", about: "Uzun kollu, sessiz adımlı, beklenmedik yerden çıkan iri goblinler."},
    {name: "Minotor", base: "goliath", rarity: "Nadir", about: "Boğa başlı, labirent gibi zihinli, öfkesi kadar onuru da güçlü."},
    {name: "Sentor", base: "goliath", rarity: "Çok nadir", about: "Yarı at yarı insan bozkır göçebeleri; hız ve özgürlük onların dinidir."},
    {name: "Satir", base: "halfling", rarity: "Nadir", about: "Keçi bacaklı, müzik ve şenlik düşkünü orman halkı."},
    {name: "Deniz halkı", base: "elf", rarity: "Nadir", about: "Derinlerden karaya çıkmış, solungaçlı ve tuz kokulu halk."},
    {name: "Mantar halkı", base: "gnome", rarity: "Çok nadir", about: "Yeraltında sporlarla düşünen, yavaş ve bilge varlıklar."},
    {name: "Yarı-dev", base: "goliath", rarity: "Nadir", about: "Dev kanı taşıyan, kapı eşiklerinde eğilmek zorunda kalanlar."},
    {name: "Işık-doğan", base: "tiefling", rarity: "Çok nadir", about: "Kanında göksel bir iz taşıyan; gözlerinde bazen ışık yanar."},
    {name: "Gölge-doğan", base: "tiefling", rarity: "Çok nadir", about: "Gölge düzleminin izini taşıyan, solgun ve sessiz soy."},
    {name: "Yüzsüz", base: "human", rarity: "Çok nadir", about: "Yüzünü değiştirebilen, kimliği bir maske gibi taşıyan halk."},
    {name: "Pirinç beden", base: "dwarf", rarity: "Çok nadir", about: "Savaş için dövülmüş, ruh kazanmış yapay beden."},
    {name: "Ağaç halkı", base: "gnome", rarity: "Çok nadir", about: "Yaşlı ormanların yavaş konuşan, kabuk tenli bekçileri."},
    {name: "Tavşan halkı", base: "halfling", rarity: "Nadir", about: "Uzun kulaklı, ürkek görünüp şaşırtıcı derecede cesur gezginler."},
    {name: "Yılan halkı", base: "tiefling", rarity: "Çok nadir", about: "Eski imparatorlukların pullu, soğuk gözlü mirasçıları."},
  ];

  /* Hazır karakterler (LB41). Değerler srd52.build_character ile test edilir
     (tests/test_lobby.py: PregenTests); JSON bloğu oradan okunur. */
  const PREGENS = /* PREGENS-JSON */[
   {
    "id": "brena",
    "title": "Brena Taşkalkan",
    "tag": "Dwarf Fighter · Soldier",
    "desc": "Ağır zırhlı ön saf. Sağlam, basit, ilk oyuna en rahat seçim.",
    "values": {
     "name": "Brena Taşkalkan",
     "homeland": "skarvheim",
     "species": "dwarf",
     "archetype": "fighter",
     "background": "soldier",
     "equipment": "heavy",
     "method": "standard_array",
     "bonus_mode": "2-1",
     "boost": "str",
     "minor": "con",
     "str": "15",
     "con": "14",
     "dex": "13",
     "wis": "12",
     "cha": "10",
     "int": "8",
     "class_skill_1": "perception",
     "class_skill_2": "survival"
    },
    "story": {
     "hook": "Bölüğüm Karanlık Geçit'te dağıldı; sancağımı geri almadan dönmeyeceğim.",
     "look": "Kısa kesilmiş kızıl saç, kalkanında üç çentik.",
     "personality": "Az konuşur, söz verdiyse tutar.",
     "ideal": "Kimse geride bırakılmaz.",
     "flaw": "Emir vermeyi sever, almayı sevmez."
    }
   },
   {
    "id": "mirel",
    "title": "Mirel Gölgeadım",
    "tag": "Halfling Rogue · Criminal",
    "desc": "Kilit, cep ve gölge ustası. Sneak Attack ile tek vuruşta büyük hasar.",
    "values": {
     "name": "Mirel Gölgeadım",
     "homeland": "mirzahar",
     "species": "halfling",
     "archetype": "rogue",
     "background": "criminal",
     "equipment": "rogue_leather",
     "method": "standard_array",
     "bonus_mode": "2-1",
     "boost": "dex",
     "minor": "con",
     "dex": "15",
     "con": "14",
     "wis": "13",
     "int": "12",
     "cha": "10",
     "str": "8",
     "class_skill_1": "acrobatics",
     "class_skill_2": "perception",
     "class_skill_3": "insight",
     "class_skill_4": "investigation"
    },
    "story": {
     "hook": "Sattığım mühürlü kutunun içinde ne olduğunu sonradan öğrendim; şimdi alıcı beni arıyor.",
     "look": "Hep gülümseyen, küçük, sayısız cepli bir pelerin.",
     "personality": "Her şeyi şakaya vurur, herkesi tartar.",
     "ideal": "Borç borçtur; ödenir.",
     "flaw": "Parlak bir şey görünce aklı gider."
    }
   },
   {
    "id": "grusk",
    "title": "Grusk Demirdiş",
    "tag": "Orc Barbarian · İskele Tayfası",
    "desc": "Rage ile savaşan iri liman işçisi. Darbe alır, darbe verir.",
    "values": {
     "name": "Grusk Demirdiş",
     "homeland": "drael",
     "species": "orc",
     "archetype": "barbarian",
     "background": "iskele_tayfasi",
     "equipment": "barbarian_greataxe",
     "method": "standard_array",
     "bonus_mode": "2-1",
     "boost": "str",
     "minor": "dex",
     "str": "15",
     "con": "14",
     "dex": "13",
     "wis": "12",
     "cha": "10",
     "int": "8",
     "class_skill_1": "athletics",
     "class_skill_2": "survival"
    },
    "story": {
     "hook": "Korvath iskelesinde ustabaşımı öldürenin yüzünü gördüm; o da beni gördü.",
     "look": "Dişlerinde demir kaplama, kollarında halat yanıkları.",
     "personality": "Gürültülü, cömert, çabuk öfkelenir.",
     "ideal": "Tayfa ailedir.",
     "flaw": "Önce vurur, sonra sorar."
    }
   },
   {
    "id": "sefa",
    "title": "Sefa Külyürek",
    "tag": "Tiefling Warlock · Mühür Sahtecisi",
    "desc": "Bir güçle pazarlık etmiş sahteci. Eldritch Blast ve keskin dil.",
    "values": {
     "name": "Sefa Külyürek",
     "homeland": "veradan",
     "species": "tiefling",
     "lineage": "infernal",
     "size": "Medium",
     "archetype": "warlock",
     "background": "muhur_sahtecisi",
     "equipment": "warlock_leather",
     "method": "standard_array",
     "bonus_mode": "2-1",
     "boost": "cha",
     "minor": "dex",
     "cha": "15",
     "con": "14",
     "dex": "13",
     "wis": "12",
     "int": "10",
     "str": "8",
     "class_skill_1": "arcana",
     "class_skill_2": "intimidation"
    },
    "story": {
     "hook": "Sahtesini yaptığım bir mühür gerçek bir kapıyı açtı; içeriden biri bana borçlu olduğumu söylüyor.",
     "look": "Kül rengi ten, uçları yanık boynuzlar, mürekkepli parmaklar.",
     "personality": "Kibar, ölçülü, her sözü pazarlık.",
     "ideal": "Özgürlük bedelini ödeyene aittir.",
     "flaw": "Pazarlığın sonunu hiç okumaz."
    }
   },
   {
    "id": "ilwen",
    "title": "Ilwen Sazgözü",
    "tag": "Wood Elf Ranger · İskele Tayfası",
    "desc": "Uzaktan vuran iz sürücü. Sessiz, sabırlı, yolu bilen.",
    "values": {
     "name": "Ilwen Sazgözü",
     "homeland": "caerwen",
     "species": "elf",
     "lineage": "wood",
     "archetype": "ranger",
     "background": "iskele_tayfasi",
     "equipment": "ranger_studded",
     "method": "standard_array",
     "bonus_mode": "2-1",
     "boost": "dex",
     "minor": "wis",
     "dex": "15",
     "wis": "14",
     "con": "13",
     "str": "12",
     "int": "10",
     "cha": "8",
     "species_skill": "survival",
     "class_skill_1": "animal_handling",
     "class_skill_2": "nature",
     "class_skill_3": "stealth"
    },
    "story": {
     "hook": "Sazlıkta bulduğum yaralı kuryenin son sözü benim adımdı.",
     "look": "Yeşil gözler, saçında örülü saz telleri.",
     "personality": "Dinler, sonra konuşur.",
     "ideal": "Doğa borcunu her zaman tahsil eder.",
     "flaw": "Şehirlerde kimseye güvenmez."
    }
   }
  ]/* /PREGENS-JSON */;

  const data = {ABILITY, ABILITY_TR, PREGENS, SKILLS, CLASSES, SPECIES, LINEAGES, FEATS, BACKGROUNDS, SPELLS, PEOPLES, TOOLS, gearList};
  if (typeof window !== "undefined") window.VAELTHAR_CREATOR_DATA = data;
  if (typeof module !== "undefined") module.exports = data;
})();
