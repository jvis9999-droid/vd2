"""Editorial scene-routing judgment + self-audit repair tests."""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import editorial_routing as er  # noqa: E402
import qa_self_audit as qa  # noqa: E402


def beat(sentence, component="TranslucentZoneOverlay", **overrides):
    scene = {
        "id": "scene-x",
        "component": component,
        "media_type": "broll",
        "sentence": sentence,
        "title": "",
        "media_query": "johor coastline aerial",
        "fallback_queries": ["coastal land reclamation", "coastline aerial"],
        "location": "",
        "region": "",
    }
    scene.update(overrides)
    return scene


class BeatClassificationTests(unittest.TestCase):
    def test_geographic_beat_routes_to_route_map(self):
        decision = er.classify_beat(beat(
            "Forest City sits 2.1 km from Singapore across the Johor Strait."
        ))
        self.assertEqual(decision["beat_type"], "geographic")
        self.assertEqual(decision["archetype"], "SilhouetteTerritoryMap")
        self.assertEqual(decision["map_mode"], "route")

    def test_geographic_beacon_mode(self):
        decision = er.classify_beat(beat(
            "The site sits at Tanjung Kupang, on Malaysia's side of the Johor Strait.",
            component="SilhouetteTerritoryMap", media_type="graphic",
        ))
        self.assertEqual(decision["archetype"], "SilhouetteTerritoryMap")
        self.assertEqual(decision["map_mode"], "beacon")

    def test_statistic_beat_routes_to_stat_counter(self):
        decision = er.classify_beat(beat(
            "Occupancy fell to 12 percent of the 700,000 promised residents."
        ))
        self.assertEqual(decision["beat_type"], "statistic")
        self.assertEqual(decision["archetype"], "PunchInStatCounter")

    def test_timeline_beat_routes_to_telemetry_curve(self):
        decision = er.classify_beat(beat(
            "Since 2018 the vacancy rate climbed every year; the timeline never reversed."
        ))
        self.assertEqual(decision["archetype"], "TelemetryCurveAndGauge")

    def test_multi_actor_beat_routes_to_actor_node_board(self):
        decision = er.classify_beat(beat(
            "Country Garden joined a Malaysian developer, and the Johor government signed the deal."
        ))
        self.assertEqual(decision["beat_type"], "actor-network")
        self.assertEqual(decision["archetype"], "ActorNodeBoard")

    def test_policy_checklist_beat_routes_to_split_checklist(self):
        decision = er.classify_beat(beat(
            "The policy sets two conditions: a visa requirement and a tax incentive, but approval rules differ."
        ))
        self.assertEqual(decision["beat_type"], "policy-contrast")
        self.assertEqual(decision["archetype"], "SplitChecklistPanel")

    def test_thesis_card_keeps_thesis_route(self):
        decision = er.classify_beat(beat(
            "Construction is not urban life.", component="ThesisStatementCard",
            media_type="graphic",
        ))
        self.assertEqual(decision["beat_type"], "thesis")
        self.assertEqual(decision["archetype"], "ThesisStatementCard")

    def test_physical_evidence_routes_to_real_media(self):
        decision = er.classify_beat(beat(
            "Construction cranes rise over concrete towers on the reclaimed shoreline."
        ))
        self.assertEqual(decision["beat_type"], "physical-evidence")
        self.assertIn(decision["archetype"], er.MEDIA_BACKED_COMPONENTS)
        self.assertEqual(decision["motion"], "slowPan")


class QueryContractTests(unittest.TestCase):
    def test_plan_fallback_count_bounds(self):
        scene = beat("The developer promised towers on the reclaimed coastline.")
        chain = er.plan_fallback_queries(scene, "johor coastline aerial")
        self.assertGreaterEqual(len(chain), 2)
        self.assertLessEqual(len(chain), 3)
        for value in chain:
            words = value.split()
            self.assertGreaterEqual(len(words), 2, value)
            self.assertNotIn(words[-1], er.TRAILING_QUERY_FILLER, value)
            self.assertEqual(len(words), len(set(words)), value)

    def test_query_cleaner_strips_filler_and_duplicates(self):
        self.assertEqual(er._clean_query("apartment towers under construction"), "apartment towers construction")
        self.assertEqual(er._clean_query("forest city city skyline"), "forest city")
        self.assertEqual(er._clean_query("highway bridge over"), "highway bridge")

    def test_abstract_query_is_rejected_and_rewritten(self):
        self.assertTrue(er.is_abstract_query("policy uncertainty"))
        self.assertTrue(er.is_abstract_query("foreign buyer backlash"))
        scene = beat("A dredger pumps sand onto the reclaimed coastline.", media_query="foreign buyer backlash")
        query, fallbacks, changed = er.ensure_query_contract(scene)
        self.assertTrue(changed)
        self.assertFalse(er.is_abstract_query(query))
        self.assertGreaterEqual(len(fallbacks), 2)
        self.assertLessEqual(len(fallbacks), 3)

    def test_camera_literal_query_is_preserved(self):
        scene = beat("A dredger pumps sand onto the reclaimed coastline.",
                     media_query="coastal reclamation dredger")
        query, _, _ = er.ensure_query_contract(scene)
        self.assertEqual(query, "coastal reclamation dredger")

    def test_banned_editorial_phrases_are_abstract(self):
        for phrase in ("red tag", "red tags", "legal trap", "insurance trap",
                       "master plan", "verified", "attributed", "analysis"):
            self.assertTrue(er.is_abstract_query(phrase), phrase)
        scene = beat("Inspectors posted notices on oceanfront properties.",
                     media_query="legal trap")
        query, fallbacks, changed = er.ensure_query_contract(scene)
        self.assertTrue(changed)
        self.assertFalse(er.is_abstract_query(query))
        self.assertGreaterEqual(len(fallbacks), 2)
        self.assertLessEqual(len(fallbacks), 3)


