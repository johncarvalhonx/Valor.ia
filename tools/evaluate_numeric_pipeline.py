from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import NUMERIC_PARSE_CONFIDENCE_THRESHOLD
from app.number_normalizer_ptbr import parse_ptbr_number


BASELINE_PT_NUMBER_WORDS = {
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
    "dez": 10,
    "onze": 11,
    "doze": 12,
    "treze": 13,
    "quatorze": 14,
    "quinze": 15,
    "dezesseis": 16,
    "dezessete": 17,
    "dezoito": 18,
    "dezenove": 19,
    "vinte": 20,
    "trinta": 30,
    "quarenta": 40,
    "cinquenta": 50,
    "sessenta": 60,
    "setenta": 70,
    "oitenta": 80,
    "noventa": 90,
    "cem": 100,
}

BASELINE_SCALE_WORDS = {
    "mil": 1000,
    "milhar": 1000,
    "milhares": 1000,
    "milhao": 1_000_000,
    "milhoes": 1_000_000,
    "bilhao": 1_000_000_000,
    "bilhoes": 1_000_000_000,
}


def _normalize(text: str) -> str:
    if not text:
        return ""
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    ).lower()


def _baseline_word_numbers_in_text(normalized_text: str) -> list[float]:
    tokens = re.findall(r"[a-z]+", normalized_text)
    if not tokens:
        return []

    numbers = []
    total = 0
    current = 0
    active = False

    for token in tokens:
        if token == "e":
            continue

        value = BASELINE_PT_NUMBER_WORDS.get(token)
        scale = BASELINE_SCALE_WORDS.get(token)

        if value is not None:
            current += value
            active = True
            continue

        if scale:
            active = True
            current = max(1, current) * scale
            total += current
            current = 0
            continue

        if active:
            numbers.append(total + current)
        total = 0
        current = 0
        active = False

    if active:
        numbers.append(total + current)
    return [float(n) for n in numbers if n]


def baseline_parse_amount(text: str) -> float | None:
    lowered = (text or "").lower()
    normalized = _normalize(text)

    cleaned = re.sub(r"(r\$|\breais\b|\bdollars?\b|\busd\b|\beur\b|\beuros?\b)", " ", lowered)
    nums = re.findall(r"(\d+[.,]?\d*)", cleaned.replace(",", "."))
    candidates = []
    for raw in nums:
        try:
            candidates.append(float(raw))
        except ValueError:
            continue

    candidates.extend(_baseline_word_numbers_in_text(normalized))
    if not candidates:
        return None
    top = max(candidates)
    if top == 0:
        return candidates[-1]
    return float(top)


def _is_close(left: float | None, right: float | None, abs_tol: float = 1e-3) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return math.isclose(float(left), float(right), abs_tol=abs_tol, rel_tol=1e-9)


def _wer(reference: str, hypothesis: str) -> float:
    ref = reference.split()
    hyp = hypothesis.split()
    if not ref:
        return 0.0 if not hyp else 1.0
    dp = [[0] * (len(hyp) + 1) for _ in range(len(ref) + 1)]
    for i in range(len(ref) + 1):
        dp[i][0] = i
    for j in range(len(hyp) + 1):
        dp[0][j] = j
    for i in range(1, len(ref) + 1):
        for j in range(1, len(hyp) + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )
    return dp[-1][-1] / len(ref)


def evaluate(dataset: list[dict], confidence_threshold: float) -> dict:
    rows = []
    baseline_correct = 0
    improved_correct = 0
    ambiguous_count = 0
    false_positive_exec = 0
    wers = []

    for sample in dataset:
        text = sample.get("text", "")
        expected = sample.get("expected")
        baseline_value = baseline_parse_amount(text)
        improved_result = parse_ptbr_number(text)
        improved_value = improved_result.value

        baseline_hit = _is_close(baseline_value, expected)
        improved_hit = _is_close(improved_value, expected)
        ambiguous = any(
            ("multiple" in warning or "ambiguous" in warning)
            for warning in improved_result.warnings
        )

        if baseline_hit:
            baseline_correct += 1
        if improved_hit:
            improved_correct += 1
        if ambiguous:
            ambiguous_count += 1

        if (not improved_hit) and (not ambiguous) and (improved_result.confidence >= confidence_threshold):
            false_positive_exec += 1

        if sample.get("stt_reference") and sample.get("stt_hypothesis"):
            wers.append(
                _wer(
                    _normalize(sample["stt_reference"]),
                    _normalize(sample["stt_hypothesis"]),
                )
            )

        rows.append(
            {
                "id": sample.get("id"),
                "text": text,
                "expected": expected,
                "baseline": baseline_value,
                "improved": improved_value,
                "baseline_correct": baseline_hit,
                "improved_correct": improved_hit,
                "improved_confidence": improved_result.confidence,
                "improved_warnings": improved_result.warnings,
            }
        )

    total = max(len(dataset), 1)
    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "cases": len(dataset),
        "metrics": {
            "numeric_accuracy_before": round(baseline_correct / total, 4),
            "numeric_accuracy_after": round(improved_correct / total, 4),
            "ambiguity_rate_after": round(ambiguous_count / total, 4),
            "false_positive_without_confirmation_after": round(false_positive_exec / total, 4),
            "wer_avg": round(sum(wers) / len(wers), 4) if wers else None,
            "wer_samples": len(wers),
        },
        "rows": rows,
    }
    return report


