import base64
import gzip
import json
import unittest
from cohort_heat import aggregate_heat, cohort
from match_desk import pack_frames, round_observations


def p(pid="10", side="CT", place="BombsiteA", x=-3230, y=1713):
    return [pid, side, x, y, 0, place, 100, "", None, None, None]


class MatchDeskTests(unittest.TestCase):

    def test_display_name_with_count_does_not_drop_multi_match_heat(self):
        profile = {"steamids":["1","2"], "demos_included":["a.dem","b.dem"],
                   "map_name":"de_mirage×2","map_key":"de_mirage",
                   "match_teams":{"a.dem":"a","b.dem":"b"}}
        demos=[{"demo_file":f,"map_name":"de_mirage",
                "teams":{"a":{"steamids":["1","2"]},"b":{"steamids":["3","4"]}}}
               for f in profile["demos_included"]]
        self.assertEqual([tid for _,tid in cohort(demos,profile)], ["a","b"])

    def test_restart_removes_abandoned_rounds_and_uses_first_round_end(self):
        from deep import _clean_live_rounds
        starts=[(100,0),(200,1),(300,2),(400,1)]
        windows=_clean_live_rounds({
            "round_freeze_end":[{"tick":t,"total_rounds_played":i} for t,i in starts],
            "round_end":[{"tick":t} for t in (150,250,350,450)]})
        self.assertEqual([(r["freeze_tick"],r["end_tick"]) for r in windows],[(100,150),(400,450)])

    def test_round_compression_keeps_id_and_coords(self):
        rows = [[0, [p()]]]
        decoded = json.loads(
            gzip.decompress(base64.b64decode(pack_frames(rows, {"10": 0})))
        )
        self.assertEqual(decoded, [[0, [[0, *p()[1:]]]]])

    def test_active_seconds_exclude_gaps_death_and_side(self):
        frames = [
            [0, [p(), p("11"), p("12", "T")]],
            [1, [p(), p("12", "T")]],
            [3, [p()]],
        ]
        r = {
            "frames": frames,
            "round": 2,
            "ct_team_id": "a",
            "t_team_id": "b",
            "winner_team_id": "a",
            "sides": {"CT": {"economy": "full"}},
        }
        demo = {"rounds": [r], "map_name": "de_mirage", "demo_file": "a.dem"}
        cells, areas, refs = aggregate_heat([(demo, "a")], "CT", "10", "full", "W")
        self.assertEqual(cells, {(0, 0): 1})
        self.assertEqual(areas, {"BombsiteA": 1})
        self.assertEqual(refs, {"a.dem R2": 1})

    def test_other_maps_and_tied_rosters_excluded(self):
        profile = {
            "steamids": ["1", "2", "3", "4"],
            "demos_included": ["a.dem"],
            "map_name": "de_mirage",
        }
        d = {
            "demo_file": "a.dem",
            "map_name": "de_dust2",
            "teams": {"a": {"steamids": ["1", "2"]}, "b": {"steamids": ["3", "4"]}},
        }
        self.assertFalse(list(cohort([d], profile)))
        d["map_name"] = "de_mirage"
        self.assertFalse(list(cohort([d], profile)))

    def test_plant_alone_is_not_a_tactic(self):
        r = {
            "plants": [{"site": "A", "elapsed_s": 12}],
            "kills": [],
            "sides": {},
            "frames": [],
        }
        self.assertIsNone(round_observations(r, "de_mirage")[1])
        ps = [p(str(i), "T") for i in range(3)]
        r["frames"] = [[9, ps], [10, ps]]
        self.assertEqual(round_observations(r, "de_mirage")[1], "≤20s · A")
