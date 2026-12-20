"""Curated, versioned multilingual vocabulary for Lost & Found Matchmaker.

Covers English, Malayalam (NFC), and reviewed Manglish spelling variants
for core categories, colors, materials, distinguishing features, and negation.
Ambiguous or unknown tokens are never translated blindly.
"""
from __future__ import annotations

from dataclasses import dataclass

VOCABULARY_VERSION = "2026.12.4.5"


@dataclass(frozen=True)
class VocabEntry:
    concept: str
    kind: str  # category | color | material | attribute | negation
    en: tuple[str, ...]
    ml: tuple[str, ...]
    manglish: tuple[str, ...]
    ambiguous: bool = False
    note: str = ""


CURATED_ENTRIES: tuple[VocabEntry, ...] = (
    # Categories
    VocabEntry("backpack", "category", ("backpack", "bag", "rucksack", "knapsack"), ("ബാക്ക്പാക്ക്", "ബാഗ്"), ("bag", "bagu", "backpack")),
    VocabEntry("water_bottle", "category", ("bottle", "water bottle", "flask"), ("കുപ്പി", "വാട്ടർ ബോട്ടിൽ", "ബോട്ടിൽ"), ("kuppi", "kupi", "water bottle")),
    VocabEntry("umbrella", "category", ("umbrella",), ("കുട",), ("kuda", "kooda")),
    VocabEntry("wallet", "category", ("wallet", "purse"), ("വാലറ്റ്", "പേഴ്സ്"), ("wallet", "vallet", "purse")),
    VocabEntry("headphones", "category", ("headphones", "headphone", "headset"), ("ഹെഡ്ഫോൺ", "ഹെഡ്ഫോൺസ്"), ("headphone", "headphones")),
    VocabEntry("earbuds", "category", ("earbuds", "earbud", "earphones", "airpods"), ("ഇയർബഡ്സ്", "ഇയർബഡ്‌സ്", "ഇയർഫോൺ"), ("earbuds", "earphones")),
    VocabEntry("charger", "category", ("charger", "adapter", "cable"), ("ചാർജർ", "കേബിൾ"), ("charger", "cable")),
    VocabEntry("power_bank", "category", ("power bank", "powerbank"), ("പവർ ബാങ്ക്",), ("powerbank", "power bank")),
    VocabEntry("watch", "category", ("watch", "wristwatch", "smartwatch"), ("വാച്ച്", "റിസ്റ്റ് വാച്ച്"), ("watch", "vaach")),
    VocabEntry("book", "category", ("book", "textbook"), ("പുസ്തകം", "ബുക്ക്"), ("pusthakam", "pustakam", "book")),
    VocabEntry("notebook", "category", ("notebook", "exercise book", "diary"), ("നോട്ട്ബുക്ക്", "നോട്ടുപുസ്തകം"), ("notebook", "note book")),
    VocabEntry("keys", "category", ("key", "keys", "keychain", "keyring"), ("താക്കോൽ", "കീചെയിൻ"), ("thakkol", "thakol", "key", "keys")),
    VocabEntry("footwear", "category", ("sandals", "sandal", "shoes", "shoe", "slippers"), ("ചെരിപ്പ്", "ചെരിപ്പുകൾ", "ഷൂ"), ("cherippu", "cheripu", "slipper", "sandals")),

    # Colors (including common Malayalam inflections: -a / -u forms)
    VocabEntry("black", "color", ("black",), ("കറുപ്പ്", "കറുത്ത"), ("karuppu", "karupu", "karutha", "karutta")),
    VocabEntry("red", "color", ("red",), ("ചുവപ്പ്", "ചുവന്ന"), ("chuvappu", "chuvapu", "chuvanna", "chuvana")),
    VocabEntry("blue", "color", ("blue",), ("നീല",), ("neela", "nila")),
    VocabEntry("brown", "color", ("brown",), ("തവിട്ട്", "തവിട്ടുനിറം", "ബ്രൗൺ"), ("thavittu", "brown")),
    VocabEntry("pink", "color", ("pink",), ("പിങ്ക്",), ("pink",)),
    VocabEntry("white", "color", ("white",), ("വെള്ള", "വെളുത്ത"), ("vella", "velutha", "velutta")),
    VocabEntry("green", "color", ("green",), ("പച്ച",), ("pacha", "pachha")),
    VocabEntry("yellow", "color", ("yellow",), ("മഞ്ഞ",), ("manja",)),
    VocabEntry("grey", "color", ("grey", "gray"), ("ചാരനിറം", "ഗ്രേ"), ("grey", "gray")),
    VocabEntry("silver", "color", ("silver",), ("സിൽവർ", "വെള്ളി"), ("silver", "velli"), ambiguous=True, note="'velli' can also mean Friday or silver metal"),
    VocabEntry("gold", "color", ("gold", "golden"), ("സ്വർണം", "ഗോൾഡ്"), ("swarnam", "gold")),

    # Materials
    VocabEntry("leather", "material", ("leather",), ("തുകൽ", "ലെതർ"), ("thukal", "leather")),
    VocabEntry("plastic", "material", ("plastic",), ("പ്ലാസ്റ്റിക്",), ("plastic",)),
    VocabEntry("metal", "material", ("metal", "metallic", "steel"), ("ലോഹം", "സ്റ്റീൽ"), ("steel", "metal")),
    VocabEntry("fabric", "material", ("fabric", "cloth", "canvas"), ("തുണി", "ക്യാൻവാസ്"), ("thuni", "cloth", "canvas")),
    VocabEntry("silicone", "material", ("silicone", "rubber"), ("സിലിക്കൺ", "റബ്ബർ"), ("silicone", "rubber")),

    # Distinguishing features & attributes
    VocabEntry("zip", "attribute", ("zip", "zipper"), ("സിപ്പ്", "സിപ്പുള്ള"), ("zip", "sippu", "zipper")),
    VocabEntry("strap", "attribute", ("strap", "belt"), ("സ്ട്രാപ്പ്", "ബെൽറ്റ്"), ("strap", "belt")),
    VocabEntry("handle", "attribute", ("handle",), ("ഹാൻഡിൽ", "പിടി"), ("handle", "pidi")),
    VocabEntry("cap", "attribute", ("cap", "lid"), ("അടപ്പ്", "ക്യാപ്പ്"), ("adappu", "adapu", "cap")),
    VocabEntry("case", "attribute", ("case", "cover"), ("കെയ്സ്", "കേസ്", "കവർ"), ("case", "cover")),
    VocabEntry("dial", "attribute", ("dial",), ("ഡയൽ",), ("dial",)),
    VocabEntry("pocket", "attribute", ("pocket",), ("പോക്കറ്റ്",), ("pocket",)),
    VocabEntry("chain", "attribute", ("chain",), ("ചെയിൻ",), ("chain",)),
    VocabEntry("small", "attribute", ("small", "compact"), ("ചെറിയ",), ("cheriya", "cheriya")),
    VocabEntry("large", "attribute", ("large", "big"), ("വലിയ",), ("valiya",)),
    VocabEntry("folded", "attribute", ("folded", "folding"), ("മടക്കാവുന്ന", "മടക്കിയ"), ("madakkavunna", "folded")),
    VocabEntry("transparent", "attribute", ("transparent", "clear"), ("സുതാര്യമായ",), ("clear", "transparent")),
    VocabEntry("matte", "attribute", ("matte",), ("മാറ്റ്",), ("matte",)),
    VocabEntry("printed", "attribute", ("printed", "print", "pattern"), ("പ്രിന്റ്", "ഡിസൈൻ"), ("print", "design")),
    VocabEntry("size", "attribute", ("size",), ("സൈസ്",), ("size",)),

    # Negation cues
    VocabEntry("not", "negation", ("not", "no", "without", "never", "isn't", "aren't", "wasn't", "weren't", "don't", "doesn't", "didn't"), ("അല്ല", "ഇല്ല", "ഇല്ലാത്ത"), ("alla", "illa", "illatha")),
)

