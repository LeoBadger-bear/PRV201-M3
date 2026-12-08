import sqlite3
import tempfile
import unittest
from pathlib import Path

from storage.database import initialize_database


class DatabaseTests(unittest.TestCase):
    def test_initialization_creates_events_table_and_connects(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "events.db"
            initialize_database(database_path)

            with sqlite3.connect(database_path) as connection:
                self.assertEqual(connection.execute("SELECT 1").fetchone(), (1,))
                table = connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type = 'table' AND name = 'events'"
                ).fetchone()

            self.assertEqual(table, ("events",))


if __name__ == "__main__":
    unittest.main()
