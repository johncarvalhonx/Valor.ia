import os
import shutil

from app.config import DB_PATH, TTS_OUTPUT_DIR


def reset_demo(confirm: bool = True) -> None:
    """
    Remove the existing demo database and TTS files.

    This is safe for local development / presentations and does not recreate
    any data by itself. Run `tools/seed_demo_data.py` afterwards to populate.
    """
    if confirm:
        answer = input(
            "This will delete the current finance.db and all files in "
            f"{TTS_OUTPUT_DIR!r}. Continue? [y/N] "
        ).strip().lower()
        if answer not in {"y", "yes"}:
            print("Aborted.")
            return

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"Deleted database file: {DB_PATH}")
    else:
        print(f"No database file found at: {DB_PATH}")

    if os.path.isdir(TTS_OUTPUT_DIR):
        count = 0
        for name in os.listdir(TTS_OUTPUT_DIR):
            path = os.path.join(TTS_OUTPUT_DIR, name)
            try:
                if os.path.isfile(path):
                    os.remove(path)
                    count += 1
                elif os.path.isdir(path):
                    shutil.rmtree(path)
                    count += 1
            except OSError as exc:
                print(f"Could not remove {path}: {exc}")
        print(f"Removed {count} file(s) from {TTS_OUTPUT_DIR}")
    else:
        print(f"No TTS output directory found at: {TTS_OUTPUT_DIR}")


if __name__ == "__main__":
    reset_demo(confirm=True)

