"""Private PRO TACTICS research, built on the existing AI Scout parser."""
from __future__ import annotations

from collections import Counter
from datetime import date
from importlib.metadata import version
import json
from math import hypot, isfinite
from pathlib import Path
import re

from map_zones import MAP_ZONES, PLACE_ZH, classify_place, get_radar_config
from report_evidence import round_facts
from visual_report import RADAR_LEVELS, licensed_radar_path, radar_file_to_data_uri, world_to_radar_uv

ROOT = Path(__file__).resolve().parent
# Distinct routes keyed to each map's nav labels. Shared macro rules below use
# map_zones' own A/Mid/B definitions, never another map's route labels.
APPROACHES = {
    "de_mirage": {
        "A": {"Ramp": {"ramp", "aramp", "tetris"}, "Palace": {"palace", "palaceinterior", "balcony"},
              "Connector": {"connector", "jungle"}},
        "B": {"Apartments": {"apartments", "bapps", "backalley"}, "Short": {"catwalk", "short", "bshort"}},
    },
    "de_anubis": {
        "A": {"A Main": {"amain", "aramp", "walkway"}, "A Connector": {"connector", "aconnector"}},
        "B": {"B Main": {"bmain", "ruins", "street"}, "Water": {"canal", "water", "bconnector"}},
    },
    "de_dust2": {
        "A": {"Long": {"longa", "longdoors", "long"}, "Catwalk": {"ashort", "catwalk", "short"}},
        "B": {"Tunnels": {"uppertunnel", "tunnels"}, "Mid Doors": {"middoors", "bdoors"}},
    },
}
FORWARD_AREAS = {
    "de_mirage": {"palacealley", "topofmid", "topmid", "backalley", "talley"},
    "de_anubis": {"outsideb", "ruins", "street", "fountain", "topofmid"},
    "de_dust2": {"longdoors", "uppertunnel", "lowertunnel", "catwalk"},
}
UTILITY = {"smokegrenade": "smoke", "flashbang": "flash", "hegrenade": "he",
           "molotov": "fire", "incgrenade": "fire", "inferno": "fire"}


