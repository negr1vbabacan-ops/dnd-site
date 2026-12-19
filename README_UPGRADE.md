# Vaelthar — Gemini S+ Leap 01

Bu paket, `feat/kamikaze-v10` dalını V4 Dünya Rehberi, 12 Aylık Takvim, Doğal Türkçe Ekonomi/Emirler, S++ DM Kuralları ve Defter Arayüzü ile tek seferde ileri taşır:

1. `PROJECT/v4_world_lore.py` (Yeni): 360 günlük 12 aylık takvim (`Frostwake` → `Saltwind`, 4 bayram), oyuncu-güvenli (`visibility: player`) bölge/yerleşim rehberi (`Korvath`, `Draskeld`, `Aurelion`, `Stillgard`, `Halcyon`, `Saltholm`, `Hallwyn`, `Marrowfen`, `Hollowspire`), sıfır Velutan ve sıfır `DM_SECRETS`.
2. `PROJECT/v4_campaign.py`:
   - Salt-okunur `public_context()` (konum, açık söylentiler, `release_hashes` doğrulamalı `revealed` ipuçları, `closed_npcs`, `calendar_date`).
   - `day` takibi ve DM için `op == "day"` (1–360 gün ilerletme), `currency_text` ve `world_locations` projeksiyonu.
3. `PROJECT/dm_turn.py` & `PROJECT/ollama_dm.py`:
   - `TurnContext.v4_public_context` bağlantısı, kapalı NPC'lerin `local_dm()` içinde susturulması.
   - S++ DM kuralları: NPC sessiz kalma/işine dönme özgürlüğü ve oyuncuların yanlış teorilerini düzeltmeme.
4. `PROJECT/v4_turn.py`: Doğal Türkçe `match_order()` (`rest`, `rent`, `buy`, `pray`), `format_currency()` ve `spend()` yardımcıları.
5. `PROJECT/room-journal.js` & `PROJECT/tests/room-journal.test.cjs`:
   - Oyuncu ve DM defterinde `Takvim` gösterimi, DM'de `Gün +1` / `Gün +7` düğmeleri.
   - Oyuncu defterinde aranabilir `Dünya rehberi` bölümü (`pagehide` koruması korunarak).
6. `docs/Vaelthar_Dunya_Tasarimi_V4.md`: §16'daki `Pell, Aksel, Oswin, Livia` sızıntısı temizlendi.
7. `PROJECT/tests/test_v4_splus_upgrade.py`: 7 birim testi.
