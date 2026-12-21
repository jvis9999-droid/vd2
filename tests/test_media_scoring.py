"""Scoring / dedupe tests for scripts/cloud_pipeline.py (no network, no render)."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cloud_pipeline as cp  # noqa: E402


def scene(**overrides):
    base = {
        "id": "scene-2",
        "component": "TranslucentZoneOverlay",
        "media_type": "broll",
        "media_kind": "video",
        "sentence": "A dredger pumps sand onto the reclaimed shoreline beside Forest City.",
        "title": "RECLAMATION",
        "media_query": "johor coastline aerial",
        "fallback_queries": ["coastal land reclamation", "coastline aerial"],
        "location": "FOREST CITY, JOHOR",
        "region": "JOHOR STRAIT",
        "visual_subject": "coastal land reclamation dredger",
    }
    base.update(overrides)
    return base


_counter = {"n": 0}


def candidate(title="coastal land reclamation dredger aerial", width=1920, height=1080,
              is_video=True, provider="PEXELS VIDEO", url=None, asset_id=None,
              metadata="johor malaysia coastline"):
    _counter["n"] += 1
    suffix = f"{_counter['n']}"
    return {
        "media_source": provider,
        "provider": provider,
        "license": "Pexels License",
        "author": "test",
        "title": title,
        "metadata": metadata,
        "width": width,
        "height": height,
        "is_video": is_video,
        "asset_id": asset_id or f"asset-{suffix}",
        "download_url": url or f"https://cdn.example.com/clip-{suffix}.mp4",
        "page_url": "https://example.com/page",
    }


def score(cand, sc=None, query="johor coastline aerial", want_video=True,
          used=None, min_width=None):
    used = used or (set(), set(), set())
    kwargs = {} if min_width is None else {"min_width": min_width}
    return cp.score_media_candidate(
        cand, sc or scene(), query, want_video, used[0], used[1], used[2], **kwargs
    )


class OrientationAndResolutionTests(unittest.TestCase):
    def test_portrait_asset_is_rejected(self):
        self.assertIsNone(score(candidate(width=1080, height=1920)))

    def test_square_asset_is_rejected(self):
        self.assertIsNone(score(candidate(width=1080, height=1080)))

    def test_below_hd_width_is_rejected(self):
        self.assertIsNone(score(candidate(width=640, height=360)))

    def test_hd_landscape_is_accepted(self):
        self.assertIsNotNone(score(candidate(width=1920, height=1080)))

    def test_relaxed_tier_allows_960px(self):
        self.assertIsNone(score(candidate(width=960, height=540)))
        self.assertIsNotNone(score(candidate(width=960, height=540), min_width=960))


class TopicTrapTests(unittest.TestCase):
    def test_space_clip_rejected_for_reclamation_beat(self):
        self.assertIsNone(score(candidate(title="astronaut walking on mars", metadata="nasa space")))

    def test_abstract_particles_rejected_on_concrete_place(self):
        self.assertIsNone(score(candidate(title="abstract particles gradient loop", metadata="bokeh")))

    def test_crystal_loop_always_rejected(self):
        self.assertIsNone(score(candidate(title="crystal prism fractal loop", metadata="vaporwave")))

    def test_wrong_country_flag_rejected_when_anchored(self):
        self.assertIsNone(score(candidate(title="american flag waving in wind", metadata="usa")))

    def test_foreign_landmark_rejected_when_anchored(self):
        self.assertIsNone(score(candidate(title="eiffel tower at sunset", metadata="paris france")))

    def test_anchor_country_landmark_allowed(self):
        self.assertIsNotNone(score(candidate(title="petronas towers kuala lumpur skyline")))

    def test_unanchored_scene_tolerates_generic_flag(self):
        unanchored = scene(
            location="", region="", sentence="A symbol of global capital.",
            media_query="city skyline aerial",
            fallback_queries=["urban buildings", "city street traffic"],
        )
        self.assertIsNotNone(score(candidate(title="american flag waving"), sc=unanchored))

    def test_watermarked_domain_rejected(self):
        self.assertIsNone(score(candidate(url="https://www.shutterstock.com/x.mp4")))

    def test_reject_tag_tokens_rejected(self):
        for tag in ("flower", "animal", "deer", "tank", "skyscraper", "city"):
            self.assertIsNone(
                score(candidate(title=f"{tag} photography", metadata=tag)),
                f"tag {tag} should be rejected",
            )


class DedupeTests(unittest.TestCase):
    def test_repeated_asset_id_rejected(self):
        cand = candidate()
        used = ({cand["asset_id"]}, set(), set())
        self.assertIsNone(score(cand, used=used))

    def test_repeated_download_url_rejected(self):
        cand = candidate()
        used = (set(), {cand["download_url"]}, set())
        self.assertIsNone(score(cand, used=used))

    def test_repeated_long_title_rejected(self):
        cand = candidate(title="coastal land reclamation dredger aerial johor")
        key = "coastal land reclamation dredger aerial johor"
        used = (set(), set(), {key})
        self.assertIsNone(score(cand, used=used))

    def test_episode_wide_dedupe_across_different_queries(self):
        first = candidate(title="johor construction cranes skyline", url="https://cdn.example.com/a.mp4", asset_id="pexels_1")
        used = (set(), set(), set())
        self.assertIsNotNone(score(first, used=used))
        used[0].add(first["asset_id"])
        used[1].add(first["download_url"])
        twin = dict(first)
        self.assertIsNone(score(twin, used=used))


class RankingTests(unittest.TestCase):
    def test_relevant_location_clip_outranks_generic_skyline(self):
        relevant = candidate(title="johor coastline reclamation aerial", metadata="malaysia forest city")
        generic = candidate(title="generic coastal view", metadata="ocean view")
        self.assertIsNotNone(score(relevant))
        self.assertIsNone(score(candidate(title="generic city skyline at dusk")))
        self.assertGreater(score(relevant), score(generic))

    def test_video_preferred_for_broll_scene(self):
        moving = candidate(title="johor coastline reclamation aerial", is_video=True)
        still = candidate(title="johor coastline reclamation aerial", is_video=False)
        self.assertGreater(score(moving), score(still))


class QueryContractTests(unittest.TestCase):
    def test_query_plan_has_primary_plus_ordered_fallbacks(self):
        plan = cp.scene_query_plan(scene())
        self.assertGreaterEqual(len(plan), 3)
        self.assertEqual(plan[0], "johor coastline aerial")
        self.assertEqual(len(set(plan)), len(plan))

    def test_abstract_query_is_rewritten_to_camera_literal(self):
        sc = scene(media_query="policy uncertainty", fallback_queries=[])
        cp.normalize_scene_queries([sc])
        self.assertFalse(cp.is_abstract_query(sc["media_query"]))
        self.assertGreaterEqual(len(sc["fallback_queries"]), 2)
        self.assertLessEqual(len(sc["fallback_queries"]), 3)
        for fallback in sc["fallback_queries"]:
            self.assertFalse(cp.is_abstract_query(fallback), fallback)

    def test_fullscreen_graphic_needs_no_media_query(self):
        graphic = {
            "id": "scene-5", "component": "SilhouetteTerritoryMap",
            "media_type": "graphic", "sentence": "The strait divides two nations.",
        }
        cp.normalize_scene_queries([graphic])
        self.assertNotIn("fallback_queries", graphic)


class CountryAnchorTests(unittest.TestCase):
    def test_johor_scene_anchors_malaysia(self):
        self.assertIn("malaysia", cp.scene_country_anchors(scene()))

    def test_singapore_scene_anchors_singapore(self):
        sc = scene(location="SINGAPORE", region="JOHOR STRAIT")
        self.assertIn("singapore", cp.scene_country_anchors(sc))

    def test_no_anchor_without_place_name(self):
        sc = scene(location="", region="", sentence="Capital moved quickly.", title="",
                   media_query="city skyline aerial")
        self.assertEqual(cp.scene_country_anchors(sc), set())


class ConstantsTests(unittest.TestCase):
    def test_candidate_volume_is_five(self):
        self.assertEqual(cp.CANDIDATES_PER_QUERY, 5)

    def test_hd_thresholds(self):
        self.assertEqual(cp.MIN_HD_WIDTH, 1280)
        self.assertLessEqual(cp.MIN_HD_FALLBACK_WIDTH, cp.MIN_HD_WIDTH)

    def test_license_whitelist_still_strict(self):
        from gomotion_pipeline import license_allowed
        self.assertTrue(license_allowed("CC-BY-4.0"))
        self.assertTrue(license_allowed("Public domain"))
        self.assertTrue(license_allowed("CC0"))
        self.assertFalse(license_allowed("CC-BY-SA-4.0"))
        self.assertFalse(license_allowed("CC-BY-NC-4.0"))
        self.assertFalse(license_allowed("All Rights Reserved"))


if __name__ == "__main__":
    unittest.main()
