from datetime import datetime, timedelta, timezone

from app import core, db


def seed_demo() -> None:
    """
    Populate the database with a small, coherent set of demo data.

    - A few incomes and expenses spread across the current month.
    - Budgets for the main categories.
    """
    db.init_db()

    now = datetime.now(timezone.utc)
    start = now.replace(day=1, hour=9, minute=0, second=0, microsecond=0)

    def at(days_offset: int, hour: int) -> str:
        return (start + timedelta(days=days_offset, hours=hour)).isoformat()

    # Clear previous data for reproducible demos.
    with db.get_conn() as conn:
        c = conn.cursor()
        c.execute("DELETE FROM logs")
        c.execute("DELETE FROM transactions")
        c.execute("DELETE FROM budgets")
        conn.commit()

    # Incomes
    db.add_transaction("income", 4000.0, "general", ts=at(0, 0))   # salary
    db.add_transaction("income", 500.0, "general", ts=at(5, 14))   # freelancing
    db.add_transaction("income", 800.0, "general", ts=at(10, 11))  # bonus

    # Expenses
    db.add_transaction("expense", 60.0, "food", ts=at(1, 12))
    db.add_transaction("expense", 45.0, "transport", ts=at(2, 8))
    db.add_transaction("expense", 120.0, "market", ts=at(3, 18))
    db.add_transaction("expense", 300.0, "bills", ts=at(4, 19))
    db.add_transaction("expense", 80.0, "entertainment", ts=at(6, 21))
    db.add_transaction("expense", 40.0, "health", ts=at(8, 16))

    # Budgets
    db.set_budget("food", 400.0)
    db.set_budget("transport", 200.0)
    db.set_budget("market", 600.0)
    db.set_budget("bills", 800.0)
    db.set_budget("entertainment", 300.0)
    db.set_budget("health", 250.0)

    summary = core.get_summary()
    print("Demo data seeded.")
    print(
        f"Balance: {summary['balance']:.2f}, "
        f"Income (month): {summary['income_month']:.2f}, "
        f"Expenses (month): {summary['expense_month']:.2f}"
    )


if __name__ == "__main__":
    seed_demo()

