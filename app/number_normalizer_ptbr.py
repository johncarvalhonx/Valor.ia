from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable


_TOKEN_RE = re.compile(r"r\$|[-+]?\d[\d.,]*|[a-z]+")

_UNIT_WORDS = {
    "zero": 0,
    "um": 1,
    "uma": 1,
    "dois": 2,
    "duas": 2,
    "tres": 3,
    "quatro": 4,
    "cinco": 5,
    "seis": 6,
    "sete": 7,
    "oito": 8,
    "nove": 9,
}

_TEEN_WORDS = {
    "dez": 10,
    "onze": 11,
    "doze": 12,
    "treze": 13,
    "quatorze": 14,
    "catorze": 14,
    "quinze": 15,
    "dezesseis": 16,
    "dezasseis": 16,
    "dezessete": 17,
    "dezoito": 18,
    "dezenove": 19,
}

_TENS_WORDS = {
    "vinte": 20,
    "trinta": 30,
    "quarenta": 40,
    "cinquenta": 50,
    "sessenta": 60,
    "setenta": 70,
    "oitenta": 80,
    "noventa": 90,
}

_HUNDREDS_WORDS = {
    "cem": 100,
    "cento": 100,
    "duzentos": 200,
    "trezentos": 300,
    "quatrocentos": 400,
    "quinhentos": 500,
    "seiscentos": 600,
    "setecentos": 700,
    "oitocentos": 800,
    "novecentos": 900,
}

_SCALE_WORDS = {
    "mil": 1_000,
    "milhao": 1_000_000,
    "milhoes": 1_000_000,
    "bilhao": 1_000_000_000,
    "bilhoes": 1_000_000_000,
}

_SLANG_THOUSAND = {"conto", "contos", "pila", "pilas"}
_HALF_WORDS = {"meio", "meia"}
_CONNECTOR_WORDS = {"e"}
_DECIMAL_MARKERS = {"virgula", "ponto"}
_CURRENCY_WORDS = {"r$", "real", "reais", "centavo", "centavos", "dinheiro"}
_NOISE_WORDS = {
    "de",
    "da",
    "do",
    "dos",
    "das",
    "pra",
    "para",
    "pro",
    "por",
    "com",
    "em",
    "no",
    "na",
    "num",
    "eh",
    "eah",
    "ah",
    "hum",
    "uh",
    "tipo",
}
_NEGATIVE_WORDS = {"menos", "negativo"}

_WORD_ALIASES = {
    "doiscentos": "duzentos",
    "dezaseis": "dezesseis",
    "dezecete": "dezessete",
    "dezessies": "dezesseis",
    "dezesete": "dezessete",
    # Erros comuns do STT (transcrições foneticas)
    "treis": "tres",
    "trez": "tres",
    "des": "dez",
    "deiz": "dez",
    "sinco": "cinco",
    "cingo": "cinco",
    "seete": "sete",
    "noove": "nove",
    "dois": "dois",
    "doi": "dois",
    "duzia": "doze",
    "quatorzi": "quatorze",
    "quinzi": "quinze",
    "vinti": "vinte",
    "trintai": "trinta",
    "cinquenti": "cinquenta",
    "sessentai": "sessenta",
    "setentai": "setenta",
    "oitentai": "oitenta",
    "noventai": "noventa",
    "mio": "mil",
    "miu": "mil",
    "mili": "mil",
    "mihão": "milhao",
    "milhao": "milhao",
    "milhões": "milhoes",
    "milhao,": "milhao",
    "duzento": "duzentos",
    "trezento": "trezentos",
    "quatrocento": "quatrocentos",
    "quinhento": "quinhentos",
    "seiscento": "seiscentos",
    "setecento": "setecentos",
    "oitocento": "oitocentos",
    "novecento": "novecentos",
    "reai": "reais",
    "real,": "real",
    "reais,": "reais",
    "centavo,": "centavo",
    "centavos,": "centavos",
}

_INTENT_STOP_WORDS = {
    "adiciona",
    "adicionar",
    "registra",
    "registrar",
    "lanca",
    "lancar",
    "gasto",
    "despesa",
    "receita",
    "salario",
    "hoje",
    "amanha",
    "categoria",
    "meta",
    "objetivo",
}


@dataclass(slots=True)
class NumberCandidate:
    value: float
    confidence: float
    text: str
    start: int
    end: int
    source: str = "unknown"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "value": self.value,
            "confidence": round(float(self.confidence), 3),
            "text": self.text,
            "start": self.start,
            "end": self.end,
            "source": self.source,
            "warnings": list(self.warnings),
        }


