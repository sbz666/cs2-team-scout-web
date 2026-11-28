"""Evidence-first CS2 demo tactical parser (v1.3 — Accurate Full-Buy Economy + 3D Z-Elevation)."""
from __future__ import annotations
import math
from collections import Counter, defaultdict
from pathlib import Path

from analyzer import actor, col, key, round_id, tick
from map_zones import classify_place, infer_plant_site, normalize_map_name

TICKS_PER_SEC = 64

EVENT_NAMES = [
    'round_announce_match_start',
    'round_freeze_end',
    'round_end',
    'bomb_planted',
    'bomb_defused',
    'player_death',
    'flashbang_detonate',
    'smokegrenade_detonate',
    'hegrenade_detonate',
    'molotov_detonate',
    'inferno_startburn',
]

DEFAULT_PHASES = (0, 5, 10, 15, 20, 25, 30, 40, 50)
TERRAIN_EXTRA_SECS = (3, 8, 12, 18, 22, 28, 35, 45, 58)

RIFLE_KEYWORDS = (
    'ak47', 'ak-47', 'm4a1', 'm4a4', 'awp', 'aug', 'sg556', 'sg 553',
    'famas', 'galil', 'ssg08', 'scar20', 'g3sg1',
)


def _team(v) -> str | None:
    if v is None:
        return None
    s = str(v).strip().upper()
    if s in ('CT', 'COUNTER-TERRORIST', 'COUNTERTERRORIST', '3'):
        return 'CT'
    if s in ('T', 'TERRORIST', 'TERRORISTS', '2'):
        return 'T'
    return None


def ident(r) -> str:
    return key(col(r, 'steamid', 'user_steamid', 'player_steamid', 'attacker_steamid'))


def read_rows(frame) -> list[dict]:
    if frame is None:
        return []
    try:
        if getattr(frame, 'empty', False):
            return []
        return frame.where(frame.notna(), None).to_dict('records')
    except Exception:
        return []


def loc(r) -> list[float] | None:
    if not r:
        return None
    x = col(r, 'X', 'x', 'user_X', 'attacker_X')
    y = col(r, 'Y', 'y', 'user_Y', 'attacker_Y')
    try:
        fx = float(x)
        fy = float(y)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            return None
        return [round(fx, 1), round(fy, 1)]
    except (TypeError, ValueError):
        return None


def loc_z(r) -> float | None:
    if not r:
        return None
    return _float_or_none(col(r, 'Z', 'z', 'user_Z', 'attacker_Z'))


def place(r) -> str | None:
    if not r:
        return None
    v = col(r, 'last_place_name', 'user_last_place_name', 'attacker_last_place_name')
    s = str(v).strip() if v is not None else ''
    return s if s and s.lower() not in ('nan', 'none') else None


def _float_or_none(v) -> float | None:
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else None
    except (TypeError, ValueError):
        return None


def _is_rifle(weapon_name: str | None) -> bool:
    if not weapon_name:
        return False
    w = str(weapon_name).lower()
    return any(k in w for k in RIFLE_KEYWORDS)


def _pick_equip(p: dict) -> float | None:
    """Prefer current_equip_value (post-buy value) over round_start_equip_value (pre-buy carried value)."""
    cur = _float_or_none(col(p, 'current_equip_value', 'equipment_value'))
    start = _float_or_none(col(p, 'round_start_equip_value'))
    if cur is not None and cur > 0:
        return cur
    if cur is not None and start is not None:
        return max(cur, start)
    return cur if cur is not None else start


def event_data(parser, name: str, coordinates: bool = False):
    problems = []
    attempts = []
    if coordinates:
        attempts += [
            dict(player=['X', 'Y', 'Z', 'last_place_name'], other=['total_rounds_played']),
            dict(player=['X', 'Y', 'last_place_name'], other=['total_rounds_played']),
            dict(player=['X', 'Y'], other=['total_rounds_played']),
        ]
    attempts += [dict(other=['total_rounds_played']), {}]
    for params in attempts:
        try:
            return read_rows(parser.parse_event(name, **params)), None
        except Exception as e:
            problems.append(str(e)[:110])
    return [], '; '.join(problems[-2:])


