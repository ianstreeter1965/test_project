import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

import app


class TimeLoggerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.original_database = app.DATABASE
        app.DATABASE = Path(self.directory.name) / "test.sqlite3"
        app.initialize()
        with app.connect() as db:
            app.create_lookup(db, "users", {"name": "Alex"})
            app.create_lookup(db, "users", {"name": "Sam"})
            app.create_lookup(db, "projects", {"name": "Build", "category": "Capex"})
            app.create_lookup(db, "activities", {"name": "Design"})

    def tearDown(self):
        app.DATABASE = self.original_database
        self.directory.cleanup()

    def entry(self, **changes):
        data = {"user_id": 1, "date": "2026-12-21", "day_of_week": "Monday",
                "start_time": "23:30", "end_time": "01:00", "project_id": 1,
                "activity_id": 1, "notes": "Overnight"}
        data.update(changes)
        return data

    def test_entries_persist_and_weekly_summary_groups_and_filters(self):
        with app.connect() as db:
            app.create_entry(db, self.entry())
            app.create_entry(db, self.entry(start_time="10:00", end_time="11:15"))
            app.create_entry(db, self.entry(user_id=2, start_time="10:00", end_time="10:30"))
            app.create_entry(db, self.entry(date="2026-12-28"))
        with app.connect() as db:
            saved = app.entries(db)
            self.assertEqual(len(saved), 4)
            self.assertEqual(saved[-1]["notes"], "Overnight")
            self.assertEqual(saved[-1]["category"], "Capex")
            result = app.summary(db, "2026-12-23")
            self.assertEqual((result["start"], result["end"]), ("2026-12-21", "2026-12-27"))
            self.assertEqual(result["items"][0]["minutes"], 195)
            self.assertEqual(app.summary(db, "2026-12-23", "1")["items"][0]["minutes"], 165)
            self.assertEqual(app.summary(db, "2026-12-20")["items"], [])

    def test_invalid_values_and_duplicate_lookup_are_rejected(self):
        with app.connect() as db:
            with self.assertRaises(ValueError):
                app.create_entry(db, self.entry(start_time="25:00"))
            with self.assertRaises(ValueError):
                app.create_entry(db, self.entry(day_of_week="Funday"))
            with self.assertRaises(ValueError):
                app.create_lookup(db, "projects", {"name": "Test", "category": "Other"})
            with self.assertRaises(app.sqlite3.IntegrityError):
                app.create_lookup(db, "users", {"name": "alex"})
            with self.assertRaises(app.sqlite3.IntegrityError):
                app.create_entry(db, self.entry(project_id=999))
            with self.assertRaises(ValueError):
                app.summary(db, "not-a-date")

    def test_http_origin_and_host_checks(self):
        server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        host = f"127.0.0.1:{server.server_port}"
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
        try:
            connection.request("GET", "/api/entries", headers={"Host": "attacker.example"})
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            payload = json.dumps(self.entry())
            headers = {"Host": host, "Content-Type": "application/json", "Origin": "http://attacker.example"}
            connection.request("POST", "/api/entries", payload, headers)
            response = connection.getresponse()
            self.assertEqual(response.status, 403)
            response.read()
            headers["Origin"] = f"http://{host}"
            connection.request("POST", "/api/entries", payload, headers)
            response = connection.getresponse()
            self.assertEqual(response.status, 201)
            response.read()
            connection.request("GET", "/api/entries")
            response = connection.getresponse()
            self.assertEqual(json.loads(response.read())[0]["minutes"], 90)
        finally:
            connection.close()
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
