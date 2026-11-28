"""Anti-Strat team scouting report engine (v0.5): per-team, multi-demo aggregation, EN/ZH output."""
from __future__ import annotations
from collections import Counter, defaultdict
from math import hypot


def _ct_formation_snapshot(r: dict) -> dict | None:
    """Capture CT opening setup at +15s (fallback +10s/+20s) as '2A-1Mid-2B'."""
    tl = r['sides']['CT']['timeline']
    moment = (
        next((m for m in tl if m['sec'] == 15), None)
        or next((m for m in tl if m['sec'] == 10), None)
        or next((m for m in tl if m['sec'] == 20), None)
    )
    if not moment or not moment['players']:
        return None
    counts = Counter()
    player_zones = {}
    for p in moment['players']:
        z = p['zone']
        bucket = z if z in ('A', 'Mid', 'B') else 'Other'
        counts[bucket] += 1
        player_zones[p['name']] = {'zone': bucket, 'place': p['place']}
    formation = f"{counts['A']}A-{counts['Mid']}Mid-{counts['B']}B"
    if counts['Other']:
        formation += f"-{counts['Other']}?"
    return {
        'sec': moment['sec'],
        'formation': formation,
        'counts': dict(counts),
        'players': player_zones,
    }


def _t_opening_direction(r: dict) -> tuple[str, int | None, int]:
    """Classify T early bias at +15s/+20s/+10s: 'A', 'B', 'Mid', 'Default/Split', or 'Unknown'."""
    tl = r['sides']['T']['timeline']
    for sec in (15, 20, 10, 25):
        m = next((x for x in tl if x['sec'] == sec), None)
        if not m or len(m['players']) < 3:
            continue
        c = Counter(p['zone'] for p in m['players'])
        if c['A'] >= 3 and c['A'] > c['B']:
            return 'A', sec, c['A']
        if c['B'] >= 3 and c['B'] > c['A']:
            return 'B', sec, c['B']
        if c['Mid'] >= 3:
            return 'Mid', sec, c['Mid']
        out_of_spawn = c['A'] + c['Mid'] + c['B']
        if out_of_spawn >= 3 and sec >= 15:
            return 'Default/Split', sec, out_of_spawn
    return 'Unknown', None, 0


def _detect_lurker(r: dict) -> str | None:
    """Identify a T player isolated far from the main pack (>=1400 units) around +25s/+30s."""
    tl = r['sides']['T']['timeline']
    m = next((x for x in tl if x['sec'] == 30), None) or next((x for x in tl if x['sec'] == 25), None)
    if not m:
        return None
    pts = [(p['name'], p['xy']) for p in m['players'] if p.get('xy')]
    if len(pts) < 4:
        return None
    best_name, best_min_dist = None, 0.0
    for i, (name, xy) in enumerate(pts):
        dists = [hypot(xy[0] - o[0], xy[1] - o[1]) for j, (_, o) in enumerate(pts) if j != i]
        nearest = min(dists)
        if nearest > best_min_dist:
            best_min_dist = nearest
            best_name = name
    return best_name if best_min_dist >= 1400 else None


