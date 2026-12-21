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
    "Barbarian": ["Öfkeyle savaşan ön saf savaşçısı", "Rage ile hasarı artırır, darbelere dayanır. STR ve CON ister. Yeni başlayana en kolay sınıflardan.", ["str", "con"]],
    "Bard": ["Söz, müzik ve büyüyle masayı yöneten", "İlham verir, büyü yapar, her konuda biraz bilir. CHA ister. Konuşmayı seven oyuncuya.", ["cha", "dex"]],
    "Cleric": ["Bir inancın kudretini taşıyan rahip", "İyileştirir, korur, ölümsüzleri kovar; zırhlı büyücü. WIS ister.", ["wis", "con"]],
    "Druid": ["Doğanın sesiyle büyü yapan", "Hayvan biçimine girer, bitki ve hava büyüleri yapar. WIS ister.", ["wis", "con"]],
    "Fighter": ["Her silahta usta asker", "En sağlam ve esnek savaşçı; Second Wind ile kendini toparlar. STR ya da DEX ister.", ["str", "con"]],
    "Monk": ["Bedenini silaha çeviren keşiş", "Hızlıdır, silahsız dövüşür, zırh giymez. DEX ve WIS ister.", ["dex", "wis"]],
    "Paladin": ["Yemine bağlı kutsal şövalye", "Ağır zırh, güçlü darbeler ve iyileştirme. STR ve CHA ister.", ["str", "cha"]],
    "Ranger": ["İz süren avcı ve sınır bekçisi", "Uzaktan ve yakından savaşır, doğa büyüleri yapar. DEX ve WIS ister.", ["dex", "wis"]],
    "Rogue": ["Gölgelerin ustası", "Sneak Attack ile tek darbede büyük hasar, en çok skill. DEX ister.", ["dex", "int"]],
    "Sorcerer": ["Büyüsü kanında olan", "Doğuştan büyü; az büyü bilir ama onları bükebilir. CHA ister.", ["cha", "con"]],
    "Warlock": ["Bir güçle pazarlık etmiş büyücü", "Eldritch Blast ve antlaşma yetenekleri; kısa dinlenmede güç toplar. CHA ister.", ["cha", "con"]],
    "Wizard": ["Kitaplardan büyü öğrenen bilgin", "En geniş büyü listesi, kırılgan beden. INT ister.", ["int", "con"]],
  };

  const SPECIES = {
    "Dragonborn": ["Ejder soyundan gelen pullu halk", "Breath Weapon ve soyunun elementine direnç. Gururlu, onura düşkün."],
    "Dwarf": ["Taşın ve demirin halkı", "Zehire dayanıklı, karanlıkta görür, ekstra can. İnatçı ve sadık."],
    "Elf": ["Uzun ömürlü, keskin duyulu halk", "Karanlıkta görür, uyumaz, büyüye yatkın. Lineage ile Drow, High ya da Wood Elf."],
    "Gnome": ["Meraklı, küçük ve kurnaz halk", "Büyüye karşı zihnen dirençli. Forest ya da Rock Gnome soyu."],
    "Goliath": ["Dağların iri, dev kanlı halkı", "Güçlü yapı ve dev atalarından gelen bir yetenek (soy seçimi)."],
    "Halfling": ["Küçük, cesur ve şanslı halk", "Luck ile kötü zarı yeniden atar, kalabalıkta kaybolur."],
    "Human": ["Her yerde bulunan, hırslı halk", "Ekstra skill ve ekstra origin feat. En esnek seçim."],
    "Orc": ["Dayanıklı ve kararlı halk", "Relentless Endurance ile düşmeyi bir kez reddeder, hızlı koşar."],
    "Tiefling": ["Kanında başka bir düzlemin izi olan", "Soyuna göre büyüler (Abyssal, Chthonic, Infernal) ve direnç."],
  };

  const LINEAGES = {
    "Drow": "Karanlığın elfleri: uzun karanlık görüşü, Dancing Lights ve sonra Faerie Fire.",
    "High Elf": "Büyü geleneğinin elfleri: bir wizard cantrip'i, sonra Detect Magic.",
    "Wood Elf": "Ormanın elfleri: daha hızlı yürür, Druidcraft ve sonra Longstrider.",
    "Forest Gnome": "Küçük hayvanlarla konuşur, Minor Illusion bilir.",
    "Rock Gnome": "Mucit: küçük saat işi oyuncaklar yapar, Mending ve Prestidigitation bilir.",
    "Abyssal": "Kaos soyu: zehire direnç, Poison Spray.",
    "Chthonic": "Ölüler diyarının soyu: necrotic direnç, Chill Touch.",
    "Infernal": "Cehennem soyu: ateşe direnç, Fire Bolt.",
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
    "Alert": "İnisiyatifte Proficiency Bonus kadar artı; sırayı bir yol arkadaşıyla değişebilirsin.",
    "Magic Initiate (Cleric)": "Cleric listesinden iki cantrip ve bir 1. seviye büyü.",
    "Magic Initiate (Druid)": "Druid listesinden iki cantrip ve bir 1. seviye büyü.",
    "Magic Initiate (Wizard)": "Wizard listesinden iki cantrip ve bir 1. seviye büyü.",
    "Savage Attacker": "Silah hasar zarını turda bir kez iki kez atıp yükseğini al.",
    "Skilled": "İstediğin üç skill ya da tool'da proficiency.",
  };

  const BACKGROUNDS = {
    "Acolyte": "Bir tapınakta hizmet ettin; ayinleri, kutsal metinleri ve inananların dertlerini bilirsin.",
    "Criminal": "Yasaların dışında yaşadın; kilitleri, kaçış yollarını ve kimin susacağını bilirsin.",
    "Sage": "Yıllarını kitaplar ve hocalar arasında geçirdin; bilmediğini nerede arayacağını bilirsin.",
    "Soldier": "Bir orduda ya da muhafızlıkta savaştın; emir almayı, vermeyi ve korkuyu tanırsın.",
  };

  const SPELLS = {
    // Cantrips
    "Guidance": "Bir müttefikin sonraki ability check'ine 1d4 ekler.",
    "Light": "Bir nesne bir saat boyunca meşale gibi parlar.",
    "Mending": "Kırık bir nesneyi, yırtığı ya da kopuk zinciri onarır.",
    "Resistance": "Bir müttefik bir kez gelen hasardan 1d4 düşer.",
    "Sacred Flame": "Hedefin üstüne kutsal ateş iner (Dex save), 1d8 radiant.",
    "Spare the Dying": "Ölüm zarları atan birini uzaktan dengeler.",
    "Thaumaturgy": "Sesini gürleştirir, alevleri titretir, kapıları çarpar: küçük ilahi işaretler.",
    "Control Flames": "Küçük bir ateşi büyütür, söndürür ya da şekil verir.",
    "Druidcraft": "Havayı tahmin eder, çiçek açtırır, küçük doğa etkileri yaratır.",
    "Message": "Uzaktaki birine fısıltı gönderir, o da fısıltıyla cevap verir.",
    "Poison Spray": "Zehirli bir buhar püskürtür, 1d12 poison.",
    "Produce Flame": "Avucunda ışık veren bir alev; fırlatınca 1d8 fire.",
    "Shillelagh": "Sopan ya da asan büyüyle güçlenir; vuruşta büyü yeteneğini kullanırsın.",
    "Starry Wisp": "Bir yıldız kıvılcımı fırlatır, 1d8 radiant; hedef görünmez kalamaz.",
    "Acid Splash": "Bir ya da iki yakın hedefe asit damlası, 1d6 acid.",
    "Chill Touch": "Mezar soğuğu bir el, 1d10 necrotic; hedef iyileşemez.",
    "Dancing Lights": "Havada dolaşan dört ışık ya da parlayan bir figür.",
    "Elementalism": "Rüzgâr, su, toprak ya da ateşle küçük etkiler yaratır.",
    "Fire Bolt": "Uzağa ateş oku, 1d10 fire. Büyücünün temel saldırısı.",
    "Mage Hand": "Uzaktaki küçük nesneleri tutan hayalet bir el.",
    "Minor Illusion": "Kısa süreli bir ses ya da küçük bir görüntü yanılsaması.",
    "Prestidigitation": "Küçük numaralar: temizler, ısıtır, tat verir, işaret bırakır.",
    "Ray of Frost": "Soğuk ışın, 1d8 cold; hedefin hızı düşer.",
    "Shocking Grasp": "Dokunuşla şimşek, 1d8 lightning; hedef karşılık veremez.",
    "True Strike": "Silah vuruşunu büyü gücünle yaparsın, ışıltılı bir isabet.",
    // Level 1
    "Bane": "Üç düşmanın saldırı ve save zarlarından 1d4 düşer.",
    "Bless": "Üç müttefikin saldırı ve save zarlarına 1d4 eklenir.",
    "Command": "Tek kelimelik bir emir: dur, kaç, düş, yaklaş.",
    "Create or Destroy Water": "Su yaratır ya da yok eder; yangın söndürür, susuzluğa çare olur.",
    "Cure Wounds": "Dokunduğun birini 2d8 + yetenek kadar iyileştirir.",
    "Detect Evil and Good": "Yakındaki ölümsüz, şeytan, kutsal ya da kirletilmiş şeyleri sezer.",
    "Detect Magic": "Yakındaki büyüyü ve okulunu görürsün.",
    "Detect Poison and Disease": "Zehri, hastalığı ve zehirli yaratıkları sezer.",
    "Guiding Bolt": "Işık oku, 4d6 radiant; sonraki saldırı avantajlı.",
    "Healing Word": "Uzaktan tek kelimeyle 2d4 + yetenek iyileştirme.",
    "Inflict Wounds": "Dokunuşla çürütücü güç, 2d10 necrotic.",
    "Protection from Evil and Good": "Birini ölümsüzlere, şeytanlara ve perilere karşı korur.",
    "Purify Food and Drink": "Yiyecek ve içeceği zehirden ve hastalıktan arındırır.",
    "Sanctuary": "Koruduğun kişiye saldırmak isteyen önce Wis save geçmeli.",
    "Shield of Faith": "Bir müttefikin Armor Class'ına +2.",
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
    "Thunderwave": "Gök gürültüsü dalgası, 2d8 thunder; yakındakileri geri iter.",
    "Alarm": "Bir alana biri girerse seni uyaran görünmez bir alarm.",
    "Burning Hands": "Ellerinden alev yelpazesi, 3d6 fire.",
    "Chromatic Orb": "Seçtiğin elementte bir küre, 3d8 hasar.",
    "Color Spray": "Göz kamaştıran renkler; yakındakiler kör olur.",
    "Comprehend Languages": "Bir saat boyunca her dili anlarsın.",
    "Disguise Self": "Kendini başka biri gibi gösterirsin.",
    "Expeditious Retreat": "Her turda Dash yapabilirsin: hızla kaç ya da yetiş.",
    "False Life": "Kendine geçici can verirsin.",
    "Feather Fall": "Düşen yaratıklar tüy gibi yavaşlar.",
    "Find Familiar": "Sana yardım eden ruhani bir hayvan yoldaş çağırırsın.",
    "Floating Disk": "Yük taşıyan, seni izleyen yüzen bir disk.",
    "Grease": "Zemini kaygan yapar, üstündekiler düşer.",
    "Hideous Laughter": "Hedef kahkahalarla yere yığılır, bir süre bir şey yapamaz.",
    "Identify": "Büyülü bir eşyanın ne yaptığını öğrenirsin.",
    "Illusory Script": "Yalnız seçtiğin kişilerin okuyabildiği gizli yazı.",
    "Mage Armor": "Zırhsız birinin Armor Class'ı 13 + DEX modifier olur.",
    "Magic Missile": "Asla ıskalamayan üç büyülü ok, her biri 1d4 + 1.",
    "Ray of Sickness": "Mide bulandırıcı ışın, 2d8 poison; hedef zehirlenebilir.",
    "Shield": "Tepki olarak Armor Class'a +5; vuruşu son anda savuşturursun.",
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

  /* Long-story step: questions that help a player who stares at an empty page. */
  const STORY_PROMPTS = [
    "Nerede doğdun, seni kim büyüttü?",
    "Hayatını ikiye bölen gün neydi?",
    "Kimi kaybettin ya da kimi geride bıraktın?",
    "Kime borçlusun, kim sana borçlu?",
    "Korvath'a, Veradan'a neden geldin?",
    "En büyük korkun ne, kimse bilmese de?",
    "Seni hâlâ gece uyandıran bir hata var mı?",
    "Bir gün neyi başarırsan huzur bulursun?",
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

  const data = {ABILITY, ABILITY_TR, PREGENS, SKILLS, CLASSES, SPECIES, LINEAGES, FEATS, BACKGROUNDS, SPELLS, PEOPLES, STORY_PROMPTS};
  if (typeof window !== "undefined") window.VAELTHAR_CREATOR_DATA = data;
  if (typeof module !== "undefined") module.exports = data;
})();