@dataclass(slots=True)
class ParseResult:
    value: float | None
    confidence: float
    spans: list[dict]
    normalized_text: str
    warnings: list[str] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)


def normalize_ptbr_text(text: str) -> str:
    if not text:
        return ""
    normalized = "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    ).lower()
    normalized = normalized.replace("r$", " r$ ")
    normalized = re.sub(r"[_/]+", " ", normalized)
    normalized = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", normalized)
    normalized = re.sub(r"[^\w\s.,$+-]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _canonical_word(word: str) -> str:
    cleaned = (word or "").strip().lower()
    return _WORD_ALIASES.get(cleaned, cleaned)


def _is_number_core_word(word: str) -> bool:
    w = _canonical_word(word)
    return (
        w in _UNIT_WORDS
        or w in _TEEN_WORDS
        or w in _TENS_WORDS
        or w in _HUNDREDS_WORDS
        or w in _SCALE_WORDS
        or w in _SLANG_THOUSAND
        or w in _HALF_WORDS
    )


def _is_number_related_word(word: str) -> bool:
    w = _canonical_word(word)
    return (
        _is_number_core_word(w)
        or w in _CONNECTOR_WORDS
        or w in _DECIMAL_MARKERS
        or w in _CURRENCY_WORDS
        or w in _NOISE_WORDS
        or w in _NEGATIVE_WORDS
    )


def _tokenize(normalized_text: str) -> list[tuple[str, int, int]]:
    return [(match.group(0), match.start(), match.end()) for match in _TOKEN_RE.finditer(normalized_text)]


def _parse_numeric_literal(token: str, *, currency_hint: bool = False) -> list[tuple[float, float, list[str]]]:
    raw = (token or "").strip().lower()
    if not raw:
        return []
    raw = raw.replace("r$", "").strip()
    if not raw:
        return []

    warnings: list[str] = []
    sign = 1.0
    if raw.startswith(("-", "+")):
        sign = -1.0 if raw[0] == "-" else 1.0
        raw = raw[1:]

    if not re.fullmatch(r"\d[\d.,]*", raw):
        return []

    if "." in raw and "," in raw:
        if raw.rfind(",") > raw.rfind("."):
            normalized = raw.replace(".", "").replace(",", ".")
        else:
            normalized = raw.replace(",", "")
        try:
            return [(sign * float(normalized), 0.97, warnings)]
        except ValueError:
            return []

    if "," in raw:
        parts = raw.split(",")
        if len(parts) == 2:
            left, right = parts
            if right and len(right) == 3 and left and len(left) <= 3:
                high = sign * float(left + right)
                low = sign * float(f"{left}.{right}")
                warn = ["ambiguous_comma_separator"]
                if currency_hint:
                    return [
                        (high, 0.76, warn),
                        (low, 0.38, warn + ["decimal_interpretation_low_priority"]),
                    ]
                return [
                    (high, 0.68, warn),
                    (low, 0.58, warn),
                ]
            try:
                return [(sign * float(f"{left}.{right}"), 0.93, warnings)]
            except ValueError:
                return []
        # handle 1,200,500 style
        try:
            return [(sign * float("".join(parts)), 0.86, ["comma_grouping_assumed"])]
        except ValueError:
            return []

    if "." in raw:
        parts = raw.split(".")
        if len(parts) >= 2 and all(parts):
            if len(parts) > 2 and all(len(chunk) == 3 for chunk in parts[1:]):
                try:
                    return [(sign * float("".join(parts)), 0.9, warnings)]
                except ValueError:
                    return []
            if len(parts) == 2 and len(parts[1]) == 3 and len(parts[0]) <= 3:
                high = sign * float("".join(parts))
                low = sign * float(raw)
                warn = ["ambiguous_dot_separator"]
                if currency_hint:
                    return [(high, 0.79, warn), (low, 0.4, warn + ["decimal_interpretation_low_priority"])]
                return [(high, 0.7, warn), (low, 0.56, warn)]
        try:
            return [(sign * float(raw), 0.9, warnings)]
        except ValueError:
            return []

    try:
        return [(sign * float(raw), 0.99, warnings)]
    except ValueError:
        return []


def _parse_integer_word_tokens(tokens: Iterable[str]) -> tuple[float, float, bool, list[str]] | None:
    seq = [_canonical_word(token) for token in tokens if token]
    if not seq:
        return None

    total = 0.0
    current = 0.0
    sign = 1.0
    seen_numeric = False
    used_scale = False
    warnings: list[str] = []

    for idx, token in enumerate(seq):
        if token in _CONNECTOR_WORDS or token in _CURRENCY_WORDS:
            continue
        if token in _NOISE_WORDS:
            continue

        if token in _NEGATIVE_WORDS and idx == 0:
            sign = -1.0
            continue

        if token in _UNIT_WORDS:
            current += _UNIT_WORDS[token]
            seen_numeric = True
            continue

        if token in _TEEN_WORDS:
            current += _TEEN_WORDS[token]
            seen_numeric = True
            continue

        if token in _TENS_WORDS:
            current += _TENS_WORDS[token]
            seen_numeric = True
            continue

        if token in _HUNDREDS_WORDS:
            current += _HUNDREDS_WORDS[token]
            seen_numeric = True
            continue

        if token in _SCALE_WORDS:
            seen_numeric = True
            used_scale = True
            scale = _SCALE_WORDS[token]
            group = current if current else 1.0
            total += group * scale
            current = 0.0
            continue

        if token in _SLANG_THOUSAND:
            seen_numeric = True
            used_scale = True
            base = total + current
            if base == 0:
                base = 1.0
            total = base * 1000.0
            current = 0.0
            warnings.append("slang_thousand_detected")
            continue

        if token in _HALF_WORDS:
            seen_numeric = True
            if total == 0 and current == 0:
                current = 0.5
            else:
                current += 0.5
            continue

        return None

    if not seen_numeric:
        return None

    value = sign * (total + current)
    confidence = 0.95 if used_scale else 0.96
    return value, confidence, used_scale, warnings


def _build_word_candidates(seq: list[str]) -> list[tuple[float, float, list[str]]]:
    if not seq:
        return []
    tokens = [_canonical_word(token) for token in seq]
    candidates: list[tuple[float, float, list[str]]] = []

    if any(token in _DECIMAL_MARKERS for token in tokens):
        marker_idx = next(idx for idx, token in enumerate(tokens) if token in _DECIMAL_MARKERS)
        left_tokens = tokens[:marker_idx]
        right_tokens = tokens[marker_idx + 1:]
        left_parsed = _parse_integer_word_tokens(left_tokens)
        right_parsed = _parse_integer_word_tokens(right_tokens)
        if left_parsed and right_parsed:
            left_value, left_conf, _, left_warn = left_parsed
            right_value, right_conf, _, right_warn = right_parsed
            right_abs = abs(right_value)
            if right_abs < 1000:
                divisor = 100.0 if right_abs >= 10 else 10.0
                decimal = left_value + (right_abs / divisor if left_value >= 0 else -(right_abs / divisor))
                warnings = list(left_warn) + list(right_warn)
                candidates.append((decimal, min(left_conf, right_conf) - 0.04, warnings))

    if len(tokens) >= 2 and tokens[-1] in _HALF_WORDS:
        prefix = list(tokens[:-1])
        if prefix and prefix[-1] in _CONNECTOR_WORDS:
            prefix = prefix[:-1]
        parsed = _parse_integer_word_tokens(prefix)
        if parsed:
            base, conf, _, warnings = parsed
            half_value = base + (0.5 if base >= 0 else -0.5)
            candidates.append((half_value, conf - 0.08, warnings + ["fraction_half_detected"]))

    connector_decimal_possible = False
    if "e" in tokens:
        split_idx = len(tokens) - 1 - tokens[::-1].index("e")
        left_tokens = tokens[:split_idx]
        right_tokens = tokens[split_idx + 1:]
        left_parsed = _parse_integer_word_tokens(left_tokens)
        right_parsed = _parse_integer_word_tokens(right_tokens)
        if left_parsed and right_parsed:
            left_value, left_conf, left_has_scale, left_warn = left_parsed
            right_value, right_conf, right_has_scale, right_warn = right_parsed
            right_abs = abs(right_value)
            has_currency = any(token in _CURRENCY_WORDS for token in tokens)
            has_centavo = any(token in {"centavo", "centavos"} for token in tokens)
            left_has_hundreds = any(token in _HUNDREDS_WORDS or token in _SCALE_WORDS for token in left_tokens)
            decimal_possible = (
                right_abs < 100
                and not right_has_scale
                and (
                    has_centavo
                    or (has_currency and not left_has_hundreds and abs(left_value) < 1000)
                    or (not left_has_hundreds and abs(left_value) < 1000)
                )
            )
            if decimal_possible:
                connector_decimal_possible = True
                decimal = left_value + (right_abs / 100.0 if left_value >= 0 else -(right_abs / 100.0))
                candidates.append(
                    (
                        decimal,
                        min(left_conf, right_conf) - 0.18,
                        list(left_warn) + list(right_warn) + ["interpreted_connector_as_decimal"],
                    )
                )
            # Only keep additive ambiguity for small non-scale phrases.
            # For expressions like "vinte e cinco mil", summing sides would
            # create a bogus value (20 + 5000 = 5020), so skip it when either
            # side already carries a scale word.
            if not left_has_scale and not right_has_scale:
                summed = left_value + right_value
                candidates.append(
                    (
                        summed,
                        min(left_conf, right_conf) - 0.28,
                        list(left_warn) + list(right_warn) + ["ambiguous_connector_sum"],
                    )
                )

    parsed_default = _parse_integer_word_tokens(tokens)
    if parsed_default:
        default_value, default_conf, _, default_warn = parsed_default
        if connector_decimal_possible and tokens.count("e") >= 2:
            default_conf -= 0.32
            default_warn = list(default_warn) + ["connector_sequence_maybe_decimal"]
        candidates.append((default_value, default_conf, default_warn))

    dedup: dict[float, tuple[float, list[str]]] = {}
    for value, confidence, warnings in candidates:
        value_key = round(float(value), 6)
        confidence = max(0.01, min(1.0, float(confidence)))
        existing = dedup.get(value_key)
        if existing is None or confidence > existing[0]:
            dedup[value_key] = (confidence, list(dict.fromkeys(warnings)))

    return [(value, conf, warns) for value, (conf, warns) in dedup.items()]


def _build_digit_scale_candidates(
    tokens: list[tuple[str, int, int]],
    normalized_text: str,
    index: int,
    literal_candidates: list[tuple[float, float, list[str]]],
) -> tuple[list[NumberCandidate], int]:
    """
    Compose values such as "10 mil" or "1,5 milhao" from a digit literal
    followed by a scale word.
    """
    if not literal_candidates or index >= len(tokens) - 1:
        return [], index + 1

    cursor = index + 1
    skipped = 0
    while cursor < len(tokens):
        marker = _canonical_word(tokens[cursor][0])
        if marker in _CONNECTOR_WORDS or marker in _NOISE_WORDS:
            skipped += 1
            if skipped > 2:
                return [], index + 1
            cursor += 1
            continue
        break

    if cursor >= len(tokens):
        return [], index + 1

    scale_token = _canonical_word(tokens[cursor][0])
    if scale_token in _SCALE_WORDS:
        scale = float(_SCALE_WORDS[scale_token])
        extra_warnings = ["digit_scale_composition"]
    elif scale_token in _SLANG_THOUSAND:
        scale = 1000.0
        extra_warnings = ["digit_scale_composition", "slang_thousand_detected"]
    else:
        return [], index + 1

    phrase_end = cursor
    while phrase_end + 1 < len(tokens):
        nxt = _canonical_word(tokens[phrase_end + 1][0])
        if nxt in _CURRENCY_WORDS:
            phrase_end += 1
            continue
        break

    start = tokens[index][1]
    end = tokens[phrase_end][2]
    phrase = normalized_text[start:end]

    composed: list[NumberCandidate] = []
    for value, confidence, warnings in literal_candidates:
        composed_warnings = list(dict.fromkeys(list(warnings) + extra_warnings))
        composed_confidence = max(0.01, min(1.0, float(confidence) - 0.015))
        composed.append(
            NumberCandidate(
                value=float(value) * scale,
                confidence=composed_confidence,
                text=phrase,
                start=start,
                end=end,
                source="digit_scale",
                warnings=composed_warnings,
            )
        )

    return composed, phrase_end + 1


def extract_number_candidates_ptbr(text: str) -> list[NumberCandidate]:
    normalized = normalize_ptbr_text(text)
    if not normalized:
        return []

    tokens = _tokenize(normalized)
    if not tokens:
        return []

    candidates: list[NumberCandidate] = []
    index = 0
    while index < len(tokens):
        token, start, end = tokens[index]
        canonical = _canonical_word(token)

        token_is_digit_literal = bool(token and token.lstrip("+-") and token.lstrip("+-")[0].isdigit())
        if token_is_digit_literal:
            nearby = {
                _canonical_word(tokens[pos][0])
                for pos in range(max(0, index - 2), min(len(tokens), index + 3))
            }
            currency_hint = bool(nearby.intersection(_CURRENCY_WORDS))
            literal_candidates = _parse_numeric_literal(token, currency_hint=currency_hint)
            if (
                index > 0
                and _canonical_word(tokens[index - 1][0]) in _NEGATIVE_WORDS
                and literal_candidates
            ):
                literal_candidates = [
                    (
                        (-abs(value) if value >= 0 else value),
                        confidence,
                        list(dict.fromkeys(list(warnings) + ["explicit_negative_word"])),
                    )
                    for value, confidence, warnings in literal_candidates
                ]
            scale_candidates, next_index = _build_digit_scale_candidates(
                tokens,
                normalized,
                index,
                literal_candidates,
            )
            if scale_candidates:
                candidates.extend(scale_candidates)
                index = max(next_index, index + 1)
                continue

            for value, confidence, warnings in literal_candidates:
                candidates.append(
                    NumberCandidate(
                        value=float(value),
                        confidence=confidence,
                        text=normalized[start:end],
                        start=start,
                        end=end,
                        source="digit",
                        warnings=warnings,
                    )
                )
            index += 1
            continue

        if canonical in _INTENT_STOP_WORDS and not _is_number_core_word(canonical):
            index += 1
            continue

        if not _is_number_core_word(canonical) and canonical not in _NEGATIVE_WORDS:
            index += 1
            continue

        run_end = index
        while run_end < len(tokens):
            run_token = _canonical_word(tokens[run_end][0])
            if _is_number_related_word(run_token):
                run_end += 1
                continue
            break

        run_tokens = [tokens[pos][0] for pos in range(index, run_end)]
        run_start = tokens[index][1]
        run_final = tokens[run_end - 1][2]
        phrase = normalized[run_start:run_final]
        parsed_candidates = _build_word_candidates(run_tokens)
        for value, confidence, warnings in parsed_candidates:
            candidates.append(
                NumberCandidate(
                    value=float(value),
                    confidence=confidence,
                    text=phrase,
                    start=run_start,
                    end=run_final,
                    source="word",
                    warnings=warnings,
                )
            )
        index = run_end if run_end > index else index + 1

    # Remove duplicates by (value,start,end), keeping highest confidence candidate.
    deduped: dict[tuple[float, int, int], NumberCandidate] = {}
    for item in candidates:
        key = (round(float(item.value), 6), item.start, item.end)
        existing = deduped.get(key)
        if existing is None or item.confidence > existing.confidence:
            deduped[key] = item

    ordered = sorted(
        deduped.values(),
        key=lambda c: (c.confidence, len(c.text), c.end),
        reverse=True,
    )

    # Drop isolated article-like "um/uma" candidates when a stronger non-trivial
    # numeric expression also exists (e.g., "uma receita de dois mil reais").
    def _is_standalone_article(candidate: NumberCandidate) -> bool:
        token = _canonical_word((candidate.text or "").strip())
        return (
            candidate.source == "word"
            and token in {"um", "uma"}
            and math.isclose(float(candidate.value), 1.0, rel_tol=1e-9, abs_tol=1e-9)
        )

    if len(ordered) > 1:
        has_substantive_candidate = any(
            (not _is_standalone_article(candidate)) and abs(float(candidate.value)) >= 2.0
            for candidate in ordered
        )
        if has_substantive_candidate:
            filtered = [candidate for candidate in ordered if not _is_standalone_article(candidate)]
            if filtered:
                ordered = filtered

    return ordered


def parse_ptbr_number(text: str) -> ParseResult:
    normalized = normalize_ptbr_text(text)
    candidates = extract_number_candidates_ptbr(text)
    if not candidates:
        return ParseResult(
            value=None,
            confidence=0.0,
            spans=[],
            normalized_text=normalized,
            warnings=["no_numeric_value_found"],
            candidates=[],
        )

    top = candidates[0]
    warnings = list(top.warnings)
    if len(candidates) > 1:
        second = candidates[1]
        if not math.isclose(top.value, second.value, rel_tol=1e-9, abs_tol=1e-9):
            if second.confidence >= top.confidence - 0.12:
                warnings.append("multiple_candidates_close_confidence")
            warnings.append("multiple_numeric_candidates")

    if top.confidence < 0.6:
        warnings.append("low_parse_confidence")

    return ParseResult(
        value=float(top.value),
        confidence=round(float(top.confidence), 4),
        spans=[
            {
                "start": int(top.start),
                "end": int(top.end),
                "text": top.text,
                "source": top.source,
            }
        ],
        normalized_text=normalized,
        warnings=list(dict.fromkeys(warnings)),
        candidates=[candidate.to_dict() for candidate in candidates],
    )


_ONES = {
    0: "zero",
    1: "um",
    2: "dois",
    3: "tres",
    4: "quatro",
    5: "cinco",
    6: "seis",
    7: "sete",
    8: "oito",
    9: "nove",
}

_TEENS_NUMBERS = {
    10: "dez",
    11: "onze",
    12: "doze",
    13: "treze",
    14: "quatorze",
    15: "quinze",
    16: "dezesseis",
    17: "dezessete",
    18: "dezoito",
    19: "dezenove",
}

_TENS_NUMBERS = {
    20: "vinte",
    30: "trinta",
    40: "quarenta",
    50: "cinquenta",
    60: "sessenta",
    70: "setenta",
    80: "oitenta",
    90: "noventa",
}

_HUNDREDS_NUMBERS = {
    100: "cem",
    200: "duzentos",
    300: "trezentos",
    400: "quatrocentos",
    500: "quinhentos",
    600: "seiscentos",
    700: "setecentos",
    800: "oitocentos",
    900: "novecentos",
}


def _int_to_words_ptbr(value: int) -> str:
    if value < 0:
        return "menos " + _int_to_words_ptbr(abs(value))
    if value <= 9:
        return _ONES[value]
    if value <= 19:
        return _TEENS_NUMBERS[value]
    if value < 100:
        tens = (value // 10) * 10
        remainder = value % 10
        if remainder == 0:
            return _TENS_NUMBERS[tens]
        return f"{_TENS_NUMBERS[tens]} e {_ONES[remainder]}"
    if value < 1000:
        if value in _HUNDREDS_NUMBERS:
            return _HUNDREDS_NUMBERS[value]
        hundreds = (value // 100) * 100
        remainder = value % 100
        if hundreds == 100:
            return f"cento e {_int_to_words_ptbr(remainder)}"
        return f"{_HUNDREDS_NUMBERS[hundreds]} e {_int_to_words_ptbr(remainder)}"
    if value < 1_000_000:
        thousands = value // 1000
        remainder = value % 1000
        if thousands == 1:
            prefix = "mil"
        else:
            prefix = f"{_int_to_words_ptbr(thousands)} mil"
        if remainder == 0:
            return prefix
        connector = " e " if remainder < 100 else " "
        return prefix + connector + _int_to_words_ptbr(remainder)
    if value < 1_000_000_000:
        millions = value // 1_000_000
        remainder = value % 1_000_000
        million_word = "milhao" if millions == 1 else "milhoes"
        prefix = f"{_int_to_words_ptbr(millions)} {million_word}"
        if remainder == 0:
            return prefix
        connector = " e " if remainder < 100 else " "
        return prefix + connector + _int_to_words_ptbr(remainder)

    billions = value // 1_000_000_000
    remainder = value % 1_000_000_000
    billion_word = "bilhao" if billions == 1 else "bilhoes"
    prefix = f"{_int_to_words_ptbr(billions)} {billion_word}"
    if remainder == 0:
        return prefix
    connector = " e " if remainder < 100 else " "
    return prefix + connector + _int_to_words_ptbr(remainder)


def number_to_words_ptbr(value: float | int, *, currency: bool = False) -> str:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return "valor invalido"

    negative = numeric < 0
    numeric = abs(numeric)
    integer = int(math.floor(numeric))
    decimals = int(round((numeric - integer) * 100))

    if decimals == 100:
        integer += 1
        decimals = 0

    integer_words = _int_to_words_ptbr(integer)
    if currency:
        unit = "real" if integer == 1 else "reais"
        base = f"{integer_words} {unit}"
        if decimals > 0:
            cent_unit = "centavo" if decimals == 1 else "centavos"
            base = f"{base} e {_int_to_words_ptbr(decimals)} {cent_unit}"
    else:
        base = integer_words
        if decimals > 0:
            base = f"{base} virgula {_int_to_words_ptbr(decimals)}"

    if negative:
        return f"menos {base}"
    return base