def _build_single_team_stats(team_info: dict, rounds: list[dict], team_id: str, map_name: str, demo_file: str) -> dict:
    ct_rounds = [r for r in rounds if r.get('ct_team_id') == team_id]
    t_rounds = [r for r in rounds if r.get('t_team_id') == team_id]

    ct_formations_all = Counter()
    ct_formations_by_econ = defaultdict(Counter)
    ct_player_zones = defaultdict(Counter)
    ct_early_duels = Counter()
    ct_early_zones = Counter()
    ct_pistol_list = []
    ct_round_details = []

    for r in ct_rounds:
        econ = r['sides']['CT']['economy']
        setup = _ct_formation_snapshot(r)
        if setup:
            ct_formations_all[setup['formation']] += 1
            ct_formations_by_econ[econ][setup['formation']] += 1
            for pname, pinfo in setup['players'].items():
                if pinfo['zone'] in ('A', 'Mid', 'B'):
                    ct_player_zones[pname][pinfo['zone']] += 1

        first_kill = r['kills'][0] if r['kills'] else None
        early_contact = None
        if first_kill and first_kill['elapsed_s'] is not None and first_kill['elapsed_s'] <= 25.0:
            if first_kill['attacker_side'] == 'CT':
                ct_early_duels[f"{first_kill['attacker']} (Kill)"] += 1
                if first_kill['attacker_zone'] != 'Unknown':
                    ct_early_zones[first_kill['attacker_zone']] += 1
                early_contact = f"{first_kill['attacker']} got 1st kill @ {first_kill['attacker_place'] or first_kill['attacker_zone']} (+{first_kill['elapsed_s']}s)"
            elif first_kill['victim_side'] == 'CT':
                ct_early_duels[f"{first_kill['victim']} (Death)"] += 1
                if first_kill['victim_zone'] != 'Unknown':
                    ct_early_zones[first_kill['victim_zone']] += 1
                early_contact = f"{first_kill['victim']} died 1st @ {first_kill['victim_place'] or first_kill['victim_zone']} (+{first_kill['elapsed_s']}s)"

        detail = {
            'demo': demo_file,
            'round': r['round'],
            'economy': econ,
            'is_pistol': r['is_pistol'],
            'formation': setup['formation'] if setup else 'Unknown',
            'players': setup['players'] if setup else {},
            'early_contact': early_contact,
            'plants': [p['site'] for p in r['plants'] if p.get('site')],
        }
        ct_round_details.append(detail)
        if r['is_pistol']:
            ct_pistol_list.append(detail)

    t_opening_bias = Counter()
    t_plant_sites = Counter()
    t_pistol_list = []
    t_eco_force_list = []
    t_rotates = 0
    t_committed_plants = 0
    t_lurkers = Counter()
    t_entry_players = Counter()
    t_round_details = []

    for r in t_rounds:
        econ = r['sides']['T']['economy']
        direction, dir_sec, dir_cnt = _t_opening_direction(r)
        t_opening_bias[direction] += 1

        plants = [p['site'] for p in r['plants'] if p.get('site') in ('A', 'B')]
        for s in plants:
            t_plant_sites[s] += 1

        rotated = False
        if direction in ('A', 'B') and plants:
            t_committed_plants += 1
            if plants[0] != direction:
                t_rotates += 1
                rotated = True

        lurker = _detect_lurker(r)
        if lurker:
            t_lurkers[lurker] += 1

        first_kill = r['kills'][0] if r['kills'] else None
        if first_kill:
            if first_kill['attacker_side'] == 'T':
                t_entry_players[first_kill['attacker']] += 1
            elif first_kill['victim_side'] == 'T':
                t_entry_players[first_kill['victim']] += 1

        detail = {
            'demo': demo_file,
            'round': r['round'],
            'economy': econ,
            'is_pistol': r['is_pistol'],
            'direction': direction,
            'direction_sec': dir_sec,
            'direction_players': dir_cnt,
            'plants': plants,
            'rotated': rotated,
            'lurker': lurker,
            'n_utilities': len(r['utility']),
        }
        t_round_details.append(detail)
        if r['is_pistol']:
            t_pistol_list.append(detail)
        if econ in ('eco', 'force'):
            t_eco_force_list.append(detail)

    anchors = {}
    for pname, zc in ct_player_zones.items():
        total = sum(zc.values())
        if total > 0:
            top_zone, top_n = zc.most_common(1)[0]
            anchors[pname] = {
                'primary_zone': top_zone,
                'pct': round(100 * top_n / total),
                'counts': dict(zc),
                'samples': total,
            }

    return {
        'team_id': team_id,
        'team_name': team_info['name'],
        'steamids': team_info['steamids'],
        'players': team_info['players'],
        'map_name': map_name,
        'demos_included': [demo_file],
        'ct': {
            'rounds_played': len(ct_rounds),
            'formations_all': dict(ct_formations_all.most_common()),
            'formations_by_econ': {k: dict(v.most_common()) for k, v in ct_formations_by_econ.items()},
            'anchors': anchors,
            'early_duels': dict(ct_early_duels.most_common(8)),
            'early_contact_zones': dict(ct_early_zones.most_common()),
            'pistols': ct_pistol_list,
            'rounds': ct_round_details,
        },
        't': {
            'rounds_played': len(t_rounds),
            'opening_bias': dict(t_opening_bias.most_common()),
            'plant_sites': dict(t_plant_sites.most_common()),
            'rotate_from_opening': {'rotates': t_rotates, 'compared_rounds': t_committed_plants},
            'lurkers': dict(t_lurkers.most_common(5)),
            'entry_players': dict(t_entry_players.most_common(5)),
            'pistols': t_pistol_list,
            'eco_force': t_eco_force_list,
            'rounds': t_round_details,
        },
    }


