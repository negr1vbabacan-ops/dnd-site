"""DM başvuru kaynağı: zorluk, durumlar, aksiyonlar, canavarlar, yolculuk, ışık, isimler.

Kural metni yalnız SRD 5.2.1'den (CC-BY-4.0, bkz. ``srd52.ATTRIBUTION``) özetlenir; telifli
kitap metni kopyalanmaz, her madde kısa ve kendi sözlerimizle yazılmıştır. Terimler İngilizce
kalır (Advantage, Prone, Concentration...). Canavar satırları SRD 5.2.1 stat block'larıyla karşılaştırılarak doğrulanmıştır (21.12); fark görürsen SRD kazanır.

İki tüketici vardır ve ikisi de **yalnız DM tarafını** besler:

* İnsan DM: ``reference()`` sunucuda ``/api/dm/reference`` ile yalnız DM kimliğine verilir,
  arayüzde ``room-reference.js`` arar ve gösterir. Oyuncu görünümüne hiçbir şey girmez.
* AI DM: ``ai_digest()`` istemin sabit kurallarına eklenen kısa, sayısız bir özettir; model
  durumların anlatıdaki sonucunu tutarlı kurar, DC veya zar yüzü söylemez (RULES zaten yasaklar).

Yalnız veri ve saf arama vardır: zar atmaz, veritabanına dokunmaz.
"""

from srd52 import ATTRIBUTION

# ---------------------------------------------------------------------------
# Zorluk dereceleri
# ---------------------------------------------------------------------------
#: Motorun kolay/orta/zor eşlemesi (KR13) bu merdivenin 10/15/20 basamağıdır.
DC_LADDER = (
    ("Very Easy", 5, "Neredeyse herkes başarır: açık kapıdan geçmek, bilinen bir yolu izlemek."),
    ("Easy", 10, "Eğitimsiz biri de çoğu zaman başarır: basit bir tırmanış, sıradan bir iz."),
    ("Medium", 15, "Masadaki en yaygın zorluk: yetenek ya da şans ister."),
    ("Hard", 20, "Eğitim ve uygun araç gerekir: kilitli bir kasa, fırtınalı suda yüzmek."),
    ("Very Hard", 25, "Ustalık gerekir: kapalı bir kasaba kapısını gözetlenirken zorlamak."),
    ("Nearly Impossible", 30, "Efsanevi başarı: yalnız uzman ve şanslı karakter başarır."),
)

XP_BY_CR = (
    ("0", 10, 2),
    ("1/8", 25, 2),
    ("1/4", 50, 2),
    ("1/2", 100, 2),
    ("1", 200, 2),
    ("2", 450, 2),
    ("3", 700, 2),
    ("4", 1100, 2),
    ("5", 1800, 3),
)

DAMAGE_SEVERITY = (
    ("Setback (aksilik)", "1d10", "2d10", "4d10", "10d10"),
    ("Dangerous (tehlikeli)", "2d10", "4d10", "10d10", "18d10"),
    ("Deadly (ölümcül)", "4d10", "10d10", "18d10", "24d10"),
)

