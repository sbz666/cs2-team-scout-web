"""Visual round map data engine, True 3D architectural & dual-theme renderer, Pillow PNG exporter, and 360-deg HTML5 gallery (v1.4)."""
from __future__ import annotations
import base64
import concurrent.futures
import html
import json
import math
import shutil
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from map_zones import get_radar_config, normalize_map_name, place_label_zh, radar_image_urls
from maps_3d import (
    Camera3D,
    PITCH_PRESETS,
    THEME_MODES,
    VIEW_MODES,
    export_map_3d_dict,
    get_map_3d_model,
    list_3d_maps,
    player_radar_z,
    render_3d_map_pillow,
)

ECON_ZH = {
    'pistol': '手枪局',
    'eco': 'Eco局',
    'force': '强起局',
    'half': '半起局',
    'full': '长枪局',
    'unknown': '未知',
}

FONT_SCALES = {
    '标准': 0.92,
    '大号': 1.15,
    '超大': 1.35,
}


def _finite_xy(xy) -> list[float] | None:
    if not xy or len(xy) < 2:
        return None
    try:
        x = float(xy[0])
        y = float(xy[1])
        if math.isfinite(x) and math.isfinite(y):
            return [round(x, 1), round(y, 1)]
    except (TypeError, ValueError):
        pass
    return None


def _finite_num(v) -> float | None:
    if v is None:
        return None
    try:
        fv = float(v)
        return fv if math.isfinite(fv) else None
    except (TypeError, ValueError):
        return None


def compute_homography(src_pts: list[tuple[float, float]], dst_pts: list[tuple[float, float]]) -> tuple[float, ...]:
    """Solve 8-parameter perspective homography mapping src_pts -> dst_pts (pure stdlib)."""
    A = []
    B = []
    for (x, y), (u, v) in zip(src_pts, dst_pts):
        A.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        B.append(u)
        A.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        B.append(v)

    n = 8
    M = [row + [b] for row, b in zip(A, B)]
    for c_idx in range(n):
        piv = max(range(c_idx, n), key=lambda r_idx: abs(M[r_idx][c_idx]))
        M[c_idx], M[piv] = M[piv], M[c_idx]
        div = M[c_idx][c_idx]
        if abs(div) < 1e-12:
            div = 1e-12
        for j in range(c_idx, n + 1):
            M[c_idx][j] /= div
        for r_idx in range(n):
            if r_idx != c_idx:
                fac = M[r_idx][c_idx]
                for j in range(c_idx, n + 1):
                    M[r_idx][j] -= fac * M[c_idx][j]
    return tuple(M[i][n] for i in range(n))


def apply_homography(H: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f, g, h = H
    denom = g * x + h * y + 1.0
    if abs(denom) < 1e-9:
        denom = 1e-9
    return ((a * x + b * y + c) / denom, (d * x + e * y + f) / denom)


def get_25d_quads(size: int) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    s = float(size)
    src = [(0.0, 0.0), (s, 0.0), (s, s), (0.0, s)]
    dst = [(s * 0.13, s * 0.13), (s * 0.87, s * 0.13), (s * 0.97, s * 0.86), (s * 0.03, s * 0.86)]
    return src, dst


LICENSED_RADAR_DIR = Path(__file__).resolve().parent / 'licensed_maps'
LICENSED_RADAR_FILES = {'de_dust2': 'dust2-1024.png', 'de_mirage': 'mirage-1024.png'}
LICENSED_RADAR_CREDIT = 'Minimaps by <a href="https://setpos.gg">setpos.gg</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>'


def licensed_radar_path(map_name: str) -> Path | None:
    filename = LICENSED_RADAR_FILES.get(normalize_map_name(map_name))
    if filename:
        path = LICENSED_RADAR_DIR / filename
        if path.is_file():
            return path
    return None


def is_licensed_radar(path: Path | None) -> bool:
    return bool(path and path.parent.resolve() == LICENSED_RADAR_DIR.resolve()
                and path.name in LICENSED_RADAR_FILES.values())


def get_cached_radar_path(map_name: str, cache_dir: Path) -> Path | None:
    cfg = get_radar_config(map_name)
    if not cfg:
        return None
    local_file = cache_dir / cfg['file']
    if local_file.is_file() and local_file.stat().st_size > 2_000:
        return local_file
    return None


def import_local_radar(map_name: str, src_path: str | Path, cache_dir: Path) -> Path:
    """Save a user-selected local radar image into radar_cache for permanent reuse."""
    cfg = get_radar_config(map_name)
    cache_dir.mkdir(parents=True, exist_ok=True)
    target_name = cfg['file'] if cfg else f'{normalize_map_name(map_name)}_radar.png'
    dest = cache_dir / target_name
    src = Path(src_path)
    try:
        from PIL import Image
        with Image.open(src) as im:
            im.convert('RGBA').save(dest, format='PNG')
    except Exception:
        shutil.copy2(src, dest)
    return dest


def _download_one_url(url: str, timeout: float = 4.5) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'CS2-Team-Scout-Pro/1.3'})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if data and len(data) > 5_000 and data[:8] == b'\x89PNG\r\n\x1a\n':
            return data
    except Exception:
        return None
    return None


def ensure_radar_file(
    map_name: str,
    cache_dir: Path,
    progress=lambda _: None,
    force_refresh: bool = False,
) -> Path | None:
    """Return cached official Valve CS2 radar PNG, or race multiple CDNs concurrently."""
    if not force_refresh:
        existing = get_cached_radar_path(map_name, cache_dir)
        if existing:
            return existing

    cfg = get_radar_config(map_name)
    if not cfg:
        return None
    cache_dir.mkdir(parents=True, exist_ok=True)
    local_file = cache_dir / cfg['file']

    urls = radar_image_urls(cfg['file'], map_name)
    progress(f'正在并发获取 {cfg["zh"]} 官方 3D 雷达底图（多线路加速中）...')

    for start in range(0, len(urls), 4):
        batch = urls[start:start + 4]
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(batch)) as pool:
            futs = [pool.submit(_download_one_url, u, 4.5) for u in batch]
            for fut in concurrent.futures.as_completed(futs):
                data = fut.result()
                if data:
                    local_file.write_bytes(data)
                    return local_file
    return None


def radar_file_to_data_uri(radar_path: Path | None) -> str:
    if not radar_path or not radar_path.is_file():
        return ''
    try:
        b64 = base64.b64encode(radar_path.read_bytes()).decode('ascii')
        return f'data:image/png;base64,{b64}'
    except Exception:
        return ''


def _ct_formation(r: dict, target_sec: int = 15) -> str:
    tl = r['sides']['CT']['timeline']
    moment = (
        next((m for m in tl if m['sec'] == target_sec), None)
        or next((m for m in tl if m['sec'] == 10), None)
        or next((m for m in tl if m['sec'] == 20), None)
    )
    if not moment or not moment['players']:
        return '未知'
    c = Counter(p['zone'] for p in moment['players'])
    a_n, m_n, b_n = c.get('A', 0), c.get('Mid', 0), c.get('B', 0)
    if a_n + m_n + b_n < 3:
        return '未知'
    return f'{a_n}A-{m_n}中-{b_n}B'


def _t_direction(r: dict) -> str:
    tl = r['sides']['T']['timeline']
    for sec in (15, 20, 10, 25):
        m = next((x for x in tl if x['sec'] == sec), None)
        if not m or len(m['players']) < 3:
            continue
        c = Counter(p['zone'] for p in m['players'])
        if c['A'] >= 3 and c['A'] > c['B']:
            return 'A区提速' if sec <= 15 else 'A区推进'
        if c['B'] >= 3 and c['B'] > c['A']:
            return 'B区提速' if sec <= 15 else 'B区推进'
        if c['Mid'] >= 3:
            return '中路展开'
        if c['A'] + c['Mid'] + c['B'] >= 3 and sec >= 15:
            return '疑似默认/分散'
    if not any(
        sum(p['zone'] in ('A', 'Mid', 'B') for p in moment['players']) >= 3
        for moment in tl
    ):
        return '未知'
    return '疑似分散 / 默认'


def _round_badge(r: dict) -> tuple[str, str, str]:
    """Return (label_zh, css_type, filter_key) for the round's primary economic tag."""
    ct_e = r['sides']['CT']['economy']
    t_e = r['sides']['T']['economy']

    if ct_e == 'unknown' or t_e == 'unknown':
        return '经济状态未知', 'unknown', 'unknown'
    if r.get('is_pistol') or ct_e == 'pistol' or t_e == 'pistol':
        return '手枪局', 'pistol', 'pistol'
    if ct_e == 'full' and t_e == 'full':
        return '双方长枪局', 'full', 'full'
    if ct_e == 'eco' and t_e == 'eco':
        return '双方Eco局', 'eco', 'eco'
    if ct_e == 'eco':
        return 'CT Eco局', 'eco', 'eco'
    if t_e == 'eco':
        return 'T Eco局', 'eco', 'eco'
    if ct_e == 'half' or t_e == 'half':
        return '含半起局', 'half', 'half'
    if ct_e == 'force' and t_e == 'force':
        return '双方强起局', 'force', 'force'
    if ct_e == 'force':
        return 'CT 强起局', 'force', 'force'
    if t_e == 'force':
        return 'T 强起局', 'force', 'force'
    return '未知经济局', 'unknown', 'unknown'


def _fmt_money(v) -> str:
    fv = _finite_num(v)
    if fv is None:
        return '-'
    return f'${int(round(fv)):,}'