def build_match_report(parsed: dict) -> dict:
    """Build separated Team 1 and Team 2 scouting profiles for a single demo."""
    teams_out = {}
    for tid in ('team_1', 'team_2'):
        teams_out[tid] = _build_single_team_stats(
            parsed['teams'][tid],
            parsed['rounds'],
            tid,
            parsed['map_name'],
            parsed['demo_file'],
        )
    return {
        'demo_file': parsed['demo_file'],
        'map_name': parsed['map_name'],
        'total_rounds': parsed['round_count'],
        'teams': teams_out,
        'warnings': parsed.get('warnings', {}),
        'sample_warnings': parsed.get('sample_warnings', []),
        'limitations': parsed.get('limitations', []),
    }


def aggregate_team_profiles(profiles: list[dict]) -> dict:
    """Merge multiple match profiles of the SAME opponent team."""
    if not profiles:
        raise ValueError('No team profiles provided to aggregate.')
    if len(profiles) == 1:
        return profiles[0]

    base = profiles[0]
    maps = Counter(p['map_name'] for p in profiles)
    demos = []
    steamids = set()
    players = {}

    ct_form_all = Counter()
    ct_form_econ = defaultdict(Counter)
    ct_anchors_raw = defaultdict(Counter)
    ct_early_duels = Counter()
    ct_early_zones = Counter()
    ct_pistols = []
    ct_rounds = []

    t_opening = Counter()
    t_plants = Counter()
    t_rotates = 0
    t_compared = 0
    t_lurkers = Counter()
    t_entries = Counter()
    t_pistols = []
    t_eco_force = []
    t_rounds = []

    for p in profiles:
        demos.extend(p['demos_included'])
        steamids.update(p['steamids'])
        players.update(p['players'])

        ct = p['ct']
        ct_form_all.update(ct['formations_all'])
        for econ, fm in ct['formations_by_econ'].items():
            ct_form_econ[econ].update(fm)
        for pname, info in ct['anchors'].items():
            ct_anchors_raw[pname].update(info['counts'])
        ct_early_duels.update(ct['early_duels'])
        ct_early_zones.update(ct['early_contact_zones'])
        ct_pistols.extend(ct['pistols'])
        ct_rounds.extend(ct['rounds'])

        t = p['t']
        t_opening.update(t['opening_bias'])
        t_plants.update(t['plant_sites'])
        t_rotates += t['rotate_from_opening']['rotates']
        t_compared += t['rotate_from_opening']['compared_rounds']
        t_lurkers.update(t['lurkers'])
        t_entries.update(t['entry_players'])
        t_pistols.extend(t['pistols'])
        t_eco_force.extend(t['eco_force'])
        t_rounds.extend(t['rounds'])

    anchors = {}
    for pname, zc in ct_anchors_raw.items():
        tot = sum(zc.values())
        if tot > 0:
            tz, tn = zc.most_common(1)[0]
            anchors[pname] = {'primary_zone': tz, 'pct': round(100 * tn / tot), 'counts': dict(zc), 'samples': tot}

    return {
        'team_id': base['team_id'],
        'team_name': base['team_name'],
        'steamids': sorted(steamids),
        'players': players,
        'map_name': ', '.join(f'{m}×{c}' for m, c in maps.most_common()),
        'demos_included': demos,
        'ct': {
            'rounds_played': len(ct_rounds),
            'formations_all': dict(ct_form_all.most_common()),
            'formations_by_econ': {k: dict(v.most_common()) for k, v in ct_form_econ.items()},
            'anchors': anchors,
            'early_duels': dict(ct_early_duels.most_common(10)),
            'early_contact_zones': dict(ct_early_zones.most_common()),
            'pistols': ct_pistols,
            'rounds': ct_rounds,
        },
        't': {
            'rounds_played': len(t_rounds),
            'opening_bias': dict(t_opening.most_common()),
            'plant_sites': dict(t_plants.most_common()),
            'rotate_from_opening': {'rotates': t_rotates, 'compared_rounds': t_compared},
            'lurkers': dict(t_lurkers.most_common(6)),
            'entry_players': dict(t_entries.most_common(6)),
            'pistols': t_pistols,
            'eco_force': t_eco_force,
            'rounds': t_rounds,
        },
    }


