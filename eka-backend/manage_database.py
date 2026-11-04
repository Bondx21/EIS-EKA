"""Inspect or back up an existing EKA SQLite database without exposing source text."""
import argparse
import json
import os
from pathlib import Path

from knowledge_store import KnowledgeStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    root = Path(__file__).resolve().parent
    index_directory = Path(os.getenv("EIS_INDEX_DIR", str(root / "data")))
    default = os.getenv("EIS_DATABASE_PATH", str(index_directory / "eka.sqlite3"))
    parser.add_argument("--database", default=default, help="Existing SQLite file (or EIS_DATABASE_PATH)")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("inspect", help="Print catalogue/counts; excludes document contents")
    backup = commands.add_parser("backup", help="Create a coherent new SQLite backup file")
    backup.add_argument("destination")
    audit = commands.add_parser("audit", help="Print recent operational audit events")
    audit.add_argument("--limit", default=50, type=int)
    args = parser.parse_args()
    database = Path(args.database).expanduser().resolve()
    if not database.is_file():
        parser.error("No database exists at the selected path; start/import EKA first.")
    store = KnowledgeStore(database)
    if args.action == "backup":
        try:
            result = {"backup": str(store.backup(args.destination)), "status": "saved"}
        except ValueError as exc:
            parser.error(str(exc))
    elif args.action == "audit":
        result = {"events": store.recent_audit(args.limit)}
    else:
        result = {"engine": "sqlite", "database": str(database), **store.counts(), "catalogue": store.catalogue()}
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
