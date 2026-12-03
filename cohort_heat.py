"""Aggregate only observed adjacent live samples for the selected map and team."""

from collections import Counter
from pathlib import Path
from math import log
from observed_surface import observed_surfaces, paint_observed
from report_evidence import LEVELS, local_radar, radar_floor
from PIL import Image, ImageDraw
from map_zones import get_radar_config
from visual_report import is_licensed_radar, world_to_radar_uv


def cohort(demos, profile):
    ids = set(profile["steamids"])
    for demo in demos:
        if (
            demo["map_name"] != profile.get("map_key", profile["map_name"])
            or demo["demo_file"] not in profile["demos_included"]
        ):
            continue
        recorded = profile.get("match_teams", {}).get(demo["demo_file"])
        if recorded in demo["teams"]:
            yield demo, recorded
            continue
        matches = sorted(
            (
                (len(ids.intersection(t["steamids"])), tid)
                for tid, t in demo["teams"].items()
            ),
            reverse=True,
        )
        if matches[0][0] >= 2 and matches[0][0] > matches[1][0]:
            yield demo, matches[0][1]


def aggregate_heat(matches, side, player, economy="", outcome="", floor=None):
    cells, areas = Counter(), Counter()
    coverage = {}
    for demo, tid in matches:
        cfg = get_radar_config(demo["map_name"])
        for r in demo["rounds"]:
            s = next(
                (s for s in ("CT", "T") if r.get(s.lower() + "_team_id") == tid), None
            )
            if (
                not s
                or (side and s != side)
                or (economy and r["sides"][s]["economy"] != economy)
            ):
                continue
            if outcome and (
                not r["winner_team_id"]
                or (r["winner_team_id"] == tid) != (outcome == "W")
            ):
                continue
            seconds = 0
            for (a, before), (b, after) in zip(r["frames"], r["frames"][1:]):
                if b - a != 1:
                    continue
                live = {p[0] for p in after if p[1] == s}
                for p in before:
                    if p[1] != s or p[0] not in live or (player and p[0] != player):
                        continue
                    if floor and radar_floor(demo['map_name'], p[4]) != floor:
                        continue
                    seconds += 1
                    areas[p[5] or "?"] += 1
                    if cfg:
                        x, y = world_to_radar_uv(p[2:4], {"radar_cfg": cfg})
                        if 0 <= x < 1024 and 0 <= y < 1024:
                            cells[int(x // 24), int(y // 24)] += 1
            if seconds:
                coverage[demo["demo_file"] + " R" + str(r["round"])] = seconds
    return cells, areas, coverage


def render_cohort(st, demos, profile, lang):
    t = lambda zh, en: zh if lang == "zh" else en
    matches = list(cohort(demos, profile))
    if not matches:
        st.info(t("阵容证据不足。", "Insufficient roster evidence."))
        return
    files = [d["demo_file"] for d, _ in matches]
    picked = st.multiselect(t("样本比赛", "Match sample"), files, default=files)
    matches = [(d, tid) for d, tid in matches if d["demo_file"] in picked]
    names = {
        pid: n for d, tid in matches for pid, n in d["teams"][tid]["players"].items()
    }
    for d, tid in matches:
        st.caption(
            d["demo_file"] + " · " + ", ".join(d["teams"][tid]["players"].values())
        )
    a, b, c, e = st.columns(4)
    side = a.selectbox(
        t("阵营", "Side"), ["", "CT", "T"], format_func=lambda v: v or t("全部", "All")
    )
    pid = b.selectbox(
        t("选手", "Player"),
        ["", *names],
        format_func=lambda v: names.get(v, t("全队", "Team")),
    )
    buy = c.selectbox(
        t("经济类型", "Economy"),
        ["", "pistol", "eco", "half", "force", "full", "unknown"],
        format_func=lambda v: {"pistol":t("手枪局","Pistol"),"eco":t("经济局","Eco"),"half":t("半起局","Half buy"),"force":t("强起局","Force buy"),"full":t("长枪局","Full buy"),"unknown":t("未知","Unknown")}.get(v,t("全部","All")),
    )
    result = e.selectbox(
        t("胜负", "Result"), ["", "W", "L"], format_func=lambda v: {"W":t("胜","Win"),"L":t("负","Loss")}.get(v,t("全部","All"))
    )
    map_name = profile.get("map_key", profile["map_name"])
    floor = None
    if map_name in LEVELS:
        floor = st.selectbox(t("楼层", "Level"), ["upper", "lower"],
                             format_func=lambda value: t("上层", "Upper") if value == "upper" else t("下层", "Lower"))
    cells, areas, coverage = aggregate_heat(matches, side, pid, buy, result, floor)
    total = sum(areas.values())
    st.write(
        t("有效活动量", "Observed activity")
        + f" · {total} " + t("玩家秒","player-seconds") + f" · {len(coverage)} "
        + t("个回合", "rounds")
    )
    radar = local_radar(map_name) if floor != 'lower' else None
    if cells:
        image = Image.new("RGBA", (1024, 1024), "#151a20")
        if radar:
            with Image.open(radar) as src:
                image.alpha_composite(src.convert("RGBA").resize(image.size))
        else:
            surfaces = observed_surfaces(map_name, (r for demo,_ in matches for r in demo["rounds"]))
            paint_observed(image, surfaces.get(floor or "upper"))
            st.caption(t("底层路线取自所选比赛的实测位置；叠加颜色按当前筛选统计。",
                         "Background routes use observed positions from the selected matches; colors reflect the active filters."))
        overlay = Image.new("RGBA", image.size)
        draw = ImageDraw.Draw(overlay)
        palette = [
            (40, 130, 255),
            (44, 191, 133),
            (240, 223, 64),
            (255, 149, 56),
            (248, 66, 56),
        ]
        peak = max(cells.values())
        for (x, y), v in cells.items():
            idx = round(4 * log(v) / log(peak)) if peak > 1 else 4
            draw.rectangle(
                [x * 24, y * 24, x * 24 + 23, y * 24 + 23], fill=(*palette[idx], 170)
            )
        st.image(Image.alpha_composite(image, overlay), width=700)
        if is_licensed_radar(radar):
            st.caption('[Minimaps by setpos.gg](https://setpos.gg) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)')
        st.caption(
            t(
                "低 → 高：蓝、绿、黄、橙、红。相邻存活采样间隔 1 秒，按起点计时。",
                "Low to high: blue, green, yellow, orange, red. Adjacent live samples contribute one second to the starting cell.",
            )
        )
    else:
        st.caption(t("此筛选下没有可绘制的坐标样本。", "No plottable positions for this selection."))
    if total:
        with st.expander(t("区域时长明细", "Area time details")):
            st.dataframe(
                [
                    {
                        t("区域", "Area"): k,
                        t("玩家秒", "Player-seconds"): v,
                        t("时间占比", "Share"): f"{100 * v / total:.0f}%",
                    }
                    for k, v in areas.most_common()
                ]
            )
            st.caption(", ".join(coverage))
