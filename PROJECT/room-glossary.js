/* Oyunun sözlüğü: hiç D&D oynamamış birine her terimi bir iki cümleyle anlatır. İpuçları (room-tips.js),
   karakter kâğıdı ve eşyalar buradan okur. Terimin adı İngilizce kalır, açıklaması Türkçedir; metinler Vaelthar'ın
   kendi sözleridir. Skill, feat, soy ve büyü açıklamaları tek yerde, room-creator-data.js içindedir.
   Buraya yalnız herkesin bilebileceği kural yazılır: bulunan eşyanın gizli özelliği asla (goods.py). */
(() => {
  const ABILITIES = {
    STR: "Strength, güç. Kaldırma, itme, tırmanma ve ağır silahla vurma.",
    DEX: "Dexterity, çeviklik. Kaçma, gizlenme, denge, ok atma ve hafif silahla vurma.",
    CON: "Constitution, dayanıklılık. Canının ne kadar olduğunu ve zehre, yorgunluğa ne kadar dayandığını belirler.",
    INT: "Intelligence, zekâ. Hatırlama, ipucu birleştirme ve kitap bilgisi.",
    WIS: "Wisdom, bilgelik. Fark etme, sezme ve insan okuma.",
    CHA: "Charisma, karizma. İkna, yalan, tehdit ve sahneye çıkma.",
  };

  /** Metnin içinde geçince de işaretlenen kural sözleri. */
  const RULES = {
    "Advantage": "İki d20 atarsın, yükseği sayılır. İşler senin lehine demektir.",
    "Disadvantage": "İki d20 atarsın, düşüğü sayılır. İşler sana karşı demektir.",
    "Bonus action": "Sırandaki küçük ikinci hamle. Asıl hamlenin yanında yapılır, turda bir kezdir.",
    "Proficiency Bonus": "Ustalık bonusu: iyi bildiğin işlerin zarına eklenir. Level'ın yükseldikçe büyür.",
    "Armor Class": "Sana vurmanın ne kadar zor olduğu. Rakibin zarı bu sayıya ulaşamazsa darbe ıskalar.",
    "Channel Divinity": "İnancından gelen güç. Kullanım hakkı azdır, dinlenince döner.",
    "Focus Point": "Monk'un iç gücü. Özel hamlelerde harcanır, dinlenince döner.",
    "Long Rest": "Uzun dinlenme, bir gece uykusu. Can, spell slot ve kullanım hakları geri gelir.",
    "Short Rest": "Kısa dinlenme, yaklaşık bir saat soluklanma.",
    "spell slot": "Büyü yuvası, büyünün yakıtı. Cantrip dışındaki büyüler birer tane harcar; Long Rest ile döner.",
    "cantrip": "Küçük büyü. İstediğin kadar kullanırsın, spell slot harcamaz.",
    "save": "Saving throw, kurtulma zarı. Üstüne gelen bir tehlikeden (büyü, tuzak, zehir) sıyrılmak için atılır.",
  };

  const SHEET = {
    "Can": "Ayakta kalma gücün. 0'a inerse yere düşer, bayılırsın.",
    "Speed": "Dövüşte bir turda yürüyebildiğin mesafe. 30 ft yaklaşık 9 metredir.",
    "Proficiency": RULES["Proficiency Bonus"],
    "Spell slot": RULES["spell slot"],
    "Save": "Bu özellikte ustasın: buna bağlı kurtulma zarlarına (saving throw) Proficiency Bonus'unu eklersin.",
    "Level": "Deneyimin. Hikâyede önemli bir işi bitirince yükselir; canın ve güçlerin artar.",
    "Origin feat": "Geçmişinden gelen özel yetenek. Background'ınla birlikte gelir.",
    "Tool": "Kullanmayı bildiğin alet takımı. O işi yaparken zarına Proficiency Bonus'unu eklersin.",
    "Traits": "Halkından doğuştan gelen özellikler.",
    "Breath Weapon": "Ejder nefesi. Önündeki rakibe soyunun elementini püskürtürsün; kullanım hakkı Long Rest ile döner.",
    "Ideal": "Karakterinin inandığı şey. DM seni bununla sınayabilir.",
    "Flaw": "Karakterinin zayıf yanı. Başını derde sokar, hikâyeyi de güzelleştirir.",
    "Hook": "Karakterini bu maceraya çeken şey.",
    "Bond": "Karakterinin bir kişiyle bağı. DM bu kişiyi hikâyeye getirebilir.",
    "Secret": "Yalnız senin ve DM'in bildiği gerçek.",
    "Hasar": "Vurunca rakibin canından düşen miktar.",
    "Söylenen": "Satıcının ya da veren kişinin sözü. Doğru olmak zorunda değil.",
    "Gözüne çarpan": "Bakınca kendi gözünle gördüğün ayrıntı. Ne anlama geldiğini sen düşünürsün.",
    "Öğrendiğin": "Karakterinin artık kesin bildiği şey.",
  };

  const TRAITS = {
    "Draconic Ancestry": "Ejder atandan gelen soy. Nefesinin ve direncinin elementini belirler.",
    "Damage Resistance": "Soyunun elementinden gelen hasarın yarısını alırsın.",
    "Darkvision": "Karanlıkta görürsün: zifiri karanlık sana loş gelir, ama renkleri seçemezsin.",
    "Draconic Flight": "Level 5'te kısa süreliğine kanat açıp uçabilirsin.",
    "Dwarven Resilience": "Zehre dayanıklısın: zehir hasarının yarısını alırsın, zehirlenmeye karşı Advantage ile atarsın.",
    "Dwarven Toughness": "Her level için fazladan 1 canın olur.",
    "Stonecunning": "Taşa dokununca yakındaki titreşimleri hissedersin; duvarın ardında yürüyeni bile.",
    "Elven Lineage": "Elf soyundan gelen küçük büyüler ve yetenekler.",
    "Fey Ancestry": "Aklını büyüyle çelmek zordur: büyülenmeye karşı Advantage ile atarsın.",
    "Keen Senses": "Duyuların keskin. Insight, Perception ya da Survival'dan birini baştan bilirsin.",
    "Trance": "Uyumazsın; dört saatlik bir dalgınlık sana yeter. Büyüyle de uyutulamazsın.",
    "Gnomish Cunning": "Aklına ve iradene yönelen büyülere karşı Advantage ile atarsın.",
    "Gnomish Lineage": "Gnome soyundan gelen küçük büyüler.",
    "Giant Ancestry": "Dev atandan gelen, sınırlı sayıda kullandığın özel güç.",
    "Large Form": "Level 5'te kısa süreliğine devleşebilirsin.",
    "Powerful Build": "İri yapılısın: daha çok yük taşır, seni tutandan daha kolay kurtulursun.",
    "Brave": "Kolay korkmazsın: korkuya karşı Advantage ile atarsın.",
    "Halfling Nimbleness": "Senden iri birinin yanından, bacak arasından bile geçebilirsin.",
    "Luck": "d20'de 1 atarsan zarı bir kez yeniden atarsın.",
    "Naturally Stealthy": "Senden iri birinin arkasına saklanabilirsin.",
    "Resourceful": "Long Rest'ten Heroic Inspiration ile kalkarsın: bir zarı yeniden atma hakkı.",
    "Skillful": "Fazladan bir skill bilirsin.",
    "Versatile": "Fazladan bir origin feat alırsın.",
    "Adrenaline Rush": "Bonus action ile ileri atılır, bunu yapınca biraz geçici can kazanırsın.",
    "Relentless Endurance": "Canın 0'a inecekken bir kez 1 canla ayakta kalırsın; Long Rest ile döner.",
    "Fiendish Legacy": "Başka bir düzlemden gelen kanının mirası: soyuna göre bir hasar türüne direnç ve küçük büyüler.",
    "Otherworldly Presence": "Thaumaturgy bilirsin: sesini gürletir, alevleri titretir, kapıları çarparsın.",
  };

  const TOOLS = {
    "Calligrapher's Supplies": "Hat takımı: mürekkep, kalem, parşömen. Güzel yazı yazmak ve el yazısı tanımak için.",
    "Thieves' Tools": "Kilit açma takımı: ince demirler, törpü, küçük ayna. Kilit açmak ve tuzak bozmak için.",
    "Gaming Set": "Zar ya da kâğıt takımı. Oyun oynamak, hileyi sezmek ve masa başında laf almak için.",
    "Navigator's Tools": "Denizci aletleri: pusula, harita, cetvel. Yön ve konum bulmak için.",
    "Cartographer's Tools": "Haritacı takımı. Gezdiğin yeri çizmek ve eski haritayı okumak için.",
    "Smith's Tools": "Demirci takımı: çekiç, maşa, örs. Metal onarmak ve işçiliğini tanımak için.",
    "Musical Instrument": "Çalmayı bildiğin çalgı. Kalabalığı toplar, sofrada yer açar.",
    "Forgery Kit": "Sahtecilik takımı: mürekkep, mum, boş mühür. Belge ve mühür taklit etmek ya da sahtesini tanımak için.",
    "Carpenter's Tools": "Marangoz takımı: testere, keser, çivi. Tahta işleri, köprü, barikat ve kapı için.",
    "Herbalism Kit": "Ot takımı: torbalar, havan, küçük şişeler. Bitki tanımak ve basit ilaç hazırlamak için.",
  };

  /** Başlangıç donanımı ne işe yarar. Sıra önemlidir: ilk uyan okunur (asa, odaktan önce gelir). */
  const GEAR = [
    [/greatsword/i, "İki elle tutulan büyük kılıç. Ağırdır ama çok sert vurur."],
    [/longsword/i, "Uzun kılıç. Tek elle de iki elle de kullanılan sağlam bir savaş silahı."],
    [/shortsword/i, "Kısa kılıç. Hafiftir; güç yerine çeviklikle de kullanılır."],
    [/scimitar/i, "Kavisli, hafif kılıç. Güç yerine çeviklikle de kullanılır."],
    [/dagger/i, "Hançer. Hafiftir, saklanır, yakından saplanır ya da fırlatılır."],
    [/sickle/i, "Orak. Bir tarım aleti, zorda kalınca hafif bir silah."],
    [/greataxe/i, "İki elle tutulan büyük balta. En sert vuran silahlardan."],
    [/axe/i, "El baltası. Yakından vurur, istersen fırlatırsın."],
    [/mace/i, "Topuz. Tek elle vurulan, ucu ağır bir silah."],
    [/flail/i, "Döven. Sapına zincirle bağlı ağır bir başı vardır."],
    [/javelin/i, "Cirit. Uzaktaki rakibe fırlatmak için hafif mızrak."],
    [/spear/i, "Mızrak. Yakında saplanır, gerekirse fırlatılır."],
    [/bow/i, "Yay. Uzaktan ok atarsın; dibindeki rakibe karşı kullanması zordur."],
    [/staff/i, "Uzun asa. Hem yürürken destek ve basit bir silah, hem de büyü odağı: büyülerini bunun üzerinden yaparsın."],
    [/shield/i, "Kalkan. Bir elini kaplar, sana vurmayı zorlaştırır (Armor Class +2)."],
    [/studded/i, "Perçinli deri zırh. Hafiftir, hareketini kısıtlamaz."],
    [/chain mail/i, "Halka örgü ağır zırh. Çok iyi korur ama gürültülüdür, gizlenmeyi zorlaştırır."],
    [/chain/i, "Kumaşın altına giyilen halka örgü gömlek. Orta ağırlıkta zırh."],
    [/leather/i, "Deri zırh. Hafiftir, sessizdir, az korur."],
    [/robe/i, "Cübbe. Yalnız giysidir, korumaz."],
    [/tools/i, TOOLS["Thieves' Tools"]],
    [/holy symbol/i, "Kutsal sembol. İnancının işareti; büyülerini bunu tutarak ya da göstererek yaparsın."],
    [/druidic focus/i, "Büyü odağı: doğadan gelen bir dal ya da tılsım. Büyülerini bunu tutarak yaparsın, silah değildir."],
    [/focus/i, "Büyü odağı. Büyücü, büyü yaparken gücünü bu kristalden geçirir. Silah değildir, kendi başına bir şey yapmaz; ama elinden alınırsa bazı büyülerini yapamazsın."],
    [/spellbook/i, "Büyü kitabı. Bir wizard bildiği büyüleri buraya yazar ve her gün buradan hazırlanır. Kaybetme."],
    [/instrument/i, "Çalgı. Bir bard büyülerini de bununla yapar; çalınca kalabalık toplanır."],
    [/pack/i, "Yol çantası: battaniye, ip, kav, meşale, su tulumu ve birkaç günlük yiyecek."],
  ];
  const THINGS = {
    potion: "İyileştirme iksiri. İçince ya da yaralı birine içirince 2d4 + 2 can kazandırır, sonra biter.",
    purse: "Paran. Pazarlıkta ve alışverişte buradan düşer. 1 mark, 10 chime eder.",
    found: "Şimdilik gözünle gördüğün bu kadar. İncele, kullan ya da oyunda araştır; karakterin ne öğrenirse buraya yazılır.",
  };

  /** Savaş düğmeleri (room.html, name="action"). */
  const MOVES = {
    attack: "Elindeki silahla vurursun. d20 atarsın; toplam rakibin Armor Class'ına ulaşırsa isabet eder.",
    fire_bolt: "Uzaktan ateş atarsın, 1d10 hasar. Cantrip: spell slot harcamaz.",
    eldritch_blast: "Uzaktan büyülü bir ışın atarsın, 1d10 hasar. Cantrip: spell slot harcamaz.",
    divine_smite: "Vuruşun isabet ederse kutsal güçle 2d8 fazla hasar verir.",
    action_surge: "Bu sırada bir hamle daha yaparsın. Zor an için sakla.",
    cure_wounds: "Kendini ya da dibindeki arkadaşını iyileştirirsin. Bir spell slot harcar.",
    potion: "İksir içer ya da dibindeki arkadaşına içirirsin: 2d4 + 2 can. Bonus action'dır, ayrıca vurabilirsin.",
    breath_weapon: "Önündeki rakibe ejder nefesi püskürtürsün. Kullanım hakkı sınırlıdır.",
    shove: "Rakibi itip yere düşürmeye çalışırsın. Yerdeki rakibe yakından vurmak kolaydır.",
    dodge: "Kuraldaki adı Dodge. Bu tur saldırmaz, kendini korursun: sana vuran Disadvantage ile atar.",
    rage: "Öfkelenirsin: dövüş boyunca daha sert vurur, silah hasarının yarısını alırsın.",
    reckless: "Kendini açıp var gücünle vurursun: sen Advantage ile atarsın, ama sana da Advantage ile vurulur.",
    martial_arts: "Asıl hamlenin yanında bir yumruk daha atarsın.",
    flurry: "Bir Focus Point harcayıp arka arkaya iki yumruk atarsın.",
    sacred_weapon: "Silahını kutsarsın: dövüş boyunca isabet ettirmen kolaylaşır.",
    scorching_ray: "Üç ateş ışını atarsın, her biri ayrı isabet eder. 2. seviye spell slot harcar.",
    shatter: "Rakibin yanında gürültülü bir patlama: 3d8 hasar. 2. seviye spell slot harcar.",
    cure_wounds_2: "Cure Wounds'un güçlüsü: 4d8 iyileştirir. 2. seviye spell slot harcar.",
    second_wind: "Derin bir nefes alıp 1d10 + level kadar can toplarsın.",
    lay_on_hands: "Dokunarak kendini ya da arkadaşını iyileştirirsin. Can havuzun sınırlıdır.",
    hunters_mark: "Rakibi işaretlersin: ona her isabetin 1d6 fazla vurur.",
    bardic_inspiration: "Arkadaşını yüreklendirirsin: zarı tutmazsa 1d6 ekler.",
    divine_spark: "Rakibe kutsal bir ışık gönderirsin: 1d8 + Wisdom hasar.",
    preserve_life: "Yanındaki ağır yaralılara can dağıtırsın.",
    wild_shape: "Kurda dönüşürsün; ısırığın rakibi yere serebilir. Yeniden basınca kendi hâline dönersin.",
    innate_sorcery: "Büyün taşar: dövüş boyunca saldırı büyülerini Advantage ile atarsın.",
    quickened_spell: "Fire Bolt'u hızla atarsın; asıl hamlen sana kalır.",
    steady_aim: "Hiç kıpırdamadan nişan alırsın: bu sıradaki vuruşun Advantage alır.",
    magic_missile: "Üç büyülü ok, hiç ıskalamaz. Bir spell slot harcar.",
    guiding_bolt: "Işık oku, 4d6 hasar. Vurursan rakibe sonraki saldırı kolaylaşır. Bir spell slot harcar.",
    thunderwave: "Gök gürültüsü dalgası: dibindeki rakibe 2d8 hasar. Bir spell slot harcar.",
    hit_run: "Bir kez vurur, hemen ardından dövüşten çekilirsin. Cunning Action sayesinde rakip arkandan vuramaz.",
    help: "Rakibin dikkatini çekersin: arkadaşının sonraki vuruşu Advantage alır.",
    disengage: "Dikkatle çözülürsün: bu sırada uzaklaşırken rakip arkandan vuramaz.",
    retreat: "Dövüşü bırakıp uzaklaşırsın.",
    stand: "Yerden kalkarsın. Hareketinin yarısını harcar.",
    move: "Rakibe yaklaşır ya da ondan uzaklaşırsın. Dibinden ayrılırsan arkandan vurabilir.",
    death_save: "Baygınsın. d20 atarsın: 10 ve üstü başarı. Üç başarı hayatta tutar, üç başarısızlık öldürür.",
    end: "Hamlen bitti. Sıra ötekine geçer.",
  };

  const data = () => window.VAELTHAR_CREATOR_DATA || {};
  const own = (table, key) => (table && Object.hasOwn(table, key) ? table[key] : "");

  /** Bir terimin açıklaması; bilinmeyen terim boş döner ve ipucusuz kalır. */
  function find(term) {
    const name = String(term || "").trim();
    const { SKILLS, CLASSES, SPECIES, LINEAGES, FEATS, BACKGROUNDS, SPELLS } = data();
    const skill = own(SKILLS, name);
    if (skill) return skill[1] + " (" + skill[0].toUpperCase() + ")";
    const being = own(CLASSES, name) || own(SPECIES, name);
    if (being) return being[0] + ". " + being[1];
    for (const table of [ABILITIES, SHEET, RULES, TRAITS, TOOLS, FEATS, LINEAGES, BACKGROUNDS, SPELLS]) {
      const text = own(table, name);
      if (text) return text;
    }
    return "";
  }

  const useOf = name => (GEAR.find(([pattern]) => pattern.test(name)) || [])[1] || "";

  /** "2d6 + 3" gibi bir zarı sözle anlatır. */
  function dice(text) {
    const [, count, sides, sign, extra] = String(text).match(/^(\d+)d(\d+)(?:\s*([+−-])\s*(\d+))?$/) || [];
    if (!count) return "";
    const roll = (count === "1" ? "" : count + " tane ") + sides + " yüzlü zar atılır" + (count === "1" ? "" : ", toplanır");
    return roll + (extra ? (sign === "+" ? ", üstüne " + extra + " eklenir" : ", " + extra + " düşülür") : "") + ".";
  }

  /* Büyük küçük harf ayrımı yok: "Bonus action" ile "bonus action" aynı terimdir. Uzun ad kısa addan önce denenir. */
  const RULE_NAMES = Object.fromEntries(Object.keys(RULES).map(name => [name.toLowerCase(), name]));
  const IN_TEXT = new RegExp("\\b(?:(" + Object.keys(RULES).sort((a, b) => b.length - a.length).join("|") + ")|(\\d+d\\d+(?: [+−] \\d+)?))(?![\\p{L}\\d])", "giu");

  /** Metni parçalar: [yazı, açıklama]; açıklaması olmayan parça düz yazıdır. */
  function split(text) {
    const parts = [];
    let at = 0;
    for (const match of String(text).matchAll(IN_TEXT)) {
      if (match.index > at) parts.push([text.slice(at, match.index), ""]);
      parts.push([match[0], match[1] ? RULES[RULE_NAMES[match[1].toLowerCase()]] : dice(match[2])]);
      at = match.index + match[0].length;
    }
    if (at < String(text).length) parts.push([String(text).slice(at), ""]);
    return parts;
  }

  window.roomGlossary = { find, useOf, dice, split, THINGS, MOVES };
})();
