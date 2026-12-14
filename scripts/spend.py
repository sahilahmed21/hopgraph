"""Total paid spend of the MultiHop-RAG runs (ledger rows with cached=0, usd = tokens x assumed price).

Usage: python scripts/spend.py <ledger.sqlite> <limit_usd>
Prints each run id and the total; exits 2 if the total has reached the limit, so a shell script can stop before the next call."""
import sqlite3
import sys


def main(path: str, limit: float) -> int:
    db = sqlite3.connect(path)
    rows = db.execute("SELECT run_id, COALESCE(SUM(usd), 0) FROM llm_calls WHERE cached=0 AND status='ok' "
                      "GROUP BY run_id ORDER BY run_id").fetchall()
    total = sum(u for _, u in rows)
    for r, u in rows:
        print(f"{r}: ${u:.4f}")
    print(f"total: ${total:.4f} of ${limit:.2f}")
    return 2 if total >= limit else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], float(sys.argv[2])))