def auto_group_team_across_matches(match_reports: list[dict]) -> list[dict]:
    """Cluster teams across multiple demos by SteamID overlap (>=2 shared players)."""
    clusters: list[dict] = []
    for mr in match_reports:
        for tid in ('team_1', 'team_2'):
            prof = mr['teams'][tid]
            pids = set(prof['steamids'])
            matched = None
            best_overlap = 0
            for cl in clusters:
                ov = len(pids & cl['steamids'])
                if ov >= 2 and ov > best_overlap:
                    best_overlap = ov
                    matched = cl
            if matched:
                matched['steamids'].update(pids)
                matched['profiles'].append(prof)
            else:
                clusters.append({'steamids': set(pids), 'profiles': [prof]})

    clusters.sort(key=lambda c: len(c['profiles']), reverse=True)
    return [aggregate_team_profiles(c['profiles']) for c in clusters]


def _pct_list(counter_dict: dict, total: int, limit: int = 5) -> str:
    if not counter_dict or total <= 0:
        return 'N/A'
    parts = []
    for k, v in list(counter_dict.items())[:limit]:
        parts.append(f'{k}: {v} ({round(100 * v / total)}%)')
    return ' | '.join(parts)


def render_team_markdown(profile: dict, lang: str = 'en') -> str:
    """Generate clean, Discord-ready Anti-Strat brief in English ('en') or Chinese ('zh')."""
    ct = profile['ct']
    t = profile['t']
    en = (lang == 'en')

    lines = [
        f"# {'ANTI-STRAT SCOUTING BRIEF' if en else 'CS2 战队战术侦察简报'} — {profile['team_name']}",
        f"- **{'Map' if en else '地图'}**: `{profile['map_name']}` | **{'Demos' if en else '样本场次'}**: {len(profile['demos_included'])} ({', '.join(profile['demos_included'][:5])})",
        f"- **{'Roster' if en else '阵容'}**: {', '.join(profile['players'].values()) or 'Unknown'}",
        '',
        f"## 1. {'CT-SIDE DEFENSIVE SETUPS (+15s)' if en else '1. CT 方防守阵型（开局 +15 秒）'}  *(n = {ct['rounds_played']} rounds)*",
        f"- **{'Overall Defaults' if en else '全回合阵型'}**: {_pct_list(ct['formations_all'], ct['rounds_played'])}",
    ]

    for econ_key, label_en, label_zh in (
        ('full', 'Full Buy', '长枪局'),
        ('force', 'Force / Half-Buy', '强起/半起局'),
        ('eco', 'Eco', 'Eco 局'),
    ):
        fm = ct['formations_by_econ'].get(econ_key)
        if fm:
            sub_tot = sum(fm.values())
            lines.append(f"- **{label_en if en else label_zh}** (n={sub_tot}): {_pct_list(fm, sub_tot, 4)}")

    if ct['pistols']:
        p_txt = '; '.join(f"{p['demo']} R{p['round']}: `{p['formation']}`" for p in ct['pistols'])
        lines.append(f"- **{'CT Pistols' if en else 'CT 手枪局'}**: {p_txt}")

    lines.append('')
    lines.append(f"### {'CT Player Anchors & Early Aggression (<25s)' if en else 'CT 队员常驻防区与前压倾向（前 25 秒）'}")
    if ct['anchors']:
        for pname, info in sorted(ct['anchors'].items(), key=lambda x: (x[1]['primary_zone'], -x[1]['pct'])):
            lines.append(
                f"- **{pname}**: {info['primary_zone']} ({info['pct']}%, n={info['samples']}) — {info['counts']}"
            )
    else:
        lines.append(f"- {'Insufficient place data.' if en else '缺少地图区域数据。'}")

    if ct['early_duels']:
        lines.append(
            f"- **{'Early Contact Players (<25s)' if en else '前 25 秒高频首接触队员'}**: "
            + ', '.join(f'{k}×{v}' for k, v in list(ct['early_duels'].items())[:5])
        )
    if ct['early_contact_zones']:
        lines.append(
            f"- **{'Early Contact Zones' if en else '前 25 秒高频交火区'}**: "
            + ', '.join(f'{k}×{v}' for k, v in ct['early_contact_zones'].items())
        )

    lines += [
        '',
        f"## 2. {'T-SIDE OFFENSIVE TENDENCIES' if en else '2. T 方进攻动向与习惯'}  *(n = {t['rounds_played']} rounds)*",
        f"- **{'Opening Macro Bias (+15s)' if en else '开局多人倾向（+15 秒）'}**: {_pct_list(t['opening_bias'], t['rounds_played'])}",
        f"- **{'Actual Plant Sites' if en else '实际下包分布'}**: {_pct_list(t['plant_sites'], sum(t['plant_sites'].values()))}",
    ]

    rot = t['rotate_from_opening']
    if rot['compared_rounds'] > 0:
        rot_pct = round(100 * rot['rotates'] / rot['compared_rounds'])
        lines.append(
            f"- **{'Fake / Late-Rotate Rate' if en else '假打/后期转点率'}**: {rot['rotates']}/{rot['compared_rounds']} ({rot_pct}%)"
        )

    if t['pistols']:
        p_lines = []
        for p in t['pistols']:
            pl = '/'.join(p['plants']) if p['plants'] else ('No plant' if en else '未下包')
            p_lines.append(f"{p['demo']} R{p['round']}: {p['direction']} → Plant: {pl}")
        lines.append(f"- **{'T Pistols' if en else 'T 手枪局'}**: " + ' | '.join(p_lines))

    if t['eco_force']:
        ef_dirs = Counter(x['direction'] for x in t['eco_force'])
        ef_plants = Counter(s for x in t['eco_force'] for s in x['plants'])
        lines.append(
            f"- **{'Eco / Force Bias' if en else 'Eco / 强起局动向'}** (n={len(t['eco_force'])}): "
            f"{'Opening' if en else '开局'} {dict(ef_dirs)} | {'Plants' if en else '下包'} {dict(ef_plants)}"
        )

    if t['entry_players']:
        lines.append(
            f"- **{'Primary Entry / First-Contact' if en else '首杀/突破位'}**: "
            + ', '.join(f'{k} ({v})' for k, v in t['entry_players'].items())
        )
    if t['lurkers']:
        lines.append(
            f"- **{'Detected Lurkers (Isolated >=1400u @ +30s)' if en else '自由人倾向（+30 秒远离大部队）'}**: "
            + ', '.join(f'{k} ({v} rds)' for k, v in t['lurkers'].items())
        )

    lines += [
        '',
        f"## 3. {'ROUND-BY-ROUND EVIDENCE LOG' if en else '3. 逐回合证据记录'}",
        f"### CT ({len(ct['rounds'])} rds)",
    ]
    for r in ct['rounds']:
        ec = f" | {r['early_contact']}" if r['early_contact'] else ''
        lines.append(f"- [{r['demo']}] R{r['round']} ({r['economy']}): `{r['formation']}`{ec}")

    lines.append(f"\n### T ({len(t['rounds'])} rds)")
    for r in t['rounds']:
        pl = ','.join(r['plants']) if r['plants'] else '-'
        rot_tag = ' [ROTATE]' if r['rotated'] else ''
        lurk_tag = f" | Lurk: {r['lurker']}" if r['lurker'] else ''
        lines.append(
            f"- [{r['demo']}] R{r['round']} ({r['economy']}): Open `{r['direction']}` (+{r['direction_sec'] or '?'}s) → Plant `{pl}`{rot_tag}{lurk_tag}"
        )

    return '\n'.join(lines) + '\n'
