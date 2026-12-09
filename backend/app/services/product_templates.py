"""Omborga tez qo'shish uchun tayyor ro'yxatlar (muassasa turiga qarab) va kiritilgan qiymatlarni bir xillashtirish.

Ro'yxat faqat taklif: rahbar keraklisini belgilab qo'shadi, narx va qoldiqni o'zi kiritadi. Brend emas —
umumiy (xalqaro) nomlar, shunda har bir muassasa o'zi ishlatadigan mahsulotga moslab o'zgartiradi.
Element: (nomi, kategoriya, o'lchov birligi, kam qolish chegarasi).
"""
import re

Template = tuple[str, str, str, int]

_HYGIENE: list[Template] = [
    ("Tibbiy qo'lqop (nitril)", "Gigiyena", "juft", 50),
    ("Tibbiy niqob (bir martalik)", "Gigiyena", "dona", 50),
    ("Bir martalik salfetka", "Gigiyena", "dona", 100),
    ("Paxta", "Gigiyena", "g", 200),
    ("Spirt 70%", "Antiseptik", "ml", 500),
    ("Xlorgeksidin 0,05%", "Antiseptik", "ml", 500),
    ("Sirt dezinfeksiyasi eritmasi", "Dezinfeksiya", "ml", 1000),
]

_MEDICAL: list[Template] = [
    ("Shpris 2 ml", "Shpris va igna", "dona", 20),
    ("Shpris 5 ml", "Shpris va igna", "dona", 20),
    ("Shpris 10 ml", "Shpris va igna", "dona", 10),
    ("Steril salfetka", "Bog'lov", "dona", 20),
    ("Bint (steril)", "Bog'lov", "dona", 10),
    ("Plastir", "Bog'lov", "dona", 10),
    ("Vodorod peroksid 3%", "Antiseptik", "ml", 500),
    ("Bir martalik choyshab", "Gigiyena", "dona", 20),
]