# ---------------------------------------------------------------------------
# Durumlar (Conditions)
# ---------------------------------------------------------------------------
#: ``lines``: DM'in masada bakacağı etkiler. ``ai``: AI DM istemine giren tek cümlelik anlatı sonucu.
CONDITIONS = (
    {
        "id": "blinded",
        "name": "Blinded",
        "ai": "görmez; görüşe bağlı her şeyi kaçırır",
        "lines": [
            "Göremez; görmeye bağlı ability check'lerde otomatik başarısız olur.",
            "Ona yapılan attack roll'lar Advantage, onun attack roll'ları Disadvantage alır.",
        ],
    },
    {
        "id": "charmed",
        "name": "Charmed",
        "ai": "büyüleyene zarar veremez, onu dost bilir",
        "lines": [
            "Büyüleyene saldıramaz, ona zararlı yetenek ya da büyü yöneltemez.",
            "Büyüleyen, onunla sosyal etkileşim check'lerinde Advantage alır.",
        ],
    },
    {
        "id": "deafened",
        "name": "Deafened",
        "ai": "duymaz; işitmeye bağlı her şeyi kaçırır",
        "lines": ["Duyamaz; işitmeye bağlı ability check'lerde otomatik başarısız olur."],
    },
    {
        "id": "exhaustion",
        "name": "Exhaustion",
        "ai": "bitkindir; her seviye onu biraz daha yavaşlatır, altıncıda ölür",
        "lines": [
            "Kümülatif, 1–6 seviye. Her seviye tüm d20 Test'lerinden 2 düşer, Speed'den 5 ft düşer.",
            "6. seviyede karakter ölür.",
            "Long Rest bir seviye siler (yeterli yiyecek ve içecekle).",
        ],
    },
    {
        "id": "frightened",
        "name": "Frightened",
        "ai": "korkunun kaynağı görüşündeyken cesaretini yitirir ve ona yaklaşmaz",
        "lines": [
            "Korku kaynağı görüş hattındayken ability check ve attack roll'larda Disadvantage.",
            "Kaynağa isteyerek yaklaşamaz.",
        ],
    },
    {
        "id": "grappled",
        "name": "Grappled",
        "ai": "tutulmuştur; yerinden kımıldayamaz",
        "lines": [
            "Speed 0 olur, hiçbir bonustan yararlanamaz.",
            "Tutan dışındaki hedeflere attack roll'larda Disadvantage.",
            "Tutan hareket ederse onu sürükleyebilir (ek hareket maliyetiyle).",
            "Tutan Incapacitated olursa ya da etki alanından çıkarılırsa biter.",
        ],
    },
    {
        "id": "incapacitated",
        "name": "Incapacitated",
        "ai": "hiçbir şey yapamaz; konuşamaz, dikkati dağılmıştır",
        "lines": [
            "Action, Bonus Action ve Reaction kullanamaz.",
            "Concentration bozulur, konuşamaz.",
            "Sürprizde initiative'de Disadvantage.",
        ],
    },
    {
        "id": "invisible",
        "name": "Invisible",
        "ai": "görünmezdir; kim olduğu belli değildir, izi hâlâ aranabilir",
        "lines": [
            "Özel yardım olmadan görülemez; saklanmak için Heavily Obscured sayılır.",
            "Ona attack roll'lar Disadvantage, onun attack roll'ları Advantage alır.",
            "Initiative'de Advantage.",
        ],
    },
    {
        "id": "paralyzed",
        "name": "Paralyzed",
        "ai": "kıpırdayamaz, savunmasızdır",
        "lines": [
            "Incapacitated; Speed 0.",
            "Str ve Dex save'lerinde otomatik başarısız.",
            "Ona attack roll'lar Advantage alır; 5 ft içinden isabet Critical Hit olur.",
        ],
    },
    {
        "id": "petrified",
        "name": "Petrified",
        "ai": "taşa dönmüştür; hissetmez, yaşlanmaz",
        "lines": [
            "Taşa (ya da başka katı maddeye) dönüşür; ağırlığı on katına çıkar, yaşlanmaz.",
            "Incapacitated; Speed 0; Str ve Dex save'lerinde otomatik başarısız.",
            "Ona attack roll'lar Advantage alır; tüm hasara Resistance, Poison hasarına Immunity.",
            "Poisoned ve hastalık etkisini askıya alır (bitirmez).",
        ],
    },
    {
        "id": "poisoned",
        "name": "Poisoned",
        "ai": "midesi bulanır, elleri güvenilmezdir",
        "lines": ["Attack roll'larda ve ability check'lerde Disadvantage."],
    },
    {
        "id": "prone",
        "name": "Prone",
        "ai": "yerdedir; kalkmak çaba ister",
        "lines": [
            "Yalnız sürünebilir (her feet 1 ek feet) ya da ayağa kalkarak biter (Speed'in yarısı).",
            "Kendi attack roll'larında Disadvantage.",
            "Ona yapılan attack roll: saldıran 5 ft içindeyse Advantage, değilse Disadvantage.",
        ],
    },
    {
        "id": "restrained",
        "name": "Restrained",
        "ai": "bağlıdır; kıpırdayamaz ve kendini savunamaz",
        "lines": [
            "Speed 0.",
            "Ona attack roll'lar Advantage, onun attack roll'ları Disadvantage.",
            "Dex save'lerinde Disadvantage.",
        ],
    },
    {
        "id": "stunned",
        "name": "Stunned",
        "ai": "sersemlemiştir; ne yapacağını bilemez",
        "lines": ["Incapacitated; Str ve Dex save'lerinde otomatik başarısız.", "Ona attack roll'lar Advantage alır."],
    },
    {
        "id": "unconscious",
        "name": "Unconscious",
        "ai": "bilinçsizdir; çevresinden habersiz yere yığılmıştır",
        "lines": [
            "Incapacitated ve Prone; elindekini bırakır; Speed 0; çevresinden habersiz.",
            "Str ve Dex save'lerinde otomatik başarısız.",
            "Ona attack roll'lar Advantage alır; 5 ft içinden isabet Critical Hit olur.",
        ],
    },
)

# ---------------------------------------------------------------------------
# Death saves ve ölüm kuralları
# ---------------------------------------------------------------------------
DEATH_RULES = (
    "0 HP'ye düşen karakter Unconscious olur ve her turunun başında Death Saving Throw atar (d20, modifier yok).",
    "10 ya da üstü: 1 başarı. 9 ya da altı: 1 başarısızlık. Natural 20: 1 HP ile ayağa kalkar. Natural 1: 2 başarısızlık.",
    "3 başarı: Stable olur (zar atmaz, 0 HP'de kalır). 3 başarısızlık: ölür. Sayaç Stable ya da iyileşmeyle sıfırlanır.",
    "0 HP'deyken hasar alırsan 1 başarısızlık; Critical Hit ise 2 başarısızlık.",
    "0 HP'ye düşerken kalan hasar HP maximum'a eşit ya da büyükse karakter anında ölür (Instant Death).",
    "Stabilize etmek: 5 ft içinden Medicine check DC 10 (Action) ya da Spare the Dying. Stable karakter 1d4 saat sonra 1 HP ile uyanır.",
    "Herhangi bir iyileşme (ör. Healing Word) 0 HP'deki karakteri 1+ HP'ye döndürür; Prone ve Unconscious biter.",
    "Vaelthar: ölü karakter Long Rest ile dönmez (DX14); ölümü DM masada ilan eder, kayıt sunucuda kesinleşir.",
)

