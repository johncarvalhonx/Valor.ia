import argparse
import json

from app import nlu
from app.config import DB_PATH, NLU_MODEL_PATH
from app.sqlite_runtime import prepare_sqlite_runtime

prepare_sqlite_runtime()
import sqlite3


def fetch_log_samples(limit=None, min_confidence=0.4, include_failed=False):
    samples = []
    conn = sqlite3.connect(DB_PATH)
    try:
        cursor = conn.cursor()
        query = """
        SELECT raw_text, intent, slots, success
        FROM logs
        WHERE intent IS NOT NULL AND intent != ''
        ORDER BY id DESC
        """
        if limit:
            cursor.execute(query + " LIMIT ?", (limit,))
        else:
            cursor.execute(query)

        for raw_text, intent, slots_json, success in cursor.fetchall():
            if not raw_text or not intent:
                continue
            if not include_failed and not success:
                continue
            confidence = 0.0
            if slots_json:
                try:
                    slots_payload = json.loads(slots_json)
                    confidence = float(slots_payload.get("confidence") or 0.0)
                except (ValueError, json.JSONDecodeError, TypeError):
                    confidence = 0.0
            if confidence < min_confidence:
                continue
            samples.append((raw_text, intent))
    finally:
        conn.close()
    return samples


def main():
    parser = argparse.ArgumentParser(description="Treina o modelo de NLU e salva em disco.")
    parser.add_argument("--from-logs", action="store_true",
                        help="Inclui frases armazenadas nos logs do banco de dados.")
    parser.add_argument("--limit", type=int, default=None,
                        help="Quantidade maxima de logs usados no treinamento.")
    parser.add_argument("--min-confidence", type=float, default=0.4,
                        help="Confianca minima para exemplos vindos dos logs.")
    parser.add_argument("--include-failed", action="store_true",
                        help="Inclui comandos marcados como insucesso nos logs.")
    parser.add_argument("--output", default=NLU_MODEL_PATH,
                        help="Caminho do arquivo .json para salvar o modelo.")
    args = parser.parse_args()

    samples = list(nlu.INTENT_DATA)
    if args.from_logs:
        samples.extend(
            fetch_log_samples(
                limit=args.limit,
                min_confidence=args.min_confidence,
                include_failed=args.include_failed,
            )
        )

    if not samples:
        raise SystemExit("Nenhum exemplo disponivel para treinar o modelo.")

    model = nlu.train_model(samples)
    nlu.save_model(model, args.output)
    print(f"Modelo treinado com {len(samples)} exemplos e salvo em {args.output}")


if __name__ == "__main__":
    main()
