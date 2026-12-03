"""Render measured activity when no redistributable radar exists for a floor.

The visual does not reconstruct floor plans. Cells and links come exclusively
from live demo samples; bomb markers come from recorded plant events.
"""
from collections import Counter, defaultdict
from math import hypot, isfinite

from map_zones import get_radar_config
from report_evidence import LEVELS, radar_floor

CELL = 16
MAX_STEP = 235


def observed_surfaces(map_name, rounds):
    cfg = get_radar_config(map_name)
    if not cfg:
        return {}
    occupied = defaultdict(Counter)
    transitions = defaultdict(Counter)
    callouts = defaultdict(lambda: defaultdict(Counter))
    def cell(x, y, z):
        floor = radar_floor(map_name, z) if map_name in LEVELS else "upper"
        u = (x - cfg["pos_x"]) / cfg["scale"]
        v = (cfg["pos_y"] - y) / cfg["scale"]
        if floor and isfinite(u) and isfinite(v) and 0 <= u < 1024 and 0 <= v < 1024:
            return floor, (int(u // CELL), int(v // CELL))
        return None

    for r in rounds:
        previous = {}
        for second, rows in r.get("frames", []):
            current = {}
            for pid, _, x, y, z, label, *_ in rows:
                result = cell(x, y, z)
                if result is None:
                    continue
                floor, point = result
                occupied[floor][point] += 1
                if label:
                    callouts[floor][label][point] += 1
                old = previous.get(pid)
                if (old and second - old[0] == 1 and floor == old[1] and
                        old[2] != point and hypot(x - old[3], y - old[4]) <= MAX_STEP):
                    transitions[floor][tuple(sorted((point, old[2])))] += 1
                current[pid] = (second, floor, point, x, y)
            previous = current
        for plant in r.get("plants", []):
            if plant.get("site") not in ('A','B') or not plant.get("xy"):
                continue
            result = cell(*plant["xy"], plant.get("z"))
            if result:
                floor, point = result
                callouts[floor][plant["site"]][point] += 1

    return {
        floor: {
            "cell": CELL,
            "cells": [[x,y,n] for (x,y),n in counts.items()],
            "edges": [[*a,*b] for a,b in transitions[floor]],
            "labels": [
                [label, *cells.most_common(1)[0][0]]
                for label,cells in sorted(callouts[floor].items(),
                    key=lambda item: (item[0] not in ("A","B","TSpawn","CTSpawn"), -item[1].total()))[:24]
            ],
        }
        for floor, counts in occupied.items()
    }


def paint_observed(image, surface):
    """Draw the same observed transitions beneath a cohort heatmap."""
    from PIL import ImageDraw

    if not surface:
        return
    draw = ImageDraw.Draw(image)
    size = surface["cell"]
    def middle(column, row):
        return column * size + size // 2, row * size + size // 2
    for ax, ay, bx, by in surface["edges"]:
        draw.line((middle(ax, ay), middle(bx, by)), fill="#526775", width=6)
    for x, y, count in surface["cells"]:
        draw.rectangle((x*size+2,y*size+2,(x+1)*size-3,(y+1)*size-3),
                       fill="#3b525c" if count >= 4 else "#2c3d46")