# Contextual phrase mappings checked before token-level mapping to prevent
# uncontrolled expansion and preserve modifier-noun associations.
CONTEXTUAL_PHRASES: dict[str, str] = {
    "chuvanna zip": "red zip",
    "chuvana zip": "red zip",
    "ചുവന്ന സിപ്പ്": "red zip",
    "ചുവന്ന സിപ്പുള്ള": "red zip",
    "karutha bag": "black bag",
    "karutta bag": "black bag",
    "കറുത്ത ബാഗ്": "black bag",
    "neela kuppi": "blue bottle",
    "നീല കുപ്പി": "blue bottle",
    "cheriya kuda": "small umbrella",
    "ചെറിയ കുട": "small umbrella",
    "water bottle": "water bottle",
    "power bank": "power bank",
    "exercise book": "notebook",
}

# Build deterministic lookup tables keyed by casefolded NFC form.
TOKEN_TO_CONCEPT: dict[str, VocabEntry] = {}
for _entry in CURATED_ENTRIES:
    for _term in (*_entry.en, *_entry.ml, *_entry.manglish):
        _key = _term.casefold()
        if " " not in _key and _key not in TOKEN_TO_CONCEPT:
            TOKEN_TO_CONCEPT[_key] = _entry

MANGLISH_ONLY_TERMS: frozenset[str] = frozenset(
    t.casefold()
    for e in CURATED_ENTRIES
    for t in e.manglish
    if t.casefold() not in {en_t.casefold() for en_t in e.en} and " " not in t
)
ENGLISH_KNOWN_TERMS: frozenset[str] = frozenset(
    t.casefold() for e in CURATED_ENTRIES for t in e.en if " " not in t
)
MALAYALAM_NEGATION_SUFFIXES: tuple[str, ...] = ("ല്ല",)
