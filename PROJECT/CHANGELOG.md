# Değişiklik kaydı



## 2026-12-22 · Düşman can çubuğu ve keşfedilen envanter

- **Can çubuğu** (`room-foe.js`): savaşta rakibin adıyla durur; sayı ve yüzde yok. Kaybedilen parça beyaz kalıp erir, büyük vuruşta sarsılır, ağır yarada çatlar, rakip düşünce kaybolur. Zar havadayken oynamaz.
- Sunucu gerçek canı göndermez: `rules.foe_health` beş kademeden birini verir (`rules_room.health_step`). Her kademeye birden çok can değeri düşer.
- **Hata:** alınan eşya, sayfa yenilenene kadar envanterde görünmüyordu (`renderParty` yalnız parti değişince çiziyordu). Özel sahnede de kayboluyordu. İkisi de düzeldi.
- **Envanter** (`room-pack.js`): yuvalar ve seçilen eşyanın kartı. Yalnız üzerindekiler görünür; biten iksir ve büyü yuvası satırı kalktı (büyü yuvası karakter kâğıdında).
- **Keşif:** eşya artık satıcının iddiasıyla değil, görünen hâliyle adlandırılır ("Pas rengi bıçak"); asıl adı incelenince ya da kullanılınca yazılır. Gözüne çarpan ayrıntı kartta kalır. "İncele" ve "Kullan" cümleyi masaya söyler.
- **Bulunan eşya:** yere düşen rakibin üstü aranabilir; altı açılışın her birinde ayrı, gizli özelliği olan bir eşya çıkar (`WARES.json`, `foe_of`).
- Test: `test_foe_health.py`, `test_goods.py`, `room-pack.test.cjs`. Doğrulanmadı: gerçek telefon, gerçek DM modeli.
