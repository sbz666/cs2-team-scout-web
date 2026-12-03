"""Self-contained, offline match desk. Round frames use local player indices."""

import base64
import gzip
import json
from pathlib import Path

from observed_surface import observed_surfaces
from report_evidence import LEVELS, local_radar, round_facts
from map_zones import PLACE_ZH
from coach import build_coach_findings
from map_zones import get_radar_config
from scout_analytics import build_team_round_evidence
from visual_report import is_licensed_radar, radar_file_to_data_uri

ROOT = Path(__file__).resolve().parent


def pack_frames(frames, player_index):
    encoded = []
    for second, players in frames:
        encoded.append([second, [[player_index[str(p[0])], *p[1:]] for p in players]])
    raw = json.dumps(
        encoded, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return base64.b64encode(
        gzip.compress(raw.encode(), compresslevel=3, mtime=0)
    ).decode()


def round_observations(r, map_name):
    """Derive phase observations from measured samples. Unknown zones stay unknown."""
    from collections import Counter
    from map_zones import classify_place

    frames = r.get("frames", [])
    summaries = []
    plant = next(iter(r["plants"]), None)
    names = {
        p["steamid"]: p["name"]
        for s in r["sides"].values()
        for m in s["timeline"]
        for p in m["players"]
    }
    phase_times = sorted(
        set(
            [5, 10, 15, 20, 30, 45]
            + ([int(plant["elapsed_s"]) + 1] if plant else [])
            + ([int(frames[-1][0])] if frames else [])
        )
    )
    for sec, ps in frames:
        if sec not in phase_times:
            continue
        for side in ("T", "CT"):
            selected = [p for p in ps if p[1] == side]
            summaries.append(
                dict(
                    time=sec,
                    side=side,
                    positions=[
                        [p[0], names.get(p[0], p[0]), p[5], p[2], p[3]]
                        for p in selected
                    ],
                )
            )
    # Classify only sustained multi-player site presence corroborated by a site fight or a plant.
    entries = []
    per_second = {}
    for sec, ps in frames:
        counts = Counter(classify_place(map_name, p[5]) for p in ps if p[1] == "T")
        per_second[sec] = counts
        for site in ("A", "B"):
            if counts[site] >= 3 and per_second.get(sec - 1, {}).get(site, 0) >= 3:
                if not entries or entries[-1][1] != site:
                    entries.append((sec, site))
    tactic = None
    if entries:
        sec, site = entries[-1]
        corroborated = (
            plant and plant["site"] == site and plant["elapsed_s"] >= sec - 1
        ) or any(
            k["victim_zone"] == site
            and k["elapsed_s"] >= sec - 1
            and k["elapsed_s"] <= sec + 20
            for k in r["kills"]
        )
        if corroborated:
            first_site = entries[0][1]
            tactic = (
                first_site + " → " + site
                if first_site != site
                else "Mid → " + site
                if any(c["Mid"] >= 3 for t, c in per_second.items() if t < sec)
                else ("≤20s · " if sec <= 20 else "") + site
            )
    return summaries, tactic


def match_payload(parsed):
    teams = parsed["teams"]
    players = {
        str(pid): name
        for team in teams.values()
        for pid, name in team["players"].items()
    }
    for r in parsed["rounds"]:
        for s in r["sides"].values():
            for moment in s["timeline"]:
                for p in moment["players"]:
                    if p["steamid"]:
                        players[str(p["steamid"])] = p["name"]
        for _, rows in r.get("frames", []):
            for p in rows:
                players.setdefault(str(p[0]), str(p[0]))
    index = {pid: i for i, pid in enumerate(players)}
    rounds = []
    for r in parsed["rounds"]:
        events = []

        def event(kind, row, text, pos=None, pid=None, z=None):
            events.append(
                dict(
                    kind=kind,
                    time=row["elapsed_s"],
                    tick=row["tick"],
                    text=text or "",
                    xy=pos,
                    pid=pid,
                    z=z if z is not None else row.get("z"),
                )
            )

        previous = {}
        previous_time = None
        for second, ps in r.get("frames", []):
            current = {p[0]: p for p in ps if p[5]}
            if previous_time is not None and second == previous_time + 1:
                for pid in current.keys() & previous.keys():
                    old, new = previous[pid], current[pid]
                    if old[5] != new[5]:
                        event(
                            "region_sample",
                            {
                                "tick": r["freeze_tick"]
                                + int(second * r["ticks_per_sec"]),
                                "elapsed_s": second,
                            },
                            f"{players[pid]} · {old[5]} → {new[5]}",
                            new[2:4],
                            pid,
                        )
            previous, previous_time = current, second

        for obj in r.get("objective_events", []):
            event(
                obj["type"],
                obj,
                " ".join(filter(None, [obj["player"], obj["detail"]])),
                obj["xy"],
                obj.get("pid"),
            )
        for row in r["kills"]:
            event(
                "kill",
                row,
                f"{row['attacker']} → {row['victim']} · {row['weapon']}",
                row.get("attacker_event_xy"),
                row["attacker_id"],
                row.get("attacker_event_z"),
            )
            event(
                "death",
                row,
                row["victim"],
                row.get("victim_event_xy"),
                row["victim_id"],
                row.get("victim_event_z"),
            )
        trades = set()
        for i, k in enumerate(r["kills"]):
            if (
                not k.get("attacker_team_id")
                or not k.get("victim_team_id")
                or k["attacker_team_id"] == k["victim_team_id"]
            ):
                continue
            for prev in reversed(r["kills"][:i]):
                if k["elapsed_s"] - prev["elapsed_s"] > 5:
                    break
                if (
                    prev["tick"] not in trades
                    and prev["attacker_id"] == k["victim_id"]
                    and prev.get("victim_team_id") == k["attacker_team_id"]
                    and prev["victim_id"] != k["attacker_id"]
                ):
                    event(
                        "trade",
                        k,
                        f"{k['attacker']} → {k['victim']} (+{k['elapsed_s'] - prev['elapsed_s']:.1f}s)",
                        k["attacker_xy"],
                        k["attacker_id"],
                    )
                    trades.add(prev["tick"])
                    break
        for row in r["plants"]:
            event(
                "bomb_planted",
                row,
                f"{row['planter']} · {row['site'] or '?'}",
                row["xy"],
            )
        for row in r["utility"]:
            event(row["type"], row, row["player"], row["xy"], row["steamid"])
        for row in r["damage"]:
            event(
                "damage",
                row,
                f"{row['attacker']} → {row['victim']} · {row['damage']}",
                row.get("attacker_xy"),
                row["attacker_id"],
                row.get("attacker_z"),
            )
        for row in r["blinds"]:
            event(
                "blind",
                row,
                f"{row['attacker']} → {row['victim']} · {row['duration_s']} s",
            )
        phases, tactic = round_observations(r, parsed["map_name"])
        stats = {}
        for side_data in r["sides"].values():
            for moment in side_data["timeline"]:
                for p in moment["players"]:
                    if p["steamid"]:
                        stats.setdefault(
                            p["steamid"],
                            dict(k=0, d=0, a=0, hp=0, first=0, opening_death=0),
                        )
        opposed = [
            k
            for k in r["kills"]
            if k.get("attacker_team_id")
            and k.get("victim_team_id")
            and k["attacker_team_id"] != k["victim_team_id"]
        ]
        for k in r["kills"]:
            if k["victim_id"] in stats:
                stats[k["victim_id"]]["d"] += 1
        for i, k in enumerate(opposed):
            for key, field in [("attacker_id", "k"), ("assister_id", "a")]:
                if k.get(key) in stats:
                    stats[k[key]][field] += 1
            if i == 0:
                for key, field in [
                    ("attacker_id", "first"),
                    ("victim_id", "opening_death"),
                ]:
                    if k[key] in stats:
                        stats[k[key]][field] += 1
        for hit in r["damage"]:
            if (
                hit["attacker_id"] in stats
                and hit.get("victim_team_id")
                and hit.get("attacker_team_id")
                and hit["victim_team_id"] != hit["attacker_team_id"]
                and hit.get("damage") is not None
            ):
                stats[hit["attacker_id"]]["hp"] += hit["damage"]
        rounds.append(
            dict(
                phases=phases,
                facts=round_facts(r, parsed["map_name"]),
                tactic=tactic,
                stats=stats,
                n=r["round"],
                raw=r["raw_round_idx"],
                start=r["freeze_tick"],
                duration=(r["round_end_tick"] - r["freeze_tick"]) / r["ticks_per_sec"],
                CT=r.get("ct_team_id"),
                T=r.get("t_team_id"),
                winner=r["winner_team_id"],
                score=r.get("score_before"),
                complete=r.get("complete"),
                buy={side: s["economy"] for side, s in r["sides"].items()},
                value={side: s["equipment_total"] for side, s in r["sides"].items()},
                events=sorted(events, key=lambda e: e["tick"]),
                frames=pack_frames(r.get("frames", []), index),
                frames_n=len(r.get("frames", [])),
            )
        )
    coach = {}
    for tid in teams:
        evidence = build_team_round_evidence(parsed, tid)
        for row in evidence:
            r = next(item for item in rounds if item["n"] == row["round"])
            r.setdefault("analysis", {})[row["side"]] = {
                k: row[k]
                for k in (
                    "formation",
                    "formation_second",
                    "samples",
                    "directions",
                    "opening_direction_15s",
                )
            }
        coach[tid] = {
            lang: build_coach_findings({"evidence_rounds": evidence}, lang)
            for lang in ("en", "zh")
        }
    map_name = parsed["map_name"]
    radar = local_radar(map_name)
    return dict(
        file=parsed["demo_file"]
        if parsed["demo_file"].startswith("Match ")
        and parsed["demo_file"][6:].isdigit()
        else "Match 1",
        places=PLACE_ZH,
        observed_span=round(
            (
                parsed["rounds"][-1]["round_end_tick"]
                - parsed["rounds"][0]["freeze_tick"]
            )
            / parsed["rounds"][0]["ticks_per_sec"],
            1,
        )
        if rounds
        else None,
        warnings=sorted(parsed.get("warnings", {})),
        map=map_name,
        teams=teams,
        score=parsed["final_score"],
        roster=list(players.items()),
        rounds=rounds,
        coach=coach,
        radar=radar_file_to_data_uri(radar),
        licensed_radar=is_licensed_radar(radar),
        levels=LEVELS.get(map_name),
        observed=observed_surfaces(map_name, parsed['rounds']) if not radar or map_name in LEVELS else {},
        cfg=get_radar_config(map_name),
    )


def render_match(parsed, legacy_html=""):
    legacy = base64.b64encode(
        gzip.compress(legacy_html.encode(), compresslevel=3, mtime=0)
    ).decode()
    data = json.dumps(
        match_payload(parsed),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )
    return (
        (ROOT / "match_desk.html")
        .read_text(encoding="utf8")
        .replace("/*MATCH_DATA*/null", data.replace("<", "\\u003c"))
        .replace("__LEGACY_MAP_GZIP__", legacy)
    )
