import io
import json
import os
import sys
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tmphome
os.environ["PPL_HOME"] = tmphome.mkdtemp(prefix="pplhome-")
import panel_client
from ppl import cli, config, paths, presets, routing, tomlout
from ppl.errors import PplError
from ppl.studio import files


class TestPresets(panel_client.StudioTestCase):
    def setUp(self):
        super().setUp()
        config.ensure()

    def test_balanced_is_the_example_routing(self):
        with open(paths.defaults_dir() / "routing.example.toml", "rb") as handle:
            example = tomllib.load(handle)
        self.assertEqual(presets.matching(example), "balanced")

    def test_presets_still_match_a_routing_file_without_the_reflector(self):
        text = (paths.defaults_dir() / "routing.example.toml").read_text(encoding="utf-8")
        self.assertNotIn("[roles.ppl-reflector]", text)
        self.assertEqual(presets.matching(routing.loads(text)), "balanced")

    def test_applying_a_preset_does_not_write_the_reflector_fallback(self):
        routing.apply_preset("economy")
        written = tomllib.loads(paths.routing_file().read_text(encoding="utf-8"))
        self.assertNotIn("ppl-reflector", written["roles"])

    def test_every_preset_covers_every_role_with_a_declared_tier_and_a_known_effort(self):
        tiers = routing.tiers(routing.load())
        for name, roles in presets.PRESETS.items():
            # The reflector is not in a preset: it follows the briefer's routing.
            self.assertEqual(sorted(roles), sorted(
                r for r in routing.REQUIRED_ROLES if r != "ppl-reflector"), name)
            for role, spec in roles.items():
                self.assertIn(spec["tier"], tiers, (name, role))
                self.assertIn(spec["effort"], routing.EFFORT_LEVELS, (name, role))
                for tier in spec.get("by_risk", {}).values():
                    self.assertIn(tier, tiers, (name, role))

    def test_applying_a_preset_rewrites_the_roles_and_keeps_the_tiers(self):
        before = routing.tiers(routing.load())
        routing.apply_preset("economy")
        after = routing.load()
        self.assertEqual(presets.matching(after), "economy")
        self.assertEqual(routing.tiers(after), before)
        self.assertNotIn("by_risk", after["roles"]["ppl-code-worker"])

    def test_an_unknown_preset_is_refused(self):
        with self.assertRaises(PplError) as caught:
            routing.apply_preset("cheapest")
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")

    def test_a_preset_naming_a_tier_routing_does_not_declare_is_refused(self):
        doc = routing.load()
        del doc["tiers"]["heavy"]
        paths.routing_file().write_text(tomlout.dumps(doc), encoding="utf-8")
        with self.assertRaises(PplError) as caught:
            routing.apply_preset("max")
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("heavy", caught.exception.message)

    def test_validate_config_refuses_an_unknown_effort(self):
        doc = routing.load()
        doc["roles"]["ppl-verifier"]["params"]["effort"] = "turbo"
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertIn("turbo", caught.exception.message)

    def test_validate_config_refuses_an_unknown_tier(self):
        doc = routing.load()
        doc["roles"]["ppl-verifier"]["tier"] = "giant"
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")

    def write_routing(self, doc):
        paths.routing_file().write_text(tomlout.dumps(doc), encoding="utf-8")

    def broken_params(self):
        doc = routing.load()
        doc["roles"]["ppl-verifier"]["params"] = "fast"
        self.write_routing(doc)
        return doc

    def test_a_preset_keeps_a_role_param_other_than_effort(self):
        doc = routing.load()
        doc["roles"]["ppl-code-worker"]["params"]["temperature"] = 0.2
        self.write_routing(doc)
        routing.apply_preset("economy")
        params = routing.load()["roles"]["ppl-code-worker"]["params"]
        self.assertEqual(params, {"effort": "medium", "temperature": 0.2})

    def test_a_preset_keeps_the_comments_of_routing_toml(self):
        config.ensure()
        for name in ("max", "economy", "balanced"):
            before = paths.routing_file().read_text(encoding="utf-8").splitlines()
            routing.apply_preset(name)
            after = paths.routing_file().read_text(encoding="utf-8").splitlines()
            comments = [line for line in before if line.startswith("#")]
            self.assertGreater(len(comments), 5)
            self.assertEqual([line for line in after if line.startswith("#")], comments, name)

    def test_a_preset_replaces_a_provider_and_model_a_role_pinned_itself(self):
        doc = routing.load()
        entry = doc["roles"]["ppl-test-worker"]
        del entry["tier"]
        entry.update(provider="claude-code-subagent", model="pinned")
        self.write_routing(doc)
        routing.apply_preset("economy")
        entry = routing.load()["roles"]["ppl-test-worker"]
        self.assertEqual(entry["tier"], "average")
        self.assertNotIn("provider", entry)
        self.assertNotIn("model", entry)

    def test_a_refused_preset_leaves_routing_toml_byte_identical(self):
        doc = routing.load()
        del doc["tiers"]["heavy"]
        doc["roles"]["ppl-verifier"]["params"] = "fast"
        self.write_routing(doc)
        broken = paths.routing_file().read_bytes()
        for name in ("cheapest", "max", "economy"):
            with self.subTest(name):
                with self.assertRaises(PplError) as caught:
                    routing.apply_preset(name)
                self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
                self.assertEqual(paths.routing_file().read_bytes(), broken)

    def test_apply_preset_refuses_params_that_are_not_a_table_and_names_the_role(self):
        self.broken_params()
        with self.assertRaises(PplError) as caught:
            routing.apply_preset("economy")
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("ppl-verifier", caught.exception.message)

    def test_matching_and_summary_refuse_params_that_are_not_a_table(self):
        doc = self.broken_params()
        for call in (presets.matching, routing.summary):
            with self.subTest(call.__name__):
                with self.assertRaises(PplError) as caught:
                    call(doc)
                self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
                self.assertIn("ppl-verifier", caught.exception.message)

    def test_validate_config_refuses_a_missing_role(self):
        doc = routing.load()
        del doc["roles"]["ppl-verifier"]
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("ppl-verifier", caught.exception.message)

    def test_validate_config_refuses_params_that_are_not_a_table(self):
        doc = routing.load()
        doc["roles"]["ppl-verifier"]["params"] = "fast"
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("params", caught.exception.message)

    def test_validate_config_refuses_a_by_risk_that_is_not_a_table(self):
        doc = routing.load()
        doc["roles"]["ppl-code-worker"]["by_risk"] = "good"
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("by_risk", caught.exception.message)

    def test_validate_config_refuses_a_by_risk_tier_that_is_not_declared(self):
        doc = routing.load()
        doc["roles"]["ppl-code-worker"]["by_risk"] = {"high": "giant"}
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("giant", caught.exception.message)

    def test_validate_config_refuses_a_role_whose_provider_is_unknown(self):
        doc = routing.load()
        entry = doc["roles"]["ppl-verifier"]
        del entry["tier"]
        entry.update(provider="nowhere", model="pinned")
        with self.assertRaises(PplError) as caught:
            routing.validate_config(doc)
        self.assertEqual(caught.exception.code, "SCHEMA_INVALID")
        self.assertIn("nowhere", caught.exception.message)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_the_cli_refuses_a_preset_when_params_is_not_a_table(self):
        self.broken_params()
        code, _, err = self.run_cli("routing", "preset", "economy")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err)["error_code"], "SCHEMA_INVALID")

    def test_the_cli_asks_for_a_preset_name(self):
        code, _, err = self.run_cli("routing", "preset")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(err)["error_code"], "SCHEMA_INVALID")

    def test_routing_apply_is_gone_since_a_lane_renders_its_own_agents(self):
        code, out, err = self.run_cli("routing", "apply")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertEqual(json.loads(err)["error_code"], "SCHEMA_INVALID")

    def test_routing_show_refuses_a_positional_role_name(self):
        code, out, err = self.run_cli("routing", "show", "ppl-verifier")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertEqual(json.loads(err)["error_code"], "SCHEMA_INVALID")
        self.assertIn("--role", json.loads(err)["message"])

    def test_the_cli_applies_a_preset(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["routing", "preset", "max"]), 0)
        self.assertEqual(presets.matching(routing.load()), "max")

    def test_the_preset_document_writes_nothing_and_is_what_the_cli_writes(self):
        before = paths.routing_file().read_bytes()
        document = routing.preset_document("economy")
        self.assertEqual(presets.matching(document), "economy")
        self.assertEqual(paths.routing_file().read_bytes(), before)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["routing", "preset", "economy"]), 0)
        self.assertEqual(tomllib.loads(paths.routing_file().read_text(encoding="utf-8")), document)
        self.assertFalse((paths.home() / "studio").exists())

    LOW_RISK = {
        # preset: {role: (by_risk.low, by_risk_effort.low)}
        "economy": {"ppl-briefer": (None, "medium"), "ppl-code-worker": (None, "low"),
                    "ppl-test-worker": (None, "low")},
        "balanced": {"ppl-briefer": (None, "medium"), "ppl-code-worker": (None, "medium"),
                     "ppl-test-worker": (None, "medium")},
        "max": {"ppl-briefer": (None, "high"), "ppl-code-worker": ("average", None),
                "ppl-test-worker": ("average", None)},
    }

    def test_each_preset_writes_its_low_risk_entries(self):
        # rule: R-ROUTING-BY-RISK
        for name, rows in self.LOW_RISK.items():
            document = routing.preset_document(name)
            for role in routing.REQUIRED_ROLES:
                if role == "ppl-reflector":
                    continue
                with self.subTest(preset=name, role=role):
                    entry = document["roles"][role]
                    tier, effort = rows.get(role, (None, None))
                    self.assertEqual((entry.get("by_risk") or {}).get("low"), tier)
                    self.assertEqual((entry.get("by_risk_effort") or {}).get("low"), effort)
            self.assertEqual(presets.matching(document), name)

    def test_the_high_risk_entries_stay(self):
        self.assertEqual(routing.preset_document("balanced")["roles"]["ppl-code-worker"]["by_risk"],
                         {"high": "good"})
        self.assertEqual(routing.preset_document("max")["roles"]["ppl-code-worker"]["by_risk"],
                         {"high": "heavy", "low": "average"})

    def test_no_preset_gives_the_challenger_the_verifier_or_the_responder_a_low_risk_entry(self):
        for name in presets.PRESETS:
            document = routing.preset_document(name)
            for role in ("ppl-brief-challenger", "ppl-verifier", "ppl-review-responder"):
                with self.subTest(preset=name, role=role):
                    entry = document["roles"][role]
                    self.assertNotIn("low", entry.get("by_risk") or {})
                    self.assertNotIn("by_risk_effort", entry)
            self.assertNotIn("ppl-reflector", document["roles"])

    def test_every_preset_low_risk_effort_is_a_known_level(self):
        for name, roles in presets.PRESETS.items():
            for role, spec in roles.items():
                for risk, effort in spec.get("by_risk_effort", {}).items():
                    self.assertIn(risk, ("low", "normal", "high"), (name, role))
                    self.assertIn(effort, routing.EFFORT_LEVELS, (name, role))

    def test_a_routing_whose_by_risk_effort_differs_matches_no_preset(self):
        document = routing.preset_document("balanced")
        document["roles"]["ppl-briefer"]["by_risk_effort"] = {"low": "low"}
        self.assertIsNone(presets.matching(document))
        del document["roles"]["ppl-briefer"]["by_risk_effort"]
        self.assertIsNone(presets.matching(document))

    def test_a_preset_drops_a_by_risk_effort_it_does_not_name(self):
        doc = routing.load()
        doc["roles"]["ppl-verifier"]["by_risk_effort"] = {"low": "low"}
        self.write_routing(doc)
        routing.apply_preset("balanced")
        self.assertNotIn("by_risk_effort", routing.load()["roles"]["ppl-verifier"])

    def test_summary_names_the_model_each_role_resolves_to(self):
        rows = {row["role"]: row for row in routing.summary()}
        tiers = routing.tiers(routing.load())
        self.assertEqual(rows["ppl-verifier"]["model"], tiers["good"]["model"])
        self.assertEqual(rows["ppl-code-worker"]["by_risk"], {"high": "good"})