def _clean_live_rounds(events: dict) -> list[dict]:
    """Build ordered live round windows [start_tick, end_tick), dropping warmup, knife rounds, and restored backups."""
    freeze_raw = [e for e in events.get('round_freeze_end', []) if tick(e) is not None]
    if not freeze_raw:
        raise ValueError('缺少 round_freeze_end 事件，无法重建回合时间线。')

    freeze_raw.sort(key=lambda e: tick(e))

    match_starts = [tick(e) for e in events.get('round_announce_match_start', []) if tick(e) is not None]
    if match_starts:
        last_start = max(match_starts)
        after = [e for e in freeze_raw if tick(e) >= last_start - 10 * TICKS_PER_SEC]
        if len(after) >= 6:
            freeze_raw = after

    by_rid: dict[int, dict] = {}
    fallback_idx = 0
    for ev in freeze_raw:
        rid_val = round_id(ev)
        try:
            rid_int = int(float(rid_val)) if rid_val is not None else fallback_idx
        except (TypeError, ValueError):
            rid_int = fallback_idx
        fallback_idx += 1
        prev = by_rid.get(rid_int)
        if prev is None or tick(ev) > tick(prev):
            by_rid[rid_int] = ev

    ordered = sorted(by_rid.items(), key=lambda kv: tick(kv[1]))

    windows = []
    for idx, (rid_int, ev) in enumerate(ordered):
        start_t = tick(ev)
        end_t = tick(ordered[idx + 1][1]) - 1 if idx + 1 < len(ordered) else 10**12
        windows.append({
            'round_idx': rid_int,
            'round_num': idx + 1,
            'freeze_tick': start_t,
            'end_tick': end_t,
        })
    return windows


def read_deep(path: str | Path, progress=lambda _: None, phases=DEFAULT_PHASES) -> dict:
    from demoparser2 import DemoParser

    p = Path(path)
    if not p.is_file() or p.suffix.lower() != '.dem':
        raise ValueError(f'请选择有效 .dem 文件: {path}')

    progress(f'正在加载 Demo: {p.name}')
    parser = DemoParser(str(p))

    header = {}
    try:
        header = parser.parse_header() or {}
    except Exception:
        header = {}
    map_name = normalize_map_name(header.get('map_name'))

    events = {}
    warnings = {}
    coord_events = {
        'player_death', 'bomb_planted',
        'flashbang_detonate', 'smokegrenade_detonate',
        'hegrenade_detonate', 'molotov_detonate', 'inferno_startburn',
    }
    for name in EVENT_NAMES:
        progress(f'读取事件: {name}')
        records, error = event_data(parser, name, name in coord_events)
        events[name] = records
        if error and name != 'round_announce_match_start':
            warnings[name] = error

    windows = _clean_live_rounds(events)

    wanted: dict[int, tuple[int, int]] = {}
    terrain_ticks: set[int] = set()
    for w in windows:
        for sec in phases:
            st = w['freeze_tick'] + int(sec * TICKS_PER_SEC)
            if st < w['end_tick']:
                wanted[st] = (w['round_num'], sec)
        for tsec in TERRAIN_EXTRA_SECS:
            tt = w['freeze_tick'] + int(tsec * TICKS_PER_SEC)
            if tt < w['end_tick'] and tt not in wanted:
                terrain_ticks.add(tt)

    death_ticks = set()
    min_live_tick = windows[0]['freeze_tick']
    for ev in events.get('player_death', []):
        t = tick(ev)
        if t is not None and t >= min_live_tick:
            if t - 32 >= 0:
                death_ticks.add(t - 32)

    errs = []
    prop_groups = [
        [
            'X', 'Y', 'Z', 'team_name', 'team_clan_name', 'health', 'is_alive',
            'last_place_name', 'active_weapon_name', 'current_equip_value',
            'round_start_equip_value', 'total_rounds_played',
        ],
        [
            'X', 'Y', 'Z', 'team_name', 'health', 'is_alive',
            'last_place_name', 'active_weapon_name', 'current_equip_value',
            'total_rounds_played',
        ],
        [
            'X', 'Y', 'Z', 'team_name', 'health', 'last_place_name',
            'current_equip_value', 'round_start_equip_value', 'total_rounds_played',
        ],
        ['X', 'Y', 'Z', 'team_name', 'health', 'last_place_name', 'total_rounds_played'],
        ['X', 'Y', 'team_name', 'total_rounds_played'],
        ['X', 'Y', 'team_num'],
    ]

    def extract(ticks_set: set[int], label: str, custom_groups=None) -> list[dict]:
        if not ticks_set:
            return []
        sorted_ticks = sorted(ticks_set)
        groups = custom_groups or prop_groups
        for props in groups:
            try:
                progress(f'{label} ({len(sorted_ticks)} 个时间点)...')
                return read_rows(parser.parse_ticks(props, ticks=sorted_ticks))
            except Exception as e:
                errs.append(f'{label}: {str(e)[:120]}')
        return []

    samples = extract(set(wanted), '提取各回合玩家站位与经济')
    for r in samples:
        mark = wanted.get(tick(r))
        if mark:
            r['_rnum'], r['_sec'] = mark

    duel_samples = extract(death_ticks, '提取首杀交火坐标')

    # Fast lightweight pass for dense 3D terrain elevation carving
    terrain_groups = [
        ['X', 'Y', 'Z', 'is_alive', 'last_place_name'],
        ['X', 'Y', 'Z', 'health', 'last_place_name'],
        ['X', 'Y', 'Z'],
    ]
    terrain_samples = extract(terrain_ticks, '采样地图3D高低差地形', terrain_groups)

    return {
        'demo_file': p.name,
        'map_name': map_name,
        'header': header,
        'windows': windows,
        'events': events,
        'snapshots': samples,
        'duel_snapshots': duel_samples,
        'terrain_snapshots': terrain_samples,
        'warnings': warnings,
        'sample_warnings': errs,
        'phase_seconds': list(phases),
        'tickrate_assumption': TICKS_PER_SEC,
    }