class RoutingSnapshot(object):
    """Build a routing-clean manifest snapshot for invariant tests."""

    def build(self, graphics=True, transitions=None, graphics_back_to_back=False):
        real = [
            "Construction cranes rise over the concrete towers on the reclaimed shoreline.",
            "A dredger pumps sand onto the waterfront as apartment towers rise behind it.",
            "Fishing boats return to the mangrove coastline at dusk.",
            "Empty apartment balconies face the strait under flat grey light.",
            "Cargo ships wait offshore beside the container port cranes.",
            "A tower crane lifts a concrete panel over the half-built facade.",
            "Traffic crosses the causeway bridge toward the city center.",
            "Mangrove roots hold the shoreline beside the construction site.",
        ]
        scenes = []
        for index, sentence in enumerate(real, 1):
            scenes.append({
                "id": f"scene-{index}",
                "component": "TranslucentZoneOverlay",
                "media_type": "broll",
                "sentence": sentence,
                "media_query": "johor coastline aerial",
                "fallback_queries": ["coastal land reclamation", "coastline aerial"],
            })
        if graphics:
            graphic_a = {
                "id": "scene-g1", "component": "SilhouetteTerritoryMap",
                "media_type": "graphic", "mode": "beacon",
                "sentence": "The site sits on Malaysia's side of the Johor Strait.",
            }
            graphic_b = {
                "id": "scene-g2", "component": "ThesisStatementCard",
                "media_type": "graphic",
                "sentence": "Construction is not urban life.",
            }
            if graphics_back_to_back:
                scenes = [graphic_a, graphic_b] + scenes
            else:
                scenes = [graphic_a] + scenes[:3] + [graphic_b] + scenes[3:]
        for index, scene in enumerate(scenes):
            scene.setdefault("durationInFrames", 150)
            if transitions:
                scene["transition"] = transitions[index % len(transitions)]
        return scenes


class RoutingInvariantTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = RoutingSnapshot()

    def test_clean_snapshot_passes(self):
        scenes = self.snapshot.build(transitions=["snap"] * 7 + ["dissolve"] * 2 + ["wipe"])
        violations, warnings, metrics = er.validate_routing(scenes)
        self.assertEqual(violations, [])
        self.assertGreaterEqual(metrics["map_count"], 1)
        self.assertLessEqual(metrics["graphic_share"], er.GRAPHIC_RUNTIME_MAX)

    def test_two_graphics_back_to_back_fails(self):
        scenes = self.snapshot.build(graphics_back_to_back=True,
                                     transitions=["snap"] * 7 + ["dissolve"] * 2 + ["wipe"])
        violations, _, _ = er.validate_routing(scenes)
        self.assertTrue(any("real-media scenes after" in v for v in violations), violations)

    def test_abstract_media_query_fails(self):
        scenes = self.snapshot.build(transitions=["snap"] * 7 + ["dissolve"] * 2 + ["wipe"])
        for scene in scenes:
            if scene["component"] != "TranslucentZoneOverlay":
                continue
            scene["media_query"] = "policy uncertainty"
            scene["fallback_queries"] = []
            break
        violations, _, _ = er.validate_routing(scenes)
        self.assertTrue(any("abstract" in v for v in violations), violations)

    def test_missing_fallback_queries_fails(self):
        scenes = self.snapshot.build(transitions=["snap"] * 7 + ["dissolve"] * 2 + ["wipe"])
        for scene in scenes:
            if scene["component"] == "TranslucentZoneOverlay":
                scene["fallback_queries"] = ["coastline aerial"]
                break
        violations, _, _ = er.validate_routing(scenes)
        self.assertTrue(any("fallback_queries" in v for v in violations), violations)

    def test_transition_mix_guard(self):
        scenes = self.snapshot.build(transitions=["dissolve"] * 10)
        violations, _, _ = er.validate_routing(scenes)
        self.assertTrue(any("snap share" in v for v in violations), violations)

    def test_enforce_repairs_queries_and_routes(self):
        scenes = self.snapshot.build(transitions=["snap"] * 7 + ["dissolve"] * 2 + ["wipe"])
        for scene in scenes:
            if scene["component"] == "TranslucentZoneOverlay":
                scene["media_query"] = "policy uncertainty"
                scene["fallback_queries"] = []
        records = er.enforce_routing_rules(scenes, strict=False)
        self.assertTrue(records)
        for scene in scenes:
            if scene["component"] != "TranslucentZoneOverlay":
                continue
            self.assertFalse(er.is_abstract_query(scene["media_query"]))
            self.assertGreaterEqual(len(scene["fallback_queries"]), 2)

    def test_metrics_report_map_share(self):
        scenes = self.snapshot.build(transitions=["snap"] * 7 + ["dissolve"] * 2 + ["wipe"])
        metrics = er.routing_metrics(scenes)
        self.assertGreater(metrics["map_share"], 0)
        self.assertGreater(metrics["transition_total"], 0)