TEMPLATES: dict[str, list[Template]] = {
    "ent": [
        ("Quloq voronkasi (bir martalik)", "LOR asboblari", "dona", 50),
        ("Til bosgich (shpatel)", "LOR asboblari", "dona", 50),
        ("Burun tamponi", "LOR asboblari", "dona", 20),
        ("Quloq turundasi", "LOR asboblari", "dona", 20),
        ("Quloq yuvish shprisi (Jane)", "LOR asboblari", "dona", 2),
        ("Lidokain 10% sprey", "Anestetik", "flakon", 2),
        ("Lidokain 2% ampula", "Anestetik", "ampula", 10),
        ("Ksilometazolin 0,1% tomchi", "Burun uchun", "flakon", 5),
        ("Dengiz suvi (burun spreyi)", "Burun uchun", "flakon", 5),
        ("Furatsilin eritmasi", "Antiseptik", "ml", 500),
        ("Bor spirti 3%", "Quloq uchun", "ml", 100),
        ("Adrenalin 0,1% ampula", "Shoshilinch", "ampula", 5),
        *_MEDICAL, *_HYGIENE,
    ],
    "dental": [
        ("Artikain 4% karpula", "Anestetik", "karpula", 50),
        ("Karpula ignasi", "Anestetik", "dona", 50),
        ("Kompozit plomba materiali", "Plomba", "shpris", 5),
        ("Adgeziv (bond)", "Plomba", "flakon", 2),
        ("Etching gel 37%", "Plomba", "shpris", 3),
        ("Shisha-ionomer tsement", "Plomba", "quti", 2),
        ("Vaqtinchalik plomba materiali", "Plomba", "quti", 2),
        ("Endodontik fayl (K-file)", "Endodontiya", "quti", 5),
        ("Gutapercha shtiftlari", "Endodontiya", "quti", 3),
        ("Kanal plombalash pastasi", "Endodontiya", "quti", 2),
        ("Natriy gipoxlorit 3%", "Endodontiya", "ml", 500),
        ("Bor (olmosli)", "Asboblar", "dona", 20),
        ("Matritsa lentasi", "Asboblar", "dona", 50),
        ("Pona (wedge)", "Asboblar", "dona", 100),
        ("Paxta valigi", "Gigiyena", "dona", 200),
        ("So'lak so'rgichi", "Gigiyena", "dona", 100),
        ("Bemor salfetkasi (fartuk)", "Gigiyena", "dona", 100),
        ("Alginat ottisk massasi", "Ortopediya", "g", 500),
        ("Polirovka pastasi", "Gigiyena", "g", 50),
        *_HYGIENE,
    ],
    "clinic": [
        ("Venoz kateter", "Infuziya", "dona", 10),
        ("Infuziya tizimi", "Infuziya", "dona", 10),
        ("Natriy xlorid 0,9% 200 ml", "Infuziya", "flakon", 10),
        ("Glyukoza 5% 200 ml", "Infuziya", "flakon", 5),
        ("Spirtli salfetka", "Antiseptik", "dona", 100),
        ("Glyukometr test-poloskasi", "Diagnostika", "dona", 50),
        ("Termometr g'ilofi", "Diagnostika", "dona", 50),
        ("EKG elektrodi", "Diagnostika", "dona", 50),
        ("Adrenalin 0,1% ampula", "Shoshilinch", "ampula", 5),
        *_MEDICAL, *_HYGIENE,
    ],
    "pharmacy": [
        ("Paratsetamol 500 mg tabletka", "Og'riq qoldiruvchi", "quti", 10),
        ("Ibuprofen 200 mg tabletka", "Og'riq qoldiruvchi", "quti", 10),
        ("Drotaverin 40 mg tabletka", "Spazmolitik", "quti", 10),
        ("Loratadin 10 mg tabletka", "Allergiyaga qarshi", "quti", 5),
        ("Omeprazol 20 mg kapsula", "Oshqozon", "quti", 5),
        ("Faollashtirilgan ko'mir", "Oshqozon", "quti", 10),
        ("Rehidratatsiya kukuni", "Oshqozon", "paket", 20),
        ("Askorbin kislota (vitamin C)", "Vitaminlar", "quti", 10),
        ("Yod 5%", "Antiseptik", "flakon", 10),
        ("Brilliant yashili 1%", "Antiseptik", "flakon", 10),
        ("Vodorod peroksid 3%", "Antiseptik", "flakon", 10),
        ("Natriy xlorid 0,9% 200 ml", "Infuziya", "flakon", 10),
        ("Shpris 5 ml", "Tibbiy buyumlar", "dona", 50),
        ("Bint (steril)", "Tibbiy buyumlar", "dona", 20),
        ("Plastir", "Tibbiy buyumlar", "dona", 20),
        ("Tibbiy niqob (bir martalik)", "Tibbiy buyumlar", "dona", 100),
        ("Termometr (raqamli)", "Tibbiy buyumlar", "dona", 3),
    ],
    "barbershop": [
        ("Ustara tig'i (bir martalik)", "Soqol", "dona", 50),
        ("Soqol olish geli", "Soqol", "ml", 500),
        ("Soqoldan keyingi losyon", "Soqol", "ml", 500),
        ("Soqol yog'i", "Soqol", "ml", 100),
        ("Soch uchun mum", "Styling", "g", 200),
        ("Soch uchun gel", "Styling", "ml", 300),
        ("Shampun", "Soch parvarishi", "ml", 1000),
        ("Konditsioner", "Soch parvarishi", "ml", 1000),
        ("Bo'yin qog'oz lentasi", "Gigiyena", "rulon", 5),
        ("Bir martalik peshgir", "Gigiyena", "dona", 50),
        ("Talk", "Gigiyena", "g", 200),
        ("Soch/soqol bo'yog'i", "Bo'yash", "tyubik", 5),
        ("Oksidant 6%", "Bo'yash", "ml", 1000),
        ("Tibbiy qo'lqop (nitril)", "Gigiyena", "juft", 50),
        ("Asbob dezinfeksiyasi eritmasi", "Dezinfeksiya", "ml", 1000),
    ],
    "beauty_salon": [
        ("Soch bo'yog'i", "Bo'yash", "tyubik", 10),
        ("Oksidant 3%", "Bo'yash", "ml", 1000),
        ("Oksidant 6%", "Bo'yash", "ml", 1000),
        ("Oksidant 9%", "Bo'yash", "ml", 1000),
        ("Rangsizlantiruvchi kukun", "Bo'yash", "g", 500),
        ("Folga", "Bo'yash", "rulon", 2),
        ("Shampun", "Soch parvarishi", "ml", 1000),
        ("Soch maskasi", "Soch parvarishi", "ml", 500),
        ("Gel-lak (baza)", "Manikyur", "flakon", 3),
        ("Gel-lak (top)", "Manikyur", "flakon", 3),
        ("Gel-lak (rangli)", "Manikyur", "flakon", 10),
        ("Lak ketkazuvchi suyuqlik", "Manikyur", "ml", 500),
        ("Tirnoq egovi", "Manikyur", "dona", 20),
        ("Depilyatsiya mumi", "Depilyatsiya", "g", 1000),
        ("Kiprik yelimi", "Kiprik", "flakon", 2),
        ("Paxta disklari", "Gigiyena", "dona", 200),
        ("Bir martalik peshgir", "Gigiyena", "dona", 50),
        ("Tibbiy qo'lqop (nitril)", "Gigiyena", "juft", 50),
        ("Asbob dezinfeksiyasi eritmasi", "Dezinfeksiya", "ml", 1000),
    ],
    "face_care": [
        ("Tozalovchi gel", "Tozalash", "ml", 500),
        ("Tonik", "Tozalash", "ml", 500),
        ("Kislotali piling", "Piling", "ml", 100),
        ("Alginat niqob", "Niqob", "g", 500),
        ("Gil niqob", "Niqob", "g", 500),
        ("Namlantiruvchi krem", "Krem", "ml", 200),
        ("Quyoshdan himoya kremi SPF 50", "Krem", "ml", 100),
        ("Zardob (ampula)", "Krem", "ampula", 10),
        ("Komedon ignasi (steril)", "Asboblar", "dona", 50),
        ("Paxta disklari", "Gigiyena", "dona", 200),
        ("Bir martalik choyshab", "Gigiyena", "dona", 20),
        *_HYGIENE,
    ],
    "spa": [
        ("Massaj yog'i", "Massaj", "ml", 1000),
        ("Efir moyi", "Massaj", "ml", 50),
        ("Tana skrabi", "Tana parvarishi", "g", 1000),
        ("Gil niqob", "Tana parvarishi", "g", 1000),
        ("Dush geli", "Gigiyena", "ml", 1000),
        ("Shampun", "Gigiyena", "ml", 1000),
        ("Bir martalik sochiq", "Bir martalik", "dona", 50),
        ("Bir martalik choyshab", "Bir martalik", "dona", 50),
        ("Bir martalik shippak", "Bir martalik", "juft", 30),
        ("Bir martalik xalat", "Bir martalik", "dona", 20),
        ("Aroma sham", "Atmosfera", "dona", 10),
    ],
}