def _find_round_num(t: int | None, windows: list[dict]) -> int | None:
    if t is None:
        return None
    for w in windows:
        if w['freeze_tick'] <= t <= w['end_tick']:
            return w['round_num']
    return None


def _is_knife_round(round_kills: list[dict], ct_players: list[dict], t_players: list[dict], plants: list[dict]) -> bool:
    if plants:
        return False
    all_p = ct_players + t_players
    if not all_p:
        return False
    equips = [_float_or_none(p.get('equip')) for p in all_p]
    equips = [x for x in equips if x is not None]
    kill_weapons = [str(k.get('weapon') or '').lower() for k in round_kills]
    if kill_weapons and all('knife' in w or 'bayonet' in w or 'karambit' in w or 'dagger' in w for w in kill_weapons):
        return True
    if equips and max(equips) <= 200 and not kill_weapons:
        return True
    return False


def _classify_economy(avg_equip: float | None, is_pistol: bool, rifle_count: int = 0) -> str:
    if is_pistol:
        return 'pistol'
    if rifle_count >= 3:
        return 'full'
    if avg_equip is None:
        if rifle_count >= 1:
            return 'force'
        return 'unknown'
    if avg_equip < 1600 and rifle_count == 0:
        return 'eco'
    if avg_equip < 3100:
        return 'force'
    return 'full'