class SelfAuditRepairTests(unittest.TestCase):
    def base_manifest(self):
        return {
            "scenes": [
                {
                    "id": "scene-1", "component": "ThesisStatementCard",
                    "media_type": "graphic", "sentence": "Construction is not urban life.",
                },
                {
                    "id": "scene-2", "component": "TranslucentZoneOverlay",
                    "media_type": "broll",
                    "sentence": "A dredger pumps sand onto the reclaimed coastline.",
                    "media_query": "city skyline aerial",
                    "fallback_queries": ["urban buildings", "city street traffic"],
                },
                {
                    "id": "scene-3", "component": "TranslucentZoneOverlay",
                    "media_type": "broll",
                    "sentence": "Fishing boats return to the mangrove coastline.",
                    "media_query": "fishing boats coastline",
                    "fallback_queries": ["coastline aerial", "city skyline aerial"],
                },
            ]
        }

    def test_repairs_only_flagged_scene(self):
        manifest = self.base_manifest()
        report = {
            "panels": [
                {"scene": 2, "verdict": "mismatch", "issues": ["generic skyline"],
                 "media_query": "foreign buyer backlash",
                 "fallback_queries": ["coastal land reclamation dredger"]},
                {"scene": 3, "verdict": "ok", "issues": []},
            ]
        }
        repaired = qa.apply_repairs(manifest, report)
        self.assertEqual(repaired, ["scene-2"])
        scene2 = manifest["scenes"][1]
        scene3 = manifest["scenes"][2]
        self.assertFalse(er.is_abstract_query(scene2["media_query"]))
        self.assertGreaterEqual(len(scene2["fallback_queries"]), 2)
        self.assertLessEqual(len(scene2["fallback_queries"]), 3)
        self.assertEqual(scene2["qa_repair_pass"], 1)
        self.assertEqual(scene3["media_query"], "fishing boats coastline")
        self.assertNotIn("qa_repair_pass", scene3)

    def test_graphics_are_never_repaired(self):
        manifest = self.base_manifest()
        report = {"panels": [{"scene": 1, "verdict": "mismatch", "issues": ["blank"]}]}
        self.assertEqual(qa.apply_repairs(manifest, report), [])
        self.assertNotIn("qa_repair_pass", manifest["scenes"][0])

    def test_clean_report_marks_nothing(self):
        manifest = self.base_manifest()
        report = {"panels": [{"scene": 2, "verdict": "ok"}, {"scene": 3, "verdict": "ok"}]}
        report["clean"] = True
        self.assertEqual(qa.apply_repairs(manifest, report), [])


class PromotionGateTests(unittest.TestCase):
    def test_promote_refuses_without_clean_state(self):
        original = qa.load_state
        try:
            qa.load_state = lambda: {"clean": False}
            with self.assertRaises(SystemExit):
                qa.promote()
        finally:
            qa.load_state = original

    def test_state_roundtrip(self):
        original_state, original_path = qa.STATE, qa.STATE
        try:
            import tempfile
            qa.STATE = Path(tempfile.mkdtemp()) / "qa_audit_state.json"
            qa.save_state(clean=True, pass_index=1)
            state = json.loads(qa.STATE.read_text(encoding="utf-8"))
            self.assertTrue(state["clean"])
            self.assertEqual(state["pass_index"], 1)
            self.assertIn("updated_at", state)
        finally:
            qa.STATE = original_state


if __name__ == "__main__":
    unittest.main()
