import unittest
from report_evidence import radar_floor, round_facts
from visual_report import world_to_radar_uv
from map_zones import get_radar_config


class ReportEvidenceTests(unittest.TestCase):

    def test_train_uses_overview_floor_boundary(self):
        self.assertEqual(radar_floor("de_train", -50), "upper")
        self.assertEqual(radar_floor("de_train", -50.1), "lower")
        self.assertIsNone(radar_floor("de_train", -5001))

    def test_new_licensed_maps_have_square_images(self):
        from PIL import Image
        from visual_report import LICENSED_RADAR_FILES, licensed_radar_path
        for map_name in LICENSED_RADAR_FILES:
            with self.subTest(map_name=map_name):
                with Image.open(licensed_radar_path(map_name)) as img:
                    self.assertEqual(img.size, (1024, 1024))
                self.assertIsNotNone(get_radar_config(map_name))

    def test_boundary_and_missing_level(self):
        self.assertEqual(radar_floor("de_nuke",-495),"upper")
        self.assertEqual(radar_floor("de_nuke",-496),"lower")
        self.assertEqual(radar_floor("de_vertigo",11699),"lower")
        self.assertIsNone(radar_floor("de_vertigo",None))
        self.assertIsNone(radar_floor("de_dust2",12))

    def test_dust2_and_mirage_axes_match_reference_metadata(self):
        for name,x,y,scale in [("de_dust2",-2476,3239,4.4),("de_mirage",-3230,1713,5)]:
            cfg=get_radar_config(name)
            u,v=world_to_radar_uv([x+100*scale,y-240*scale],{"radar_cfg":cfg})
            self.assertAlmostEqual(u,100)
            self.assertAlmostEqual(v,240)

    def test_player_observations_do_not_count_death_or_missing_seconds(self):
        def player(loc):return ["123","CT",15,28,3,loc,100,""]
        r={"frames":[[15,[player("Middle")]],[16,[player("Middle")]],
                      [40,[player("BombsiteA")]],[41,[]]],"plants":[],"kills":[],"damage":[]}
        p=round_facts(r,"de_dust2")["players"]["123"]
        self.assertEqual(p["stays"],{"Middle":1})
        self.assertEqual((p["opening"],p["middle"]),("Middle","BombsiteA"))
        self.assertEqual(p["path"],[[15,"Middle"],[40,"BombsiteA"]])