class TestPresetRoutes(panel_client.StudioTestCase):
    def setUp(self):
        super().setUp()
        config.ensure()

    def test_the_presets_route_lists_the_presets_and_the_current_one(self):
        status, data, _ = panel_client.call("GET", "/api/routing/presets")
        self.assertEqual(status, 200)
        self.assertEqual([p["name"] for p in data["presets"]], list(presets.PRESETS))
        self.assertEqual(data["current"], "balanced")
        self.assertEqual(list(data["effort_levels"]), list(routing.EFFORT_LEVELS))
        self.assertEqual(len(data["roles"]), len(routing.REQUIRED_ROLES))

    def test_presets_view_carries_measured_costs(self):
        _, data, _ = panel_client.call("GET", "/api/routing/presets")
        self.assertEqual(sorted(data["measured"]), sorted(presets.PRESETS))
        self.assertEqual(data["measured"]["max"]["runs"], 0)
        from unittest import mock
        measured = {"balanced": {"runs": 3, "tokens_mean": 12345.0, "usd_mean": None}}
        with mock.patch("ppl.metrics.preset_costs", return_value=measured):
            _, data, _ = panel_client.call("GET", "/api/routing/presets")
        self.assertEqual(data["measured"], measured)

    def test_the_presets_route_answers_when_the_prices_table_is_invalid(self):
        paths.config_file().write_text('[prices."m"]\ninput = "x"\n', encoding="utf-8")
        status, data, _ = panel_client.call("GET", "/api/routing/presets")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["presets"]), len(presets.PRESETS))

    def choose(self, name, hash_value):
        return panel_client.call("POST", "/api/routing/preset",
                                 body={"name": name, "hash": hash_value})

    def test_choosing_a_preset_through_the_api_applies_it(self):
        _, view, _ = panel_client.call("GET", "/api/routing/presets")
        self.assertEqual(view["routing_hash"], files.read("routing")["hash"])
        status, data, _ = self.choose("economy", view["routing_hash"])
        self.assertEqual(status, 200)
        self.assertEqual(data["current"], "economy")
        self.assertEqual(data["routing_hash"], files.read("routing")["hash"])
        self.assertIn("# A tier names a provider and a model.", files.read("routing")["text"])

    def test_a_preset_through_the_api_keeps_the_replaced_routing_as_one_history_version(self):
        before = files.read("routing")
        status, _, _ = self.choose("economy", before["hash"])
        self.assertEqual(status, 200)
        versions = files.versions("routing")
        self.assertEqual(len(versions), 1)
        self.assertEqual(files.version_text("routing", versions[0]["version"]), before["text"])
        self.assertEqual(presets.matching(routing.load()), "economy")

    def test_a_preset_with_a_stale_hash_is_refused_and_writes_nothing(self):
        # rule: R-STUDIO-CHANGED-ON-DISK
        loaded = files.read("routing")
        changed = loaded["text"] + "\n# edited in a terminal\n"
        paths.routing_file().write_text(changed, encoding="utf-8")
        status, payload, _ = self.choose("economy", loaded["hash"])
        self.assertEqual(status, 409)
        self.assertEqual(payload["error_code"], "CHANGED_ON_DISK")
        self.assertEqual(paths.routing_file().read_text(encoding="utf-8"), changed)
        self.assertEqual(files.versions("routing"), [])

    def test_a_preset_without_a_hash_is_refused_and_writes_nothing(self):
        before = paths.routing_file().read_bytes()
        status, payload, _ = panel_client.call("POST", "/api/routing/preset", body={"name": "economy"})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error_code"], "SCHEMA_INVALID")
        self.assertEqual(paths.routing_file().read_bytes(), before)

    def test_params_that_are_not_a_table_answer_400_not_500(self):
        doc = routing.load()
        doc["roles"]["ppl-verifier"]["params"] = "fast"
        paths.routing_file().write_text(tomlout.dumps(doc), encoding="utf-8")
        for method, path, body in (("GET", "/api/routing/presets", None),
                                   ("POST", "/api/routing/preset", {"name": "economy"})):
            with self.subTest(method):
                status, payload, _ = panel_client.call(method, path, body=body)
                self.assertEqual(status, 400)
                self.assertEqual(payload["error_code"], "SCHEMA_INVALID")
                self.assertIn("ppl-verifier", payload["message"])

    def test_an_unknown_preset_through_the_api_is_refused(self):
        status, payload, _ = panel_client.call("POST", "/api/routing/preset", body={"name": "x"})
        self.assertEqual(status, 400)
        self.assertEqual(payload["error_code"], "SCHEMA_INVALID")


if __name__ == "__main__":
    unittest.main()