# ---------------------------------------------------------------------------
# Aksiyonlar
# ---------------------------------------------------------------------------
ACTIONS = (
    (
        "Attack",
        "Bir melee ya da ranged saldırı (ya da Unarmed Strike: hasar, Grapple veya Shove). Extra Attack varsa birden fazla.",
    ),
    ("Dash", "Bu tur Speed kadar ek hareket kazanırsın."),
    ("Disengage", "Turun geri kalanında hareketin Opportunity Attack tetiklemez."),
    (
        "Dodge",
        "Bir sonraki turuna dek, seni gören saldırganın attack roll'u Disadvantage alır; Dex save'lerinde Advantage.",
    ),
    ("Help", "Dostun bir ability check'inde ya da 5 ft içindeki bir düşmana karşı attack roll'unda Advantage kazanır."),
    ("Hide", "Dex (Stealth) check, DC 15; gizlenmek için Heavily Obscured ya da arkasında Cover gerekir."),
    (
        "Influence",
        "Bir canavarı ya da NPC'yi ikna etme ya da etkileme: Cha (Deception, Intimidation, Performance, Persuasion) ya da Wis (Animal Handling); DC'yi DM koyar.",
    ),
    (
        "Magic",
        "Spell yapmak (casting time 1 Action ise), bir magic item'ı kullanmak ya da özel bir yeteneği tetiklemek.",
    ),
    (
        "Ready",
        "Bir tetikleyici belirle; tetiklenince Reaction'ınla hazırladığın Action'ı yaparsın. Hazırlanan spell Concentration ister.",
    ),
    ("Search", "Wis check: Insight, Medicine, Perception ya da Survival ile bir şeyi fark etme, bulma."),
    ("Study", "Int check: Arcana, History, Investigation, Nature ya da Religion ile bilgiyi çözümleme."),
    (
        "Utilize",
        "Bir nesneyi kullanmak (kapıyı zorlamak, bir mekanizmayı çalıştırmak); çoğu nesne turda bir Free Interaction'a izin verir.",
    ),
)

ACTION_RULES = (
    "Her turda bir Action, bir Bonus Action (yalnız bir yetenek verirse), hareket ve bir serbest nesne etkileşimi vardır.",
    "Reaction turda bir kez, tetikleyiciyle kullanılır; Opportunity Attack: görebildiğin bir düşman Reach'inden çıkarsa Reaction ile bir melee saldırı.",
    "Advantage/Disadvantage: iki d20 at, yükseği ya da düşüğü al. Biri varsa diğeri iptal eder; sayısı önemsiz (yığılmaz).",
    "Unarmed Strike: Grapple ya da Shove için hedef Str ya da Dex save atar, DC = 8 + Str modifier + PB.",
    "Concentration: hasar alınca Con save, DC 10 ya da hasarın yarısı (hangisi büyükse, en çok 30). Incapacitated ya da ölüm bozar.",
    "Surprise: sürprizlenen initiative'de Disadvantage alır; sürprizde ayrı bir tur kaybı yoktur.",
    "Passive check: 10 + normal check modifier'ları (Advantage +5, Disadvantage −5).",
    "Short Rest ≥ 1 saat (Hit Die harcanır). Long Rest ≥ 8 saat, 24 saatte bir (HP ve kaynaklar yenilenir; KR12).",
)

# ---------------------------------------------------------------------------
# Cover, etki alanları
# ---------------------------------------------------------------------------
COVER = (
    (
        "Half Cover",
        "+2",
        "Yarı belden yüksek engel (alçak duvar, mobilya, başka bir yaratık).",
        "AC ve Dex save'lerine +2.",
    ),
    (
        "Three-Quarters Cover",
        "+5",
        "Kısmen kapalı (ızgara, kalın ağaç gövdesi, dar mazgal).",
        "AC ve Dex save'lerine +5.",
    ),
    ("Total Cover", "—", "Tamamen kapalı.", "Doğrudan hedef alınamaz; yalnız etki alanı büyüleri engel aşarsa vurur."),
)

AREAS = (
    ("Cone", "Köşeden açılır; her noktada genişlik, uzunluğa eşittir. Köşe etkilenmez (aksi söylenmedikçe)."),
    ("Cube", "Kenar uzunluğu belirtilir; bir yüzü kaynak noktasındadır. Kaynak kendini kapsamaz."),
    ("Cylinder", "Yarıçap ve yükseklik belirtilir; merkez bir noktadır (genelde yukarıdan aşağı)."),
    (
        "Emanation",
        "Yaratık ya da nesneden her yöne çıkar; onunla hareket eder. Kaynak kendini kapsamaz (aksi söylenmedikçe).",
    ),
    ("Line", "Genişlik ve uzunluk belirtilir (varsayılan 5 ft genişlik); kaynak noktadan düz bir çizgi."),
    ("Sphere", "Merkez bir noktadır, yarıçap belirtilir. Duvar köşesinde engellenir, serbestçe yayılmaz."),
)