def normalize(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def canonical_team(name):
    key = normalize(name)
    return {"teamfalcons": "falcons", "teamspirit": "spirit", "teamvitality": "vitality",
            "natusvincere": "navi", "fazeclan": "faze", "g2esports": "g2",
            "furiaesports": "furia", "auroragaming": "aurora",
            "themongolz": "mongolz"}.get(key, key)


def known_date(parsed):
    for key in ("match_date", "recording_date", "date"):
        value = str(parsed.get(key, ""))[:10]
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            continue
    return None


def side_name(round_data, team):
    return next((side for side in ("T", "CT") if round_data.get(side.lower() + "_team_id") == team), None)


def is_enemy_kill(kill):
    return bool(kill.get("attacker_team_id") and kill.get("victim_team_id")
                and kill["attacker_team_id"] != kill["victim_team_id"]
                and kill.get("elapsed_s") is not None)


def classify_round(round_data, map_name, side, team, facts):
    """Classify observable signatures without consulting the round result."""
    if map_name not in MAP_ZONES:
        return "unclassified", None, None, []
    frames = [(sec, {str(p[0]): p[5] for p in people if p[1] == side and p[5]})
              for sec, people in round_data.get("frames", [])]
    if len(frames) < 5:
        return "unclassified", None, None, []
    counts = {sec: Counter(classify_place(map_name, name) for name in players.values())
              for sec, players in frames}
    opening_t, opening = min(frames, key=lambda row: abs(row[0] - 10))
    setup = Counter(classify_place(map_name, name) for name in opening.values())
    if abs(opening_t - 10) > 2 or sum(setup[z] for z in ("A", "Mid", "B")) < 3:
        setup = Counter()
    plant = facts["plant"]
    combat = facts["combat"]
    sites = ("A", "B")
    if side == "T":
        entries = []
        for sec, count in counts.items():
            if plant and sec > plant[0]:
                break
            for site in sites:
                if (count[site] >= 3 and counts.get(sec - 1, {}).get(site, 0) >= 3
                        and (any(0 <= k["t"] - sec <= 14 and
                                 classify_place(map_name, k["vt"] if k["team"] == team else k["at"]) == site
                                 for k in combat)
                             or (plant and plant[1] == site and 0 <= plant[0] - sec <= 16))):
                    entries.append((sec, site))
        if not entries:
            if setup["Mid"] >= 2 and max(setup["A"], setup["B"]) < 3:
                return "default", "Mid", opening_t, []
            if all(setup[z] >= 1 for z in ("A", "Mid", "B")):
                return "default", "Spread", opening_t, []
            return "unclassified", None, None, []
        entry, site = entries[0]
        for sec, other in entries:
            if other != site and sec >= entry + 8 and (not plant or other == plant[1]):
                return ("late_rotate" if sec >= 70 else "rotate"), other, sec, [site]
        prior = {pid: normalize(place) for sec, players in frames if sec == entry for pid, place in players.items()}
        approach = APPROACHES.get(map_name, {}).get(site, {})
        routes = sorted(label for label, locations in approach.items() if any(p in locations for p in prior.values()))
        kinds = {utility_kind(u["type"]) for u in round_data.get("utility", [])
                 if u.get("team_id") == team and abs(u["elapsed_s"] - entry) <= 8
                 and (u.get("zone") == site or classify_place(map_name, u.get("place")) == site)}
        if "smoke" in kinds and len(kinds) >= 2:
            return "execute", site, entry, routes
        if len(routes) >= 2 and any(count["Mid"] >= 2 for t, count in counts.items() if entry-18 <= t < entry):
            return "mid_split", site, entry, routes
        if len(routes) >= 2:
            return "multiple", site, entry, routes
        return ("fast" if entry <= 25 else "slow" if entry >= 55 else "site"), site, entry, routes

    if plant and plant[1] in sites:
        site = plant[1]
        for sec, count in counts.items():
            if sec > plant[0] + 2 and count[site] >= 2:
                if any(k["team"] == team and sec-2 <= k["t"] <= sec+12
                       and classify_place(map_name, k["vt"]) == site for k in combat) or any(
                    e["type"] == "bomb_begindefuse" and sec-2 <= e["elapsed_s"] <= sec+12
                    for e in round_data.get("objective_events", [])):
                    before = max((t for t in counts if t <= plant[0]), default=None)
                    if before is not None and counts[before][site] < 2:
                        return "retake", site, sec, []
                break
    if not setup:
        return "unclassified", None, None, []
    formation = f'{setup["A"]}A / {setup["Mid"]}M / {setup["B"]}B'
    if max(setup["A"], setup["B"]) >= 3:
        site = "A" if setup["A"] >= 3 else "B"
        return "stack", site, opening_t, [formation]
    if setup["Mid"] >= 2:
        return "mid_control", "Mid", opening_t, [formation]
    if all(setup[z] for z in ("A", "Mid", "B")):
        return "hold", "Spread", opening_t, [formation]
    return "unclassified", None, None, []


def utility_kind(value):
    weapon = str(value or "").lower().removeprefix("weapon_")
    for prefix, kind in UTILITY.items():
        if weapon.startswith(prefix):
            return kind
    return None


def supporting_signals(round_data, side, map_name, team, facts):
    frames = round_data.get("frames", [])
    grouped = [(t, [p for p in players if p[1] == side]) for t, players in frames]
    signals = []
    plant = facts["plant"]
    if plant and side == "T" and any(t >= plant[0]+3 and players for t, players in grouped):
        signals.append({"type": "postplant", "time": plant[0], "players": []})

    if side == "T":
        alone = Counter()
        for t, players in grouped:
            if not 8 <= t <= 35 or len(players) != 5:
                continue
            zones = [classify_place(map_name, p[5]) for p in players]
            for player, zone in zip(players, zones):
                if zone in {"A", "Mid", "B"} and zones.count(zone) == 1 and all(
                    hypot(player[2]-other[2], player[3]-other[3]) >= 760
                    for other in players if other[0] != player[0]
                ):
                    alone[str(player[0])] += 1
        for pid, samples in alone.items():
            if samples >= 8:
                signals.append({"type": "lurk", "time": None, "players": [pid], "samples": samples})
        return signals

    forward = FORWARD_AREAS.get(map_name, set())
    for t, players in grouped:
        if 6 <= t <= 22:
            nearby = [str(p[0]) for p in players if normalize(p[5]) in forward]
            if len(nearby) >= 2:
                signals.append({"type": "push", "time": t, "players": nearby})
                break
    damage = [hit for hit in round_data.get("damage", [])
              if hit.get("attacker_team_id") == team and hit.get("victim_team_id")
              and hit.get("victim_team_id") != team and hit.get("attacker_xy")]
    for index, hit in enumerate(damage):
        partner = next((other for other in damage[index+1:]
                        if 0 <= other["elapsed_s"]-hit["elapsed_s"] <= 2.5
                        and hit["victim_id"] == other["victim_id"] and hit["attacker_id"] != other["attacker_id"]
                        and hypot(hit["attacker_xy"][0]-other["attacker_xy"][0],
                                  hit["attacker_xy"][1]-other["attacker_xy"][1]) >= 300), None)
        if partner:
            signals.append({"type": "crossfire", "time": partner["elapsed_s"],
                            "players": [str(hit["attacker_id"]), str(partner["attacker_id"])]})
            break
    if plant and grouped and any(e["type"] == "bomb_exploded" for e in round_data.get("objective_events", [])):
        t, players = grouped[-1]
        ended = (round_data["round_end_tick"]-round_data["freeze_tick"])/round_data["ticks_per_sec"]
        kept = [str(p[0]) for p in players if t >= ended-2 and p[7]
                and classify_place(map_name,p[5]) not in (plant[1], "Unknown")]
        if 1 <= len(kept) <= 2:
            signals.append({"type": "save", "time": t, "players": kept})
    return signals


def compact_round(round_data, match, team):
    side = side_name(round_data, team)
    opponent = "CT" if side == "T" else "T"
    if not side:
        return None
    facts = round_facts(round_data, match["map"])
    kind, site, execute, routes = classify_round(round_data, match["map"], side, team, facts)
    winner = round_data.get("winner_team_id")
    valid = bool(round_data.get("complete") and winner in match["teams"])
    target = round_data["sides"][side]
    own_economy = target.get("economy", "unknown")
    enemy_economy = round_data["sides"][opponent].get("economy", "unknown")
    start = next((m for m in target["timeline"] if 0 <= m["sec"] <= 5), None)
    lineup = sorted({str(p["steamid"]) for p in start["players"] if p.get("steamid")}) if start else []
    player_names = {str(p["steamid"]): p["name"] for data in round_data["sides"].values()
                    for moment in data["timeline"] for p in moment["players"] if p.get("steamid")}
    settings = get_radar_config(match["map"])
    floor = RADAR_LEVELS.get(match["map"])

    def point(xy, z=None):
        if not settings or not xy:
            return None
        if floor and (z is None or not floor[0] <= z <= floor[2]):
            return None
        uv = world_to_radar_uv(xy, {"radar_cfg": settings})
        if not uv or not all(isfinite(value) for value in uv):
            return None
        return [*(round(value) for value in uv), int(bool(floor and z < floor[1]))]

    frames = []
    for sec, players in round_data.get("frames", []):
        plotted = []
        for pid, player_side, x, y, z, place, *equipment in players:
            uv = point([x, y], z)
            if uv:
                yaw = equipment[2] if len(equipment) > 2 else None
                plotted.append([str(pid), player_side, *uv, yaw])
        frames.append([sec, plotted])

    kills = []
    for event in sorted(filter(is_enemy_kill, round_data.get("kills", [])), key=lambda e: e["elapsed_s"]):
        kills.append({"t": event["elapsed_s"], "a": event["attacker"], "v": event["victim"],
                      "aid": str(event["attacker_id"]), "vid": str(event["victim_id"]),
                      "ours": event["attacker_team_id"] == team,
                      "at": event.get("attacker_place"), "vt": event.get("victim_place"),
                      "xy": point(event.get("victim_event_xy") or event.get("victim_xy"),
                                  event.get("victim_event_z") if event.get("victim_event_xy") else event.get("victim_z"))})
    trades = []
    for i, kill in enumerate(kills):
        response = next((k for k in kills[i + 1:] if 0 <= k["t"] - kill["t"] <= 5
                         and k["vid"] == kill["aid"] and k["ours"] != kill["ours"]), None)
        if response:
            trades.append({"t": response["t"], "a": response["a"], "v": response["v"], "aid": response["aid"], "ours": response["ours"]})

    util = []
    for event in round_data.get("utility", []):
        grenade = utility_kind(event.get("type"))
        if grenade:
            util.append({"kind": grenade, "phase": "effect", "t": event["elapsed_s"],
                         "player": event.get("player"), "pid": str(event.get("steamid", "")),
                         "place": event.get("place"), "xy": point(event.get("xy"), event.get("z")),
                         "ours": event.get("team_id") == team})
    objective = []
    for event in round_data.get("objective_events", []):
        pid = str(event.get("pid", ""))
        if event["type"] == "grenade_thrown":
            grenade = utility_kind(event.get("detail"))
            if grenade:
                util.append({"kind": grenade, "phase": "throw", "t": event["elapsed_s"],
                             "player": event.get("player"), "pid": pid,
                             "place": None, "xy": point(event.get("xy"), event.get("z")),
                             "ours": pid in facts["players"] and facts["players"][pid]["side"] == side})
        elif event["type"] in ("bomb_begindefuse", "bomb_defused", "bomb_exploded", "round_end"):
            objective.append({"kind": event["type"], "t": event["elapsed_s"], "player": event.get("player")})

    routes_by_player = []
    target_ids = lineup or [str(pid) for pid, f in facts["players"].items() if f["side"] == side]
    for pid in target_ids:
        recorded = facts["players"].get(pid, {})
        path = recorded.get("path", [])
        routes_by_player.append({
            "id": pid, "name": player_names.get(pid) or match["teams"][team]["players"].get(pid) or pid,
            "route": path, "opening": path[0][1] if path else None, "last": path[-1][1] if path else None,
            "first_contact": recorded.get("contact"),
            "throws": sum(u["pid"] == pid and u["phase"] == "throw" for u in util),
            "trades": sum(k["aid"] == pid and k["ours"] for k in trades),
        })
    own_value = target.get("equipment_avg")
    enemy_value = round_data["sides"][opponent].get("equipment_avg")
    lineup_key = ",".join(lineup) if len(lineup) == 5 else ""
    return {
        "match": match["id"], "round": round_data["round"], "map": match["map"], "team": team,
        "side": side, "valid": valid, "won": winner == team if valid else None,
        "economy": own_economy, "enemy_economy": enemy_economy,
        "own_value": own_value, "enemy_value": enemy_value,
        "lineup": lineup_key, "players": routes_by_player, "names": player_names,
        "kind": kind, "site": site, "execute": execute, "routes": routes,
        "opening": next((m["zone_count"] for m in target["timeline"] if m["sec"] == 10), {}),
        "groups": facts[side.lower()],
        "plant": facts["plant"], "plant_xy": [
            point(event.get("xy"), event.get("z")) for event in round_data.get("plants", [])
        ][:1], "reason": facts["reason"], "kills": kills, "trades": trades,
        "utility": sorted(util, key=lambda event: event["t"]), "objective": objective, "frames": frames,
        "signals": supporting_signals(round_data, side, match["map"], team, facts),
        "end": round((round_data["round_end_tick"] - round_data["freeze_tick"]) / round_data["ticks_per_sec"], 1),
    }


def prepare_match(parsed, match_id, match_date=None):
    return {"id": match_id, "map": parsed["map_name"], "date": match_date or known_date(parsed),
            "teams": parsed["teams"], "score": parsed["final_score"]}


def build_research(selected, label):
    """The cohort contains only matches the researcher explicitly assigned."""
    import html
    matches, rounds, maps = [], [], {}
    for parsed, meta, team in selected:
        matches.append({**meta, "target": team})
        for round_data in parsed["rounds"]:
            row = compact_round(round_data, meta, team)
            if row:
                rounds.append(row)
        name = meta["map"]
        if name not in maps:
            path = licensed_radar_path(name)
            maps[name] = {"radar": radar_file_to_data_uri(path) if path else "",
                          "floors": 2 if name in RADAR_LEVELS else 1,
                          "upperOnly": name in RADAR_LEVELS}
    return {"schema": 1, "team": html.unescape(label), "matches": matches, "rounds": rounds,
            "maps": maps, "places": PLACE_ZH, "visibility": "private",
            "rulesVersion": "2.0", "parserVersion": version("demoparser2")}


def make_html(payload):
    # File-derived player names must stay inside the inert JSON script element.
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    encoded = encoded.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = (ROOT / "pro_tactics_report.html").read_text(encoding="utf-8")
    script = (ROOT / "pro_tactics_report.js").read_text(encoding="utf-8")
    return template.replace("__RESEARCH_JS__", script, 1).replace("__RESEARCH_JSON__", encoded, 1)


def parse_demo(path, progress=lambda _: None, *, stage=lambda *_: None):
    from deep import read_deep, summaries
    raw = read_deep(path, progress=progress, tactics_progress=stage)
    stage("summary", 1, 1)
    parsed = summaries(raw)
    parsed["match_date"] = known_date(dict(raw.get("header", {})))
    return parsed


def digest_file(path):
    with Path(path).open("rb") as file:
        from hashlib import file_digest
        return file_digest(file, "sha256").hexdigest()