def _render_markdown(report: dict) -> str:
    metrics = report["metrics"]
    rows = report["rows"]

    regressions = [row for row in rows if (not row["improved_correct"])]
    improvements = [
        row for row in rows if row["improved_correct"] and not row["baseline_correct"]
    ]

    lines = [
        "# Numeric Reliability Report",
        "",
        f"- Timestamp: {report['timestamp']}",
        f"- Cases: {report['cases']}",
        f"- Numeric accuracy (before): {metrics['numeric_accuracy_before']:.2%}",
        f"- Numeric accuracy (after): {metrics['numeric_accuracy_after']:.2%}",
        f"- Ambiguity rate (after): {metrics['ambiguity_rate_after']:.2%}",
        f"- False positives without confirmation (after): {metrics['false_positive_without_confirmation_after']:.2%}",
    ]

    if metrics.get("wer_avg") is not None:
        lines.append(f"- WER avg: {metrics['wer_avg']:.4f} (samples={metrics['wer_samples']})")

    lines.extend(
        [
            "",
            "## Cases improved by the new parser",
        ]
    )
    if improvements:
        for row in improvements[:10]:
            lines.append(
                f"- {row['id']}: expected={row['expected']} baseline={row['baseline']} improved={row['improved']}"
            )
    else:
        lines.append("- None")

    lines.extend(
        [
            "",
            "## Remaining regressions / risky cases",
        ]
    )
    if regressions:
        for row in regressions[:10]:
            lines.append(
                f"- {row['id']}: expected={row['expected']} improved={row['improved']} warnings={row['improved_warnings']}"
            )
    else:
        lines.append("- None")

    lines.extend(
        [
            "",
            "## Full case table",
            "",
            "| id | expected | baseline | improved | baseline_ok | improved_ok | warnings |",
            "|---|---:|---:|---:|:---:|:---:|---|",
        ]
    )
    for row in rows:
        lines.append(
            "| {id} | {expected} | {baseline} | {improved} | {baseline_correct} | {improved_correct} | {warnings} |".format(
                id=row["id"],
                expected=row["expected"],
                baseline=row["baseline"],
                improved=row["improved"],
                baseline_correct="Y" if row["baseline_correct"] else "N",
                improved_correct="Y" if row["improved_correct"] else "N",
                warnings=", ".join(row["improved_warnings"]),
            )
        )
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Evaluate numeric parsing reliability (before vs after).")
    parser.add_argument(
        "--dataset",
        default=str(ROOT / "tools" / "numeric_eval_dataset.json"),
        help="Dataset JSON path.",
    )
    parser.add_argument(
        "--output-json",
        default=str(ROOT / "logs" / "numeric_eval_report.json"),
        help="Output JSON report path.",
    )
    parser.add_argument(
        "--output-md",
        default=str(ROOT / "docs" / "numeric_reliability_report.md"),
        help="Output Markdown report path.",
    )
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=float(NUMERIC_PARSE_CONFIDENCE_THRESHOLD),
        help="Threshold used to estimate false positives without confirmation.",
    )
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    report = evaluate(dataset, confidence_threshold=float(args.confidence_threshold))

    output_json = Path(args.output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(report, ensure_ascii=True, indent=2), encoding="utf-8")

    output_md = Path(args.output_md)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(_render_markdown(report), encoding="utf-8")

    print(f"Numeric evaluation complete. JSON: {output_json}")
    print(f"Numeric evaluation complete. Markdown: {output_md}")
    print(json.dumps(report["metrics"], ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
