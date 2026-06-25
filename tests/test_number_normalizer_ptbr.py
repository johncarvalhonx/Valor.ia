import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from app.number_normalizer_ptbr import number_to_words_ptbr, parse_ptbr_number


def test_parse_ptbr_number_does_not_create_5020_from_vinte_e_cinco_mil():
    parsed = parse_ptbr_number("adicione vinte e cinco mil reais")
    assert parsed.value == 25000.0
    assert "multiple_numeric_candidates" not in parsed.warnings
    values = {candidate["value"] for candidate in parsed.candidates}
    assert 25000.0 in values
    assert 5020.0 not in values


def test_parse_ptbr_number_keeps_compound_thousand_plus_units():
    parsed = parse_ptbr_number("adicionar cinco mil e vinte reais")
    assert parsed.value == 5020.0
    assert "multiple_numeric_candidates" not in parsed.warnings


def test_parse_ptbr_number_keeps_thirty_two_thousand_unambiguous():
    parsed = parse_ptbr_number("adicionar trinta e dois mil reais")
    assert parsed.value == 32000.0
    values = {candidate["value"] for candidate in parsed.candidates}
    assert 2030.0 not in values


def test_parse_ptbr_number_bulk_roundtrip_for_thousands():
    thousands = [1, 2, 3, 5, 8, 10, 12, 20, 25, 32, 50, 99]
    tails = [0, 1, 5, 10, 20, 25, 40, 99, 100, 120, 250, 500, 999]

    for thousand in thousands:
        for tail in tails:
            value = float(thousand * 1000 + tail)
            phrase = f"adicionar {number_to_words_ptbr(value, currency=True)}"
            parsed = parse_ptbr_number(phrase)
            assert parsed.value == pytest.approx(value, abs=1e-6)
            assert "multiple_numeric_candidates" not in parsed.warnings


def test_parse_ptbr_number_bulk_roundtrip_for_millions():
    millions = [1, 2, 3, 5, 8, 10, 12, 21, 34, 55, 99]
    thousands = [0, 1, 5, 10, 25, 99, 100, 250, 999]
    tails = [0, 1, 5, 10, 20, 55, 99, 100, 321, 999]

    for million in millions:
        for thousand in thousands:
            for tail in tails:
                value = float(million * 1_000_000 + thousand * 1000 + tail)
                phrase = f"adicionar {number_to_words_ptbr(value, currency=True)}"
                parsed = parse_ptbr_number(phrase)
                assert parsed.value == pytest.approx(value, abs=1e-6)
                assert "multiple_numeric_candidates" not in parsed.warnings


def test_parse_ptbr_number_bulk_roundtrip_for_billions():
    billions = [1, 2, 3, 5, 8, 10, 12]
    millions = [0, 1, 5, 10, 25, 99, 250, 999]
    thousands = [0, 1, 10, 25, 99, 250, 999]
    tails = [0, 1, 20, 99, 321, 999]

    for billion in billions:
        for million in millions:
            for thousand in thousands:
                for tail in tails:
                    value = float(
                        billion * 1_000_000_000
                        + million * 1_000_000
                        + thousand * 1000
                        + tail
                    )
                    phrase = f"adicionar {number_to_words_ptbr(value, currency=True)}"
                    parsed = parse_ptbr_number(phrase)
                    assert parsed.value == pytest.approx(value, abs=1e-6)
                    assert "multiple_numeric_candidates" not in parsed.warnings


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("adicionar um milhao e vinte mil reais", 1_020_000.0),
        ("adicionar dois milhoes e cinquenta mil reais", 2_050_000.0),
        ("adicionar um bilhao e cinco mil reais", 1_000_005_000.0),
        ("adicionar mil e duzentos reais", 1200.0),
        ("adicionar trinta e cinco mil e quarenta reais", 35040.0),
    ],
)
def test_parse_ptbr_number_large_scale_expressions(text, expected):
    parsed = parse_ptbr_number(text)
    assert parsed.value == pytest.approx(expected, abs=1e-6)
    assert parsed.confidence >= 0.9


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("adicionar um bilhao e vinte e cinco mil e quarenta e dois reais", 1_000_025_042.0),
        ("adicionar um bilhao vinte e cinco mil quarenta e dois reais", 1_000_025_042.0),
        ("adicionar dois bilhoes trezentos mil reais", 2_000_300_000.0),
        ("adicionar tres milhoes doiscentos mil reais", 3_200_000.0),
        ("adicionar doiscentos e cinco mil reais", 205_000.0),
        ("adicionar dezaseis mil reais", 16_000.0),
        ("adicionar dezecete mil reais", 17_000.0),
        ("adicionar dezesete mil reais", 17_000.0),
        ("adicionar dezessies mil reais", 16_000.0),
    ],
)
def test_parse_ptbr_number_stt_noisy_large_scale_variants(text, expected):
    parsed = parse_ptbr_number(text)
    assert parsed.value == pytest.approx(expected, abs=1e-6)
    assert parsed.confidence >= 0.9
    assert "multiple_numeric_candidates" not in parsed.warnings


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("adicionar -10 reais", -10.0),
        ("adicionar menos 10 reais", -10.0),
        ("adicionar menos 10 mil reais", -10_000.0),
    ],
)
def test_parse_ptbr_number_preserves_negative_sign(text, expected):
    parsed = parse_ptbr_number(text)
    assert parsed.value == pytest.approx(expected, abs=1e-6)
    assert parsed.confidence >= 0.85