def build_payload(parsed: dict, radar_data_uri: str = '') -> dict:
    """Build strictly JSON-safe (no NaN) payload with Z-elevation & terrain callouts."""
    map_name = normalize_map_name(parsed.get('map_name'))
    cfg = get_radar_config(map_name)
    rounds_out = []

    all_xs: list[float] = []
    all_ys: list[float] = []
    all_zs: list[float] = []
    terrain_grid: dict[tuple[int, int], list[float]] = {}
    place_pts: dict[str, list[list[float]]] = defaultdict(list)
    zone_pts: dict[str, list[list[float]]] = defaultdict(list)

    for tp in parsed.get('terrain_points', []):
        if len(tp) < 3:
            continue
        xy = _finite_xy(tp[:2])
        zv = _finite_num(tp[2])
        if not xy:
            continue
        all_xs.append(xy[0])
        all_ys.append(xy[1])
        if zv is not None:
            all_zs.append(zv)
        cell = (int(xy[0] // 55), int(xy[1] // 55))
        terrain_grid[cell] = [xy[0], xy[1], round(zv, 1) if zv is not None else 0.0]
        if len(tp) >= 4 and tp[3]:
            place_pts[str(tp[3])].append(xy)

    for r in parsed.get('rounds', []):
        badge_label, badge_type, filter_key = _round_badge(r)
        ct_eq = r['sides']['CT'].get('equipment_avg')
        t_eq = r['sides']['T'].get('equipment_avg')
        ct_form = _ct_formation(r, 15)
        t_dir = _t_direction(r)

        plants = r.get('plants', [])
        if plants:
            p0 = plants[0]
            site_txt = f"{p0['site']}包" if p0.get('site') else '已下包'
            el0 = _finite_num(p0.get('elapsed_s'))
            plant_tag = f"{site_txt} (+{round(el0, 1)}s)" if el0 is not None else site_txt
        else:
            plant_tag = '未下包'

        first_kill = r['kills'][0] if r.get('kills') else None
        fk_obj = None
        if first_kill:
            side_tag = first_kill.get('attacker_side') or ''
            el_fk = _finite_num(first_kill.get('elapsed_s'))
            el_str = f'+{round(el_fk, 1)}s' if el_fk is not None else ''
            fk_text = f"首杀: {first_kill.get('attacker', '?')} ({el_str})" if el_str else f"首杀: {first_kill.get('attacker', '?')}"
            fk_obj = {
                'attacker': str(first_kill.get('attacker') or ''),
                'victim': str(first_kill.get('victim') or ''),
                'attacker_side': str(side_tag),
                'elapsed_s': round(el_fk, 1) if el_fk is not None else None,
                'attacker_xy': _finite_xy(first_kill.get('attacker_xy')),
                'victim_xy': _finite_xy(first_kill.get('victim_xy')),
                'attacker_z': _finite_num(first_kill.get('attacker_z')),
                'victim_z': _finite_num(first_kill.get('victim_z')),
            }
        else:
            fk_text = '无首杀记录'

        winner = r.get('winner')
        win_txt = 'CT 获胜' if winner == 'CT' else ('T 获胜' if winner == 'T' else '结果未知')
        one_liner = f'{fk_text} · {win_txt}'

        frames: dict[str, dict[str, list[dict]]] = {}
        avail_secs = set()
        for side in ('CT', 'T'):
            for m in r['sides'][side]['timeline']:
                sec_i = int(m['sec'])
                sec_k = str(sec_i)
                avail_secs.add(sec_i)
                frames.setdefault(sec_k, {'CT': [], 'T': []})
                for p in m['players']:
                    xy = _finite_xy(p.get('xy'))
                    if not xy:
                        continue
                    zv = _finite_num(p.get('z'))
                    all_xs.append(xy[0])
                    all_ys.append(xy[1])
                    if zv is not None:
                        all_zs.append(zv)
                    cell = (int(xy[0] // 55), int(xy[1] // 55))
                    if cell not in terrain_grid:
                        terrain_grid[cell] = [xy[0], xy[1], round(zv, 1) if zv is not None else 0.0]
                    z_zone = p.get('zone') or ''
                    if z_zone in ('A', 'Mid', 'B'):
                        zone_pts[z_zone].append(xy)
                    pl_name = p.get('place')
                    if pl_name:
                        place_pts[str(pl_name)].append(xy)
                    wep = str(p.get('weapon') or '').lower()
                    frames[sec_k][side].append({
                        'n': str(p.get('name') or '')[:11],
                        'id': str(p.get('steamid') or p.get('name') or ''),
                        'xy': xy,
                        'z': round(zv, 1) if zv is not None else None,
                        'zone': z_zone,
                        'awp': 'awp' in wep,
                    })

        utils_out = []
        for u in r.get('utility', []):
            ut = u.get('type', '')
            uxy = _finite_xy(u.get('xy'))
            if not uxy:
                continue
            us = _finite_num(u.get('elapsed_s'))
            uz = _finite_num(u.get('z'))
            if 'smoke' in ut:
                kind = 'smoke'
            elif 'flash' in ut:
                kind = 'flash'
            elif 'hegrenade' in ut:
                kind = 'he'
            elif 'molo' in ut or 'inferno' in ut:
                kind = 'fire'
            else:
                continue
            utils_out.append({
                'k': kind,
                's': round(us, 1) if us is not None else 0.0,
                'xy': uxy,
                'z': round(uz, 1) if uz is not None else None,
                'source_event': ut,
            })

        plants_out = []
        for p in plants:
            pxy = _finite_xy(p.get('xy'))
            if not pxy:
                continue
            ps = _finite_num(p.get('elapsed_s'))
            pz = _finite_num(p.get('z'))
            plants_out.append({
                'site': str(p.get('site') or 'C4'),
                's': round(ps, 1) if ps is not None else None,
                'xy': pxy,
                'z': round(pz, 1) if pz is not None else None,
            })

        sb = r.get('score_before') or {'ct': 0, 't': 0}
        ct_e_code = r['sides']['CT']['economy']
        t_e_code = r['sides']['T']['economy']
        rounds_out.append({
            'round': int(r['round']),
            'half': str(r.get('half', '上半场')),
            'score_ct': int(sb.get('ct', 0)),
            'score_t': int(sb.get('t', 0)),
            'winner': str(winner or ''),
            'badge_label': badge_label,
            'badge_type': badge_type,
            'filter_key': filter_key,
            'ct_econ': ct_e_code,
            't_econ': t_e_code,
            'ct_econ_zh': ECON_ZH.get(ct_e_code, '未知'),
            't_econ_zh': ECON_ZH.get(t_e_code, '未知'),
            'ct_money': _fmt_money(ct_eq),
            't_money': _fmt_money(t_eq),
            'ct_form': ct_form,
            't_dir': t_dir,
            'plant_tag': plant_tag,
            'summary': one_liner,
            'secs': sorted(avail_secs),
            'frames': frames,
            'first_kill': fk_obj,
            'plants': plants_out,
            'utils': utils_out,
        })

    bounds = None
    if all_xs and all_ys:
        bounds = {
            'min_x': round(min(all_xs), 1),
            'max_x': round(max(all_xs), 1),
            'min_y': round(min(all_ys), 1),
            'max_y': round(max(all_ys), 1),
        }

    z_range = {'min_z': 0.0, 'max_z': 100.0}
    if all_zs:
        s_zs = sorted(all_zs)
        lo = s_zs[max(0, int(len(s_zs) * 0.03))]
        hi = s_zs[min(len(s_zs) - 1, int(len(s_zs) * 0.97))]
        if hi - lo < 25.0:
            hi = lo + 25.0
        z_range = {'min_z': round(lo, 1), 'max_z': round(hi, 1)}

    terrain_pts = sorted(terrain_grid.values(), key=lambda t: t[2])[:1800]

    zone_centers: dict[str, list[float]] = {}
    for z_key, pts in zone_pts.items():
        if pts:
            zone_centers[z_key] = [
                round(sum(p[0] for p in pts) / len(pts), 1),
                round(sum(p[1] for p in pts) / len(pts), 1),
            ]

    place_labels = []
    seen_zh = set()
    for raw_pl, pts in sorted(place_pts.items(), key=lambda kv: -len(kv[1])):
        if len(pts) < 4:
            continue
        zh = place_label_zh(raw_pl)
        if not zh or zh in seen_zh:
            continue
        ax = round(sum(p[0] for p in pts) / len(pts), 1)
        ay = round(sum(p[1] for p in pts) / len(pts), 1)
        if any(math.hypot(ax - pl['xy'][0], ay - pl['xy'][1]) < 360 for pl in place_labels):
            continue
        seen_zh.add(zh)
        is_site = ('A包点' in zh) or ('B包点' in zh)
        place_labels.append({'label': zh, 'xy': [ax, ay], 'is_site': is_site})
        if len(place_labels) >= 14:
            break

    teams = parsed.get('teams') or {}
    t1_name = str(teams.get('team_1', {}).get('name', 'Team A'))
    t2_name = str(teams.get('team_2', {}).get('name', 'Team B'))
    fs = parsed.get('final_score') or {'team_1': 0, 'team_2': 0}

    return {
        'demo_file': str(parsed.get('demo_file', '')),
        'map_name': map_name,
        'map_zh': cfg['zh'] if cfg else map_name,
        'radar_cfg': cfg,
        'radar_data_uri': radar_data_uri,
        'radar_fallback_urls': radar_image_urls(cfg['file'], map_name) if cfg else [],
        'bounds': bounds,
        'z_range': z_range,
        'terrain_pts': terrain_pts,
        'zone_centers': zone_centers,
        'place_labels': place_labels,
        'team1': t1_name,
        'team2': t2_name,
        'score_text': f"{int(fs.get('team_1', 0))} : {int(fs.get('team_2', 0))}",
        'round_count': len(rounds_out),
        'map_3d': export_map_3d_dict(map_name),
        'rounds': rounds_out,
    }


def world_to_radar_uv(xy: list[float] | None, payload: dict) -> tuple[float, float] | None:
    """Map CS2 world (x, y) into 1024x1024 radar coordinates (u, v)."""
    if not xy or len(xy) < 2:
        return None
    x, y = float(xy[0]), float(xy[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    cfg = payload.get('radar_cfg')
    if cfg:
        u = (x - cfg['pos_x']) / cfg['scale']
        v = (cfg['pos_y'] - y) / cfg['scale']
        return (u, v)
    b = payload.get('bounds') or {'min_x': -3000.0, 'max_x': 3000.0, 'min_y': -3000.0, 'max_y': 3000.0}
    pad = 92.0
    span = max(b['max_x'] - b['min_x'], b['max_y'] - b['min_y'], 1000.0)
    cx = (b['min_x'] + b['max_x']) / 2.0
    cy = (b['min_y'] + b['max_y']) / 2.0
    u = pad + ((x - (cx - span / 2.0)) / span) * (1024.0 - pad * 2.0)
    v = pad + (((cy + span / 2.0) - y) / span) * (1024.0 - pad * 2.0)
    return (u, v)


def world_to_2d_py(xy: list[float] | None, payload: dict, size: int, has_radar: bool) -> tuple[float, float] | None:
    if not xy or len(xy) < 2:
        return None
    x, y = float(xy[0]), float(xy[1])
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    cfg = payload.get('radar_cfg')
    if cfg and has_radar:
        px = ((x - cfg['pos_x']) / cfg['scale']) * (size / 1024.0)
        py = ((cfg['pos_y'] - y) / cfg['scale']) * (size / 1024.0)
        return (px, py)
    b = payload.get('bounds') or {'min_x': -3000.0, 'max_x': 3000.0, 'min_y': -3000.0, 'max_y': 3000.0}
    pad = size * 0.09
    span = max(b['max_x'] - b['min_x'], b['max_y'] - b['min_y'], 1000.0)
    cx = (b['min_x'] + b['max_x']) / 2.0
    cy = (b['min_y'] + b['max_y']) / 2.0
    px = pad + ((x - (cx - span / 2.0)) / span) * (size - pad * 2.0)
    py = pad + (((cy + span / 2.0) - y) / span) * (size - pad * 2.0)
    return (px, py)


def world_to_screen_v14(
    xy: list[float] | None,
    z: float | None,
    payload: dict,
    size: int,
    has_radar: bool,
    view_mode: str = '3d_model',
    cam: Camera3D | None = None,
    z_boost: float = 14.0,
) -> tuple[float, float, float, float, float] | None:
    """Unified 2D / True-3D projection returning (ground_x, ground_y, top_x, top_y, depth)."""
    if view_mode == '2d':
        pt2 = world_to_2d_py(xy, payload, size, has_radar)
        if not pt2:
            return None
        return (pt2[0], pt2[1], pt2[0], pt2[1], pt2[1])

    uv = world_to_radar_uv(xy, payload)
    if not uv:
        return None
    if cam is None:
        cam = Camera3D(size)
    u, v = uv
    rz = player_radar_z(payload.get('map_name'), z, payload.get('z_range'))
    gx, gy, g_depth = cam.project(u, v, 2.0)
    tx, ty, t_depth = cam.project(u, v, rz + z_boost)
    return (gx, gy, tx, ty, (g_depth + t_depth) * 0.5)


def pick_nearest_sec(r: dict, target_sec: int) -> int:
    if str(target_sec) in r.get('frames', {}):
        return target_sec
    secs = r.get('secs') or [15]
    return min(secs, key=lambda s: abs(s - target_sec))


def _load_pil_font(size: int, bold: bool = False):
    from PIL import ImageFont
    sz = max(10, int(round(size)))
    candidates = [
        'msyhbd.ttc' if bold else 'msyh.ttc',
        'simhei.ttf',
        'arialbd.ttf' if bold else 'arial.ttf',
        'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf',
    ]
    for fp in candidates:
        try:
            return ImageFont.truetype(fp, sz)
        except OSError:
            continue
    return ImageFont.load_default()


def _elevation_color(z_norm: float) -> tuple[int, int, int, int]:
    t = max(0.0, min(1.0, z_norm))
    r = int(42 + t * 62)
    g = int(56 + t * 64)
    b = int(76 + t * 56)
    return (r, g, b, 255)


def _render_2d_base_pillow(
    payload: dict,
    size: int,
    radar_path: Path | None = None,
    font_scale: float = 1.15,
):
    """Render crisp 2D top-down official radar or 3D-shaded offline relief map."""
    from PIL import Image, ImageDraw

    flat = Image.new('RGBA', (size, size), (13, 19, 29, 255))
    has_radar = False

    if radar_path and radar_path.is_file():
        try:
            with Image.open(radar_path) as rad_im:
                rad_rgba = rad_im.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
                flat.paste(rad_rgba, (0, 0))
                tint = Image.new('RGBA', (size, size), (7, 11, 18, 46))
                flat = Image.alpha_composite(flat, tint)
                has_radar = True
        except Exception:
            has_radar = False

    if not has_radar:
        draw = ImageDraw.Draw(flat, 'RGBA')
        step = size / 8.0
        for i in range(1, 8):
            draw.line([(i * step, 0), (i * step, size)], fill=(148, 163, 184, 24), width=1)
            draw.line([(0, i * step), (size, i * step)], fill=(148, 163, 184, 24), width=1)

        tpts = payload.get('terrain_pts', [])
        zr = payload.get('z_range') or {'min_z': 0.0, 'max_z': 100.0}
        z_span = max(zr['max_z'] - zr['min_z'], 25.0)

        mapped_cells = []
        for tp in tpts:
            pt = world_to_2d_py(tp[:2], payload, size, False)
            if pt:
                zn = max(0.0, min(1.0, (tp[2] - zr['min_z']) / z_span))
                mapped_cells.append((pt[0], pt[1], zn))

        rad_wall = max(11, int(size * 0.029))
        rad_floor = max(8, int(size * 0.022))
        shadow_off = max(4, int(size * 0.009))

        for px, py, _ in mapped_cells:
            draw.ellipse(
                [px - rad_wall + shadow_off, py - rad_wall + shadow_off, px + rad_wall + shadow_off, py + rad_wall + shadow_off],
                fill=(4, 7, 12, 220),
            )
        for px, py, _ in mapped_cells:
            draw.ellipse([px - rad_wall, py - rad_wall, px + rad_wall, py + rad_wall], fill=(23, 33, 49, 255))
        for px, py, zn in mapped_cells:
            col = _elevation_color(zn)
            draw.ellipse([px - rad_floor, py - rad_floor, px + rad_floor, py + rad_floor], fill=col)
            if zn >= 0.55:
                rim = max(2, int(rad_floor * 0.72))
                draw.ellipse([px - rim - 1, py - rim - 1, px + rim - 1, py + rim - 1], outline=(186, 208, 232, 85), width=1)

        f_site = _load_pil_font(int(size * 0.030 * min(font_scale, 1.25)), bold=True)
        f_place = _load_pil_font(int(size * 0.022 * min(font_scale, 1.22)), bold=True)

        for pl in payload.get('place_labels', []):
            pt = world_to_2d_py(pl['xy'], payload, size, False)
            if not pt:
                continue
            lbl = pl['label']
            if pl.get('is_site'):
                rr = int(size * 0.045)
                draw.ellipse([pt[0] - rr, pt[1] - rr, pt[0] + rr, pt[1] + rr], fill=(239, 68, 68, 52), outline=(248, 113, 113, 185), width=2)
                draw.text((pt[0], pt[1]), lbl, fill=(254, 226, 226, 235), font=f_site, anchor='mm')
            else:
                bb = draw.textbbox((0, 0), lbl, font=f_place)
                tw, th = bb[2] - bb[0], bb[3] - bb[1]
                draw.rounded_rectangle([pt[0] - tw / 2 - 5, pt[1] - th / 2 - 2, pt[0] + tw / 2 + 5, pt[1] + th / 2 + 3], radius=4, fill=(10, 15, 25, 165))
                draw.text((pt[0], pt[1]), lbl, fill=(203, 213, 225, 220), font=f_place, anchor='mm')

        if not payload.get('place_labels'):
            zc = payload.get('zone_centers', {})
            for z_key, zh_lbl in (('A', 'A区'), ('Mid', '中路'), ('B', 'B区')):
                if z_key in zc:
                    pt = world_to_2d_py(zc[z_key], payload, size, False)
                    if pt:
                        draw.text((pt[0], pt[1]), zh_lbl, fill=(226, 232, 240, 195), font=f_site, anchor='mm')

    return flat, has_radar


def render_base_map_pillow(
    payload: dict,
    size: int,
    radar_path: Path | None = None,
    view_mode: str = '3d_model',
    yaw_deg: float = -22.0,
    pitch_deg: float = 48.0,
    theme: str = 'realistic',
    font_scale: float = 1.15,
    is_3d: bool | None = None,
):
    """Render base map in 3d_model, 3d_radar, or 2d mode.

    Returns (PIL.Image RGBA, used_radar: bool, cam: Camera3D | None).
    """
    if is_3d is not None and view_mode == '3d_model':
        view_mode = '3d_model' if is_3d else '2d'

    if view_mode == '2d':
        img, has_rad = _render_2d_base_pillow(payload, size, radar_path=radar_path, font_scale=font_scale)
        return img, has_rad, None

    fusion = (view_mode == '3d_radar')
    return render_3d_map_pillow(
        payload.get('map_name'),
        size,
        yaw_deg=yaw_deg,
        pitch_deg=pitch_deg,
        radar_path=radar_path,
        fusion_radar=fusion,
        font_scale=font_scale,
        terrain_pts=payload.get('terrain_pts'),
        z_range=payload.get('z_range'),
        bounds=payload.get('bounds'),
        theme=theme,
    )


def _view_mode_label(view_mode: str, theme: str) -> str:
    vm = {'3d_model': '3D立体模型', '3d_radar': '3D雷达融合', '2d': '2D俯视'}.get(view_mode, '3D立体模型')
    if view_mode == '2d':
        return vm
    th = '战术白模' if theme == 'tactical' else '实景原色'
    return f"{vm}·{th}"


def export_round_png_pillow(
    payload: dict,
    r: dict,
    target_sec: int,
    radar_path: Path | None,
    out_png: str | Path,
    show_names: bool = True,
    show_trails: bool = True,
    show_kill: bool = True,
    show_util: bool = False,
    view_mode: str = '3d_model',
    yaw_deg: float = -22.0,
    pitch_deg: float = 48.0,
    theme: str = 'realistic',
    font_scale: float = 1.15,
    is_3d: bool | None = None,
) -> Path:
    """Render high-res 860x1025 PNG (True 3D/2D map + dual theme + depth-sorted pawns + 3-line footer)."""
    from PIL import Image, ImageDraw

    if is_3d is not None and view_mode == '3d_model':
        view_mode = '3d_model' if is_3d else '2d'

    W = 860
    FOOTER_H = 165
    H = W + FOOTER_H
    is_3d_view = (view_mode != '2d')

    base_map, has_radar, cam = render_base_map_pillow(
        payload, W, radar_path=radar_path, view_mode=view_mode,
        yaw_deg=yaw_deg, pitch_deg=pitch_deg, theme=theme, font_scale=font_scale,
    )
    img = Image.new('RGBA', (W, H), (13, 19, 29, 255))
    img.paste(base_map, (0, 0))
    draw = ImageDraw.Draw(img, 'RGBA')

    use_sec = pick_nearest_sec(r, target_sec)
    frame = r['frames'].get(str(use_sec), {'CT': [], 'T': []})

    # 1. Movement trails on ground plane
    if show_trails:
        prev_secs = [s for s in r.get('secs', []) if s <= use_sec]
        for side, col_rgba in (('CT', (56, 189, 248, 175)), ('T', (251, 146, 60, 175))):
            by_pid: dict[str, list[tuple[float, float]]] = defaultdict(list)
            for s in prev_secs:
                for p in r['frames'].get(str(s), {}).get(side, []):
                    sp = world_to_screen_v14(p.get('xy'), p.get('z'), payload, W, has_radar, view_mode, cam)
                    if sp:
                        by_pid[p['id']].append((sp[0], sp[1]))
            for pts in by_pid.values():
                if len(pts) >= 2:
                    draw.line(pts, fill=col_rgba, width=3)

    # 2. Utilities (3D translucent smoke spheres & molotov blooms)
    if show_util:
        for u in r.get('utils', []):
            if u.get('s', 0) > use_sec + 5:
                continue
            sp = world_to_screen_v14(u.get('xy'), u.get('z'), payload, W, has_radar, view_mode, cam, z_boost=12.0)
            if not sp:
                continue
            gx, gy, tx, ty, _ = sp
            if u.get('k') == 'smoke':
                rr = 28
                if is_3d_view:
                    draw.ellipse([gx - rr, gy - int(rr * 0.52), gx + rr, gy + int(rr * 0.52)], fill=(15, 23, 42, 95))
                    draw.ellipse([tx - rr, ty - rr, tx + rr, ty + rr], fill=(203, 213, 225, 130), outline=(241, 245, 249, 225), width=2)
                    draw.ellipse([tx - int(rr * 0.55), ty - int(rr * 0.65), tx + int(rr * 0.2), ty - int(rr * 0.05)], fill=(255, 255, 255, 85))
                else:
                    draw.ellipse([gx - rr, gy - rr, gx + rr, gy + rr], fill=(203, 213, 225, 115), outline=(241, 245, 249, 220), width=2)
            elif u.get('k') == 'fire':
                rr = 24
                ry = int(rr * (0.62 if is_3d_view else 1.0))
                draw.ellipse([gx - rr, gy - ry, gx + rr, gy + ry], fill=(239, 68, 68, 120), outline=(251, 146, 60, 235), width=2)
            elif u.get('k') == 'flash':
                rr = 20
                draw.ellipse([tx - rr, ty - rr, tx + rr, ty + rr], fill=(250, 204, 21, 100), outline=(254, 240, 138, 240), width=3)
            elif u.get('k') == 'he':
                rr = 18
                draw.ellipse([gx - rr, gy - rr, gx + rr, gy + rr], fill=(239, 68, 68, 115), outline=(248, 113, 113, 245), width=2)

    # 3. First kill line + crimson X
    fk = r.get('first_kill')
    if show_kill and fk and fk.get('victim_xy'):
        vsp = world_to_screen_v14(fk.get('victim_xy'), fk.get('victim_z'), payload, W, has_radar, view_mode, cam)
        asp = world_to_screen_v14(fk.get('attacker_xy'), fk.get('attacker_z'), payload, W, has_radar, view_mode, cam) if fk.get('attacker_xy') else None
        if asp and vsp:
            draw.line([(asp[2], asp[3]), (vsp[2], vsp[3])], fill=(244, 63, 94, 225), width=3)
        if vsp:
            vx, vy = vsp[2], vsp[3]
            d = 12
            draw.line([(vx - d, vy - d), (vx + d, vy + d)], fill=(255, 46, 85, 255), width=4)
            draw.line([(vx + d, vy - d), (vx - d, vy + d)], fill=(255, 46, 85, 255), width=4)

    # 4. Bomb plants
    f_c4 = _load_pil_font(int(16 * font_scale), bold=True)
    for pl in r.get('plants', []):
        sp = world_to_screen_v14(pl.get('xy'), pl.get('z'), payload, W, has_radar, view_mode, cam, z_boost=18.0)
        if not sp:
            continue
        gx, gy, tx, ty, _ = sp
        if is_3d_view:
            draw.ellipse([gx - 15, gy - 8, gx + 15, gy + 8], fill=(0, 0, 0, 150))
            draw.line([(gx, gy), (tx, ty)], fill=(248, 113, 113, 220), width=3)
        draw.ellipse([tx - 24, ty - 24, tx + 24, ty + 24], fill=(239, 68, 68, 92))
        draw.ellipse([tx - 16, ty - 16, tx + 16, ty + 16], fill=(239, 68, 68, 255), outline=(255, 255, 255, 255), width=2)
        draw.text((tx, ty), 'C4', fill=(255, 255, 255, 255), font=f_c4, anchor='mm')

    # 5. Depth-sorted 3D/2D player pawns
    f_letter = _load_pil_font(int(16 * font_scale), bold=True)
    f_name = _load_pil_font(int(17 * font_scale), bold=True)
    rad = int(15 * min(1.22, 0.85 + 0.25 * font_scale))

    draw_list = []
    for side in ('CT', 'T'):
        for p in frame.get(side, []):
            sp = world_to_screen_v14(p.get('xy'), p.get('z'), payload, W, has_radar, view_mode, cam)
            if sp:
                draw_list.append((sp[4], side, p, sp))
    draw_list.sort(key=lambda item: item[0])

    for _, side, p, (gx, gy, tx, ty, _) in draw_list:
        core_c = (56, 189, 248, 255) if side == 'CT' else (251, 146, 60, 255)
        halo_c = (56, 189, 248, 115) if side == 'CT' else (251, 146, 60, 115)
        name_c = (224, 242, 254, 255) if side == 'CT' else (255, 237, 213, 255)

        if is_3d_view:
            draw.ellipse([gx - rad * 0.95, gy - rad * 0.48, gx + rad * 0.95, gy + rad * 0.48], fill=(0, 0, 0, 165))
            draw.line([(gx, gy), (tx, ty)], fill=core_c, width=3)

        draw.ellipse([tx - rad - 5, ty - rad - 5, tx + rad + 5, ty + rad + 5], fill=halo_c)
        outline_c = (250, 204, 21, 255) if p.get('awp') else (255, 255, 255, 255)
        draw.ellipse([tx - rad, ty - rad, tx + rad, ty + rad], fill=core_c, outline=outline_c, width=3 if p.get('awp') else 2)
        draw.text((tx, ty), 'C' if side == 'CT' else 'T', fill=(9, 17, 28, 255), font=f_letter, anchor='mm')

        if show_names and p.get('n'):
            nm = p['n']
            bbox = draw.textbbox((0, 0), nm, font=f_name)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            bx = tx - tw / 2 - 7
            by = ty - rad - th - 12
            draw.rounded_rectangle([bx, by, bx + tw + 14, by + th + 8], radius=6, fill=(7, 11, 19, 232), outline=(51, 65, 85, 210), width=1)
            draw.text((tx, by + 3), nm, fill=name_c, font=f_name, anchor='ma')

    # Top-left status pill
    f_pill = _load_pil_font(int(17 * font_scale), bold=True)
    pill_txt = f"站位 +{use_sec}s · {_view_mode_label(view_mode, theme)}"
    pb = draw.textbbox((0, 0), pill_txt, font=f_pill)
    pw = (pb[2] - pb[0]) + 30
    draw.rounded_rectangle([16, 16, 16 + pw, 54], radius=18, fill=(11, 15, 23, 228), outline=(96, 165, 250, 140), width=1)
    draw.text((16 + pw / 2, 35), pill_txt, fill=(255, 255, 255, 255), font=f_pill, anchor='mm')

    # 3-line large-font analysis footer
    draw.rectangle([0, W, W, H], fill=(20, 28, 43, 255))
    draw.line([(0, W), (W, W)], fill=(56, 78, 112, 255), width=2)

    f_h1 = _load_pil_font(int(26 * min(font_scale, 1.25)), bold=True)
    f_badge = _load_pil_font(int(19 * min(font_scale, 1.25)), bold=True)
    f_tag = _load_pil_font(int(18 * min(font_scale, 1.25)), bold=True)
    f_sub = _load_pil_font(int(17 * min(font_scale, 1.25)), bold=False)

    draw.text((24, W + 22), f"第 {r['round']} 局 · {r['half']} · 比分 {r['score_ct']}:{r['score_t']}", fill=(241, 245, 249, 255), font=f_h1)

    badge_colors = {
        'pistol': ((168, 85, 247, 255), (255, 255, 255, 255)),
        'eco':    ((239, 68, 68, 255),  (255, 255, 255, 255)),
        'force':  ((245, 158, 11, 255), (17, 24, 39, 255)),
        'full':   ((34, 197, 94, 255),  (5, 46, 22, 255)),
    }
    bgc, fgc = badge_colors.get(r['badge_type'], ((59, 130, 246, 255), (255, 255, 255, 255)))
    bb = draw.textbbox((0, 0), r['badge_label'], font=f_badge)
    bw = (bb[2] - bb[0]) + 32
    draw.rounded_rectangle([W - bw - 24, W + 18, W - 24, W + 58], radius=20, fill=bgc)
    draw.text((W - bw / 2 - 24, W + 38), r['badge_label'], fill=fgc, font=f_badge, anchor='mm')

    draw.text((24, W + 76), f"CT: {r['ct_form']} ({r['ct_money']})", fill=(125, 211, 252, 255), font=f_tag)
    draw.text((325, W + 76), f"T: {r['t_dir']} ({r['t_money']})", fill=(253, 186, 116, 255), font=f_tag)
    draw.text((615, W + 76), f"包点: {r['plant_tag']}", fill=(252, 165, 165, 255), font=f_tag)
    draw.text((24, W + 120), f"{payload['map_zh']}  ｜  {r['summary']}", fill=(203, 213, 225, 255), font=f_sub)

    out_p = Path(out_png)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    img.convert('RGB').save(out_p, format='PNG')
    return out_p


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__</title>
<style>
  :root {
    --bg: #0b0f17;
    --panel: #131a26;
    --card: #161f2e;
    --border: #253247;
    --text: #eef3fb;
    --muted: #94a3b8;
    --pistol: #a855f7;
    --eco: #ef4444;
    --force: #f59e0b;
    --full: #22c55e;
    --fs: 1.15;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: "Microsoft YaHei UI", "PingFang SC", "Segoe UI", system-ui, sans-serif;
    line-height: 1.48;
  }
  .topbar {
    position: sticky;
    top: 0;
    z-index: 50;
    background: rgba(11, 15, 23, 0.96);
    border-bottom: 1px solid var(--border);
    padding: 14px 20px;
  }
  .topbar-inner { max-width: 1640px; margin: 0 auto; display: flex; flex-direction: column; gap: 10px; }
  .head-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
  .title-block h1 { font-size: calc(20px * var(--fs)); font-weight: 800; letter-spacing: 0.3px; }
  .title-sub { color: var(--muted); font-size: calc(12.5px * var(--fs)); margin-top: 2px; }
  .legend { display: flex; flex-wrap: wrap; gap: 10px; font-size: calc(12px * var(--fs)); color: var(--muted); align-items: center; }
  .leg-item { display: inline-flex; align-items: center; gap: 5px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
  .radar-status {
    font-size: calc(11.5px * var(--fs));
    padding: 4px 10px;
    border-radius: 999px;
    background: #1a2436;
    border: 1px solid #304363;
    color: #cbd5e1;
  }
  .radar-status.ok { border-color: rgba(34, 197, 94, 0.55); color: #86efac; }
  .upload-btn {
    background: #1d2c44;
    color: #bae6fd;
    border: 1px solid rgba(56, 189, 248, 0.5);
    padding: 5px 11px;
    border-radius: 999px;
    font-size: calc(11.5px * var(--fs));
    font-weight: 600;
    cursor: pointer;
  }
  .upload-btn:hover { background: #2563eb; color: #fff; }
  .controls { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; }
  .ctrl-group { display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
  .ctrl-label { font-size: calc(12px * var(--fs)); color: var(--muted); margin-right: 2px; font-weight: 600; }
  .pill-btn {
    background: var(--panel);
    color: var(--text);
    border: 1px solid var(--border);
    padding: 5px 12px;
    border-radius: 999px;
    font-size: calc(12px * var(--fs));
    cursor: pointer;
    transition: all 0.14s;
  }
  .pill-btn:hover { border-color: #4b6285; }
  .pill-btn.active { background: #2563eb; border-color: #3b82f6; color: #fff; font-weight: 700; }
  .pill-btn.active[data-filter="pistol"] { background: var(--pistol); border-color: var(--pistol); }
  .pill-btn.active[data-filter="eco"]    { background: var(--eco); border-color: var(--eco); }
  .pill-btn.active[data-filter="half"]   { background: #d97706; border-color: #f59e0b; color: #111; }
  .pill-btn.active[data-filter="force"]  { background: var(--force); border-color: var(--force); color: #111; }
  .pill-btn.active[data-filter="full"]   { background: var(--full); border-color: var(--full); color: #052e16; }
  .pill-btn.active[data-theme="tactical"] { background: #0284c7; border-color: #38bdf8; }
  .pill-btn.active[data-theme="realistic"] { background: #b45309; border-color: #f59e0b; }
  .toggle-lbl {
    display: inline-flex; align-items: center; gap: 5px;
    font-size: calc(12px * var(--fs)); color: var(--text);
    cursor: pointer; padding: 4px 9px; border-radius: 8px;
    background: var(--panel); border: 1px solid var(--border);
  }
  .main { max-width: 1640px; margin: 18px auto 40px; padding: 0 20px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(390px, 1fr)); gap: 18px; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    transition: transform 0.14s, border-color 0.14s;
  }
  .card:hover { transform: translateY(-2px); border-color: #3b557a; }
  .canvas-wrap {
    position: relative;
    width: 100%;
    aspect-ratio: 1 / 1;
    background: #0d131d;
    cursor: grab;
  }
  .canvas-wrap:active { cursor: grabbing; }
  .canvas-wrap canvas { width: 100%; height: 100%; display: block; }
  .zoom-hint {
    position: absolute; right: 10px; top: 10px;
    background: rgba(11,15,23,0.82); color: #cbd5e1;
    border: 1px solid rgba(148,163,184,0.35);
    border-radius: 8px; padding: 3px 9px; font-size: 11px; cursor: pointer;
  }
  .zoom-hint:hover { background: #2563eb; color: #fff; }
  .card-foot { padding: 12px 15px 14px; display: flex; flex-direction: column; gap: 7px; border-top: 1px solid var(--border); }
  .foot-r1 { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .r-title { font-size: calc(15px * var(--fs)); font-weight: 800; }
  .badge {
    padding: 3px 11px; border-radius: 999px; font-size: calc(12px * var(--fs)); font-weight: 800;
  }
  .badge.pistol { background: var(--pistol); color: #fff; }
  .badge.eco    { background: var(--eco); color: #fff; }
  .badge.force  { background: var(--force); color: #111; }
  .badge.full   { background: var(--full); color: #052e16; }
  .foot-r2 { display: flex; flex-wrap: wrap; gap: 6px 12px; font-size: calc(12.5px * var(--fs)); font-weight: 700; }
  .tag-ct { color: #7dd3fc; }
  .tag-t  { color: #fdba74; }
  .tag-pl { color: #fca5a5; }
  .foot-r3 { font-size: calc(12px * var(--fs)); color: var(--muted); }
  .empty { text-align: center; color: var(--muted); padding: 64px 20px; font-size: 18px; }
  .modal-bg {
    position: fixed; inset: 0; background: rgba(5, 8, 14, 0.90);
    z-index: 200; display: none; align-items: center; justify-content: center; padding: 16px;
  }
  .modal-bg.open { display: flex; }
  .modal-box {
    background: var(--card); border: 1px solid #354764; border-radius: 16px;
    width: min(880px, 96vw); max-height: 95vh; overflow: auto;
    padding: 16px 18px; display: flex; flex-direction: column; gap: 10px;
  }
  .modal-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
  .modal-canvas-wrap {
    width: min(680px, 100%); aspect-ratio: 1 / 1; margin: 0 auto;
    background: #0d131d; border-radius: 10px; overflow: hidden; cursor: grab;
  }
  .modal-canvas-wrap:active { cursor: grabbing; }
  .modal-canvas-wrap canvas { width: 100%; height: 100%; display: block; }
  .modal-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 7px; }
  .close-btn {
    background: #273449; color: #fff; border: none; padding: 6px 14px;
    border-radius: 8px; cursor: pointer; font-size: 14px; font-weight: 700;
  }
  .close-btn:hover { background: #ef4444; }
</style>
</head>
<body>

<div class="topbar">
  <div class="topbar-inner">
    <div class="head-row">
      <div class="title-block">
        <h1 id="pageTitle">CS2BZ AI Scout V2.0</h1>
        <div class="title-sub" id="pageSub"></div>
      </div>
      <div class="legend">
        <span class="leg-item"><span class="dot" style="background:#38bdf8"></span>CT</span>
        <span class="leg-item"><span class="dot" style="background:#fb923c"></span>T</span>
        <span class="leg-item"><span class="dot" style="background:#facc15;border:2px solid #fff"></span>AWP</span>
        <span class="leg-item"><span class="dot" style="background:#ef4444"></span>C4/首杀</span>
        <span class="leg-item"><span class="dot" style="background:#cbd5e1"></span>烟</span>
        <span class="leg-item"><span class="dot" style="background:#facc15"></span>闪</span>
        <span class="leg-item"><span class="dot" style="background:#ef4444"></span>火/HE</span>
        <span class="radar-status" id="radarStatus">战术示意模型已就绪（非游戏原始地图网格）</span>
        <label class="upload-btn">导入本地雷达图<input type="file" id="localRadarInput" accept="image/*" style="display:none" /></label>
      </div>
    </div>

    <div class="controls">
      <div class="ctrl-group" id="viewFilters">
        <span class="ctrl-label">视图:</span>
        <button class="pill-btn active" data-view="3d_model">3D 立体模型</button>
        <button class="pill-btn" data-view="3d_radar">3D 雷达融合</button>
        <button class="pill-btn" data-view="2d">2D 经典俯视</button>
      </div>
      <div class="ctrl-group" id="themeFilters">
        <span class="ctrl-label">主题:</span>
        <button class="pill-btn active" data-theme="realistic">实景原色</button>
        <button class="pill-btn" data-theme="tactical">战术白模</button>
      </div>
      <div class="ctrl-group" id="camFilters">
        <span class="ctrl-label">视角:</span>
        <button class="pill-btn" id="btnYawL">⟲ -45°</button>
        <button class="pill-btn" id="btnYawR">⟳ +45°</button>
        <button class="pill-btn" data-pitch="34">低平视 34°</button>
        <button class="pill-btn active" data-pitch="48">标准 48°</button>
        <button class="pill-btn" data-pitch="64">高空 64°</button>
        <button class="pill-btn" id="btnResetCam">重置</button>
      </div>
    </div>

    <div class="controls">
      <div class="ctrl-group" id="typeFilters">
        <span class="ctrl-label">局型:</span>
        <button class="pill-btn active" data-filter="all">全部</button>
        <button class="pill-btn" data-filter="pistol">手枪局</button>
        <button class="pill-btn" data-filter="eco">Eco局</button>
        <button class="pill-btn" data-filter="force">强起局</button>
        <button class="pill-btn" data-filter="half">半起局</button>
        <button class="pill-btn" data-filter="full">长枪局</button>
      </div>
      <div class="ctrl-group" id="halfFilters">
        <span class="ctrl-label">半场:</span>
        <button class="pill-btn active" data-half="all">全场</button>
        <button class="pill-btn" data-half="上半场">上半场</button>
        <button class="pill-btn" data-half="下半场">下半场</button>
        <button class="pill-btn" data-half="加时赛">加时赛</button>
      </div>
      <div class="ctrl-group" id="secFilters">
        <span class="ctrl-label">时刻:</span>
        <button class="pill-btn" data-sec="5">+5s</button>
        <button class="pill-btn" data-sec="10">+10s</button>
        <button class="pill-btn active" data-sec="15">+15s 默认</button>
        <button class="pill-btn" data-sec="20">+20s</button>
        <button class="pill-btn" data-sec="25">+25s</button>
        <button class="pill-btn" data-sec="30">+30s</button>
      </div>
      <div class="ctrl-group" id="fontFilters">
        <span class="ctrl-label">字号:</span>
        <button class="pill-btn" data-fs="0.95">标准</button>
        <button class="pill-btn active" data-fs="1.15">大号</button>
        <button class="pill-btn" data-fs="1.32">超大</button>
      </div>
      <div class="ctrl-group">
        <label class="toggle-lbl"><input type="checkbox" id="optNames" checked /> 名字</label>
        <label class="toggle-lbl"><input type="checkbox" id="optTrails" checked /> 轨迹</label>
        <label class="toggle-lbl"><input type="checkbox" id="optKill" checked /> 首杀</label>
        <label class="toggle-lbl"><input type="checkbox" id="optUtil" /> 道具事件</label>
      </div>
    </div>
  </div>
</div>

<div class="main">
  <div class="grid" id="grid"></div>
</div>

<div class="modal-bg" id="modalBg">
  <div class="modal-box">
    <div class="modal-head">
      <div id="modalTitle" style="font-size:19px;font-weight:800;"></div>
      <div style="display:flex;gap:8px;">
        <button class="pill-btn" id="btnSavePng">保存高清 PNG</button>
        <button class="close-btn" id="btnCloseModal">关闭</button>
      </div>
    </div>
    <div class="modal-canvas-wrap" id="modalCanvasWrap">
      <canvas id="modalCanvas"></canvas>
    </div>
    <div style="text-align:center;font-size:12px;color:#94a3b8;">提示：在画布上按住鼠标左键左右/上下拖拽即可 360° 自由旋转与俯仰调整视角</div>
    <div class="modal-bar" id="modalSecBar"></div>
    <div id="modalInfo" style="font-size:14px;color:#cbd5e1;text-align:center;"></div>
  </div>
</div>

<script>
var DATA = __DATA_JSON__;

var state = {
  viewMode: '3d_model',
  theme: 'realistic',
  yaw: -22,
  pitch: 48,
  filterType: 'all',
  filterHalf: 'all',
  sec: 15,
  fontScale: 1.15,
  showNames: true,
  showTrails: true,
  showKill: true,
  showUtil: false,
  radarImg: null,
  radarLoaded: false,
  baseCacheKey: '',
  baseCanvas: null,
  modalRound: null,
  modalSec: 15
};

document.getElementById('pageTitle').textContent = 'CS2 真 3D 回合彩色站位图 — ' + DATA.map_zh + ' (' + DATA.score_text + ')';
document.getElementById('pageSub').textContent = DATA.team1 + ' vs ' + DATA.team2 + ' ｜ 录像: ' + DATA.demo_file + ' ｜ 共 ' + DATA.round_count + ' 局';

// Update filter pill counts
(function initFilterCounts() {
  var counts = { all: 0, pistol: 0, eco: 0, force: 0, half: 0, full: 0 };
  for (var i = 0; i < DATA.rounds.length; i++) {
    counts.all++;
    var k = DATA.rounds[i].filter_key;
    if (counts[k] !== undefined) counts[k]++;
  }
  var labels = { all: '全部', pistol: '手枪局', eco: 'Eco局', force: '强起局', half: '半起局', full: '长枪局' };
  document.querySelectorAll('#typeFilters .pill-btn').forEach(function(btn) {
    var f = btn.getAttribute('data-filter');
    btn.textContent = labels[f] + ' (' + (counts[f] || 0) + ')';
  });
})();

function rRect(ctx, x, y, w, h, r) {
  var rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
  ctx.lineTo(x + w, y + h - rr);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  ctx.lineTo(x + rr, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
  ctx.lineTo(x, y + rr);
  ctx.quadraticCurveTo(x, y, x + rr, y);
  ctx.closePath();
}

function hexToRgb(h) {
  h = (h || '#888888').replace('#', '');
  if (h.length === 3) h = h[0]+h[0]+h[1]+h[1]+h[2]+h[2];
  return [parseInt(h.slice(0,2),16)||128, parseInt(h.slice(2,4),16)||128, parseInt(h.slice(4,6),16)||128];
}

function shadeRgb(rgb, factor, tint) {
  var r = rgb[0] * factor, g = rgb[1] * factor, b = rgb[2] * factor;
  if (tint && factor > 0.85) {
    var mix = Math.min(0.22, (factor - 0.85) * 0.45);
    r = r * (1 - mix) + tint[0] * mix;
    g = g * (1 - mix) + tint[1] * mix;
    b = b * (1 - mix) + tint[2] * mix;
  }
  return [
    Math.max(0, Math.min(255, Math.round(r))),
    Math.max(0, Math.min(255, Math.round(g))),
    Math.max(0, Math.min(255, Math.round(b)))
  ];
}

function rgbaStr(rgb, a) {
  return 'rgba(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ',' + (a / 255).toFixed(3) + ')';
}

function makeCamera(size, yawDeg, pitchDeg) {
  var p = Math.max(24, Math.min(86, pitchDeg));
  var yr = yawDeg * Math.PI / 180;
  var pr = p * Math.PI / 180;
  var cosY = Math.cos(yr), sinY = Math.sin(yr);
  var sinP = Math.sin(pr), cosP = Math.cos(pr);
  var boundSpan = Math.abs(cosY) + Math.abs(sinY);
  var scale = (size * 0.80) / (1024 * (0.72 + 0.28 * boundSpan));
  var cx = size * 0.50, cy = size * 0.535, perspD = 3400;
  var lx = -0.52, ly = -0.44, lz = 0.73;
  var ln = Math.sqrt(lx*lx + ly*ly + lz*lz);
  var sun = [lx/ln, ly/ln, lz/ln];
  return {
    size: size, yawDeg: yawDeg, pitchDeg: p,
    cosY: cosY, sinY: sinY, sinP: sinP, cosP: cosP,
    project: function(u, v, z) {
      var dx = u - 512, dy = v - 512;
      var rx = dx * cosY - dy * sinY;
      var ry = dx * sinY + dy * cosY;
      var depth = ry * cosP + (z || 0) * sinP;
      var pf = perspD / Math.max(900, perspD - depth);
      var sx = cx + rx * scale * pf;
      var sy = cy + (ry * sinP - (z || 0) * cosP * 1.18) * scale * pf;
      return [sx, sy, depth];
    },
    faceShade: function(nx, ny, nz) {
      var dot = nx * sun[0] + ny * sun[1] + nz * sun[2];
      return Math.max(0.46, Math.min(1.18, 0.72 + 0.44 * dot));
    },
    isVertVisible: function(nx, ny) {
      return (nx * (-sinY) + ny * cosY) > -0.02;
    }
  };
}

function getActivePalette() {
  var m = DATA.map_3d;
  if (!m) return null;
  if (state.theme === 'tactical' && m.palette_tactical) return m.palette_tactical;
  return m.palette;
}

function worldToRadarUV(xy) {
  if (!xy || xy.length < 2) return null;
  var x = xy[0], y = xy[1];
  if (!isFinite(x) || !isFinite(y)) return null;
  if (DATA.radar_cfg) {
    return [(x - DATA.radar_cfg.pos_x) / DATA.radar_cfg.scale, (DATA.radar_cfg.pos_y - y) / DATA.radar_cfg.scale];
  }
  var b = DATA.bounds || { min_x: -3000, max_x: 3000, min_y: -3000, max_y: 3000 };
  var pad = 92, span = Math.max(b.max_x - b.min_x, b.max_y - b.min_y, 1000);
  var cx = (b.min_x + b.max_x) * 0.5, cy = (b.min_y + b.max_y) * 0.5;
  return [pad + ((x - (cx - span * 0.5)) / span) * (1024 - pad * 2), pad + (((cy + span * 0.5) - y) / span) * (1024 - pad * 2)];
}

function playerRadarZ(worldZ) {
  var m = DATA.map_3d;
  if (worldZ === null || worldZ === undefined || !isFinite(worldZ)) return 14;
  if (m && m.dual_deck) return (worldZ >= (m.z_split || 0)) ? 62 : 14;
  var zr = DATA.z_range || { min_z: 0, max_z: 100 };
  var span = Math.max(zr.max_z - zr.min_z, 25);
  var zn = Math.max(0, Math.min(1, (worldZ - zr.min_z) / span));
  return 10 + zn * 52;
}

function worldTo2D(xy, size) {
  if (!xy || xy.length < 2) return null;
  var x = xy[0], y = xy[1];
  if (!isFinite(x) || !isFinite(y)) return null;
  if (DATA.radar_cfg && state.radarLoaded) {
    return [((x - DATA.radar_cfg.pos_x) / DATA.radar_cfg.scale) * (size / 1024), ((DATA.radar_cfg.pos_y - y) / DATA.radar_cfg.scale) * (size / 1024)];
  }
  var b = DATA.bounds || { min_x: -3000, max_x: 3000, min_y: -3000, max_y: 3000 };
  var pad = size * 0.09, span = Math.max(b.max_x - b.min_x, b.max_y - b.min_y, 1000);
  var cx = (b.min_x + b.max_x) * 0.5, cy = (b.min_y + b.max_y) * 0.5;
  return [pad + ((x - (cx - span * 0.5)) / span) * (size - pad * 2), pad + (((cy + span * 0.5) - y) / span) * (size - pad * 2)];
}

function worldToScreen(xy, z, size, cam, zBoost) {
  if (state.viewMode === '2d') {
    var p2 = worldTo2D(xy, size);
    return p2 ? [p2[0], p2[1], p2[0], p2[1], p2[1]] : null;
  }
  var uv = worldToRadarUV(xy);
  if (!uv) return null;
  var rz = playerRadarZ(z);
  var g = cam.project(uv[0], uv[1], 2);
  var t = cam.project(uv[0], uv[1], rz + (zBoost || 14));
  return [g[0], g[1], t[0], t[1], (g[2] + t[2]) * 0.5];
}

function drawPoly(ctx, pts, fill, stroke, lw) {
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (var i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.closePath();
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1; ctx.stroke(); }
}

function drawBox3D(ctx, cam, p, baseRgb, sunTint, alphaMul) {
  var a = Math.max(25, Math.min(255, Math.round((p.a || 255) * alphaMul)));
  var b0 = cam.project(p.u0, p.v0, p.z0), b1 = cam.project(p.u1, p.v0, p.z0);
  var b2 = cam.project(p.u1, p.v1, p.z0), b3 = cam.project(p.u0, p.v1, p.z0);
  var t0 = cam.project(p.u0, p.v0, p.z1), t1 = cam.project(p.u1, p.v0, p.z1);
  var t2 = cam.project(p.u1, p.v1, p.z1), t3 = cam.project(p.u0, p.v1, p.z1);
  var edgeCol = p.ol ? rgbaStr(hexToRgb(p.ol), a) : rgbaStr(shadeRgb(baseRgb, 0.42), Math.round(a * 0.85));
  var sides = [
    [0, -1, [b0, b1, t1, t0]],
    [1,  0, [b1, b2, t2, t1]],
    [0,  1, [b2, b3, t3, t2]],
    [-1, 0, [b3, b0, t0, t3]]
  ];
  var vis = [];
  for (var i = 0; i < sides.length; i++) {
    var s = sides[i];
    if (cam.isVertVisible(s[0], s[1])) {
      var avgD = (s[2][0][2] + s[2][1][2] + s[2][2][2] + s[2][3][2]) * 0.25;
      vis.push([avgD, s[0], s[1], s[2]]);
    }
  }
  vis.sort(function(x, y) { return x[0] - y[0]; });
  for (var j = 0; j < vis.length; j++) {
    var sh = cam.faceShade(vis[j][1], vis[j][2], 0);
    drawPoly(ctx, vis[j][3], rgbaStr(shadeRgb(baseRgb, sh, sunTint), a), edgeCol, 1);
  }
  var topSh = cam.faceShade(0, 0, 1);
  drawPoly(ctx, [t0, t1, t2, t3], rgbaStr(shadeRgb(baseRgb, topSh, sunTint), a), edgeCol, 1);
}

function drawPlane3D(ctx, cam, p, baseRgb, sunTint, alphaMul) {
  var a = Math.max(20, Math.min(255, Math.round((p.a || 255) * alphaMul)));
  var pts = [cam.project(p.u0, p.v0, p.z), cam.project(p.u1, p.v0, p.z), cam.project(p.u1, p.v1, p.z), cam.project(p.u0, p.v1, p.z)];
  var sh = cam.faceShade(0, 0, 1);
  var edgeCol = p.ol ? rgbaStr(hexToRgb(p.ol), Math.min(255, a + 30)) : rgbaStr(shadeRgb(baseRgb, 0.55), Math.round(a * 0.65));
  drawPoly(ctx, pts, rgbaStr(shadeRgb(baseRgb, sh, sunTint), a), edgeCol, 1);
}

function drawRamp3D(ctx, cam, p, baseRgb, sunTint, alphaMul) {
  var a = Math.max(30, Math.min(255, Math.round((p.a || 255) * alphaMul)));
  var z0 = p.z0, z1 = p.z1, d = p.d || 'N';
  var zb = [z0, z0, z0, z0];
  var zt = d === 'N' ? [z1,z1,z0,z0] : d === 'S' ? [z0,z0,z1,z1] : d === 'E' ? [z0,z1,z1,z0] : [z1,z0,z0,z1];
  var coords = [[p.u0,p.v0],[p.u1,p.v0],[p.u1,p.v1],[p.u0,p.v1]];
  var b = [], t = [];
  for (var i = 0; i < 4; i++) {
    b.push(cam.project(coords[i][0], coords[i][1], zb[i]));
    t.push(cam.project(coords[i][0], coords[i][1], zt[i]));
  }
  var edge = rgbaStr(shadeRgb(baseRgb, 0.45), a);
  var sides = [[0,-1,[b[0],b[1],t[1],t[0]]],[1,0,[b[1],b[2],t[2],t[1]]],[0,1,[b[2],b[3],t[3],t[2]]],[-1,0,[b[3],b[0],t[0],t[3]]]];
  for (var j = 0; j < sides.length; j++) {
    if (cam.isVertVisible(sides[j][0], sides[j][1])) {
      var sh = cam.faceShade(sides[j][0], sides[j][1], 0);
      drawPoly(ctx, sides[j][2], rgbaStr(shadeRgb(baseRgb, sh, sunTint), a), edge, 1);
    }
  }
  drawPoly(ctx, t, rgbaStr(shadeRgb(baseRgb, cam.faceShade(0, 0, 1) * 1.03, sunTint), a), edge, 1);
}

function drawCyl3D(ctx, cam, p, baseRgb, sunTint, alphaMul) {
  var a = Math.max(30, Math.min(255, Math.round((p.a || 255) * alphaMul)));
  var segs = Math.max(8, p.segs || 12);
  var bp = [], tp = [];
  for (var i = 0; i < segs; i++) {
    var ang = 2 * Math.PI * i / segs;
    var ux = p.u + Math.cos(ang) * p.r, vy = p.v + Math.sin(ang) * p.r;
    bp.push(cam.project(ux, vy, p.z0));
    tp.push(cam.project(ux, vy, p.z1));
  }
  var edge = rgbaStr(shadeRgb(baseRgb, 0.42), a);
  var faces = [];
  for (var j = 0; j < segs; j++) {
    var k = (j + 1) % segs;
    var am = 2 * Math.PI * (j + 0.5) / segs;
    var nx = Math.cos(am), ny = Math.sin(am);
    if (cam.isVertVisible(nx, ny)) {
      var q = [bp[j], bp[k], tp[k], tp[j]];
      faces.push([(q[0][2]+q[1][2]+q[2][2]+q[3][2])*0.25, nx, ny, q]);
    }
  }
  faces.sort(function(x, y) { return x[0] - y[0]; });
  for (var f = 0; f < faces.length; f++) {
    drawPoly(ctx, faces[f][3], rgbaStr(shadeRgb(baseRgb, cam.faceShade(faces[f][1], faces[f][2], 0), sunTint), a), edge, 1);
  }
  drawPoly(ctx, tp, rgbaStr(shadeRgb(baseRgb, cam.faceShade(0, 0, 1), sunTint), a), edge, 1);
}

function drawTexturedRadarQuad(ctx, cam, img) {
  // Fast tiled perspective approximation (16x16 grid) for 3D radar fusion in pure Canvas2D
  var N = 14;
  ctx.save();
  ctx.globalAlpha = 0.90;
  var step = 1024 / N;
  for (var r = 0; r < N; r++) {
    for (var c = 0; c < N; c++) {
      var u0 = c * step, v0 = r * step, u1 = u0 + step, v1 = v0 + step;
      var p0 = cam.project(u0, v0, 1), p1 = cam.project(u1, v0, 1), p2 = cam.project(u1, v1, 1), p3 = cam.project(u0, v1, 1);
      var sx0 = (c / N) * img.width, sy0 = (r / N) * img.height, sw = img.width / N, sh = img.height / N;
      // Draw two triangles via affine transform
      drawTriTex(ctx, img, sx0, sy0, sx0+sw, sy0, sx0+sw, sy0+sh, p0[0], p0[1], p1[0], p1[1], p2[0], p2[1]);
      drawTriTex(ctx, img, sx0, sy0, sx0+sw, sy0+sh, sx0, sy0+sh, p0[0], p0[1], p2[0], p2[1], p3[0], p3[1]);
    }
  }
  ctx.restore();
}

function drawTriTex(ctx, img, u0, v0, u1, v1, u2, v2, x0, y0, x1, y1, x2, y2) {
  var det = (u1 - u0) * (v2 - v0) - (u2 - u0) * (v1 - v0);
  if (Math.abs(det) < 1e-6) return;
  ctx.save();
  ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.lineTo(x2, y2); ctx.closePath(); ctx.clip();
  var a = ((x1 - x0) * (v2 - v0) - (x2 - x0) * (v1 - v0)) / det;
  var b = ((y1 - y0) * (v2 - v0) - (y2 - y0) * (v1 - v0)) / det;
  var c = ((u1 - u0) * (x2 - x0) - (u2 - u0) * (x1 - x0)) / det;
  var d = ((u1 - u0) * (y2 - y0) - (u2 - u0) * (y1 - y0)) / det;
  var e = x0 - a * u0 - c * v0;
  var f = y0 - b * u0 - d * v0;
  ctx.transform(a, b, c, d, e, f);
  ctx.drawImage(img, 0, 0);
  ctx.restore();
}

function renderBaseCanvas(size) {
  var key = [size, state.viewMode, state.theme, Math.round(state.yaw), Math.round(state.pitch), state.radarLoaded ? 1 : 0, Math.round(state.fontScale * 100)].join('|');
  if (state.baseCacheKey === key && state.baseCanvas) return state.baseCanvas;

  var cvs = document.createElement('canvas');
  cvs.width = size; cvs.height = size;
  var ctx = cvs.getContext('2d');

  if (state.viewMode === '2d') {
    ctx.fillStyle = '#0d131d';
    ctx.fillRect(0, 0, size, size);
    if (state.radarLoaded && state.radarImg) {
      ctx.drawImage(state.radarImg, 0, 0, size, size);
      ctx.fillStyle = 'rgba(7,11,18,0.18)';
      ctx.fillRect(0, 0, size, size);
    } else {
      ctx.strokeStyle = 'rgba(148,163,184,0.10)'; ctx.lineWidth = 1;
      for (var g = 1; g < 8; g++) {
        var p = size * g / 8;
        ctx.beginPath(); ctx.moveTo(p, 0); ctx.lineTo(p, size); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(0, p); ctx.lineTo(size, p); ctx.stroke();
      }
      var zr = DATA.z_range || { min_z: 0, max_z: 100 };
      var span = Math.max(zr.max_z - zr.min_z, 25);
      var rW = Math.max(8, size * 0.025), rF = Math.max(6, size * 0.019);
      for (var i = 0; i < (DATA.terrain_pts || []).length; i++) {
        var tp = DATA.terrain_pts[i], pt = worldTo2D(tp, size);
        if (!pt) continue;
        var zn = Math.max(0, Math.min(1, (tp[2] - zr.min_z) / span));
        ctx.fillStyle = 'rgba(20,30,45,0.9)';
        ctx.beginPath(); ctx.arc(pt[0], pt[1], rW, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = 'rgb(' + Math.round(42+zn*62) + ',' + Math.round(56+zn*64) + ',' + Math.round(76+zn*56) + ')';
        ctx.beginPath(); ctx.arc(pt[0], pt[1], rF, 0, Math.PI * 2); ctx.fill();
      }
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      for (var j = 0; j < (DATA.place_labels || []).length; j++) {
        var pl = DATA.place_labels[j], lp = worldTo2D(pl.xy, size);
        if (!lp) continue;
        ctx.font = 'bold ' + Math.round(size * (pl.is_site ? 0.028 : 0.021)) + 'px "Microsoft YaHei UI", sans-serif';
        ctx.fillStyle = pl.is_site ? '#fecaca' : '#cbd5e1';
        ctx.fillText(pl.label, lp[0], lp[1]);
      }
    }
    state.baseCacheKey = key; state.baseCanvas = cvs;
    return cvs;
  }

  // True 3D architectural rendering
  var cam = makeCamera(size, state.yaw, state.pitch);
  var model = DATA.map_3d;
  var pal = getActivePalette() || {};
  var bgTop = pal.bg_top || '#0d1526', bgBot = pal.bg_bot || '#060a12';
  var sunTint = hexToRgb(pal.sun_tint || '#ffe8c2');
  var slabRgb = hexToRgb(pal.slab || '#243042');
  var slabEdge = hexToRgb(pal.slab_edge || '#567296');
  var groundRgb = hexToRgb(pal.ground || '#161f2c');

  var grad = ctx.createLinearGradient(0, 0, 0, size);
  grad.addColorStop(0, bgTop); grad.addColorStop(1, bgBot);
  ctx.fillStyle = grad; ctx.fillRect(0, 0, size, size);

  // Drop shadow + base plinth
  var shPts = [cam.project(46,46,-40), cam.project(978,46,-40), cam.project(978,978,-40), cam.project(46,978,-40)];
  drawPoly(ctx, shPts, 'rgba(2,4,10,0.62)');
  drawBox3D(ctx, cam, { u0:52, v0:52, u1:972, v1:972, z0:-26, z1:0, a:255 }, slabRgb, sunTint, 1.0);

  var usedRadar = false;
  if (state.viewMode === '3d_radar' && state.radarLoaded && state.radarImg) {
    drawTexturedRadarQuad(ctx, cam, state.radarImg);
    usedRadar = true;
  } else {
    drawPlane3D(ctx, cam, { u0:60, v0:60, u1:964, v1:964, z:0.5, a:255, ol: pal.slab_edge || '#567296' }, groundRgb, sunTint, 1.0);
  }

  if (model && model.primitives) {
    var prims = model.primitives.slice();
    var alphaMul = usedRadar ? 0.56 : 1.0;
    prims.sort(function(a, b) {
      if ((a.tier || 1) !== (b.tier || 1)) return (a.tier || 1) - (b.tier || 1);
      var au = a.t === 'cyl' ? a.u : (a.u0 + a.u1) * 0.5;
      var av = a.t === 'cyl' ? a.v : (a.v0 + a.v1) * 0.5;
      var az = a.t === 'plane' ? a.z : (a.z0 + a.z1) * 0.5;
      var bu = b.t === 'cyl' ? b.u : (b.u0 + b.u1) * 0.5;
      var bv = b.t === 'cyl' ? b.v : (b.v0 + b.v1) * 0.5;
      var bz = b.t === 'plane' ? b.z : (b.z0 + b.z1) * 0.5;
      return cam.project(au, av, az)[2] - cam.project(bu, bv, bz)[2];
    });
    for (var pi = 0; pi < prims.length; pi++) {
      var pr = prims[pi];
      if (usedRadar && (pr.tier || 1) === 0) continue;
      var rgb = hexToRgb(pal[pr.c] || pr.c || '#888888');
      if (pr.t === 'box') drawBox3D(ctx, cam, pr, rgb, sunTint, alphaMul);
      else if (pr.t === 'plane') drawPlane3D(ctx, cam, pr, rgb, sunTint, alphaMul);
      else if (pr.t === 'ramp') drawRamp3D(ctx, cam, pr, rgb, sunTint, alphaMul);
      else if (pr.t === 'cyl') drawCyl3D(ctx, cam, pr, rgb, sunTint, alphaMul);
    }

    // Site beacons
    for (var si = 0; si < (model.sites || []).length; si++) {
      var s = model.sites[si];
      var sc = cam.project(s.u, s.v, (s.z || 10) + 2);
      var radPx = Math.max(12, s.r * size / 1180);
      var srgb = hexToRgb(pal[s.c] || s.c || '#ef4444');
      ctx.save();
      ctx.beginPath(); ctx.ellipse(sc[0], sc[1], radPx, radPx * 0.62, 0, 0, Math.PI * 2);
      ctx.fillStyle = rgbaStr(srgb, 82); ctx.fill();
      ctx.strokeStyle = rgbaStr(srgb, 230); ctx.lineWidth = 2; ctx.stroke();
      ctx.font = 'bold ' + Math.round(13 * Math.min(state.fontScale, 1.25)) + 'px "Microsoft YaHei UI", sans-serif';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillStyle = '#ffffff'; ctx.fillText(s.label, sc[0], sc[1]);
      ctx.restore();
    }

    // Callout labels
    ctx.save();
    ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    var fLbl = Math.max(10, Math.round(11.5 * Math.min(state.fontScale, 1.2)));
    ctx.font = 'bold ' + fLbl + 'px "Microsoft YaHei UI", sans-serif';
    for (var li = 0; li < (model.labels || []).length; li++) {
      var lb = model.labels[li];
      var lp3 = cam.project(lb.u, lb.v, lb.z || 12);
      var tw = ctx.measureText(lb.text).width;
      rRect(ctx, lp3[0] - tw / 2 - 5, lp3[1] - fLbl * 0.65, tw + 10, fLbl * 1.3, 4);
      ctx.fillStyle = 'rgba(9,14,24,0.74)'; ctx.fill();
      ctx.fillStyle = lb.k === 'spawn' ? '#fde68a' : '#e2e8f0';
      ctx.fillText(lb.text, lp3[0], lp3[1]);
    }
    ctx.restore();
  }

  // Compass badge
  var ccx = size - 36, ccy = size - 36;
  ctx.save();
  ctx.beginPath(); ctx.arc(ccx, ccy, 19, 0, Math.PI * 2);
  ctx.fillStyle = 'rgba(10,15,24,0.78)'; ctx.fill();
  ctx.strokeStyle = 'rgba(100,116,139,0.7)'; ctx.lineWidth = 1; ctx.stroke();
  var yr = cam.yawDeg * Math.PI / 180;
  ctx.strokeStyle = '#f87171'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(ccx, ccy); ctx.lineTo(ccx + Math.sin(yr) * 12, ccy - Math.cos(yr) * 12); ctx.stroke();
  ctx.fillStyle = '#94a3b8'; ctx.font = 'bold 10px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(((Math.round(cam.yawDeg) % 360) + 360) % 360 + '°', ccx, ccy + 10);
  ctx.restore();

  state.baseCacheKey = key; state.baseCanvas = cvs;
  return cvs;
}

function pickNearestSec(r, targetSec) {
  if (r.frames && r.frames[String(targetSec)]) return targetSec;
  var best = (r.secs && r.secs.length) ? r.secs[0] : 15, bestDiff = 9999;
  for (var i = 0; i < (r.secs || []).length; i++) {
    var s = r.secs[i], d = Math.abs(s - targetSec);
    if (d < bestDiff) { bestDiff = d; best = s; }
  }
  return best;
}

function drawRoundCanvas(canvas, r, targetSec, pixelSize) {
  var dpr = Math.min(window.devicePixelRatio || 1, 2);
  var size = pixelSize || 480;
  canvas.width = Math.round(size * dpr);
  canvas.height = Math.round(size * dpr);
  var ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  var is3D = (state.viewMode !== '2d');
  var cam = is3D ? makeCamera(size, state.yaw, state.pitch) : null;
  var base = renderBaseCanvas(size);
  ctx.drawImage(base, 0, 0, size, size);

  var useSec = pickNearestSec(r, targetSec);
  var frame = (r.frames && r.frames[String(useSec)]) ? r.frames[String(useSec)] : { CT: [], T: [] };
  var fs = state.fontScale;

  // Trails
  if (state.showTrails) {
    var prevSecs = (r.secs || []).filter(function(s) { return s <= useSec; });
    [['CT', 'rgba(56,189,248,0.68)'], ['T', 'rgba(251,146,60,0.68)']].forEach(function(pair) {
      var side = pair[0], col = pair[1], byId = {};
      for (var i = 0; i < prevSecs.length; i++) {
        var arr = (r.frames[String(prevSecs[i])] || {})[side] || [];
        for (var j = 0; j < arr.length; j++) {
          var p = arr[j], sp = worldToScreen(p.xy, p.z, size, cam, 14);
          if (sp) { if (!byId[p.id]) byId[p.id] = []; byId[p.id].push([sp[0], sp[1]]); }
        }
      }
      ctx.save(); ctx.strokeStyle = col; ctx.lineWidth = 2.2; ctx.setLineDash([5, 3]);
      Object.keys(byId).forEach(function(id) {
        var pts = byId[id];
        if (pts.length >= 2) {
          ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
          for (var k = 1; k < pts.length; k++) ctx.lineTo(pts[k][0], pts[k][1]);
          ctx.stroke();
        }
      });
      ctx.restore();
    });
  }

  // Utilities
  if (state.showUtil && r.utils && r.utils.length) {
    for (var ui = 0; ui < r.utils.length; ui++) {
      var u = r.utils[ui];
      if (u.s > useSec + 5) continue;
      var usp = worldToScreen(u.xy, u.z, size, cam, 12);
      if (!usp) continue;
      var ur = size * (u.k === 'smoke' ? 0.032 : 0.026);
      ctx.save();
      if (u.k === 'smoke') {
        if (is3D) {
          ctx.beginPath(); ctx.ellipse(usp[0], usp[1], ur, ur * 0.52, 0, 0, Math.PI * 2);
          ctx.fillStyle = 'rgba(15,23,42,0.42)'; ctx.fill();
        }
        ctx.beginPath(); ctx.arc(usp[2], usp[3], ur, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(203,213,225,0.48)'; ctx.fill();
        ctx.strokeStyle = 'rgba(241,245,249,0.88)'; ctx.lineWidth = 1.6; ctx.stroke();
      } else if (u.k === 'fire') {
        ctx.beginPath(); ctx.ellipse(usp[0], usp[1], ur, ur * (is3D ? 0.6 : 1), 0, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(239,68,68,0.45)'; ctx.fill();
        ctx.strokeStyle = 'rgba(251,146,60,0.9)'; ctx.lineWidth = 1.6; ctx.stroke();
      } else if (u.k === 'flash') {
        ctx.beginPath(); ctx.arc(usp[2], usp[3], ur * 0.8, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(250,204,21,0.38)'; ctx.fill();
        ctx.strokeStyle = 'rgba(254,240,138,0.95)'; ctx.lineWidth = 2; ctx.stroke();
      } else if (u.k === 'he') {
        ctx.beginPath(); ctx.arc(usp[0], usp[1], ur * 0.72, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(239,68,68,0.42)'; ctx.fill();
        ctx.strokeStyle = 'rgba(248,113,113,0.95)'; ctx.lineWidth = 2; ctx.stroke();
      }
      ctx.restore();
    }
  }

  // First kill
  if (state.showKill && r.first_kill && r.first_kill.victim_xy) {
    var fk = r.first_kill;
    var vsp = worldToScreen(fk.victim_xy, fk.victim_z, size, cam, 14);
    var asp = fk.attacker_xy ? worldToScreen(fk.attacker_xy, fk.attacker_z, size, cam, 14) : null;
    if (asp && vsp) {
      ctx.save(); ctx.strokeStyle = 'rgba(244,63,94,0.88)'; ctx.lineWidth = 2.4; ctx.setLineDash([6, 4]);
      ctx.beginPath(); ctx.moveTo(asp[2], asp[3]); ctx.lineTo(vsp[2], vsp[3]); ctx.stroke();
      ctx.restore();
    }
    if (vsp) {
      var vx = vsp[2], vy = vsp[3], d = size * 0.014;
      ctx.save(); ctx.strokeStyle = '#ff2e55'; ctx.lineWidth = 3.2;
      ctx.beginPath(); ctx.moveTo(vx-d, vy-d); ctx.lineTo(vx+d, vy+d); ctx.moveTo(vx+d, vy-d); ctx.lineTo(vx-d, vy+d); ctx.stroke();
      ctx.restore();
    }
  }

  // Bomb plants
  for (var bi = 0; bi < (r.plants || []).length; bi++) {
    var bsp = worldToScreen(r.plants[bi].xy, r.plants[bi].z, size, cam, 18);
    if (!bsp) continue;
    if (is3D) {
      ctx.fillStyle = 'rgba(0,0,0,0.55)'; ctx.beginPath(); ctx.ellipse(bsp[0], bsp[1], 11, 6, 0, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = '#f87171'; ctx.lineWidth = 2.2; ctx.beginPath(); ctx.moveTo(bsp[0], bsp[1]); ctx.lineTo(bsp[2], bsp[3]); ctx.stroke();
    }
    ctx.fillStyle = 'rgba(239,68,68,0.34)'; ctx.beginPath(); ctx.arc(bsp[2], bsp[3], 17, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = '#ef4444'; ctx.strokeStyle = '#fff'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(bsp[2], bsp[3], 11, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#fff'; ctx.font = 'bold 10px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText('C4', bsp[2], bsp[3]);
  }

  // Players depth-sorted
  var items = [];
  ['CT', 'T'].forEach(function(side) {
    var arr = frame[side] || [];
    for (var i = 0; i < arr.length; i++) {
      var sp = worldToScreen(arr[i].xy, arr[i].z, size, cam, 14);
      if (sp) items.push([sp[4], side, arr[i], sp]);
    }
  });
  items.sort(function(a, b) { return a[0] - b[0]; });

  var rad = Math.max(8, size * 0.019 * (0.85 + 0.16 * fs));
  for (var pi2 = 0; pi2 < items.length; pi2++) {
    var side2 = items[pi2][1], pl2 = items[pi2][2], sp2 = items[pi2][3];
    var core = side2 === 'CT' ? '#38bdf8' : '#fb923c';
    var halo = side2 === 'CT' ? 'rgba(56,189,248,0.38)' : 'rgba(251,146,60,0.38)';
    var ncol = side2 === 'CT' ? '#e0f2fe' : '#ffedd5';
    if (is3D) {
      ctx.fillStyle = 'rgba(0,0,0,0.58)'; ctx.beginPath(); ctx.ellipse(sp2[0], sp2[1], rad*0.95, rad*0.48, 0, 0, Math.PI*2); ctx.fill();
      ctx.strokeStyle = core; ctx.lineWidth = 2.4; ctx.beginPath(); ctx.moveTo(sp2[0], sp2[1]); ctx.lineTo(sp2[2], sp2[3]); ctx.stroke();
    }
    ctx.fillStyle = halo; ctx.beginPath(); ctx.arc(sp2[2], sp2[3], rad + 4, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = core; ctx.strokeStyle = pl2.awp ? '#facc15' : '#ffffff'; ctx.lineWidth = pl2.awp ? 3 : 1.8;
    ctx.beginPath(); ctx.arc(sp2[2], sp2[3], rad, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#09111c'; ctx.font = 'bold ' + Math.round(rad * 1.05) + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(side2 === 'CT' ? 'C' : 'T', sp2[2], sp2[3] + 0.5);

    if (state.showNames && pl2.n) {
      var nf = Math.max(10, Math.round(size * 0.021 * fs));
      ctx.font = 'bold ' + nf + 'px "Microsoft YaHei UI", sans-serif';
      var tw = ctx.measureText(pl2.n).width;
      var bx = sp2[2] - tw / 2 - 5, by = sp2[3] - rad - nf - 7;
      rRect(ctx, bx, by, tw + 10, nf + 5, 4);
      ctx.fillStyle = 'rgba(7,11,19,0.88)'; ctx.fill();
      ctx.strokeStyle = 'rgba(51,65,85,0.85)'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = ncol; ctx.fillText(pl2.n, sp2[2], by + nf * 0.52 + 2);
    }
  }

  // Top-left pill
  var vLabel = state.viewMode === '2d' ? '2D俯视' : ((state.viewMode === '3d_radar' ? '3D雷达融合' : '3D立体模型') + '·' + (state.theme === 'tactical' ? '战术白模' : '实景原色'));
  var pill = '+' + useSec + 's · ' + vLabel;
  var pf = Math.max(11, Math.round(size * 0.023 * Math.min(fs, 1.2)));
  ctx.font = 'bold ' + pf + 'px "Microsoft YaHei UI", sans-serif';
  var pw = ctx.measureText(pill).width + 20;
  rRect(ctx, 10, 10, pw, pf + 12, 12);
  ctx.fillStyle = 'rgba(11,15,23,0.86)'; ctx.fill();
  ctx.strokeStyle = 'rgba(96,165,250,0.55)'; ctx.lineWidth = 1; ctx.stroke();
  ctx.fillStyle = '#ffffff'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
  ctx.fillText(pill, 20, 10 + (pf + 12) / 2);
}

function attachDragRotate(el, onRotate) {
  var dragging = false, lx = 0, ly = 0;
  el.addEventListener('mousedown', function(e) {
    if (state.viewMode === '2d' || e.button !== 0) return;
    dragging = true; lx = e.clientX; ly = e.clientY;
    e.preventDefault();
  });
  window.addEventListener('mousemove', function(e) {
    if (!dragging) return;
    var dx = e.clientX - lx, dy = e.clientY - ly;
    lx = e.clientX; ly = e.clientY;
    state.yaw = (state.yaw + dx * 0.55) % 360;
    state.pitch = Math.max(24, Math.min(84, state.pitch + dy * 0.35));
    onRotate();
  });
  window.addEventListener('mouseup', function() { dragging = false; });
}

function renderGrid() {
  var grid = document.getElementById('grid');
  grid.innerHTML = '';
  var list = DATA.rounds.filter(function(r) {
    if (state.filterType !== 'all' && r.filter_key !== state.filterType) return false;
    if (state.filterHalf !== 'all' && r.half !== state.filterHalf) return false;
    return true;
  });
  if (!list.length) {
    grid.innerHTML = '<div class="empty">当前筛选条件下没有回合，请切换上方「局型」或「半场」。</div>';
    return;
  }
  list.forEach(function(r) {
    var card = document.createElement('div');
    card.className = 'card';
    card.innerHTML =
      '<div class="canvas-wrap"><canvas></canvas><span class="zoom-hint">放大 / 导出</span></div>' +
      '<div class="card-foot">' +
        '<div class="foot-r1"><span class="r-title">第 ' + r.round + ' 局 · ' + r.half + ' · ' + r.score_ct + ':' + r.score_t + '</span>' +
        '<span class="badge ' + r.badge_type + '">' + r.badge_label + '</span></div>' +
        '<div class="foot-r2"><span class="tag-ct">CT: ' + r.ct_form + ' (' + r.ct_money + ')</span>' +
        '<span class="tag-t">T: ' + r.t_dir + ' (' + r.t_money + ')</span>' +
        '<span class="tag-pl">' + r.plant_tag + '</span></div>' +
        '<div class="foot-r3">' + r.summary + '</div>' +
      '</div>';
    grid.appendChild(card);
    var cvs = card.querySelector('canvas');
    drawRoundCanvas(cvs, r, state.sec, 420);
    card.querySelector('.zoom-hint').onclick = function(e) { e.stopPropagation(); openModal(r); };
    card.querySelector('.canvas-wrap').ondblclick = function() { openModal(r); };
    attachDragRotate(card.querySelector('.canvas-wrap'), function() {
      renderGrid();
      if (state.modalRound && document.getElementById('modalBg').classList.contains('open')) renderModal();
    });
  });
}

function openModal(r) {
  state.modalRound = r;
  state.modalSec = state.sec;
  document.getElementById('modalBg').classList.add('open');
  renderModal();
}

function renderModal() {
  var r = state.modalRound;
  if (!r) return;
  document.getElementById('modalTitle').textContent = '第 ' + r.round + ' 局 [' + r.badge_label + '] · ' + r.half + ' · ' + r.score_ct + ':' + r.score_t;
  document.getElementById('modalInfo').textContent = 'CT: ' + r.ct_form + ' (' + r.ct_money + ')  ｜  T: ' + r.t_dir + ' (' + r.t_money + ')  ｜  ' + r.plant_tag + '  ｜  ' + r.summary;
  drawRoundCanvas(document.getElementById('modalCanvas'), r, state.modalSec, 680);
  var bar = document.getElementById('modalSecBar');
  bar.innerHTML = '';
  (r.secs || [15]).forEach(function(s) {
    var b = document.createElement('button');
    b.className = 'pill-btn' + (s === state.modalSec ? ' active' : '');
    b.textContent = '+' + s + 's';
    b.onclick = function() { state.modalSec = s; renderModal(); };
    bar.appendChild(b);
  });
}

attachDragRotate(document.getElementById('modalCanvasWrap'), function() {
  renderModal();
  renderGrid();
});

document.getElementById('btnCloseModal').onclick = function() { document.getElementById('modalBg').classList.remove('open'); };
document.getElementById('modalBg').onclick = function(e) { if (e.target.id === 'modalBg') document.getElementById('modalBg').classList.remove('open'); };
document.getElementById('btnSavePng').onclick = function() {
  if (!state.modalRound) return;
  var a = document.createElement('a');
  a.download = DATA.map_name + '_R' + state.modalRound.round + '_' + state.viewMode + '_' + state.theme + '.png';
  a.href = document.getElementById('modalCanvas').toDataURL('image/png');
  a.click();
};

function bindGroup(sel, attr, fn) {
  document.querySelectorAll(sel + ' .pill-btn').forEach(function(btn) {
    btn.onclick = function() {
      document.querySelectorAll(sel + ' .pill-btn').forEach(function(x) { x.classList.remove('active'); });
      btn.classList.add('active');
      fn(btn.getAttribute(attr));
      renderGrid();
      if (state.modalRound && document.getElementById('modalBg').classList.contains('open')) renderModal();
    };
  });
}

bindGroup('#viewFilters', 'data-view', function(v) { state.viewMode = v; });
bindGroup('#themeFilters', 'data-theme', function(v) { state.theme = v; });
bindGroup('#typeFilters', 'data-filter', function(v) { state.filterType = v; });
bindGroup('#halfFilters', 'data-half', function(v) { state.filterHalf = v; });
bindGroup('#secFilters', 'data-sec', function(v) { state.sec = parseInt(v, 10); });
bindGroup('#fontFilters', 'data-fs', function(v) { state.fontScale = parseFloat(v); document.documentElement.style.setProperty('--fs', v); });

document.querySelectorAll('#camFilters [data-pitch]').forEach(function(btn) {
  btn.onclick = function() {
    document.querySelectorAll('#camFilters [data-pitch]').forEach(function(x) { x.classList.remove('active'); });
    btn.classList.add('active');
    state.pitch = parseFloat(btn.getAttribute('data-pitch'));
    renderGrid();
    if (state.modalRound && document.getElementById('modalBg').classList.contains('open')) renderModal();
  };
});
document.getElementById('btnYawL').onclick = function() { state.yaw = (state.yaw - 45) % 360; renderGrid(); if (state.modalRound) renderModal(); };
document.getElementById('btnYawR').onclick = function() { state.yaw = (state.yaw + 45) % 360; renderGrid(); if (state.modalRound) renderModal(); };
document.getElementById('btnResetCam').onclick = function() { state.yaw = -22; state.pitch = 48; renderGrid(); if (state.modalRound) renderModal(); };

['optNames', 'optTrails', 'optKill', 'optUtil'].forEach(function(id) {
  document.getElementById(id).onchange = function(e) {
    if (id === 'optNames') state.showNames = e.target.checked;
    if (id === 'optTrails') state.showTrails = e.target.checked;
    if (id === 'optKill') state.showKill = e.target.checked;
    if (id === 'optUtil') state.showUtil = e.target.checked;
    renderGrid();
    if (state.modalRound && document.getElementById('modalBg').classList.contains('open')) renderModal();
  };
});

document.getElementById('localRadarInput').onchange = function(e) {
  var f = e.target.files && e.target.files[0];
  if (!f) return;
  var fr = new FileReader();
  fr.onload = function() {
    var im = new Image();
    im.onload = function() {
      state.radarImg = im; state.radarLoaded = true;
      var st = document.getElementById('radarStatus');
      st.textContent = '已加载本地雷达图（请确认与本地图坐标匹配）'; st.classList.add('ok');
      renderGrid();
      if (state.modalRound && document.getElementById('modalBg').classList.contains('open')) renderModal();
    };
    im.src = fr.result;
  };
  fr.readAsDataURL(f);
};

function loadRadarBackground() {
  var urls = [];
  if (DATA.radar_data_uri) urls.push(DATA.radar_data_uri);
  if (DATA.radar_fallback_urls) urls = urls.concat(DATA.radar_fallback_urls);
  var idx = 0;
  function tryNext() {
    if (idx >= urls.length) return;
    var im = new Image();
    var done = false;
    var timer = setTimeout(function() { if (!done) { done = true; idx++; tryNext(); } }, 4000);
    im.onload = function() {
      if (done) return; done = true; clearTimeout(timer);
      state.radarImg = im; state.radarLoaded = true;
      var st = document.getElementById('radarStatus');
      st.textContent = '3D 模型 + 官方雷达已就绪'; st.classList.add('ok');
      if (state.viewMode !== '3d_model') renderGrid();
    };
    im.onerror = function() { if (!done) { done = true; clearTimeout(timer); idx++; tryNext(); } };
    im.src = urls[idx];
  }
  tryNext();
}

renderGrid();
loadRadarBackground();
</script>
</body>
</html>
"""


def generate_html_report(parsed: dict, output_html: str | Path, progress=lambda _: None, radar_path: Path | None = None) -> Path:
    out_path = Path(output_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(__file__).resolve().parent / 'radar_cache'

    if radar_path is None:
        map_name = parsed.get('map_name', '')
        radar_path = licensed_radar_path(map_name) or get_cached_radar_path(map_name, cache_dir)
    radar_uri = radar_file_to_data_uri(radar_path)
    payload = build_payload(parsed, radar_uri)

    title = html.escape(
        f"CS2BZ AI Scout V2.0 - 战术示意回合图 - {payload['map_zh']} ({payload['demo_file']})"
    )
    data_json = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace('</', '<\\/')
    html_text = HTML_TEMPLATE.replace('__TITLE__', title).replace('__DATA_JSON__', data_json)

    if is_licensed_radar(radar_path):
        html_text = html_text.replace(
            '<span class="radar-status" id="radarStatus">',
            f'<span>{LICENSED_RADAR_CREDIT}</span> <span class="radar-status" id="radarStatus">',
            1,
        ).replace('3D 模型 + 官方雷达已就绪', '3D 模型 + 战术底图已就绪')
    out_path.write_text(html_text, encoding='utf-8')
    return out_path
