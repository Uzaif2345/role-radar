"""Tests for feed loading (JSON, JSONL, CSV)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from role_radar.ingest import IngestError, load_opportunities, make_id, parse_rows


class IngestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write(self, name: str, content: str) -> Path:
        path = self.tmp / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_json_list(self) -> None:
        path = self.write(
            "feed.json",
            json.dumps(
                [
                    {
                        "id": "opp-1",
                        "sender": "A",
                        "company": "B",
                        "title": "AI Engineer",
                        "text": "Hello",
                        "received_at": "2026-12-28",
                    }
                ]
            ),
        )
        items = load_opportunities(path)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].id, "opp-1")
        self.assertEqual(items[0].title, "AI Engineer")

    def test_json_object_with_opportunities_key(self) -> None:
        path = self.write(
            "feed.json",
            json.dumps({"opportunities": [{"title": "Role", "text": "Body"}]}),
        )
        items = load_opportunities(path)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "feed")
        self.assertTrue(items[0].id.startswith("opp-"))

    def test_jsonl(self) -> None:
        lines = [
            json.dumps({"title": "One", "text": "first"}),
            "",
            json.dumps({"title": "Two", "text": "second"}),
        ]
        path = self.write("feed.jsonl", "\n".join(lines))
        items = load_opportunities(path)
        self.assertEqual([item.title for item in items], ["One", "Two"])

    def test_jsonl_bad_line_reports_lineno(self) -> None:
        path = self.write("feed.jsonl", '{"title": "One", "text": "first"}\nnot json\n')
        with self.assertRaises(IngestError) as ctx:
            load_opportunities(path)
        self.assertIn("line 2", str(ctx.exception))

    def test_csv_with_aliased_columns(self) -> None:
        csv_text = (
            "Content,Sender,Company,Position,Date\n"
            '"Hi there","Priya","Nimbus","AI Engineer","2026-12-27"\n'
        )
        path = self.write("feed.csv", csv_text)
        items = load_opportunities(path)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].sender, "Priya")
        self.assertEqual(items[0].company, "Nimbus")
        self.assertEqual(items[0].title, "AI Engineer")
        self.assertEqual(items[0].text, "Hi there")
        self.assertEqual(items[0].received_at, "2026-12-27")

    def test_generated_id_is_stable(self) -> None:
        row = {"sender": "A", "company": "B", "title": "C", "text": "D"}
        first = parse_rows([row])[0].id
        second = parse_rows([dict(row)])[0].id
        self.assertEqual(first, second)
        self.assertEqual(first, make_id("feed", "A", "B", "C", "D"))

    def test_explicit_id_wins(self) -> None:
        items = parse_rows([{"id": "mine-1", "title": "C", "text": "D"}])
        self.assertEqual(items[0].id, "mine-1")

    def test_missing_title_raises(self) -> None:
        with self.assertRaises(IngestError) as ctx:
            parse_rows([{"text": "D"}])
        self.assertIn("row 1", str(ctx.exception))
        self.assertIn("title", str(ctx.exception))

    def test_missing_text_raises(self) -> None:
        with self.assertRaises(IngestError) as ctx:
            parse_rows([{"title": "C"}])
        self.assertIn("text", str(ctx.exception))

    def test_non_object_row_raises(self) -> None:
        with self.assertRaises(IngestError):
            parse_rows(["just a string"])

    def test_unsupported_suffix_raises(self) -> None:
        path = self.write("feed.txt", "title,text\nA,B\n")
        with self.assertRaises(IngestError) as ctx:
            load_opportunities(path)
        self.assertIn("unsupported", str(ctx.exception))

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(IngestError):
            load_opportunities(self.tmp / "nope.json")

    def test_invalid_json_raises(self) -> None:
        path = self.write("bad.json", "{not json")
        with self.assertRaises(IngestError) as ctx:
            load_opportunities(path)
        self.assertIn("invalid JSON", str(ctx.exception))

    def test_empty_json_returns_empty_list(self) -> None:
        path = self.write("empty.json", "[]")
        self.assertEqual(load_opportunities(path), [])


if __name__ == "__main__":
    unittest.main()