def _identify_rosters(rounds_raw: list[dict]) -> tuple[dict, dict]:
    seed_ct: set[str] = set()
    seed_t: set[str] = set()
    clan_ct: Counter = Counter()
    clan_t: Counter = Counter()
    names_map: dict[str, str] = {}

    for r in rounds_raw:
        for side in ('CT', 'T'):
            for m in r['sides'][side]['timeline']:
                for p in m['players']:
                    if p['steamid']:
                        names_map[p['steamid']] = p['name'] or p['steamid']
        if not seed_ct or not seed_t:
            ct0 = next((m['players'] for m in r['sides']['CT']['timeline'] if m['sec'] == 0), [])
            t0 = next((m['players'] for m in r['sides']['T']['timeline'] if m['sec'] == 0), [])
            if len(ct0) >= 3 and len(t0) >= 3:
                seed_ct = {p['steamid'] for p in ct0 if p['steamid']}
                seed_t = {p['steamid'] for p in t0 if p['steamid']}

    team1_ids = set(seed_ct)
    team2_ids = set(seed_t)

    for r in rounds_raw:
        ct_tl = r['sides']['CT']['timeline']
        t_tl = r['sides']['T']['timeline']
        ct_ids = {p['steamid'] for m in ct_tl[:2] for p in m['players'] if p['steamid']}
        t_ids = {p['steamid'] for m in t_tl[:2] for p in m['players'] if p['steamid']}

        score_1_ct = len(ct_ids & team1_ids) + len(t_ids & team2_ids)
        score_2_ct = len(ct_ids & team2_ids) + len(t_ids & team1_ids)

        if score_1_ct >= score_2_ct:
            r['ct_team_id'] = 'team_1'
            r['t_team_id'] = 'team_2'
            for m in ct_tl[:1]:
                for p in m['players']:
                    if p.get('clan'):
                        clan_ct[p['clan']] += 1
            for m in t_tl[:1]:
                for p in m['players']:
                    if p.get('clan'):
                        clan_t[p['clan']] += 1
        else:
            r['ct_team_id'] = 'team_2'
            r['t_team_id'] = 'team_1'
            for m in ct_tl[:1]:
                for p in m['players']:
                    if p.get('clan'):
                        clan_t[p['clan']] += 1
            for m in t_tl[:1]:
                for p in m['players']:
                    if p.get('clan'):
                        clan_ct[p['clan']] += 1

    def make_label(clan_counter: Counter, pids: set[str], fallback: str) -> str:
        if clan_counter:
            top_clan, cnt = clan_counter.most_common(1)[0]
            if top_clan and cnt >= 3:
                return top_clan
        sample_names = sorted(names_map.get(pid, pid) for pid in pids)[:3]
        return f'{fallback} ({", ".join(sample_names)})' if sample_names else fallback

    teams = {
        'team_1': {
            'id': 'team_1',
            'name': make_label(clan_ct, team1_ids, 'Team A'),
            'steamids': sorted(team1_ids),
            'players': {pid: names_map.get(pid, pid) for pid in sorted(team1_ids)},
        },
        'team_2': {
            'id': 'team_2',
            'name': make_label(clan_t, team2_ids, 'Team B'),
            'steamids': sorted(team2_ids),
            'players': {pid: names_map.get(pid, pid) for pid in sorted(team2_ids)},
        },
    }
    return teams, names_map


