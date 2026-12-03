import unittest
from observed_surface import observed_surfaces
from map_zones import get_radar_config


class ObservedSurfaceTests(unittest.TestCase):
    def test_tracks_only_measured_cells_and_nearby_same_floor_links(self):
        cfg = get_radar_config("de_nuke")
        ox,oy,scale = (cfg[k] for k in ("pos_x","pos_y","scale"))
        def point(pid,u,v,z,area):
            return [pid,"CT",ox+scale*u,oy-scale*v,z,area]
        frames = [
            [0,[point("1",160,160,-700,"B"),point("2",500,500,-100,"A")]],
            [1,[point("1",180,160,-700,"B"),point("2",500,500,None,"A")]],
            [2,[point("1",190,160,-490,"Connector")]],
            [4,[point("1",200,160,-490,"Connector")]],
        ]
        surfaces=observed_surfaces("de_nuke",[{"frames":frames}])
        self.assertEqual(surfaces["lower"]["edges"],[[10,10,11,10]])
        self.assertEqual(surfaces["upper"]["edges"],[])
        self.assertEqual(sum(c[2] for c in surfaces["upper"]["cells"]),3)
        self.assertIn(["B",10,10],surfaces["lower"]["labels"])
        self.assertNotIn(["B",10,10],surfaces["upper"]["labels"])

    def test_without_observed_samples_stays_empty(self):
        self.assertEqual(observed_surfaces("de_overpass",[]),{})
