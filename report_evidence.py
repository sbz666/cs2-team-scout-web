"""Evidence for phase narratives, keyed by the same round and SteamID as the replay."""

from collections import Counter, defaultdict
from math import hypot
from pathlib import Path
from map_zones import classify_place
from visual_report import get_cached_radar_path, licensed_radar_path

ROOT = Path(__file__).resolve().parent


def local_radar(map_name):
    licensed = licensed_radar_path(map_name)
    if licensed:
        return licensed
    # These are the supported single-overview maps with project-owned calibration
    # records. The desktop project's user-provided images stay outside the website.
    if map_name not in {"de_dust2", "de_mirage", "de_ancient"}:
        return None
    for directory in (
        ROOT / "radar_cache",
        ROOT.parent / "CS2_Team_Scout_Pro_v1.4" / "radar_cache",
    ):
        image = get_cached_radar_path(map_name, directory)
        if image:
            return image
    return None


# Vertical overview sections in AWPy-data release 2000951 (world Z).
LEVELS = {"de_nuke": (-10000, -495, 10000), "de_vertigo": (-10000, 11700, 20000)}


def radar_floor(map_name, z):
    bounds = LEVELS.get(map_name)
    if bounds is None or z is None or not bounds[0] <= z <= bounds[2]:
        return None
    return "lower" if z < bounds[1] else "upper"


def round_facts(r, map_name):
    frames = r.get("frames", [])
    player_data = {}
    groups = {s: defaultdict(list) for s in ("T", "CT")}
    last_group = {}
    planted = r["plants"][0] if r["plants"] else None
    plant_time = planted["elapsed_s"] if planted else None
    # A location is credited only for a measured one-second interval with a live player at both ends.
    for i, (sec, rows) in enumerate(frames):
        following = frames[i + 1] if i + 1 < len(frames) else None
        live_next = (
            {p[0] for p in following[1]}
            if following and following[0] == sec + 1
            else set()
        )
        for s in ("CT", "T"):
            side_rows = [p for p in rows if p[1] == s]
            places = Counter(p[5] for p in side_rows if p[5])
            if places:
                loc, n = places.most_common(1)[0]
                if n >= 2 and last_group.get(s) != loc:
                    groups[s]["groups"].append([sec, loc, n])
                    last_group[s] = loc
        for pid, s, x, y, z, place, *_ in rows:
            p = player_data.setdefault(
                pid,
                {
                    "side": s,
                    "stays": Counter(),
                    "opening": None,
                    "middle": None,
                    "post": None,
                    "path": [],
                    "levels": Counter(),
                },
            )
            level = radar_floor(map_name, z)
            if level and pid in live_next:
                p["levels"][level] += 1
            if not place:
                continue
            if pid in live_next:
                p["stays"][place] += 1
            if sec == 15:
                p["opening"] = place
            if sec == 40:
                p["middle"] = place
            if plant_time is not None and sec >= plant_time and p["post"] is None:
                p["post"] = place
            if not p["path"] or p["path"][-1][1] != place:
                p["path"].append([sec, place])

    def near(pid, t):
        frame = next(
            (ps for sec, ps in reversed(frames) if sec <= t and t - sec <= 1.1), []
        )
        return next((p[5] for p in frame if p[0] == pid), None)

    combat = []
    for k in r["kills"]:
        x = k["elapsed_s"]
        if (
            k.get("attacker_team_id")
            and k.get("victim_team_id")
            and k["attacker_team_id"] != k["victim_team_id"]
        ):
            combat.append(
                {
                    "t": x,
                    "a": k["attacker"],
                    "v": k["victim"],
                    "aid": k["attacker_id"],
                    "vid": k["victim_id"],
                    "team": k["attacker_team_id"],
                    "at": near(k["attacker_id"], x) or k.get("attacker_place"),
                    "vt": k.get("victim_place") or near(k["victim_id"], x),
                }
            )
    for hit in sorted(r.get("damage", []), key=lambda e: e["tick"]):
        if not hit.get("attacker_team_id") or hit["attacker_team_id"] == hit.get(
            "victim_team_id"
        ):
            continue
        for pid in (hit["attacker_id"], hit["victim_id"]):
            if pid in player_data and "contact" not in player_data[pid]:
                loc = near(pid, hit["elapsed_s"])
                if loc:
                    player_data[pid]["contact"] = [hit["elapsed_s"], loc]
    for k in combat:
        for pid, field, loc in [
            (k["aid"], "kills", k["at"]),
            (k["vid"], "deaths", k["vt"]),
        ]:
            if pid in player_data and loc:
                player_data[pid].setdefault(field, []).append(loc)
    execute = None
    for sec, ps in frames:
        if plant_time is not None and sec > plant_time:
            break
        inside = Counter(classify_place(map_name, p[5]) for p in ps if p[1] == "T")
        for site in ("A", "B"):
            if inside[site] < 3:
                continue
            if any(
                k["t"] >= sec
                and k["t"] <= sec + 8
                and classify_place(map_name, k["vt"]) == site
                for k in combat
            ) or (planted and planted["site"] == site and 0 <= plant_time - sec <= 8):
                execute = [sec, site, inside[site]]
    return {
        "players": player_data,
        "ct": groups["CT"]["groups"],
        "t": groups["T"]["groups"],
        "combat": combat,
        "execute": execute,
        "plant": [plant_time, planted["site"], planted["planter"]] if planted else None,
        "reason": next(
            (
                e["detail"]
                for e in r.get("objective_events", [])
                if e["type"] == "round_end"
            ),
            None,
        ),
    }