AREA_RULES = (
    "Etki alanı kaynağından Total Cover ile ayrılmış yaratıkları etkilemez; kaynağı hattından görülemeyen nokta seçilemez.",
    "Büyük alanlarda ölçek: 5 ft = bir kare; 20 ft yarıçaplı Sphere = 4 kare yarıçap.",
)

# ---------------------------------------------------------------------------
# Yolculuk
# ---------------------------------------------------------------------------
TRAVEL_PACE = (
    ("Fast", "400 ft", "4 mi", "30 mi", "Passive Perception −5."),
    ("Normal", "300 ft", "3 mi", "24 mi", "—"),
    ("Slow", "200 ft", "2 mi", "18 mi", "Stealth kullanabilir."),
)

TRAVEL_RULES = (
    "Difficult Terrain: her feet 2 feet sayılır (yarı hız); yoğun orman, bataklık, derin kar, dik yamaç.",
    "Forced March: günde 8 saati aşan her saat için Con save, DC 10 + fazla saat sayısı; başarısızlık 1 Exhaustion.",
    "Binekli yolculuk günde 8 saat boyunca mount'un hızıyla gider; mount'a yük bindirmek hızını düşürür.",
    "Navigasyon: Wis (Survival) check; Fast pace'te DC artar, kötü hava ya da bilinmeyen arazide Disadvantage.",
    "Forage: Wis (Survival) DC 10 ile günlük yiyecek; Normal pace'te bir görev hakkı.",
    "Yiyecek: günde 1 libre (~0,45 kg); yarısıyla gün sayılır, ardışık gün yarısı 1 Exhaustion riskidir.",
    "Su: günde 1 galon (sıcak havada 2); yetersizse Con save DC 15, başarısızlık 1 Exhaustion.",
    "Ekip rolleri (isteğe bağlı): navigator, forager, scout, lookout. Rolsüz yol sakin; rol varsa DM zar ister.",
)

# ---------------------------------------------------------------------------
# Işık ve görüş, tehlikeler
# ---------------------------------------------------------------------------
LIGHT_LEVELS = (
    ("Bright Light", "Normal görüş."),
    ("Dim Light", "Lightly Obscured: bu alanda görmeye bağlı Wis (Perception) check'lerde Disadvantage."),
    ("Darkness", "Heavily Obscured: göremeyen yaratık gibi Blinded sayılır (Darkvision yoksa)."),
)

LIGHT_SOURCES = (
    ("Candle (mum)", "5 ft", "+5 ft", "1 saat"),
    ("Torch (meşale)", "20 ft", "+20 ft", "1 saat"),
    ("Lamp (kandil)", "15 ft", "+30 ft", "6 saat / pint yağ"),
    ("Hooded Lantern", "30 ft", "+30 ft", "6 saat / pint yağ"),
    ("Bullseye Lantern", "60 ft koni", "+60 ft", "6 saat / pint yağ"),
)

VISION = (
    (
        "Darkvision",
        "Belirtilen menzilde Darkness'ı Dim Light, Dim Light'ı Bright Light gibi görür (renk yok, gri tonlar).",
    ),
    ("Blindsight", "Görüşsüz, menzil içinde çevresini algılar."),
    ("Tremorsense", "Temas ettiği yüzeyden gelen titreşimi algılar; menzil içinde yerdeki yaratıkları bulur."),
    ("Truesight", "Karanlıkta, görünmezde, illüzyonlarda ve şekil değiştirmede gerçeği görür."),
)

HAZARDS = (
    ("Falling", "10 ft başına 1d6 Bludgeoning, en çok 20d6; karakter Prone düşer."),
    ("Suffocation", "Nefes tutma: 1 + Con modifier dakika (en az 30 sn). Süre bitince her tur 1 Exhaustion."),
    ("Fire/Acid (nesne etkisi)", "Setback/Dangerous/Deadly tablosundan hasar seç; seviyeye göre ölçeklenir."),
    ("Fiziksel hasar sınıfı", "Bkz. Damage Severity tablosu; tuzak ve çevre için DM hızlı karar aracı."),
)

