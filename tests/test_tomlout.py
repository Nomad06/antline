import datetime
import tomllib
import unittest
from pathlib import Path

from ppl import tomlout
from ppl.errors import PplError

SOURCE = Path(__file__).resolve().parents[1] / "ppl" / "_assets"


def harness_doc(name):
    with open(SOURCE / "defaults" / "harnesses" / name / "harness.toml", "rb") as handle:
        return tomllib.load(handle)


class TestRoundTrip(unittest.TestCase):
    def assertRoundTrips(self, doc):
        text = tomlout.dumps(doc)
        self.assertEqual(tomllib.loads(text), doc, text)
        return text

    def test_both_example_harnesses_round_trip(self):
        for name in ("example-maven", "example-generic"):
            with self.subTest(harness=name):
                self.assertRoundTrips(harness_doc(name))

    def test_a_nested_table_array_is_written_as_table_array_entries(self):
        text = self.assertRoundTrips(harness_doc("example-maven"))
        self.assertIn("[[guard.shape]]\n", text)
        self.assertIn("[[gate]]\n", text)
        self.assertIn('required_flags = [["-pl", "^:[A-Za-z][\\\\w.-]*$"], ["-am", ""]]', text)

    def test_an_empty_table_survives(self):
        self.assertRoundTrips({"env": {}, "harness": {"name": "x"}})

    def test_every_supported_shape(self):
        self.assertRoundTrips({
            "title": "top",
            "count": 3,
            "ratio": 0.5,
            "on": True,
            "off": False,
            "empty": [],
            "words": ["a", "b"],
            "pairs": [["-x", ""], ["-y", "z"]],
            "harness": {"active": "example-maven", "nested": {"deep": {"leaf": 1}}},
            "setup": {"version": 1, "done": ["routing"], "skipped": []},
            "gate": [{"name": "build", "command": "make build"}, {"name": "lint", "command": "x"}],
            "guard": {"shape": [{"argv0": "mvn", "env_prefix": True, "one_goal_of": ["test"]}]},
            "inline": [{"a": 1, "b": {"c": "d"}}],
        })

    def test_strings_are_escaped_and_ascii(self):
        doc = {"s": 'quote " backslash \\ tab \t newline \n del \x7f bell \x07 e\u00e9 \U0001f600'}
        text = self.assertRoundTrips(doc)
        self.assertEqual(text, text.encode("ascii").decode("ascii"))

    def test_keys_that_are_not_bare_are_quoted(self):
        self.assertRoundTrips({"a.b": 1, "with space": {"x y": "z", "ok_key-1": 2}})

    def test_keys_starting_with_an_underscore_are_left_out(self):
        doc = harness_doc("example-maven")
        doc["_dir"] = "/somewhere"
        text = tomlout.dumps(doc)
        self.assertNotIn("_dir", text)
        del doc["_dir"]
        self.assertEqual(tomllib.loads(text), doc)

    def test_an_unsupported_value_is_a_type_error(self):
        with self.assertRaises(TypeError):
            tomlout.dumps({"x": object()})

    def test_half_a_surrogate_pair_is_refused(self):
        # TOML has no such character: written as an escape it makes the file unreadable
        for doc in ({"x": "a\ud800"}, {"\udc80": 1}, {"t": {"x": ["\udfff"]}}):
            with self.subTest(doc=ascii(doc)), self.assertRaises(PplError) as caught:
                tomlout.dumps(doc)
            self.assertEqual(caught.exception.code, "SCHEMA_INVALID")


class TestEdited(unittest.TestCase):
    """edited() changes a file its owner wrote by its own lines."""

    def edited(self, text, doc):
        out = tomlout.edited(text, doc)
        self.assertEqual(tomllib.loads(out), doc, out)
        return out

    def test_the_comments_and_the_order_stay(self):
        text = ('# top\n\n[b]  # the b table\n# about x\nx = 1  # why x\n\n'
                '"q = #" = "a # b"  # odd\nlist = [  # several\n  "one",  # first\n  "two",\n]  # end\n'
                'y = 2\n\n# about a\n[a]\nz = 0.5\n')
        doc = {"b": {"x": 3, "q = #": "c", "list": [], "new": True}, "a": {"z": 0.5},
               "c": {"k": "v"}}
        self.assertEqual(self.edited(text, doc),
                         '# top\n\n[b]  # the b table\n# about x\nx = 3  # why x\n\n'
                         '"q = #" = "c"  # odd\nlist = []  # end\nnew = true\n\n'
                         '# about a\n[a]\nz = 0.5\n\n[c]\nk = "v"\n')

    def test_a_value_dumps_cannot_write_stays_where_it_is(self):
        day = datetime.date(2026, 1, 2)
        self.assertEqual(self.edited("[a]\nd = 2026-01-02\nx = 1\n", {"a": {"d": day, "x": 2}}),
                         "[a]\nd = 2026-01-02\nx = 2\n")

    def test_true_is_told_from_one(self):
        self.assertEqual(tomlout.edited("[a]\nx = 1\n", {"a": {"x": True}}), "[a]\nx = true\n")

    def test_a_table_in_a_table_changes_by_its_own_lines_too(self):
        text = ('# roles\n[r.one]\ntier = "good"  # strong\nparams = { effort = "high" }\n'
                '# lighter\nby_risk = { low = "x" }\n\n[r.two]\ntier = "average"\n\n'
                '[s]\nin = { a = 1 }  # inline\n[s.sub.deep]\nk = 1  # deep\n')
        doc = {"r": {"one": {"tier": "good", "params": {"effort": "low"}},
                     "two": {"tier": "heavy"}, "three": {"tier": "good", "more": {"x": 1}}},
               "s": {"in": {"a": 2}, "new": {"b": 1}, "sub": {"deep": {"k": 2}}}}
        self.assertEqual(self.edited(text, doc),
                         '# roles\n[r.one]\ntier = "good"  # strong\nparams = {effort = "low"}\n'
                         '# lighter\n\n[r.two]\ntier = "heavy"\n\n'
                         '[s]\nin = {a = 2}  # inline\nnew = {b = 1}\n[s.sub.deep]\nk = 2  # deep\n\n'
                         '[r.three]\ntier = "good"\n\n[r.three.more]\nx = 1\n')

    def test_a_file_of_comments_alone_keeps_them(self):
        self.assertEqual(self.edited("# mine\n", {"a": {"x": 1}}), "# mine\n\n[a]\nx = 1\n")

    def test_a_change_the_lines_cannot_take_writes_the_whole_document(self):
        for text, doc in (("a = {x = 1}\n", {"a": {"x": 2}}),
                          ("a.x = 1\n", {"a": {"x": 2}}),
                          ("[a.b]\nx = 1\n", {"a": {"b": {"x": 1}, "y": 2}}),
                          ("[a]\nx = 1\n[a.b]\ny = 1\n", {"a": {"x": 1}}),
                          ("[[a]]\nx = 1\n", {"a": [{"x": 2}]}),
                          ("[a]\nx = 1\n[b]\ny = 1\n", {"a": {"x": 1}}),
                          ("x = 1\n", {"x": 2}),
                          ("", {"a": {"x": 1}})):
            with self.subTest(text=text):
                self.assertEqual(self.edited(text, doc), tomlout.dumps(doc))


if __name__ == "__main__":
    unittest.main()