def summaries(raw: dict) -> dict:
    map_name = raw.get('map_name', 'unknown')
    events = raw['events']
    windows = raw['windows']
    win_by_rnum = {w['round_num']: w for w in windows}

    grid = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in raw['snapshots']:
        rnum = r.get('_rnum')
        sec = r.get('_sec')
        if rnum is None or sec is None:
            continue
        side = _team(col(r, 'team_name', 'team_num'))
        if side not in ('CT', 'T'):
            continue
        hp = _float_or_none(col(r, 'health'))
        if hp is not None and hp <= 0:
            continue
        if r.get('is_alive') is False:
            continue
        grid[rnum][sec][side].append(r)

    winner_by_r: dict[int, str] = {}
    for e in events.get('round_end', []):
        rnum = _find_round_num(tick(e), windows)
        if rnum is None:
            continue
        w_side = _team(col(e, 'winner', 'winner_team', 'team'))
        if w_side in ('CT', 'T'):
            winner_by_r[rnum] = w_side

    plants_by_r = defaultdict(list)
    for e in events.get('bomb_planted', []):
        rnum = _find_round_num(tick(e), windows)
        if rnum is None:
            continue
        p_place = place(e)
        site = infer_plant_site(map_name, p_place, col(e, 'site', 'bombsite'))
        plants_by_r[rnum].append({
            'tick': tick(e),
            'elapsed_s': round((tick(e) - win_by_rnum[rnum]['freeze_tick']) / TICKS_PER_SEC, 1),
            'site': site,
            'place': p_place,
            'xy': loc(e),
            'z': loc_z(e),
            'planter': key(col(e, 'user_name', 'user_steamid')),
        })

    kills_by_r = defaultdict(list)
    for e in events.get('player_death', []):
        rnum = _find_round_num(tick(e), windows)
        if rnum is not None:
            kills_by_r[rnum].append(e)

    util_kinds = (
        'smokegrenade_detonate',
        'molotov_detonate',
        'inferno_startburn',
        'flashbang_detonate',
        'hegrenade_detonate',
    )
    util_by_r = defaultdict(list)
    for kind in util_kinds:
        for e in events.get(kind, []):
            rnum = _find_round_num(tick(e), windows)
            if rnum is None:
                continue
            t = tick(e)
            u_xy = loc(e)
            if not u_xy:
                continue
            util_by_r[rnum].append({
                'type': kind,
                'tick': t,
                'elapsed_s': round((t - win_by_rnum[rnum]['freeze_tick']) / TICKS_PER_SEC, 1),
                'player': key(col(e, 'user_name', 'player_name', 'user_steamid', 'steamid')),
                'steamid': ident(e),
                'place': place(e),
                'zone': classify_place(map_name, place(e)),
                'xy': u_xy,
                'z': loc_z(e),
            })

    duel_grid = defaultdict(list)
    for p in raw.get('duel_snapshots', []):
        t = tick(p)
        if t is not None:
            duel_grid[t].append(p)

    # Compact terrain cloud from snapshots + terrain_snapshots (x, y, z, place)
    terrain_cells: dict[tuple[int, int], list] = {}
    for src_list in (raw.get('snapshots', []), raw.get('terrain_snapshots', [])):
        for p in src_list:
            hp = _float_or_none(col(p, 'health'))
            if hp is not None and hp <= 0:
                continue
            if p.get('is_alive') is False:
                continue
            pxy = loc(p)
            if not pxy:
                continue
            pz = loc_z(p)
            cell = (int(pxy[0] // 55), int(pxy[1] // 55))
            p_pl = place(p)
            if cell not in terrain_cells:
                terrain_cells[cell] = [pxy[0], pxy[1], round(pz, 1) if pz is not None else 0.0, p_pl or '']
            elif pz is not None and terrain_cells[cell][2] == 0.0:
                terrain_cells[cell][2] = round(pz, 1)

    rounds = []
    for w in windows:
        rnum = w['round_num']
        phases = grid.get(rnum, {})
        if not phases:
            continue

        sides = {}
        for side in ('CT', 'T'):
            timeline = []
            for sec in sorted(phases):
                people = phases[sec].get(side, [])
                if not people:
                    continue
                players = []
                for p in people:
                    p_place = place(p)
                    clan = key(col(p, 'team_clan_name'))
                    equip = _pick_equip(p)
                    pz = loc_z(p)
                    players.append({
                        'name': key(col(p, 'name', 'player_name', 'steamid')),
                        'steamid': ident(p),
                        'clan': clan or None,
                        'place': p_place,
                        'zone': classify_place(map_name, p_place),
                        'xy': loc(p),
                        'z': round(pz, 1) if pz is not None else None,
                        'equip': equip,
                        'weapon': key(col(p, 'active_weapon_name', 'active_weapon')) or None,
                    })
                timeline.append({
                    'sec': sec,
                    'players': players,
                    'zone_count': dict(Counter(p['zone'] for p in players)),
                })

            # Compute TRUE post-buy equipment per player across sec in (0, 5, 10)
            peak_equip_by_pid: dict[str, float] = {}
            rifle_pids: set[str] = set()
            for m in timeline:
                if m['sec'] in (0, 5, 10, 15):
                    for p in m['players']:
                        pid = p['steamid'] or p['name']
                        if not pid:
                            continue
                        if _is_rifle(p.get('weapon')):
                            rifle_pids.add(pid)
                        if m['sec'] in (0, 5, 10) and p['equip'] is not None:
                            prev = peak_equip_by_pid.get(pid)
                            if prev is None or p['equip'] > prev:
                                peak_equip_by_pid[pid] = p['equip']

            start = next((m for m in timeline if m['sec'] == 0), timeline[0] if timeline else None)
            equips = list(peak_equip_by_pid.values())
            avg_equip = round(sum(equips) / len(equips), 1) if len(equips) >= 3 else None
            total_equip = round(sum(equips)) if len(equips) >= 3 else None
            sides[side] = {
                'timeline': timeline,
                'equipment_total': total_equip,
                'equipment_avg': avg_equip,
                'rifle_count': len(rifle_pids),
                'player_count_at_start': len(start['players']) if start else 0,
            }

        raw_kills = sorted(kills_by_r.get(rnum, []), key=lambda e: tick(e) or 0)
        mapped_kills = []
        for e in raw_kills:
            t = tick(e)
            aid = actor(e, 'attacker')
            vid = actor(e, 'victim')
            pre = duel_grid.get(t - 32, []) if t is not None else []
            att_snap = next((x for x in pre if ident(x) == aid), None)
            vic_snap = next((x for x in pre if ident(x) == vid), None)
            att_place = place(att_snap) if att_snap else None
            vic_place = place(vic_snap) if vic_snap else place(e)
            mapped_kills.append({
                'tick': t,
                'elapsed_s': round((t - w['freeze_tick']) / TICKS_PER_SEC, 1) if t is not None else None,
                'attacker': key(col(e, 'attacker_name', 'attacker_steamid')),
                'victim': key(col(e, 'user_name', 'user_steamid', 'victim_name')),
                'attacker_id': aid,
                'victim_id': vid,
                'attacker_side': _team(col(att_snap, 'team_name', 'team_num')) if att_snap else None,
                'victim_side': _team(col(vic_snap, 'team_name', 'team_num')) if vic_snap else None,
                'attacker_place': att_place,
                'attacker_zone': classify_place(map_name, att_place),
                'victim_place': vic_place,
                'victim_zone': classify_place(map_name, vic_place),
                'weapon': key(col(e, 'weapon')) or None,
                'headshot': bool(col(e, 'headshot')),
                'attacker_xy': loc(att_snap) if att_snap else None,
                'victim_xy': loc(vic_snap) if vic_snap else loc(e),
                'attacker_z': loc_z(att_snap) if att_snap else None,
                'victim_z': loc_z(vic_snap) if vic_snap else loc_z(e),
            })

        ct0 = next((m['players'] for m in sides['CT']['timeline'] if m['sec'] == 0), [])
        t0 = next((m['players'] for m in sides['T']['timeline'] if m['sec'] == 0), [])
        if len(rounds) == 0 and _is_knife_round(mapped_kills, ct0, t0, plants_by_r.get(rnum, [])):
            continue

        rounds.append({
            'round': len(rounds) + 1,
            'raw_round_idx': w['round_idx'],
            'freeze_tick': w['freeze_tick'],
            'winner': winner_by_r.get(rnum),
            'sides': sides,
            'plants': plants_by_r.get(rnum, []),
            'kills': mapped_kills,
            'utility': sorted(util_by_r.get(rnum, []), key=lambda u: u['tick'] or 0),
        })

    teams, _ = _identify_rosters(rounds)

    score = {'team_1': 0, 'team_2': 0}
    half_idx = 1
    prev_ct_team = None
    for i, r in enumerate(rounds):
        is_side_swap = prev_ct_team is not None and r['ct_team_id'] != prev_ct_team
        if is_side_swap:
            half_idx += 1
        prev_ct_team = r['ct_team_id']

        if i >= 24 or half_idx >= 3:
            half_label = '加时赛'
        elif half_idx == 1:
            half_label = '上半场'
        else:
            half_label = '下半场'

        r['half'] = half_label
        r['score_before'] = {
            'ct': score[r['ct_team_id']],
            't': score[r['t_team_id']],
        }

        ct_avg = r['sides']['CT']['equipment_avg']
        t_avg = r['sides']['T']['equipment_avg']
        ct_rifles = r['sides']['CT'].get('rifle_count', 0)
        t_rifles = r['sides']['T'].get('rifle_count', 0)
        equip_looks_pistol = (
            ct_rifles == 0 and t_rifles == 0
            and (ct_avg is None or ct_avg <= 1450)
            and (t_avg is None or t_avg <= 1450)
        )
        is_pistol = (i == 0 or (is_side_swap and half_idx == 2)) and equip_looks_pistol
        r['is_pistol'] = is_pistol
        r['is_overtime'] = (half_label == '加时赛')

        for side in ('CT', 'T'):
            r['sides'][side]['economy'] = _classify_economy(
                r['sides'][side]['equipment_avg'],
                is_pistol,
                r['sides'][side].get('rifle_count', 0),
            )

        if r.get('winner') == 'CT':
            score[r['ct_team_id']] += 1
        elif r.get('winner') == 'T':
            score[r['t_team_id']] += 1

    return {
        'demo_file': raw.get('demo_file', ''),
        'map_name': map_name,
        'round_count': len(rounds),
        'final_score': score,
        'teams': teams,
        'rounds': rounds,
        'terrain_points': list(terrain_cells.values())[:2400],
        'warnings': raw.get('warnings', {}),
        'sample_warnings': raw.get('sample_warnings', []),
        'limitations': [
            'Macro zones (A/Mid/B) are mapped from CS2 NavMesh last_place_name per competitive map.',
            'Snapshots are sampled at 0/5/10/15/20/25/30/40/50s after freeze_end (64 tick/s).',
            'CT setups represent opening defaults at +15s (before mid-round rotations).',
            'Economy tiers use peak post-buy current_equip_value (+0~10s) and primary rifle count (Eco <$1600, Force <$3100, Full >=$3100 or >=3 rifles).',
            'Lurker & aggression metrics are behavioral tendencies, not absolute tactical calls; verify key rounds in demo.',
        ],
    }