# ---------------------------------------------------------------------------
# Canavarlar
# ---------------------------------------------------------------------------
#: ``xp`` SRD CR tablosundan; ``atk`` DM'in elinde doğrudan okuyacağı satırlar.
MONSTERS = (
    {
        "id": "commoner",
        "name": "Commoner",
        "type": "Small Humanoid",
        "cr": "0",
        "xp": 10,
        "ac": 10,
        "hp": "4 (1d8)",
        "speed": "30 ft",
        "abilities": "Str 10 Dex 10 Con 10 Int 10 Wis 10 Cha 10",
        "atk": ["Club +2, 5 ft, 1d4 Bludgeoning."],
        "traits": ["Training: DM'in seçtiği bir skill'de ability check'lerde Advantage."],
    },
    {
        "id": "giant-rat",
        "name": "Giant Rat",
        "type": "Small Beast",
        "cr": "1/8",
        "xp": 25,
        "ac": 13,
        "hp": "7 (2d6)",
        "speed": "30 ft, tırmanış 30 ft",
        "abilities": "Str 7 Dex 16 Con 11 Int 2 Wis 10 Cha 4",
        "atk": ["Bite +5, 5 ft, 1d4+3 Piercing."],
        "traits": [
            "Darkvision 60 ft. Pack Tactics: hedefin 5 ft içinde Incapacitated olmayan müttefik varsa saldırıda Advantage."
        ],
    },
    {
        "id": "bandit",
        "name": "Bandit",
        "type": "Small Humanoid",
        "cr": "1/8",
        "xp": 25,
        "ac": 12,
        "hp": "11 (2d8+2)",
        "speed": "30 ft",
        "abilities": "Str 11 Dex 12 Con 12 Int 10 Wis 10 Cha 10",
        "atk": ["Scimitar +3, 5 ft, 1d6+1 Slashing.", "Light Crossbow +3, 80/320 ft, 1d8+1 Piercing."],
        "traits": [],
    },
    {
        "id": "guard",
        "name": "Guard",
        "type": "Small Humanoid",
        "cr": "1/8",
        "xp": 25,
        "ac": 16,
        "hp": "11 (2d8+2)",
        "speed": "30 ft",
        "abilities": "Str 13 Dex 12 Con 12 Int 10 Wis 11 Cha 10",
        "atk": ["Spear +3, 5 ft ya da 20/60 ft, 1d6+1 Piercing."],
        "traits": ["Perception +2, Passive 12."],
    },
    {
        "id": "goblin-warrior",
        "name": "Goblin Warrior",
        "type": "Small Fey",
        "cr": "1/4",
        "xp": 50,
        "ac": 15,
        "hp": "10 (3d6)",
        "speed": "30 ft",
        "abilities": "Str 8 Dex 15 Con 10 Int 10 Wis 8 Cha 8",
        "atk": [
            "Scimitar +4, 5 ft, 1d6+2 Slashing (+1d4 Slashing, saldırı Advantage'lıysa).",
            "Shortbow +4, 80/320 ft, 1d6+2 Piercing (+1d4 Piercing, saldırı Advantage'lıysa).",
        ],
        "traits": ["Darkvision 60 ft. Stealth +6.", "Nimble Escape (Bonus Action): Disengage ya da Hide."],
    },
    {
        "id": "wolf",
        "name": "Wolf",
        "type": "Medium Beast",
        "cr": "1/4",
        "xp": 50,
        "ac": 12,
        "hp": "11 (2d8+2)",
        "speed": "40 ft",
        "abilities": "Str 14 Dex 15 Con 12 Int 3 Wis 12 Cha 6",
        "atk": ["Bite +4, 5 ft, 1d6+2 Piercing; Medium ya da küçük hedef Prone olur."],
        "traits": [
            "Pack Tactics: hedefin 5 ft içinde Incapacitated olmayan müttefik varsa Advantage.",
            "Darkvision 60 ft. Perception +5, Stealth +4.",
        ],
    },
    {
        "id": "skeleton",
        "name": "Skeleton",
        "type": "Medium Undead",
        "cr": "1/4",
        "xp": 50,
        "ac": 14,
        "hp": "13 (2d8+4)",
        "speed": "30 ft",
        "abilities": "Str 10 Dex 16 Con 15 Int 6 Wis 8 Cha 5",
        "atk": ["Shortsword +5, 5 ft, 1d6+3 Piercing.", "Shortbow +5, 80/320 ft, 1d6+3 Piercing."],
        "traits": [
            "Immunity: Poison, Exhaustion, Poisoned.",
            "Darkvision 60 ft.",
            "Vulnerability: Bludgeoning (SRD veri setinde alan yok; masa kuralı olarak tut).",
        ],
    },
    {
        "id": "zombie",
        "name": "Zombie",
        "type": "Medium Undead",
        "cr": "1/4",
        "xp": 50,
        "ac": 8,
        "hp": "15 (2d8+6)",
        "speed": "20 ft",
        "abilities": "Str 13 Dex 6 Con 16 Int 3 Wis 6 Cha 5",
        "atk": ["Slam +3, 5 ft, 1d8+1 Bludgeoning."],
        "traits": [
            "Immunity: Poison, Exhaustion, Poisoned.",
            "Darkvision 60 ft.",
            "Undead Fortitude: 0 HP'ye düşünce Con save (DC 5 + alınan hasar); Radiant ya da Critical Hit değilse başarıda 1 HP'de kalır.",
        ],
    },
    {
        "id": "brown-bear",
        "name": "Brown Bear",
        "type": "Large Beast",
        "cr": "1",
        "xp": 200,
        "ac": 11,
        "hp": "22 (3d10+6)",
        "speed": "40 ft, tırmanış 30 ft",
        "abilities": "Str 17 Dex 12 Con 15 Int 2 Wis 13 Cha 7",
        "atk": [
            "Multiattack: bir Bite + bir Claw.",
            "Bite +5, 5 ft, 1d8+3 Piercing.",
            "Claw +5, 5 ft, 1d4+3 Slashing; Large ya da küçük hedef Prone olur.",
        ],
        "traits": ["Darkvision 60 ft. Perception +3."],
    },
    {
        "id": "giant-spider",
        "name": "Giant Spider",
        "type": "Large Beast",
        "cr": "1",
        "xp": 200,
        "ac": 14,
        "hp": "26 (4d10+4)",
        "speed": "30 ft, tırmanış 30 ft",
        "abilities": "Str 14 Dex 16 Con 12 Int 2 Wis 11 Cha 4",
        "atk": [
            "Bite +5, 5 ft, 1d8+3 Piercing + 2d6 Poison.",
            "Web (Recharge 5–6): 60 ft içinde bir hedef, Dex save DC 13; başarısızlıkta Restrained (ağ yok edilene dek; ağ AC 10, HP 5, Fire'a Vulnerability, Poison/Psychic Immunity).",
        ],
        "traits": ["Spider Climb. Web Walker. Darkvision 60 ft. Perception +4, Stealth +7."],
    },
    {
        "id": "ogre",
        "name": "Ogre",
        "type": "Large Giant",
        "cr": "2",
        "xp": 450,
        "ac": 11,
        "hp": "68 (8d10+24)",
        "speed": "40 ft",
        "abilities": "Str 19 Dex 8 Con 16 Int 5 Wis 7 Cha 7",
        "atk": ["Greatclub +6, 5 ft, 2d8+4 Bludgeoning.", "Javelin +6, 5 ft ya da 30/120 ft, 2d6+4 Piercing."],
        "traits": ["Darkvision 60 ft."],
    },
    {
        "id": "owlbear",
        "name": "Owlbear",
        "type": "Large Monstrosity",
        "cr": "3",
        "xp": 700,
        "ac": 13,
        "hp": "59 (7d10+21)",
        "speed": "40 ft, tırmanış 40 ft",
        "abilities": "Str 20 Dex 12 Con 17 Int 3 Wis 12 Cha 7",
        "atk": ["Multiattack: iki Rend.", "Rend +7, 5 ft, 2d8+5 Slashing."],
        "traits": ["Darkvision 60 ft. Perception +5."],
    },
)

