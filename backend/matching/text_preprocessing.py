"""Pure, deterministic multilingual text normalization and tokenization.

Supports English, Malayalam, Manglish, and mixed-language inputs for the
Lost & Found Matchmaker retrieval pipeline. Requires no ML dependencies,
no network access, and performs no database writes or query logging.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from matching.vocabulary import (
    CONTEXTUAL_PHRASES,
    ENGLISH_KNOWN_TERMS,
    MALAYALAM_NEGATION_SUFFIXES,
    MANGLISH_ONLY_TERMS,
    TOKEN_TO_CONCEPT,
    VOCABULARY_VERSION,
    VocabEntry,
)

PREPROCESSING_VERSION = "4.5.1"
MAX_INPUT_LENGTH = 2000
MAX_QUERY_ALTERNATIVES = 3

ZWJ = "\u200d"
ZWNJ = "\u200c"
ALLOWED_FORMAT_CHARS = frozenset({ZWJ, ZWNJ})
ALLOWED_CONTROL_CHARS = frozenset({"\t", "\n", "\r"})

# Quote and dash normalization table.
PUNCT_TRANSLATION = str.maketrans({
    "’": "'",
    "‘": "'",
    "“": '"',
    "”": '"',
    "–": "-",
    "—": "-",
    "−": "-",
})

# Latin letters including Latin-1 Supplement & Latin Extended-A/B (excluding × ÷).
LATIN_LETTER_CLASS = r"A-Za-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u024F"

# Mark-aware tokenizer:
# 1) Malayalam orthographic sequences (base letters, virama, vowel signs,
#    anusvara/visarga, chillu sequences, and internal ZWJ/ZWNJ joiners)
# 2) Latin/alphanumeric words (including accented brands) with optional internal
#    dot/hyphen/apostrophe (preserves HD-435, 1.5, don't, over-ear, USB-C, Hermès)
TOKEN_PATTERN = re.compile(
    r"[\u0D00-\u0D7F]+(?:[\u200C\u0D00-\u0D7F\u200D]*[\u0D00-\u0D7F])*"
    rf"|[{LATIN_LETTER_CLASS}0-9]+(?:[.'-][{LATIN_LETTER_CLASS}0-9]+)*"
)
MALAYALAM_CHAR_RE = re.compile(r"[\u0D00-\u0D7F]")
LATIN_CHAR_RE = re.compile(rf"[{LATIN_LETTER_CLASS}]")
DIGIT_ONLY_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
CLAUSE_SPLIT_RE = re.compile(r"[,;]+")


class PreprocessingError(ValueError):
    """Base error for invalid preprocessing inputs."""


class EmptyInputError(PreprocessingError):
    """Raised when input is empty or contains only whitespace/punctuation."""


class OversizedInputError(PreprocessingError):
    """Raised when input exceeds MAX_INPUT_LENGTH without silent truncation."""


class InvalidControlCharacterError(PreprocessingError):
    """Raised when disallowed control or formatting characters appear."""


@dataclass(frozen=True)
class TokenSpan:
    text: str
    casefolded: str
    script: str  # malayalam | latin | numeric | mixed_alnum
    concept: str | None
    kind: str | None
    is_negation: bool
    ambiguous: bool


@dataclass(frozen=True)
class PreprocessingResult:
    preprocessing_version: str
    vocabulary_version: str
    original_length: int
    normalized_text: str
    casefolded_text: str
    script_profile: str
    tokens: tuple[TokenSpan, ...]
    token_strings: tuple[str, ...]
    mapped_concepts: dict[str, list[str]]
    unmapped_tokens: tuple[str, ...]
    attribute_phrases: tuple[str, ...]
    negated_clauses: tuple[str, ...]
    has_negation: bool
    ambiguous_or_conflicting_cues: tuple[str, ...]
    alternatives: tuple[str, ...]


def validate_raw_input(text: str, *, max_length: int = MAX_INPUT_LENGTH) -> None:
    """Validate type, length bounds, and disallowed control characters."""
    if not isinstance(text, str):
        raise TypeError("Input text must be a str.")
    if len(text) > max_length:
        raise OversizedInputError(
            f"Input length {len(text)} exceeds maximum allowed {max_length} characters."
        )
    disallowed = 0
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "Cc" and ch not in ALLOWED_CONTROL_CHARS:
            disallowed += 1
        elif cat == "Cf" and ch not in ALLOWED_FORMAT_CHARS:
            disallowed += 1
    if disallowed:
        raise InvalidControlCharacterError(
            f"Input contains {disallowed} disallowed control/format character(s)."
        )


def normalize_text(text: str, *, max_length: int = MAX_INPUT_LENGTH) -> str:
    """Apply validation, NFC normalization, punctuation/whitespace cleanup.

    Preserves Malayalam combining marks, vowel signs, virama, and meaningful
    ZWJ/ZWNJ joiners while collapsing repeated joiners and Unicode whitespace.
    """
    validate_raw_input(text, max_length=max_length)
    nfc = unicodedata.normalize("NFC", text).translate(PUNCT_TRANSLATION)
    # Collapse repeated consecutive ZWJ/ZWNJ and strip stray joiners at edges.
    nfc = re.sub(r"\u200d{2,}", ZWJ, nfc)
    nfc = re.sub(r"\u200c{2,}", ZWNJ, nfc)
    # Collapse all Unicode whitespace runs to single ASCII spaces.
    collapsed = " ".join(nfc.split())
    cleaned = collapsed.strip(f"{ZWJ}{ZWNJ} ")
    if not cleaned:
        raise EmptyInputError("Input text is empty after whitespace normalization.")
    return cleaned


def casefold_preserving_malayalam(normalized_text: str) -> str:
    """Casefold Latin characters while keeping Malayalam NFC sequence intact."""
    return unicodedata.normalize("NFC", normalized_text.casefold())


def _classify_token_script(token: str) -> str:
    has_ml = bool(MALAYALAM_CHAR_RE.search(token))
    has_lat = bool(LATIN_CHAR_RE.search(token))
    if has_ml and not has_lat:
        return "malayalam"
    if has_lat and not has_ml:
        return "latin"
    if DIGIT_ONLY_RE.match(token):
        return "numeric"
    return "mixed_alnum"


def _is_negation_token(casefolded: str, entry: VocabEntry | None) -> bool:
    if entry and entry.kind == "negation":
        return True
    if MALAYALAM_CHAR_RE.search(casefolded) and casefolded.endswith(MALAYALAM_NEGATION_SUFFIXES):
        return len(casefolded) > 2
    return False


def tokenize_text(normalized_text: str) -> tuple[TokenSpan, ...]:
    """Segment normalized text into mark-aware Unicode TokenSpans."""
    spans: list[TokenSpan] = []
    for match in TOKEN_PATTERN.finditer(normalized_text):
        raw_tok = match.group(0).strip(".-'")
        if not raw_tok:
            continue
        folded = raw_tok.casefold()
        script = _classify_token_script(raw_tok)
        entry = TOKEN_TO_CONCEPT.get(folded)
        is_neg = _is_negation_token(folded, entry)
        spans.append(
            TokenSpan(
                text=raw_tok,
                casefolded=folded,
                script=script,
                concept=entry.concept if entry else None,
                kind=entry.kind if entry else ("negation" if is_neg else None),
                is_negation=is_neg,
                ambiguous=entry.ambiguous if entry else False,
            )
        )
    if not spans:
        raise EmptyInputError("Input contains no searchable alphanumeric or Malayalam tokens.")
    return tuple(spans)


def detect_script_profile(tokens: tuple[TokenSpan, ...]) -> str:
    """Summarize observed script and curated-Manglish cues without guessing unknowns."""
    scripts = {t.script for t in tokens}
    has_ml = "malayalam" in scripts
    latin_tokens = [t.casefolded for t in tokens if t.script in {"latin", "mixed_alnum"}]
    has_manglish = any(tok in MANGLISH_ONLY_TERMS for tok in latin_tokens)
    has_english = any(tok in ENGLISH_KNOWN_TERMS for tok in latin_tokens)

    if has_ml and latin_tokens:
        return "mixed_malayalam_latin"
    if has_ml:
        return "malayalam"
    if has_manglish and has_english:
        return "mixed_english_manglish"
    if has_manglish:
        return "manglish"
    if latin_tokens:
        return "latin_or_english"
    return "numeric"


def _extract_clauses_and_attributes(
    normalized_text: str,
    tokens: tuple[TokenSpan, ...],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Preserve attribute-noun phrases per clause, negated clauses, and conflicting color cues."""
    attribute_phrases: list[str] = []
    negated_clauses: list[str] = []
    conflicts: list[str] = []
    for tok in tokens:
        if tok.ambiguous:
            tag = f"ambiguous_term:{tok.casefolded}"
            if tag not in conflicts:
                conflicts.append(tag)

    for raw_clause in CLAUSE_SPLIT_RE.split(normalized_text):
        clause = raw_clause.strip()
        if not clause or not TOKEN_PATTERN.search(clause):
            continue
        clause_tokens = tokenize_text(clause)
        for idx in range(len(clause_tokens) - 1):
            left, right = clause_tokens[idx], clause_tokens[idx + 1]
            if left.kind in {"color", "material", "attribute"} and right.kind in {"category", "attribute"}:
                phrase = f"{left.text} {right.text}"
                if phrase not in attribute_phrases:
                    attribute_phrases.append(phrase)

        if any(t.is_negation for t in clause_tokens):
            negated_clauses.append(clause)
            continue

        colors = []
        for t in clause_tokens:
            if t.kind == "color" and t.concept and t.concept not in colors:
                colors.append(t.concept)
        # Flag if multiple distinct colors appear with explicit conjunction/disjunction
        if len(colors) >= 2 and any(t.casefolded in {"and", "അല്ലെങ്കിൽ", "or"} for t in clause_tokens):
            conflicts.append(f"multiple_colors_in_clause:{','.join(colors)}")

    return tuple(attribute_phrases), tuple(negated_clauses), tuple(conflicts)