# O'lchov birliklari: bitta ma'no — bitta yozuv ("шт", "ta", "Dona." -> "dona"), aks holda qoldiq va hisobotda
# "dona" va "шт" ikki xil narsa bo'lib ko'rinadi. Noma'lum birlik o'zgarmaydi (kichik harfga keltiriladi).
UNITS = ["dona", "juft", "quti", "paket", "flakon", "ampula", "karpula", "shpris", "tyubik", "rulon",
         "ml", "l", "mg", "g", "kg", "m", "sm"]
_UNIT_ALIASES = {
    "ta": "dona", "dana": "dona", "шт": "dona", "штук": "dona", "штука": "dona", "pcs": "dona", "pc": "dona",
    "piece": "dona", "ea": "dona", "dona": "dona",
    "пара": "juft", "pair": "juft",
    "уп": "quti", "упак": "quti", "упаковка": "quti", "коробка": "quti", "box": "quti", "pack": "paket",
    "пакет": "paket", "флакон": "flakon", "fl": "flakon", "flakon": "flakon", "vial": "flakon",
    "ампула": "ampula", "amp": "ampula", "карпула": "karpula", "шприц": "shpris", "туба": "tyubik",
    "tube": "tyubik", "рулон": "rulon", "roll": "rulon",
    "мл": "ml", "millilitr": "ml", "литр": "l", "л": "l", "litr": "l", "lt": "l",
    "мг": "mg", "г": "g", "гр": "g", "gr": "g", "gramm": "g", "кг": "kg", "м": "m", "см": "sm", "cm": "sm",
}


def normalize_unit(unit: str) -> str:
    u = unit.strip().lower().rstrip(".")
    return _UNIT_ALIASES.get(u, u)


def normalize_name(name: str) -> str:
    """Ortiqcha bo'shliqlarni olib tashlaydi: "Shpris  5 ml " va "Shpris 5 ml" — bitta mahsulot."""
    return re.sub(r"\s+", " ", name).strip()


def templates_for(category_slug: str | None) -> list[Template]:
    return TEMPLATES.get(category_slug or "", [])
