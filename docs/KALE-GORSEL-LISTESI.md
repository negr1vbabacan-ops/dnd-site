# Varnesk Kalesi · görsel listesi (Accio)

Oyunda şu an kendi 3B modellerimizden çizilmiş yer tutucular duruyor (`tools/render_castle_art.py`).
Accio'nun görseli **aynı dosya adıyla** `PROJECT/art/` içine konur; kodda değişiklik gerekmez.
Ardından `python tools/build_art_webp.py` çalışır.

## Teslim kuralları

- 16:9, **1920×1080** (daha büyükse küçültülür), JPG, kalite 85–90, 500 KB altı.
- Her görselden 3 deneme al, elle seç. Yazı, imza, filigran, çerçeve olmasın.
- **Sağ üçte bir sakin ve koyu** olmalı: konuşma sütunu orada durur. **Alt beşte bir** de sakin kalmalı.
- Oyuncu resmin içinde sağa sola bakar; kenarlarda da bakılacak bir şey olsun.
- Tablodaki yer (soldan %, üstten %) önemlidir: o noktada ekranda bir ad yazar. Yeri değişirse
  `PROJECT/WORLDS/vaelthar/VISIONS.json` içindeki `x` ve `y` düzeltilir.
- Referans oyunların ekran görüntüsünü girdi olarak yükleme; yalnız aşağıdaki metni kullan.

Bütün promptların başına bu paragraf gelir:

```
Dark fantasy oil painting, visible brushwork, grounded and believable, lived-in medieval place at night, one warm fire light against cold blue moonlight, strong rim light and drifting haze, deep blacks, restrained saturation, cinematic 16:9 wide shot from eye height. The whole frame stays readable, only the bottom fifth is calm. No text, no letters, no signature, no watermark, no magic glow, no lens flare, no border, no modern objects.
```

## 1. Beş yer (zorunlu)

| Dosya | Yer | Ekranda ad yazan noktalar |
|---|---|---|
| `scene-kale-avlu.jpg` | İç avlu | **geldi (Accio, 23.12)**: ışıklı kapı 13, 44 · anahtarlı kadın 31, 61 · darağacı 50, 40 · satıcı 65, 60 · sura çıkan basamaklar 75, 41 |
| `scene-kale-salon.jpg` | Büyük salon | alçak kapı 42, 54 · ocak başındaki kadın 54, 53 · ocak 57, 60 |
| `scene-kale-sur.jpg` | Sur yolu | kırmızı pelerinli şövalye 41, 44 · mangal 65, 55 · inen basamaklar 84, 80 |
| `scene-kale-merdiven.jpg` | Servis merdiveni | dipteki ışık 49, 46 · ışığın önündeki nöbetçi 49, 54 |
| `scene-kale-zindan.jpg` | Zindan | parmaklığın ardındaki adam 43, 52 · merdiven 9, 57 · fener 78, 62 |

**Avlu**
```
Rain-soaked inner courtyard of a poor stone castle. In the middle a half-built wooden gallows with one hooded carpenter working on it. Patched sackcloth refugee tents along the walls, a small cooking fire before one tent. On the left a doorway glowing with firelight between two torches. In the back wall a lowered iron portcullis, beside it a woman with a large ring of keys. On the right worn stone steps climb to the battlements. Wet flagstones reflect the torches.
```
**Salon**
```
Long great hall turned into a refugee shelter. About sixty people sleep in rows on straw under thin blankets, overturned tables block the wind. A huge hearth with a low fire at the back, a woman in an apron stirs an iron cauldron in front of it. Immediately left of the hearth a low arched service door stands ajar with faint light behind it. Tall glassless windows on the left let in pale moonlight. Heavy roof beams.
```
**Sur**
```
Narrow battlement walkway in wind and slanting rain. A tall knight in a faded red cloak and dented steel pauldrons stands at the crenels with his back to us, hands on the stone, sword still sheathed. Behind him an iron brazier with embers. A round tower at the end of the walk. Beyond the wall a black valley with a few distant chimneys, a thin dirty red line of dawn far on the left horizon.
```
**Merdiven**
```
Steep narrow vaulted service stair going down, seen from the top. Steps worn hollow in the middle. A niche with three candle stubs on the left wall. At the bottom an ember-lit landing, and against that light the dark silhouette of a guard sitting on a step, throwing bone dice.
```
**Zindan**
```
Low stone dungeon. One arched cell with heavy iron bars fills the centre left. Behind the bars a thin clerk sits on straw with his knees drawn up, setting seven pebbles in a row. Cold moonlight falls on him from a small high window. A lantern on a barrel in front of the cell on the right. Stairs lead up at the far left edge.
```

## 2. Üç karşılaşma (zorunlu; kişi ekranı doldurur)

Kişi solda, resmin soldan %15–50 arasındadır. Yüzü yarı gölgede kalır; arkadan ışık alır. Yer belli olmaz, çünkü aynı resim kalenin birkaç yerinde kullanılır.

| Dosya | Kim |
|---|---|
| `scene-kale-devriye.jpg` | İki asker, öndeki feneri yüzünüze tutuyor |
| `scene-kale-cocuk.jpg` | Pelerininizin ucunu çeken beş altı yaşında kız |
| `scene-kale-kardes.jpg` | Kucağında katlanmış, bir kolu ıslak beyaz gömlek taşıyan genç kadın |

**Devriye**
```
Close view. Two castle soldiers have just come around a dark stone corner. The older one on the left raises a lantern toward the viewer, his face half in shadow. Behind him a very young soldier looks away.
```
**Çocuk**
```
Seen from an adult's eye height, looking slightly down. A small refugee girl in an oversized brown cloak tugs the hem of the viewer's cloak, whose dark edge enters from the right. She holds a bitten crust of bread and looks up with a serious face. Firelight behind her.
```
**Kardeş**
```
Waist-up view of a young woman in a dark blue cloak standing in a stone passage, holding a neatly folded white linen shirt to her chest. One wet sleeve hangs down and drips. Tired eyes, no tears. Warm light behind her, cold rim light on her hood.
```

## 3. Yüzler (isteğe bağlı; repliğin yanında durur)

Dikey, **640×800**, omuzdan yukarı, koyu düz zemin. Dosya gelene kadar yalnız ad yazar.

| Dosya | Kişi |
|---|---|
| `npc-companion_ansel.jpg` | Borçsuz Ansel: ellisinde şövalye, kısa kır sakal, solmuş kırmızı pelerin, parmağında düz demir yüzük. Gururlu değil, yorgun. |
| `npc-guard_tilda.jpg` | Anahtarcı Tilda: kırklarında, saçı sıkı toplanmış, belinde anahtar halkası, sayı sayar gibi bakan gözler |
| `npc-worker_soup.jpg` | Çorbacı: altmışında, kolları sıvalı, yüzü ocağın ışığında |
| `npc-opponent_sentry.jpg` | Nöbetçi, lakabı Çift Altı: otuzunda, burnu kırılıp yanlış kaynamış, avucunda iki kemik zar |
