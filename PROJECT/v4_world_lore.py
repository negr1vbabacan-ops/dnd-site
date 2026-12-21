"""Player-safe Vaelthar world lore, 12-month calendar, and public gazetteer.

Strictly visibility: player. Zero DM_SECRETS, zero Velutan names.
"""

# KN01 / DX01: yıllar Büyük Kırılma'dan sayılır (KS = Kırılma Sonrası).
# Günümüz 1328 KS; Solan Taçlar Çağı 1247'de başladı, 1328 onun 82. yılıdır.
ERA_NAME = "Solan Taçlar Çağı"
ERA_START_YEAR = 1247
BASE_YEAR = 1328
YEAR_SUFFIX = "KS"

MONTHS = (
    {"index": 1, "name": "Frostwake", "season": "Kış", "days": 30},
    {"index": 2, "name": "Deephearth", "season": "Kış", "days": 30, "festival": "Longquiet (15–21)"},
    {"index": 3, "name": "Ashchill", "season": "Kış", "days": 30},
    {"index": 4, "name": "Thawmark", "season": "İlkbahar", "days": 30},
    {"index": 5, "name": "Seedturn", "season": "İlkbahar", "days": 30, "festival": "Sealfast (10–12)"},
    {"index": 6, "name": "Rainveil", "season": "İlkbahar", "days": 30},
    {"index": 7, "name": "Highbell", "season": "Yaz", "days": 30},
    {"index": 8, "name": "Sunbrand", "season": "Yaz", "days": 30, "festival": "Tollrest (15)"},
    {"index": 9, "name": "Dustreach", "season": "Yaz", "days": 30},
    {"index": 10, "name": "Reapfall", "season": "Sonbahar", "days": 30},
    {"index": 11, "name": "Mistward", "season": "Sonbahar", "days": 30, "festival": "Hollowtide (20)"},
    {"index": 12, "name": "Saltwind", "season": "Sonbahar", "days": 30},
)

FESTIVALS = (
    {
        "name": "Longquiet",
        "season": "Kış",
        "month": "Deephearth",
        "place": "Stillgard · Cevap Bekleyenler",
        "summary": "Yedi gün sessizlik ve oruç; Kesikler karşı gösteri yapar.",
    },
    {
        "name": "Sealfast",
        "season": "İlkbahar",
        "month": "Seedturn",
        "place": "Aurelion · Soy Tanıkları",
        "summary": "Yıllık tasdik; tüm kayıtlar yenilenir; kuyruklar, rüşvet ve sahte belgeler artar.",
    },
    {
        "name": "Tollrest",
        "season": "Yaz",
        "month": "Sunbrand",
        "place": "Korvath",
        "summary": "Bir gün çanlar susar, kapılar ücretsiz açılır; Crest ve Sump birbirine şaka yapar.",
    },
    {
        "name": "Hollowtide",
        "season": "Sonbahar",
        "month": "Mistward",
        "place": "Threnn · Ölü Taşıyıcıları",
        "summary": "Ölüler gecesi; taşıyıcı tabusu o gece gevşer ve taşıyıcılara yemek verilir.",
    },
)

PUBLIC_LOCATIONS = (
    {
        "id": "loc_korvath",
        "name": "Korvath",
        "region": "Veradan",
        "visibility": "player",
        "summary": "Yüksek Crest ile sisli alt Slips/Sump arasında asılı, çanlarıyla ünlü geçiş kenti.",
    },
    {
        "id": "loc_draskeld",
        "name": "Draskeld",
        "region": "Wetholt Sırtı",
        "visibility": "player",
        "summary": "Sözleşmeli asker loncasının yağmurlu sırttaki taş kalesi; imzası yağmur ve zincir halkaları.",
    },
    {
        "id": "loc_aurelion",
        "name": "Aurelion",
        "region": "Veradan",
        "visibility": "player",
        "summary": "Soy Tanıkları arşivlerinin ve yıllık Sealfast tasdiklerinin beyaz taşlı merkezi.",
    },
    {
        "id": "loc_stillgard",
        "name": "Stillgard",
        "region": "Skarvheim",
        "visibility": "player",
        "summary": "Cevap Bekleyenler manastırı; kışın Longquiet sessizliğine bürünür.",
    },
    {
        "id": "loc_halcyon",
        "name": "Astravel · Halcyon Collegium",
        "region": "Asterion",
        "visibility": "player",
        "summary": "Asterion'un merkezi Astravel'de, Collegium kürsülerinin ve kayıtlı büyü araştırmalarının yapıldığı akademi.",
    },
    {
        "id": "loc_saltholm",
        "name": "Saltholm",
        "region": "Veradan",
        "visibility": "player",
        "summary": "Korvath'a dört saatlik yolda, Tuz Ortaklığı'nın vinç kuleleri ve tuz ocaklarıyla çevrili sert işçi yerleşimi.",
    },
    {
        "id": "loc_hallwyn",
        "name": "Hallwyn Manastırı",
        "region": "Veradan",
        "visibility": "player",
        "summary": "Korvath'a yarım günlük yolda, ölmek üzere olanları ve yolcuyu kabul eden eski manastır.",
    },
    {
        "id": "loc_marrowfen",
        "name": "Marrowfen",
        "region": "Veradan",
        "visibility": "player",
        "summary": "Korvath'a bir günlük yolda, sazlık geçitleri ve sisli iskeleleriyle bilinen bataklık kıyısı balıkçı ve kömürcü köyü.",
    },
    {
        "id": "loc_hollowspire",
        "name": "Hollowspire",
        "region": "Drael",
        "visibility": "player",
        "summary": "Eski dünyanın rüzgârla oyulmuş kulesi ve çevresindeki kül düzlükleri.",
    },
)


def format_vaelthar_date(day_index=0):
    """Convert 0-based day counter into a 360-day Vaelthar calendar string."""
    total = max(0, int(day_index))
    year_offset, day_of_year = divmod(total, 360)
    month_idx, day_in_month = divmod(day_of_year, 30)
    month = MONTHS[month_idx]
    year = BASE_YEAR + year_offset
    label = f"{year} {YEAR_SUFFIX} · {month['season']} · {month['name']} {day_in_month + 1}"
    if month.get("festival"):
        label += f" ({month['festival']})"
    return label


def format_vaelthar_era(day_index=0):
    """Çağ etiketi: 0. gün için "Solan Taçlar Çağı 82. yıl"."""
    year_offset = max(0, int(day_index)) // 360
    era_year = BASE_YEAR + year_offset - ERA_START_YEAR + 1
    return f"{ERA_NAME} {era_year}. yıl"


def search_public_lore(query):
    """Search ONLY player-safe locations and festivals."""
    needle = (query or "").strip().lower()
    if not needle:
        return list(PUBLIC_LOCATIONS)
    hits = []
    for item in PUBLIC_LOCATIONS:
        blob = f"{item['name']} {item['region']} {item['summary']}".lower()
        if needle in blob:
            hits.append(item)
    return hits
