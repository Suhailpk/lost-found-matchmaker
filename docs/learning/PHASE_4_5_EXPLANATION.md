# Phase 4.5 Learning Guide — Multilingual Text Preprocessing

## 1. What NLP Is and Why Text Preprocessing Matters

**Natural Language Processing (NLP)** helps software understand and search human-written text. In Lost & Found Matchmaker, people type search queries in messy, real-world ways—uppercase or lowercase, extra spaces, punctuation, English, Malayalam script, or Manglish (Malayalam typed with English letters). **Text preprocessing** cleans and standardizes text into consistent units so matching algorithms compare meaning rather than accidental formatting differences.

## 2. How Malayalam Unicode Differs from English

English uses 26 ASCII letters where each letter is usually 1 codepoint. Malayalam (`U+0D00–U+0D7F`) is an **abugida** script that relies on:
- **Consonant + combining vowel signs** (`ക` + `ു` = `കു`, `ക` + `ോ` = `കോ`)
- **Virama / Chandrakkala** (`്`) to silence vowels or form conjuncts (`ട്ട`, `പ്പ`)
- **ZWJ (`U+200D`) and ZWNJ (`U+200C`)** to control chillu letters (`ൻ`, `ൽ`, `ർ`) and conjunct rendering

Because `കോ` can be encoded as **NFC** (`U+0D15 U+0D4B`) or **NFD** (`U+0D15 U+0D46 U+0D3E`), two identical-looking Malayalam words can fail raw string equality (`==`).

## 3. How Normalization Works

Our `normalize_text` function (`backend/matching/text_preprocessing.py`) applies a deterministic, bounded pipeline:
1. **Input bounds:** Rejects empty/whitespace-only inputs (`EmptyInputError`), disallowed control/bidi characters (`InvalidControlCharacterError`), and strings over `2000` characters (`OversizedInputError`) **without silent truncation**.
2. **NFC normalization:** Converts text to Unicode **NFC** so composed and decomposed Malayalam match identically.
3. **Whitespace & punctuation cleanup:** Collapses all Unicode spaces/tabs/newlines to single spaces, normalizes curly quotes/dashes, and keeps meaningful ZWJ/ZWNJ inside words.
4. **Latin case folding:** Keeps original capitalization (`Nike`, `OnePlus`) in `normalized_text` while producing a `casefolded_text` version for case-insensitive matching without altering Malayalam codepoints.

## 4. How Tokenization Works (Naive `\w+` vs. Mark-Aware)

Python's naive `re.findall(r"\w+", text)` **breaks Malayalam words** because `\w` matches letters and digits (`L`, `N`), **not combining marks (`Mn`, `Mc`)**!
- Input: `"കറുത്ത Nike ബാഗ്"`
- Naive `\w+`: `['കറ', 'ത', 'ത', 'Nike', 'ബ', 'ഗ']` *(vowel signs `ു` and virama `്` are destroyed!)*
- Mark-aware `tokenize_text`: `['കറുത്ത', 'Nike', 'ബാഗ്']` *(all Malayalam words, brands, hyphenated models like `HD-435`, and decimals like `1.5` stay intact!)*

## 5. Translation vs. Transliteration & Challenges of Manglish

- **Translation** converts meaning between languages (`കറുപ്പ്` ↔ `black`).
- **Transliteration** converts pronunciation/script (`കറുപ്പ്` ↔ `karuppu`).
- **Manglish challenges:** No single spelling standard (`karuppu` / `karutha` / `karutta`, `chuvanna` / `chuvana`), inflections (`ചുവപ്പ്` noun vs `ചുവന്ന` adjective), code-switching (`Karutha bag with chuvanna zip`), and homographs (`velli` can mean *silver* or *Friday*). Therefore, we never translate unknown words or blindly replace ambiguous ones—we preserve originals alongside at most `3` bounded, reviewed alternatives.

## 6. Negation Preservation & Preparing for TF-IDF

In `"Red zip, not a red bag"` or `"ചുവന്ന സിപ്പ്, ബാഗ് ചുവപ്പല്ല"`, stripping stop words like `"not"` would falsely match a red bag! Our preprocessor:
- Splits clauses deliberately on `,`/`;` so `"Red zip"` stays separate from `"not a red bag"`.
- Preserves negation tokens (`not`, `no`, `without`, `അല്ല`, `ഇല്ല`, `ല്ല` suffixes) in `negated_clauses` and flags `has_negation=True`.
- Feeds consistent NFC tokens and bounded alternatives into Phase 4.7 TF-IDF (word 1–2 grams and character 3–5 grams) without touching or persisting private user queries.

---

## Interview Questions & Practical Answers

1. **Q: Why does `re.findall(r"\w+", ...)` fail on Malayalam and other Indic scripts?**  
   **A:** Python's `\w` matches Unicode letters (`L`) and digits (`N`), not combining spacing/non-spacing marks (`Mc`, `Mn`) or ZWJ/ZWNJ. That splits Malayalam words at every vowel sign and virama. A mark-aware Unicode range pattern keeps base letters, marks, and joiners together.

2. **Q: Why keep original tokens alongside bilingual alternatives and cap alternatives at 3?**  
   **A:** Replacing everything with one translated word loses brand names, exact spellings, and nuances (like `velli`). Unlimited expansion inflates query score unfairly. Keeping the original first plus up to two reviewed cross-script pivots preserves precision while enabling cross-lingual recall.

3. **Q: How do you ensure preprocessing never hides bugs on huge or corrupted user inputs?**  
   **A:** Validate type, length (`<= 2000` chars), and disallowed control/bidi characters upfront, raising explicit errors (`EmptyInputError`, `OversizedInputError`, `InvalidControlCharacterError`) instead of silently truncating or stripping arbitrary characters.