def build_query_alternatives(
    normalized_text: str,
    tokens: tuple[TokenSpan, ...],
    *,
    max_alternatives: int = MAX_QUERY_ALTERNATIVES,
) -> tuple[str, ...]:
    """Build at most max_alternatives (default 3) bounded representations.

    1) Casefolded original normalized query (always first, original words intact).
    2) Phrase-mapped + reviewed English-pivot alternative (when curated terms exist,
       preserving negation and unknown/brand tokens unchanged).
    3) Malayalam-script cross-reference alternative (only when Latin/English/Manglish
       curated terms map cleanly to Malayalam terms, keeping originals/brands).
    """
    casefolded = casefold_preserving_malayalam(normalized_text)
    alternatives: list[str] = [casefolded]

    # Alternative 2: token-boundary-safe contextual phrase mapping + English pivot
    phrase_sequences = sorted(
        ((tuple(src.casefold().split()), dst.split()) for src, dst in CONTEXTUAL_PHRASES.items()),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    en_tokens: list[str] = []
    idx = 0
    while idx < len(tokens):
        matched_phrase = False
        for src_seq, dst_words in phrase_sequences:
            span_len = len(src_seq)
            if idx + span_len <= len(tokens) and tuple(
                t.casefolded for t in tokens[idx:idx + span_len]
            ) == src_seq:
                for dst_w in dst_words:
                    dst_entry = TOKEN_TO_CONCEPT.get(dst_w.casefold())
                    if dst_entry and not dst_entry.ambiguous and dst_entry.en:
                        en_tokens.append(dst_entry.en[0])
                    else:
                        en_tokens.append(dst_w)
                idx += span_len
                matched_phrase = True
                break
        if matched_phrase:
            continue
        tok = tokens[idx]
        if tok.concept and not tok.ambiguous:
            entry = TOKEN_TO_CONCEPT.get(tok.casefolded)
            if entry and entry.en:
                en_tokens.append(entry.en[0])
                idx += 1
                continue
        en_tokens.append(tok.casefolded)
        idx += 1
    en_variant = " ".join(en_tokens)
    if en_variant and en_variant not in alternatives and len(alternatives) < max_alternatives:
        alternatives.append(en_variant)

    # Alternative 3: Malayalam lexical cross-reference for non-Malayalam curated terms
    if any(
        tok.script != "malayalam" and tok.concept and not tok.ambiguous
        for tok in tokens
    ):
        ml_tokens: list[str] = []
        for tok in tokens:
            if tok.script != "malayalam" and tok.concept and not tok.ambiguous:
                entry = TOKEN_TO_CONCEPT.get(tok.casefolded)
                if entry and entry.ml:
                    ml_tokens.append(entry.ml[0])
                    continue
            ml_tokens.append(tok.text)
        ml_variant = unicodedata.normalize("NFC", " ".join(ml_tokens))
        if ml_variant and ml_variant not in alternatives and len(alternatives) < max_alternatives:
            alternatives.append(ml_variant)

    return tuple(alternatives[:max_alternatives])


def preprocess_text(
    text: str,
    *,
    max_length: int = MAX_INPUT_LENGTH,
    max_alternatives: int = MAX_QUERY_ALTERNATIVES,
) -> PreprocessingResult:
    """Run the full deterministic Phase 4.5 preprocessing contract."""
    normalized = normalize_text(text, max_length=max_length)
    casefolded = casefold_preserving_malayalam(normalized)
    tokens = tokenize_text(normalized)
    script_profile = detect_script_profile(tokens)
    attribute_phrases, negated_clauses, conflicts = _extract_clauses_and_attributes(normalized, tokens)

    mapped_concepts: dict[str, list[str]] = {}
    unmapped: list[str] = []
    for tok in tokens:
        if tok.concept:
            mapped_concepts.setdefault(tok.concept, [])
            if tok.text not in mapped_concepts[tok.concept]:
                mapped_concepts[tok.concept].append(tok.text)
        elif tok.script != "numeric" and tok.text not in unmapped:
            unmapped.append(tok.text)

    alternatives = build_query_alternatives(
        normalized, tokens, max_alternatives=max_alternatives
    )

    return PreprocessingResult(
        preprocessing_version=PREPROCESSING_VERSION,
        vocabulary_version=VOCABULARY_VERSION,
        original_length=len(text),
        normalized_text=normalized,
        casefolded_text=casefolded,
        script_profile=script_profile,
        tokens=tokens,
        token_strings=tuple(t.text for t in tokens),
        mapped_concepts=mapped_concepts,
        unmapped_tokens=tuple(unmapped),
        attribute_phrases=attribute_phrases,
        negated_clauses=negated_clauses,
        has_negation=bool(negated_clauses),
        ambiguous_or_conflicting_cues=conflicts,
        alternatives=alternatives,
    )