MONSTER_RULES = (
    "Canavar HP'si: sabit ortalamayı kullan (parantezdeki zar yalnız bir canavarı farklılaştırmak istersen).",
    "Hızlı canavar kurma: saldırı bonusu = PB + ability modifier; save DC = 8 + PB + modifier; PB CR 0–4'te +2, CR 5–8'de +3.",
    "Düşük seviye grup (2 oyuncu): aynı anda 1–3 CR ≤1/4 canavar ya da tek bir CR 1 canavar çoğu zaman tehlikeli ama adil.",
    "XP bütçesi için XP_BY_CR tablosunu kullan; tablolar SRD'nin hızlı rehberidir, hesap sunucuda yapılmaz.",
)

# ---------------------------------------------------------------------------
# İsim tabloları (Vaelthar'a özgü, tamamı özgün; kanondaki isimler kullanılmaz)
# ---------------------------------------------------------------------------
NAMES = {
    "given": (
        "Alwen",
        "Brenna",
        "Cadoc",
        "Dilys",
        "Edric",
        "Fenna",
        "Gareth",
        "Halwen",
        "Isolt",
        "Jorund",
        "Kestrel",
        "Liora",
        "Maren",
        "Nolwen",
        "Orsin",
        "Perrin",
        "Quillan",
        "Rhosyn",
        "Sedric",
        "Tamsin",
        "Ulric",
        "Vesper",
        "Wynn",
        "Yorick",
        "Zerra",
        "Anselm",
        "Bryn",
        "Corra",
        "Dagny",
        "Eira",
        "Garrow",
        "Hesper",
        "Ivo",
        "Kell",
        "Lenna",
        "Merrick",
    ),
    "surname": (
        "Ashgrove",
        "Bellwether",
        "Coldwater",
        "Duskmantle",
        "Emberfall",
        "Fenwick",
        "Greyholt",
        "Harrowby",
        "Ironbark",
        "Kestrelmoor",
        "Lowtide",
        "Marlowe",
        "Nightingale",
        "Oakhollow",
        "Pennyroyal",
        "Quillfeather",
        "Ravensmoor",
        "Saltmarsh",
        "Thistledown",
        "Underhill",
        "Vale",
        "Wolfsbane",
        "Yarrow",
        "Thornwick",
    ),
    "tavern": (
        "Kırık Kürek",
        "Üç Gece Feneri",
        "Sessiz Kurt",
        "Paslı Çan",
        "Dumanlı Tuz",
        "Yarım Ay Hanı",
        "Gri Kaz",
        "Taş Kemer",
        "Solgun Gül",
        "Son Fener",
        "Bakır Geyik",
        "Islak Bayrak",
        "Tuzlu Ördek",
        "Dokuz Çan",
        "Eğri Kapı",
    ),
    "place": ("Kuzey", "Güney", "Kül", "Tuz", "Sazlık", "Çan", "Kemik", "Gümüş", "Mor", "Taş", "Kırlangıç", "Köprü"),
    "place_end": (
        "geçidi",
        "köyü",
        "iskelesi",
        "kulesi",
        "vadisi",
        "ormanı",
        "çıkmazı",
        "pazarı",
        "bataklığı",
        "burnu",
    ),
    "epithet": (
        "Tek Gözlü",
        "Sessiz",
        "Demir Eldivenli",
        "Paslı",
        "Yol Bilen",
        "Üç Parmak",
        "Kül Saçlı",
        "Dişsiz",
        "Bildiğini Satan",
        "Borç Kovalayan",
        "Çan Çalan",
        "Hiç Gülmeyen",
    ),
}

NAME_LABELS = {
    "given": "Ad",
    "surname": "Soyadı",
    "tavern": "Han adı",
    "place": "Yer adı (ön)",
    "place_end": "Yer adı (son)",
    "epithet": "Lakap",
}

# ---------------------------------------------------------------------------
# Birleşik görünüm
# ---------------------------------------------------------------------------
SECTION_ORDER = ("dc", "conditions", "death", "actions", "cover", "areas", "travel", "light", "monsters", "names")


def _dc():
    return {
        "id": "dc",
        "title": "Zorluk dereceleri",
        "intro": "DC'yi sen koy; oyuncu zar atmadan önce kendini ilan et. Hayatta kalmayı bedelli kıl, imkânsızı zorlama.",
        "entries": [
            {
                "id": "dc-ladder",
                "title": "DC merdiveni",
                "table": {"head": ["Zorluk", "DC", "Ne zaman"], "rows": [[n, v, t] for n, v, t in DC_LADDER]},
                "lines": ["Vaelthar motoru kolay / orta / zor = 10 / 15 / 20 kullanır (KR13); oyuncu isteği DC 12."],
            },
            {
                "id": "dc-formulas",
                "title": "Formüller",
                "lines": [
                    "Ability check: d20 + modifier + (proficient ise PB) ≥ DC.",
                    "Save DC: 8 + PB + spellcasting ability modifier. Attack roll: d20 + modifier + PB ≥ AC.",
                    "Passive check: 10 + modifier'lar. Group check: yarıdan fazlası başarırsa grup başarır.",
                    "Contested check: iki taraf da check atar, yüksek olan kazanır; eşitlikte durum değişmez.",
                    "Natural 1/20 ability check'te özel değildir; yalnız attack roll'da vardır (KR07).",
                ],
            },
            {
                "id": "dc-xp",
                "title": "CR, XP ve PB",
                "table": {"head": ["CR", "XP", "PB"], "rows": [[c, x, "+" + str(p)] for c, x, p in XP_BY_CR]},
            },
            {
                "id": "dc-damage",
                "title": "Hızlı hasar (Damage Severity)",
                "table": {
                    "head": ["Şiddet", "Seviye 1–4", "5–10", "11–16", "17–20"],
                    "rows": [list(r) for r in DAMAGE_SEVERITY],
                },
                "lines": ["Tuzak, çevre ve düşme gibi stat block'u olmayan hasar için hızlı karar."],
            },
        ],
    }


def _conditions():
    return {
        "id": "conditions",
        "title": "Durumlar (Conditions)",
        "intro": "Süre ve kaynak yaratığın yeteneğinde yazar; durum sonlanınca etkisi kalmaz.",
        "entries": [{"id": "cond-" + c["id"], "title": c["name"], "lines": list(c["lines"])} for c in CONDITIONS],
    }


def _death():
    return {
        "id": "death",
        "title": "Death saves",
        "intro": "0 HP, Unconscious ve ölüm: tek yerde, sırayla.",
        "entries": [{"id": "death-rules", "title": "0 HP kuralları", "lines": list(DEATH_RULES)}],
    }


def _actions():
    return {
        "id": "actions",
        "title": "Aksiyonlar",
        "intro": "Tur yapısı ve yaygın hamleler.",
        "entries": [{"id": "act-" + name.lower(), "title": name, "lines": [text]} for name, text in ACTIONS]
        + [{"id": "act-rules", "title": "Tur kuralları", "lines": list(ACTION_RULES)}],
    }


def _cover():
    return {
        "id": "cover",
        "title": "Siper (Cover)",
        "intro": "Hedefle saldıran arasındaki en iyi engel sayılır; bonuslar toplanmaz.",
        "entries": [
            {
                "id": "cover-table",
                "title": "Siper türleri",
                "table": {"head": ["Tür", "Bonus", "Örnek", "Etki"], "rows": [list(r) for r in COVER]},
            }
        ],
    }


def _areas():
    return {
        "id": "areas",
        "title": "Etki alanları (Areas of Effect)",
        "intro": "Büyü ve nefes silahı alanları.",
        "entries": [{"id": "area-" + n.lower(), "title": n, "lines": [t]} for n, t in AREAS]
        + [{"id": "area-rules", "title": "Genel", "lines": list(AREA_RULES)}],
    }


def _travel():
    return {
        "id": "travel",
        "title": "Yolculuk",
        "intro": "Hız, zorlu arazi ve yiyecek.",
        "entries": [
            {
                "id": "travel-pace",
                "title": "Travel Pace",
                "table": {"head": ["Pace", "Dakika", "Saat", "Gün", "Etki"], "rows": [list(r) for r in TRAVEL_PACE]},
            },
            {"id": "travel-rules", "title": "Yol kuralları", "lines": list(TRAVEL_RULES)},
        ],
    }


def _light():
    return {
        "id": "light",
        "title": "Işık ve görüş",
        "intro": "Karanlıkta ne görünür; hangi kaynak ne kadar aydınlatır.",
        "entries": [
            {
                "id": "light-levels",
                "title": "Işık seviyeleri",
                "table": {"head": ["Seviye", "Etki"], "rows": [list(r) for r in LIGHT_LEVELS]},
            },
            {
                "id": "light-sources",
                "title": "Işık kaynakları",
                "table": {"head": ["Kaynak", "Bright", "Dim", "Süre"], "rows": [list(r) for r in LIGHT_SOURCES]},
            },
            {
                "id": "light-vision",
                "title": "Özel görüş",
                "table": {"head": ["Duyu", "Etki"], "rows": [list(r) for r in VISION]},
            },
            {
                "id": "light-hazards",
                "title": "Çevre tehlikeleri",
                "table": {"head": ["Tehlike", "Kural"], "rows": [list(r) for r in HAZARDS]},
            },
        ],
    }


def _monsters():
    entries = []
    for m in MONSTERS:
        lines = [m["abilities"], *m["atk"], *m["traits"]]
        entries.append(
            {
                "id": "mon-" + m["id"],
                "title": m["name"],
                "stats": {
                    "type": m["type"],
                    "cr": m["cr"],
                    "xp": m["xp"],
                    "ac": m["ac"],
                    "hp": m["hp"],
                    "speed": m["speed"],
                },
                "lines": lines,
            }
        )
    entries.append({"id": "mon-rules", "title": "Canavar kurma ve bütçe", "lines": list(MONSTER_RULES)})
    return {
        "id": "monsters",
        "title": "Canavar statları",
        "intro": "SRD 5.2.1 stat block'larından özetlenmiş sık kullanılan canavarlar (21.12'de SRD verisiyle karşılaştırıldı).",
        "entries": entries,
    }


def _names():
    entries = [
        {"id": "names-" + key, "title": NAME_LABELS[key], "names": list(values)} for key, values in NAMES.items()
    ]
    return {
        "id": "names",
        "title": "İsim tabloları",
        "intro": "Vaelthar'a özgü hızlı isimler; kanondaki kişilerin adlarını kullanmaz.",
        "entries": entries,
    }


_BUILDERS = {
    "dc": _dc,
    "conditions": _conditions,
    "death": _death,
    "actions": _actions,
    "cover": _cover,
    "areas": _areas,
    "travel": _travel,
    "light": _light,
    "monsters": _monsters,
    "names": _names,
}


def reference() -> dict:
    """Tüm başvuru, DM arayüzünün okuyacağı biçimde. Her çağrıda yeni kopya (çağıran değiştirebilir)."""
    return {"attribution": ATTRIBUTION, "sections": [_BUILDERS[key]() for key in SECTION_ORDER]}


def _flatten(entry: dict) -> str:
    parts = [entry["title"], *entry.get("lines", ())]
    for row in (entry.get("table") or {}).get("rows", ()):
        parts.extend(str(cell) for cell in row)
    parts.extend(str(value) for value in (entry.get("stats") or {}).values())
    parts.extend(entry.get("names", ()))
    return " ".join(parts).casefold()


def search(query: str, data: dict | None = None) -> list[dict]:
    """Boşlukla ayrılmış her sözcüğü içeren maddeler. Tüm sözcükler gerekir (AND), büyük/küçük harf yok sayılır."""
    terms = [term for term in (query or "").casefold().split() if term]
    if not terms:
        return []
    found = []
    for section in (data or reference())["sections"]:
        for entry in section["entries"]:
            haystack = _flatten(entry) + " " + section["title"].casefold()
            if all(term in haystack for term in terms):
                found.append({"section": section["id"], "id": entry["id"], "title": entry["title"]})
    return found


def ai_digest() -> str:
    """AI DM istemine giren kısa özet: durumların anlatıdaki sonucu. Sayı, zar ya da DC içermez."""
    states = "; ".join(f"{c['name']}: {c['ai']}" for c in CONDITIONS)
    return (
        " Kural hatırlatması (yalnız tutarlı anlatmak için; oyuncuya kural, sayı veya zar söyleme): "
        "bir yaratığa durum verilmişse anlatı bunu yansıtsın. " + states + ". "
        "Canı sıfıra inen oyuncu karakteri bilinçsizdir; ölüm ve kurtulma sonucunu sunucu belirler, anlatıcı kesinleştirmez. "
        "Siper, ışık ve zorlu arazi anlatıda hissedilsin ama bonusu ya da zorluğu sayıyla anılmasın. "
        "Kurallar arka planda tutarlı kalsın; oyuncuya oyun arayüzü, menü ya da hazır eylem listesi sunma. "
        "Oyuncunun hayal gücüyle bulduğu çözümü kurallara oturtup ciddiye al."
    )
