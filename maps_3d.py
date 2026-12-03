"""True 3D architectural models & realistic per-map color palettes for all 10 CS2 competitive maps (v1.4).

Coordinate system:
- Horizontal (u, v) matches official 1024x1024 Valve CS2 radar space:
    u = (world_x - pos_x) / scale   (0 = left, 1024 = right)
    v = (pos_y - world_y) / scale   (0 = top,  1024 = bottom)
- Vertical z is in radar elevation units (0 = base slab, ~120 = tall towers / upper deck roofs).
- Pure Python stdlib + Pillow only; exports compact JSON for 360-deg interactive HTML Canvas 3D.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from map_zones import RADAR_CONFIG, normalize_map_name

MAP_ORDER = [
    'de_mirage',
    'de_inferno',
    'de_dust2',
    'de_nuke',
    'de_vertigo',
    'de_overpass',
    'de_ancient',
    'de_anubis',
    'de_train',
    'de_cache',
]

PITCH_PRESETS: dict[str, float] = {
    '低平视 (34°)': 34.0,
    '标准立体 (48°)': 48.0,
    '高空俯瞰 (64°)': 64.0,
}

VIEW_MODES = [
    ('3D 立体模型', '3d_model'),
    ('3D 雷达融合', '3d_radar'),
    ('2D 经典俯视', '2d'),
]

THEME_MODES = [
    ('实景原色', 'realistic'),
    ('战术白模', 'tactical'),
]

_TACTICAL_OVERRIDES: dict[str, str] = {
    'bg_top': '#0d1526',
    'bg_bot': '#060a12',
    'sun_tint': '#cfe8ff',
    'slab': '#172235',
    'slab_edge': '#38bdf8',
    'ground': '#0f1726',
    'water': '#164e63',
    'site': '#dc2626',
    'site_a': '#dc2626',
    'site_b': '#ea580c',
    'red_box': '#64748b',
    'blue_box': '#475569',
    'crate_red': '#64748b',
    'crate_blue': '#475569',
    'train_red': '#64748b',
    'train_blue': '#475569',
    'train_green': '#52637a',
    'train_yellow': '#78899f',
    'upper_deck': '#3b4d68',
    'lower_floor': '#182436',
    'lower_wall': '#27364c',
    'lower_conc': '#1e2c40',
    'shadow_floor': '#131d2e',
    'dark': '#141e2e',
    'tunnel': '#1c283b',
    'cave': '#1b2738',
    'track': '#162030',
}


def _to_tactical_hex(key: str, orig_hex: str) -> str:
    if key in _TACTICAL_OVERRIDES:
        return _TACTICAL_OVERRIDES[key]
    r, g, b = _hex_to_rgb(orig_hex)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    # Map luminance into crisp tactical cool-slate / architectural white-model tones
    if any(tok in key for tok in ('wall', 'plaster', 'palace', 'temple', 'ruin', 'brick', 'silo', 'steel', 'viaduct', 'roof', 'white_box', 'van', 'car', 'truck', 'crate', 'wood', 'door', 'barrel', 'tarp', 'glass', 'yellow', 'orange', 'rust', 'red_room')):
        # Architectural structures: clean bright slate-white contrast against dark tactical floor
        base_r = int(58 + lum * 112)
        base_g = int(72 + lum * 120)
        base_b = int(94 + lum * 126)
    else:
        # Floors / walkways / terrain: muted deep esports slate-navy so CT/T markers pop
        base_r = int(26 + lum * 54)
        base_g = int(36 + lum * 62)
        base_b = int(52 + lum * 76)
    return f'#{max(0, min(255, base_r)):02x}{max(0, min(255, base_g)):02x}{max(0, min(255, base_b)):02x}'


def build_tactical_palette(palette: dict[str, str]) -> dict[str, str]:
    return {k: _to_tactical_hex(k, v) for k, v in palette.items()}


def resolve_palette(model: dict | None, theme: str = 'realistic') -> dict[str, str]:
    if not model:
        return {}
    pal = model['palette']
    if theme == 'tactical':
        return build_tactical_palette(pal)
    return pal



def _hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip('#')
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _shade_rgb(rgb: tuple[int, int, int], factor: float, tint: tuple[int, int, int] | None = None) -> tuple[int, int, int]:
    r = max(0, min(255, int(rgb[0] * factor)))
    g = max(0, min(255, int(rgb[1] * factor)))
    b = max(0, min(255, int(rgb[2] * factor)))
    if tint:
        r = max(0, min(255, int(r * 0.90 + tint[0] * 0.10)))
        g = max(0, min(255, int(g * 0.90 + tint[1] * 0.10)))
        b = max(0, min(255, int(b * 0.90 + tint[2] * 0.10)))
    return (r, g, b)


def _compute_homography(src_pts: list[tuple[float, float]], dst_pts: list[tuple[float, float]]) -> tuple[float, ...]:
    A, B = [], []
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


class Camera3D:
    """True 3D camera projecting (u, v, z) in 1024x1024 radar space -> (sx, sy, depth)."""

    def __init__(self, size: int, yaw_deg: float = -22.0, pitch_deg: float = 48.0, zoom: float = 1.0):
        self.size = float(size)
        self.yaw_deg = float(yaw_deg)
        self.pitch_deg = max(24.0, min(86.0, float(pitch_deg)))
        self.zoom = float(zoom)

        yr = math.radians(self.yaw_deg)
        pr = math.radians(self.pitch_deg)
        self.cos_y = math.cos(yr)
        self.sin_y = math.sin(yr)
        self.sin_p = math.sin(pr)
        self.cos_p = math.cos(pr)

        # Auto-fit scale so full rotated 1024x1024 map fits cleanly with generous margins
        bound_span = abs(self.cos_y) + abs(self.sin_y)
        base_scale = (self.size * 0.80) / (1024.0 * (0.72 + 0.28 * bound_span))
        self.scale = base_scale * self.zoom
        self.cx = self.size * 0.50
        self.cy = self.size * 0.535
        self.persp_d = 3400.0  # Mild natural architectural perspective

        # Fixed warm directional sunlight vector in world (u, v, z)
        lx, ly, lz = -0.52, -0.44, 0.73
        norm = math.sqrt(lx * lx + ly * ly + lz * lz)
        self.sun = (lx / norm, ly / norm, lz / norm)

    def project(self, u: float, v: float, z: float = 0.0) -> tuple[float, float, float]:
        dx = u - 512.0
        dy = v - 512.0
        # Yaw rotation around vertical Z axis
        rx = dx * self.cos_y - dy * self.sin_y
        ry = dx * self.sin_y + dy * self.cos_y
        # Depth along camera view ray (smaller = farther, larger = closer to viewer)
        depth = ry * self.cos_p + z * self.sin_p
        pf = self.persp_d / max(900.0, self.persp_d - depth)
        sx = self.cx + rx * self.scale * pf
        # Screen Y: positive ry goes downward; positive z lifts upward
        sy = self.cy + (ry * self.sin_p - z * self.cos_p * 1.18) * self.scale * pf
        return (sx, sy, depth)

    def face_shade(self, nx: float, ny: float, nz: float) -> float:
        dot = nx * self.sun[0] + ny * self.sun[1] + nz * self.sun[2]
        return max(0.46, min(1.18, 0.72 + 0.44 * dot))

    def is_vertical_face_visible(self, nx: float, ny: float) -> bool:
        # Camera looks from direction (sin_y, cos_y) in (u, v) plane toward origin
        # Camera eye direction vector in (u, v) is (-sin_y, cos_y)
        view_x = -self.sin_y
        view_y = self.cos_y
        return (nx * view_x + ny * view_y) > -0.02


# ─────────────────────────────────────────────────────────────────────────────
#  Primitive constructors (compact dicts that also serialize cleanly to JSON)
# ─────────────────────────────────────────────────────────────────────────────

def _box(u0: float, v0: float, u1: float, v1: float, z0: float, z1: float, col: str,
         tier: int = 1, alpha: int = 255, outline: str | None = None, roof_line: bool = False) -> dict:
    return {
        't': 'box',
        'u0': float(u0), 'v0': float(v0), 'u1': float(u1), 'v1': float(v1),
        'z0': float(z0), 'z1': float(z1),
        'c': col, 'tier': tier, 'a': alpha, 'ol': outline, 'rl': roof_line,
    }


def _plane(u0: float, v0: float, u1: float, v1: float, z: float, col: str,
           tier: int = 0, alpha: int = 255, outline: str | None = None) -> dict:
    return {
        't': 'plane',
        'u0': float(u0), 'v0': float(v0), 'u1': float(u1), 'v1': float(v1),
        'z': float(z), 'c': col, 'tier': tier, 'a': alpha, 'ol': outline,
    }


def _ramp(u0: float, v0: float, u1: float, v1: float, z0: float, z1: float,
          rise_dir: str, col: str, tier: int = 1, alpha: int = 255) -> dict:
    """Sloped 3D wedge rising toward rise_dir in ('N','S','E','W')."""
    return {
        't': 'ramp',
        'u0': float(u0), 'v0': float(v0), 'u1': float(u1), 'v1': float(v1),
        'z0': float(z0), 'z1': float(z1),
        'dir': rise_dir, 'c': col, 'tier': tier, 'a': alpha,
    }


def _cyl(u: float, v: float, r: float, z0: float, z1: float, col: str,
         tier: int = 2, alpha: int = 255, segs: int = 12) -> dict:
    return {
        't': 'cyl',
        'u': float(u), 'v': float(v), 'r': float(r),
        'z0': float(z0), 'z1': float(z1),
        'c': col, 'tier': tier, 'a': alpha, 'segs': segs,
    }


def _site(u: float, v: float, r: float, z: float, label: str, col: str = '#ef4444', tier: int = 3) -> dict:
    return {'t': 'site', 'u': float(u), 'v': float(v), 'r': float(r), 'z': float(z), 'lbl': label, 'c': col, 'tier': tier}


def _lbl(u: float, v: float, z: float, text: str, kind: str = 'place') -> dict:
    return {'u': float(u), 'v': float(v), 'z': float(z), 'text': text, 'kind': kind}


# ─────────────────────────────────────────────────────────────────────────────
#  10 CS2 Competitive Map 3D Models — Authentic Per-Map Realistic Palettes
# ─────────────────────────────────────────────────────────────────────────────

def _build_mirage() -> dict:
    pal = {
        'bg_top': '#1c1814', 'bg_bot': '#100d0a', 'sun_tint': '#ffd9a0',
        'slab': '#4a3a2a', 'slab_edge': '#8f7254', 'ground': '#2d241b',
        'sand': '#d8b787', 'sand_hi': '#e4c99e', 'sand_lo': '#b99668',
        'wall': '#c59d6d', 'wall_hi': '#d4ae7e', 'roof': '#b86246',
        'palace': '#c9975e', 'wood': '#8c5e36', 'crate': '#9e6b3c',
        'tarp': '#3b6f8f', 'van': '#cfd6dc', 'site': '#c94a3c',
        'shadow_floor': '#9e7d54',
    }
    prims = [
        # Playable desert floor lanes & plazas
        _box(760, 310, 935, 515, 0, 10, 'sand_hi', 0),       # T Spawn
        _box(585, 520, 775, 625, 0, 10, 'sand', 0),          # A Ramp approach
        _box(395, 575, 635, 815, 0, 8,  'sand', 0),          # Bombsite A plaza
        _box(225, 640, 410, 825, 0, 10, 'sand_lo', 0),       # CT Spawn
        _box(425, 340, 765, 525, 0, 10, 'sand', 0),          # Mid avenue
        _box(350, 270, 560, 365, 0, 12, 'sand_hi', 0),       # Catwalk / Short
        _box(430, 480, 520, 595, 0, 10, 'sand_lo', 0),       # Connector
        _box(460, 355, 565, 425, 0, 4,  'shadow_floor', 0),  # Underpass (sunken)
        _box(135, 165, 365, 385, 0, 10, 'sand', 0),          # Bombsite B plaza
        _box(155, 385, 330, 580, 0, 10, 'sand_lo', 0),       # Market / Kitchen
        _box(280, 115, 690, 210, 0, 10, 'sand_lo', 0),       # B Apps lane

        # Sloped A Ramp & Mid Stairs
        _ramp(575, 535, 650, 615, 8, 24, 'E', 'sand_hi', 1), # A Ramp slope
        _ramp(435, 515, 505, 585, 10, 22, 'N', 'sand_hi', 1),# Connector stairs
        _ramp(245, 555, 315, 650, 10, 18, 'S', 'sand_lo', 1),# CT-Market alley

        # Iconic Moroccan sandstone buildings & terracotta roofs
        _box(635, 635, 860, 810, 10, 46, 'palace', 1, alpha=215, roof_line=True),  # Palace (A二楼)
        _box(585, 665, 645, 760, 28, 44, 'palace', 2, alpha=220),                  # Palace balcony overhang
        _box(760, 530, 920, 635, 10, 62, 'wall', 1, roof_line=True),               # A-Ramp south wall block
        _box(565, 220, 745, 335, 10, 66, 'wall_hi', 1, roof_line=True),            # Mid-B Apps divider building
        _box(600, 240, 725, 315, 66, 74, 'roof', 2),                               # Terracotta roof cap
        _box(350, 405, 430, 495, 10, 44, 'wall_hi', 1),                            # VIP / Sniper's Nest base
        _box(355, 412, 422, 486, 44, 54, 'roof', 2, alpha=210),                    # VIP overhang
        _box(340, 505, 425, 605, 10, 56, 'wall', 1, roof_line=True),               # Jungle / Ladder block
        _box(250, 105, 660, 185, 24, 46, 'wall_hi', 2, alpha=205),                 # B Apartments upper floor
        _box(135, 425, 255, 540, 10, 48, 'wall', 1, roof_line=True),               # Market building
        _box(145, 435, 245, 530, 48, 56, 'roof', 2),                               # Market terracotta roof
        _box(115, 585, 225, 755, 10, 64, 'wall', 1, roof_line=True),               # CT west bastion
        _box(400, 815, 635, 885, 10, 52, 'wall_hi', 1),                            # A South perimeter wall
        _box(115, 105, 235, 170, 10, 52, 'wall', 1),                               # B North perimeter

        # Iconic tactical boxes, stairs, van, arches
        _box(495, 645, 535, 695, 8, 34, 'crate', 2),         # Triple Box (三箱)
        _box(455, 720, 490, 758, 8, 28, 'crate', 2),         # Firebox / Default
        _box(540, 710, 575, 748, 8, 26, 'wood', 2),          # Default A crate
        _box(560, 605, 592, 640, 8, 28, 'crate', 2),         # Tetris
        _box(465, 585, 515, 620, 8, 26, 'sand_hi', 2),       # A Stairs
        _box(365, 710, 410, 755, 8, 36, 'tarp', 2),          # Ticket Booth (警家亭)
        _box(590, 395, 625, 435, 10, 30, 'crate', 2),        # Top Mid boxes
        _box(220, 235, 265, 275, 10, 30, 'crate', 2),        # B Default Box
        _box(270, 195, 325, 235, 10, 28, 'van', 2),          # Van (白车)
        _cyl(210, 315, 16, 10, 44, 'wall_hi', 2),            # B Pillar

        # Bombsite painted pads & beacons
        _plane(445, 630, 565, 765, 9, 'site', 1, alpha=90, outline='#f87171'),
        _plane(165, 215, 290, 335, 11, 'site', 1, alpha=90, outline='#f87171'),
        _site(505, 695, 26, 12, 'A'),
        _site(225, 275, 26, 14, 'B'),
    ]
    labels = [
        _lbl(505, 695, 32, 'A包点', 'site'),
        _lbl(225, 275, 34, 'B包点', 'site'),
        _lbl(745, 720, 52, 'A二楼/宫殿'),
        _lbl(640, 575, 28, 'A坡'),
        _lbl(575, 425, 26, '中路'),
        _lbl(390, 450, 58, 'VIP窗口'),
        _lbl(475, 540, 28, '连接'),
        _lbl(465, 310, 26, 'B小道'),
        _lbl(440, 150, 52, 'B二楼'),
        _lbl(200, 485, 60, '超市'),
        _lbl(855, 415, 24, 'T匪家', 'spawn'),
        _lbl(315, 745, 24, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_mirage', 'zh': '荒漠迷城 Mirage', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -24.0}


def _build_inferno() -> dict:
    pal = {
        'bg_top': '#1b1815', 'bg_bot': '#0f0d0b', 'sun_tint': '#ffe0b5',
        'slab': '#4b4036', 'slab_edge': '#998775', 'ground': '#2b241d',
        'cobble': '#bdb2a2', 'cobble_hi': '#cec3b3', 'cobble_lo': '#9b9080',
        'plaster': '#dfd0ba', 'plaster_warm': '#d4be9f', 'roof': '#b8533c',
        'olive': '#506e44', 'water': '#4389a6', 'wood': '#7e5536',
        'car': '#c88d32', 'site': '#c94a3c', 'stone': '#8c867d',
    }
    prims = [
        # Streets & cobblestone plazas
        _box(95,  675, 260, 845, 0, 10, 'cobble_hi', 0),     # T Spawn
        _box(255, 635, 425, 755, 0, 10, 'cobble', 0),        # T Ramp
        _box(395, 545, 655, 680, 0, 10, 'cobble', 0),        # Mid
        _box(425, 680, 680, 790, 0, 10, 'cobble_lo', 0),     # Second Mid
        _box(285, 365, 445, 635, 0, 10, 'cobble', 0),        # Banana lane
        _box(375, 165, 575, 365, 0, 16, 'cobble_hi', 0),     # Bombsite B plaza
        _box(575, 180, 725, 340, 0, 14, 'cobble_lo', 0),     # Church / Ruins
        _box(725, 250, 915, 430, 0, 12, 'cobble', 0),        # CT Spawn
        _box(665, 440, 885, 690, 0, 10, 'cobble_hi', 0),     # Bombsite A plaza
        _box(615, 365, 735, 485, 0, 10, 'cobble', 0),        # Arch / Speed
        _box(815, 565, 905, 680, 0, 4,  'cobble_lo', 0),     # Pit (sunken)

        # Sloped Banana & T Ramp
        _ramp(305, 425, 415, 585, 10, 18, 'N', 'cobble_hi', 1),  # Banana slope
        _ramp(255, 655, 370, 720, 10, 16, 'E', 'cobble_hi', 1),  # T Ramp

        # Italian terracotta villas, apartments, church & library
        _box(660, 695, 860, 820, 12, 52, 'plaster', 1, alpha=215, roof_line=True), # A Apartments (A二楼)
        _box(675, 710, 845, 805, 52, 60, 'roof', 2, alpha=215),                    # Apps clay roof
        _box(450, 390, 610, 535, 10, 64, 'plaster_warm', 1, roof_line=True),       # Mid-Banana villa block
        _box(462, 402, 598, 522, 64, 74, 'roof', 2),                               # Villa terracotta roof
        _box(135, 360, 280, 610, 10, 62, 'plaster', 1, roof_line=True),            # West Banana wall villa
        _box(148, 375, 268, 595, 62, 70, 'roof', 2),
        _box(585, 115, 755, 200, 14, 62, 'plaster', 1, roof_line=True),            # Church north hall
        _box(595, 125, 745, 190, 62, 72, 'roof', 2),
        _box(760, 425, 910, 515, 10, 58, 'plaster_warm', 1, roof_line=True),       # Library / Moto roof
        _box(772, 435, 898, 502, 58, 66, 'roof', 2),
        _box(275, 130, 375, 310, 10, 58, 'plaster', 1),                            # B west courtyard wall
        _box(585, 505, 660, 580, 10, 44, 'plaster_warm', 1),                       # Boiler room
        _box(780, 670, 880, 745, 10, 36, 'stone', 1),                              # Graveyard terrace

        # Iconic landmarks: B Fountain, Coffins, Car, Logs, Quad, Cypress trees
        _cyl(468, 255, 26, 16, 30, 'stone', 2),              # B Fountain rim
        _cyl(468, 255, 19, 18, 32, 'water', 2),              # B Fountain water
        _box(515, 200, 558, 245, 16, 38, 'stone', 2),        # Coffins (棺材)
        _box(400, 210, 435, 250, 16, 36, 'wood', 2),         # First/Second Oranges
        _box(485, 295, 520, 330, 16, 34, 'wood', 2),         # Newbox
        _box(335, 395, 378, 432, 16, 32, 'car', 2),          # Banana Car
        _box(305, 525, 345, 555, 12, 24, 'wood', 2),         # Logs
        _box(710, 535, 755, 575, 10, 34, 'wood', 2),         # A Quad / Default
        _cyl(220, 715, 22, 10, 44, 'olive', 2),              # T Spawn greenery
        _cyl(655, 245, 18, 14, 46, 'olive', 2),              # Church garden tree

        # Bombsites
        _plane(405, 205, 540, 335, 17, 'site', 1, alpha=85, outline='#f87171'),
        _plane(685, 515, 815, 640, 11, 'site', 1, alpha=85, outline='#f87171'),
        _site(472, 270, 26, 20, 'B'),
        _site(750, 575, 26, 14, 'A'),
    ]
    labels = [
        _lbl(750, 575, 36, 'A包点', 'site'),
        _lbl(472, 270, 42, 'B包点', 'site'),
        _lbl(360, 495, 30, '香蕉道'),
        _lbl(535, 610, 26, '中路'),
        _lbl(560, 740, 26, '侧道'),
        _lbl(760, 755, 62, 'A二楼'),
        _lbl(860, 625, 22, '大坑'),
        _lbl(665, 425, 28, '拱门'),
        _lbl(655, 255, 32, '教堂'),
        _lbl(835, 470, 68, '书房'),
        _lbl(175, 760, 26, 'T匪家', 'spawn'),
        _lbl(820, 340, 26, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_inferno', 'zh': '炼狱小镇 Inferno', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -22.0}


def _build_dust2() -> dict:
    pal = {
        'bg_top': '#1e1912', 'bg_bot': '#100d09', 'sun_tint': '#ffe4b0',
        'slab': '#574632', 'slab_edge': '#ab8e65', 'ground': '#30261b',
        'sand': '#e0c392', 'sand_hi': '#ecd3a7', 'sand_lo': '#c4a472',
        'wall': '#cbb082', 'wall_hi': '#d8bf93', 'tunnel': '#685e52',
        'door': '#5d736a', 'crate_blue': '#3d698c', 'crate_red': '#9e473c',
        'wood': '#8c6138', 'site': '#c94a3c', 'car': '#6e8291',
    }
    prims = [
        # Desert terrain & corridors
        _box(315, 775, 575, 920, 0, 18, 'sand_hi', 0),       # T Spawn (high)
        _box(410, 260, 560, 775, 0, 8,  'sand', 0),          # Mid valley
        _box(525, 195, 705, 300, 0, 8,  'sand_lo', 0),       # CT Spawn (low)
        _box(615, 290, 895, 755, 0, 10, 'sand', 0),          # Long A avenue
        _box(760, 635, 890, 755, 0, 3,  'sand_lo', 0),       # Long Pit (sunken)
        _box(680, 115, 885, 300, 0, 22, 'sand_hi', 0),       # Bombsite A plateau
        _box(515, 245, 705, 455, 0, 22, 'sand_hi', 1),       # Catwalk / A Short (elevated)
        _box(135, 420, 385, 730, 0, 12, 'tunnel', 0),        # B Tunnels (dark)
        _box(110, 110, 320, 345, 0, 14, 'sand', 0),          # Bombsite B plaza
        _box(320, 170, 425, 315, 0, 10, 'sand_lo', 0),       # Mid to B

        # Iconic slopes: A Ramp, Catwalk stairs, T Suicide
        _ramp(730, 285, 855, 385, 10, 22, 'N', 'sand_hi', 1),# A Ramp
        _ramp(515, 445, 595, 530, 10, 22, 'N', 'sand_hi', 1),# Catwalk stairs
        _ramp(440, 680, 515, 775, 8, 18,  'S', 'sand_hi', 1),# T Suicide slope

        # Desert limestone architecture & tunnel roofs
        _box(560, 460, 700, 725, 10, 64, 'wall', 1, roof_line=True),       # Mid-Long divider building
        _box(135, 445, 280, 635, 12, 46, 'tunnel', 1, alpha=215),          # Upper B Tunnel roof cutaway
        _box(280, 415, 405, 510, 8,  34, 'tunnel', 1, alpha=210),          # Lower B Tunnel
        _box(315, 325, 415, 415, 10, 56, 'wall_hi', 1),                    # Mid-B stone bastion
        _box(580, 115, 685, 195, 8,  52, 'wall', 1),                       # CT-A divider wall
        _box(705, 585, 800, 645, 10, 48, 'wall_hi', 1),                    # Long Doors house
        _box(95,  110, 140, 420, 10, 54, 'wall', 1),                       # B West fortress wall
        _box(880, 115, 925, 695, 10, 56, 'wall_hi', 1),                    # Long A East fortress wall

        # Landmarks: Mid Doors, Xbox, B Platform, Long Car, Crates
        _box(445, 325, 478, 345, 8,  44, 'door', 2),         # Mid Doors Left
        _box(492, 325, 525, 345, 8,  44, 'door', 2),         # Mid Doors Right
        _box(470, 455, 505, 490, 8,  32, 'wood', 2),         # Xbox (X箱)
        _box(735, 175, 775, 215, 22, 46, 'crate_red', 2),    # A Site Box
        _box(815, 435, 865, 475, 10, 28, 'car', 2),          # Long A Car
        _box(665, 630, 705, 668, 10, 34, 'crate_blue', 2),   # Long Blue Container
        _box(125, 130, 245, 215, 14, 28, 'sand_hi', 1),      # B Platform (高台)
        _box(215, 235, 255, 275, 14, 38, 'crate_blue', 2),   # B Big Box
        _box(295, 200, 322, 235, 14, 44, 'door', 2),         # B Doors
        _box(170, 285, 215, 320, 14, 28, 'car', 2),          # B Car

        # Bombsites
        _plane(710, 145, 845, 265, 23, 'site', 1, alpha=85, outline='#f87171'),
        _plane(140, 175, 275, 295, 15, 'site', 1, alpha=85, outline='#f87171'),
        _site(780, 205, 26, 26, 'A'),
        _site(205, 235, 26, 18, 'B'),
    ]
    labels = [
        _lbl(780, 205, 48, 'A包点', 'site'),
        _lbl(205, 235, 42, 'B包点', 'site'),
        _lbl(785, 515, 28, 'A大'),
        _lbl(835, 695, 20, 'A大坑'),
        _lbl(605, 330, 36, 'A小道'),
        _lbl(485, 520, 26, '中路'),
        _lbl(485, 335, 48, '中门'),
        _lbl(215, 540, 50, 'B洞'),
        _lbl(445, 845, 32, 'T匪家', 'spawn'),
        _lbl(610, 245, 26, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_dust2', 'zh': '炙热沙城2 Dust2', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -20.0}


def _build_nuke() -> dict:
    """TRUE DUAL-DECK 3D model: Lower B sublevel + Translucent Upper A reactor hall & silos."""
    pal = {
        'bg_top': '#101822', 'bg_bot': '#090e15', 'sun_tint': '#cfe5ff',
        'slab': '#2e3c4c', 'slab_edge': '#69839e', 'ground': '#1d2733',
        'asphalt': '#5c6976', 'concrete': '#83919e', 'concrete_hi': '#9ba9b5',
        'lower_floor': '#3a546d', 'lower_wall': '#2b4054',
        'upper_deck': '#8fa4b8', 'steel': '#647687', 'silo': '#a6b6c4',
        'yellow': '#d9a72e', 'red_box': '#b83c3c', 'blue_box': '#356b9c',
        'site_a': '#ef4444', 'site_b': '#f97316',
    }
    prims = [
        # ── LOWER LEVEL (B Site, Secret/K1, Ramp bottom) z = 0..42 ──
        _box(435, 385, 725, 625, 0,  8,  'lower_floor', 0),                 # B Sublevel foundation
        _box(550, 575, 740, 685, 0,  8,  'lower_floor', 0),                 # K1 / Secret tunnel
        _box(455, 415, 495, 565, 8,  34, 'lower_wall', 0),                  # B Decon / Control walls
        _box(625, 415, 685, 515, 8,  34, 'lower_wall', 0),                  # B Dark / Ramp base
        _cyl(555, 490, 24, 8, 38, 'silo', 1),                               # Lower B Reactor Core
        _plane(485, 435, 625, 555, 9, 'site_b', 1, alpha=105, outline='#fb923c'),
        _site(555, 495, 22, 12, 'B', col='#f97316', tier=1),

        # Ramp Room descending from Upper A to Lower B
        _ramp(595, 295, 705, 420, 8, 56, 'N', 'yellow', 1),                 # Ramp (铁板斜坡)

        # ── UPPER LEVEL (Outside Yard, Lobby, A Site, Heaven, CT/T Spawns) z = 54..115 ──
        _box(155, 455, 330, 620, 48, 56, 'asphalt', 2),                     # T Spawn
        _box(745, 410, 905, 580, 48, 56, 'asphalt', 2),                     # CT Spawn
        _box(330, 575, 760, 775, 48, 56, 'asphalt', 2),                     # Outside Yard (外场)
        _box(335, 375, 465, 555, 48, 56, 'concrete', 2),                    # Lobby (大厅)

        # Translucent Upper A floor plate hovering over Lower B!
        _box(465, 385, 655, 575, 52, 58, 'upper_deck', 2, alpha=175, outline='#cbd5e1'),

        # Upper A Walls, Hut, Heaven, Mini, Garage, Silo, Red Container
        _box(470, 470, 525, 535, 58, 86, 'yellow', 3, alpha=230),           # Hut (铁门房)
        _box(595, 410, 655, 510, 80, 96, 'steel', 3, alpha=220),            # Heaven (天堂高台)
        _box(555, 555, 620, 595, 58, 86, 'concrete_hi', 3),                 # Mini / Main entrance
        _box(665, 595, 755, 675, 56, 90, 'concrete', 3, roof_line=True),    # Garage (大仓)
        _box(520, 635, 605, 675, 56, 86, 'red_box', 3),                     # Red Container (红箱)
        _box(405, 625, 460, 665, 56, 82, 'blue_box', 3),                    # Blue Box
        _cyl(385, 590, 26, 56, 110, 'silo', 3),                             # Marshmallow / Silo (大筒)
        _cyl(545, 465, 22, 58, 96, 'silo', 3),                              # Upper A Silo 1
        _cyl(585, 515, 20, 58, 92, 'silo', 3),                              # Upper A Silo 2
        _box(340, 290, 595, 385, 48, 94, 'concrete', 2, roof_line=True),    # North Trophy/Radio hall
        _box(225, 260, 340, 455, 48, 88, 'steel', 2),                       # T Roof / Silo building

        # Upper A Bombsite marker
        _plane(490, 425, 620, 545, 59, 'site_a', 3, alpha=85, outline='#f87171'),
        _site(555, 485, 24, 62, 'A', col='#ef4444', tier=3),
    ]
    labels = [
        _lbl(555, 470, 102, 'A包点(上层)', 'site'),
        _lbl(555, 525, 24,  'B包点(下层)', 'site'),
        _lbl(560, 660, 92,  '外场红箱'),
        _lbl(385, 590, 118, '大筒'),
        _lbl(650, 355, 64,  '铁板斜坡'),
        _lbl(400, 465, 68,  '大厅'),
        _lbl(630, 455, 102, '天堂'),
        _lbl(710, 635, 96,  '大仓'),
        _lbl(655, 625, 22,  'K1密道(下)'),
        _lbl(240, 535, 66,  'T匪家', 'spawn'),
        _lbl(825, 495, 66,  'CT警家', 'spawn'),
    ]
    return {
        'name': 'de_nuke', 'zh': '核子危机 Nuke (双层立体)',
        'palette': pal, 'primitives': prims, 'labels': labels,
        'default_yaw': -26.0, 'dual_deck': True, 'z_split': -495.0,
    }


def _build_vertigo() -> dict:
    """TRUE DUAL-DECK 3D skyscraper construction site (50F lower + 51F upper)."""
    pal = {
        'bg_top': '#122033', 'bg_bot': '#09111d', 'sun_tint': '#dceeff',
        'slab': '#3a495c', 'slab_edge': '#7c98b6', 'ground': '#1d2938',
        'lower_conc': '#5c6b7a', 'concrete': '#9aa4ae', 'concrete_hi': '#b0bac4',
        'orange': '#de7326', 'yellow': '#e0b428', 'glass': '#497ca6',
        'steel': '#5c6773', 'site': '#ef4444', 'wood': '#a67b4b',
    }
    prims = [
        # ── 50F LOWER FLOOR (T Spawn, lower stairs, elevator base) z = 0..40 ──
        _box(165, 650, 445, 860, 0, 12, 'lower_conc', 0),                   # 50F T Spawn deck
        _box(445, 610, 740, 810, 0, 12, 'lower_conc', 0),                   # 50F A Ramp base
        _box(185, 435, 365, 650, 0, 12, 'lower_conc', 0),                   # 50F B Stairs base
        _box(395, 495, 520, 620, 0, 48, 'steel', 1),                        # Central Elevator Shaft

        # Skyscraper steel corner columns
        _box(165, 155, 195, 185, 0, 108, 'steel', 1),
        _box(775, 155, 805, 185, 0, 108, 'steel', 1),
        _box(165, 825, 195, 855, 0, 108, 'steel', 1),
        _box(775, 825, 805, 855, 0, 108, 'steel', 1),

        # Ascending Ramps (50F -> 51F)
        _ramp(585, 525, 760, 725, 12, 54, 'N', 'concrete_hi', 1),           # A Ramp (A大坡)
        _ramp(210, 395, 315, 560, 12, 54, 'N', 'concrete_hi', 1),           # B Stairs (B楼梯)
        _ramp(415, 590, 515, 705, 12, 54, 'N', 'concrete', 1),              # Mid Stairs

        # ── 51F UPPER DECK (A Site, Mid, B Site, CT Spawn) z = 52..105 ──
        _box(525, 295, 785, 535, 48, 56, 'concrete', 2, alpha=225),         # 51F Bombsite A deck
        _box(360, 295, 525, 595, 48, 56, 'concrete_hi', 2, alpha=215),      # 51F Mid corridor
        _box(175, 165, 395, 395, 48, 56, 'concrete', 2, alpha=225),         # 51F Bombsite B deck
        _box(395, 145, 590, 295, 48, 56, 'concrete_hi', 2),                 # 51F CT Spawn

        # Construction walls, safety orange barriers, yellow crane, glass parapet
        _box(755, 305, 795, 525, 56, 74, 'orange', 3),                      # A Sidewalk safety netting
        _box(595, 365, 650, 420, 56, 84, 'yellow', 3),                      # A Yellow / Crane box
        _box(665, 445, 735, 490, 56, 76, 'wood', 3),                        # A Sandbags / Scaffold
        _box(235, 220, 285, 270, 56, 84, 'yellow', 3),                      # B Generator / Quad
        _box(315, 285, 365, 330, 56, 82, 'steel', 3),                       # B Electric box
        _box(165, 160, 395, 185, 56, 76, 'glass', 3, alpha=190),            # B Skyscraper glass edge
        _box(465, 315, 525, 425, 56, 92, 'concrete', 3, roof_line=True),    # Mid-A concrete core
        _box(355, 365, 405, 475, 56, 88, 'orange', 3),                      # Mid barrier wall

        # Bombsites
        _plane(575, 345, 725, 490, 57, 'site', 3, alpha=85, outline='#f87171'),
        _plane(205, 200, 355, 345, 57, 'site', 3, alpha=85, outline='#f87171'),
        _site(650, 415, 26, 60, 'A', tier=3),
        _site(280, 275, 26, 60, 'B', tier=3),
    ]
    labels = [
        _lbl(650, 415, 86, 'A包点(51F)', 'site'),
        _lbl(280, 275, 86, 'B包点(51F)', 'site'),
        _lbl(680, 625, 50, 'A坡'),
        _lbl(445, 445, 68, '中路'),
        _lbl(260, 475, 48, 'B楼梯'),
        _lbl(490, 215, 68, 'CT警家', 'spawn'),
        _lbl(290, 755, 26, 'T匪家(50F)', 'spawn'),
    ]
    return {
        'name': 'de_vertigo', 'zh': '陨命大厦 Vertigo (双层立体)',
        'palette': pal, 'primitives': prims, 'labels': labels,
        'default_yaw': -25.0, 'dual_deck': True, 'z_split': 11680.0,
    }


def _build_overpass() -> dict:
    """Multi-tier elevation: High Park/A Plateau -> Connector -> Low Canal Water & B -> Viaduct Heaven."""
    pal = {
        'bg_top': '#121c1d', 'bg_bot': '#090e10', 'sun_tint': '#e3f4ff',
        'slab': '#334045', 'slab_edge': '#738c94', 'ground': '#1c2628',
        'grass': '#537a47', 'stone': '#a6a39a', 'stone_hi': '#bab7ad',
        'brick': '#a35147', 'viaduct': '#89949e', 'water': '#357b8c',
        'concrete': '#7c858c', 'truck': '#4a708c', 'barrel': '#d99e26',
        'site': '#ef4444', 'dark': '#4b555c',
    }
    prims = [
        # ── LOW LEVEL: Canal Water, Monster, B Site (z = 0..22) ──
        _box(555, 240, 825, 720, 0,  10, 'dark', 0),                        # Low B/Canal bed
        _plane(585, 465, 745, 705, 11, 'water', 0, alpha=235),              # Canal Water (水下)
        _box(560, 245, 755, 440, 10, 18, 'concrete', 1),                    # Bombsite B plaza
        _box(690, 435, 835, 650, 10, 38, 'dark', 1, alpha=210),             # Monster Tunnel (长管)

        # ── MID & HIGH ELEVATION: T Spawn, Park, Long A, Bathrooms, High A Site (z = 44..60) ──
        _box(405, 770, 610, 925, 0,  46, 'stone', 1),                       # T Spawn
        _box(315, 535, 540, 770, 0,  46, 'grass', 1),                       # Playground / Fountain park
        _box(200, 220, 415, 560, 0,  50, 'grass', 1),                       # Long A Park
        _box(245, 240, 365, 535, 50, 54, 'stone_hi', 1),                    # Long A paved path
        _box(410, 315, 560, 495, 0,  50, 'stone_hi', 1),                    # Bathrooms / Toilets
        _box(380, 105, 600, 305, 0,  56, 'stone_hi', 1),                    # Bombsite A high plateau & CT

        # Sloped Connector down to Canal
        _ramp(520, 470, 605, 600, 16, 48, 'W', 'stone', 1),                 # Connector stairs
        _ramp(575, 390, 645, 485, 18, 30, 'N', 'concrete', 1),              # B Short steps

        # Iconic structures: Bank (red brick), Bathrooms, Overpass Viaduct Bridge & Heaven, Pillar, Truck
        _box(390, 105, 475, 195, 56, 98, 'brick', 2, roof_line=True),       # Bank (银行红砖楼)
        _box(425, 345, 525, 445, 50, 84, 'stone', 2, alpha=220, roof_line=True),  # Bathrooms roof
        _box(340, 625, 435, 705, 46, 78, 'brick', 2),                       # Party / Playground kiosk
        _box(505, 200, 560, 255, 56, 78, 'truck', 2),                       # A Truck
        _box(465, 255, 500, 285, 56, 74, 'concrete', 2),                    # A Dice
        _cyl(655, 335, 24, 18, 66, 'viaduct', 2),                           # B Pillar
        _box(705, 355, 745, 395, 18, 36, 'barrel', 2),                      # B Barrels / Construction
        # Elevated Overpass Viaduct spanning above B!
        _box(555, 195, 815, 260, 58, 74, 'viaduct', 3, alpha=225, outline='#cbd5e1'),  # Overpass Heaven/Bridge

        # Bombsites
        _plane(425, 180, 545, 290, 57, 'site', 2, alpha=85, outline='#f87171'),
        _plane(585, 285, 715, 405, 19, 'site', 2, alpha=95, outline='#f87171'),
        _site(485, 235, 26, 60, 'A', tier=2),
        _site(650, 345, 26, 22, 'B', tier=2),
    ]
    labels = [
        _lbl(485, 235, 86, 'A包点(高台)', 'site'),
        _lbl(650, 345, 44, 'B包点(低区)', 'site'),
        _lbl(295, 385, 64, 'A大公园'),
        _lbl(475, 395, 90, '厕所'),
        _lbl(430, 150, 104, '银行'),
        _lbl(560, 535, 52, '连接'),
        _lbl(665, 585, 24, '水下运河'),
        _lbl(765, 535, 46, '工地长管'),
        _lbl(685, 225, 82, 'B天堂桥'),
        _lbl(505, 845, 56, 'T匪家', 'spawn'),
        _lbl(535, 145, 66, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_overpass', 'zh': '死亡游乐园 Overpass', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -24.0}


def _build_ancient() -> dict:
    pal = {
        'bg_top': '#111c16', 'bg_bot': '#080f0b', 'sun_tint': '#d8ffd2',
        'slab': '#2e3d31', 'slab_edge': '#6e8c72', 'ground': '#19241c',
        'stone': '#8a917e', 'stone_hi': '#a3a892', 'stone_lo': '#6d7564',
        'ruin': '#9c9076', 'moss': '#55734b', 'jungle': '#365938',
        'water': '#3c7d80', 'cave': '#535e56', 'site': '#c94a3c',
        'red_room': '#8c4b43',
    }
    prims = [
        # Temple plazas & stone corridors
        _box(415, 755, 600, 910, 0, 12, 'stone_hi', 0),      # T Spawn
        _plane(595, 675, 765, 805, 6, 'water', 0, alpha=230),# T Water approach
        _box(425, 345, 595, 670, 0, 12, 'stone', 0),         # Mid Courtyard
        _box(415, 120, 595, 255, 0, 14, 'stone_hi', 0),      # CT Spawn
        _box(165, 215, 395, 435, 0, 14, 'ruin', 0),          # Bombsite A plaza
        _box(165, 435, 315, 685, 0, 12, 'stone_lo', 0),      # A Main
        _box(335, 365, 445, 485, 0, 12, 'ruin', 0),          # Donut (甜甜圈)
        _box(235, 130, 405, 240, 0, 14, 'stone_lo', 0),      # Temple
        _box(650, 330, 875, 565, 0, 16, 'ruin', 0),          # Bombsite B plaza
        _box(565, 405, 665, 525, 0, 14, 'cave', 0),          # Cave / Cheetah (黑屋)
        _box(795, 425, 900, 665, 0, 12, 'stone_lo', 0),      # Long B / Lane

        # Sloped B Ramp & Mid steps
        _ramp(645, 565, 795, 695, 8, 18, 'N', 'stone_hi', 1),# B Ramp
        _ramp(450, 650, 565, 755, 10, 16, 'S', 'stone_hi', 1),

        # Aztec stepped pyramids, mossy ruin walls, jungle canopy
        _box(240, 275, 320, 355, 14, 42, 'ruin', 2),         # A Site Pyramid / Big Box
        _box(260, 295, 300, 335, 42, 54, 'moss', 2),         # Pyramid mossy cap
        _box(315, 495, 425, 655, 12, 62, 'stone_lo', 1, roof_line=True),  # Mid-A ruin wall
        _box(330, 510, 410, 640, 62, 70, 'moss', 2),
        _box(585, 225, 725, 335, 14, 62, 'stone_lo', 1, roof_line=True),  # CT-B temple block
        _box(600, 240, 710, 320, 62, 70, 'moss', 2),
        _box(465, 260, 555, 345, 14, 48, 'red_room', 1),     # Red Room / House
        _box(575, 415, 655, 515, 30, 52, 'cave', 2, alpha=205),           # Cave roof cutaway
        _cyl(755, 440, 26, 16, 56, 'ruin', 2),               # B Center Pillar
        _box(705, 365, 745, 405, 16, 36, 'stone_hi', 2),     # B Default crate
        _cyl(140, 320, 32, 12, 58, 'jungle', 2),             # Jungle canopy clusters
        _cyl(150, 620, 34, 12, 56, 'jungle', 2),
        _cyl(880, 280, 34, 12, 60, 'jungle', 2),
        _cyl(365, 815, 30, 12, 54, 'jungle', 2),
        _cyl(650, 845, 32, 12, 54, 'jungle', 2),

        # Bombsites
        _plane(205, 245, 360, 395, 15, 'site', 1, alpha=85, outline='#f87171'),
        _plane(685, 375, 830, 520, 17, 'site', 1, alpha=85, outline='#f87171'),
        _site(280, 320, 26, 18, 'A'),
        _site(755, 445, 26, 20, 'B'),
    ]
    labels = [
        _lbl(280, 320, 62, 'A包点', 'site'),
        _lbl(755, 445, 64, 'B包点', 'site'),
        _lbl(235, 555, 28, 'A厅'),
        _lbl(390, 425, 28, '甜甜圈'),
        _lbl(315, 185, 28, '神庙'),
        _lbl(510, 505, 28, '中路'),
        _lbl(510, 300, 54, '红屋'),
        _lbl(615, 465, 58, '黑屋'),
        _lbl(720, 625, 28, 'B坡'),
        _lbl(680, 740, 20, '水下'),
        _lbl(505, 835, 26, 'T匪家', 'spawn'),
        _lbl(505, 185, 28, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_ancient', 'zh': '远古遗迹 Ancient', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -22.0}


def _build_anubis() -> dict:
    pal = {
        'bg_top': '#1e1912', 'bg_bot': '#100d09', 'sun_tint': '#ffe6b5',
        'slab': '#574631', 'slab_edge': '#b09164', 'ground': '#2f261b',
        'sand': '#dbba80', 'sand_hi': '#e8cb96', 'sand_lo': '#bd9c66',
        'wall': '#c7a269', 'temple': '#8a7356', 'lapis': '#2e6b94',
        'water': '#35889c', 'wood': '#8c6038', 'site': '#c94a3c',
    }
    prims = [
        # Egyptian sandstone courtyards & sunken turquoise canal
        _box(405, 765, 605, 920, 0, 14, 'sand_hi', 0),       # T Spawn
        _plane(350, 480, 645, 710, 5, 'water', 0, alpha=235),# Canal Water (运河水下)
        _box(440, 305, 585, 520, 0, 20, 'sand', 0),          # Mid
        _box(410, 110, 595, 240, 0, 18, 'sand_hi', 0),       # CT Spawn
        _box(635, 210, 865, 435, 0, 18, 'sand', 0),          # Bombsite A plaza
        _box(680, 465, 855, 695, 0, 14, 'sand_lo', 0),       # A Main
        _box(175, 315, 395, 535, 0, 16, 'sand', 0),          # Bombsite B plaza
        _box(180, 545, 355, 740, 0, 14, 'sand_lo', 0),       # B Main / Ruins
        _box(280, 220, 445, 345, 0, 18, 'temple', 0),        # Palace / Temple

        # Bridge spanning OVER the canal!
        _box(455, 525, 555, 645, 22, 34, 'sand_hi', 2, outline='#9c7d4d'),  # Mid Bridge (拱桥)
        _ramp(695, 415, 815, 495, 14, 22, 'N', 'sand_hi', 1),               # A Ramp

        # Sandstone walls, lapis lazuli accents, A Heaven, Pillars
        _box(640, 205, 735, 275, 18, 56, 'wall', 2),         # A Heaven (高台)
        _box(650, 212, 725, 268, 56, 62, 'lapis', 2),        # Lapis blue roof trim
        _box(585, 310, 665, 485, 14, 58, 'wall', 1, roof_line=True),  # Mid-A sandstone block
        _box(365, 355, 445, 495, 14, 56, 'wall', 1, roof_line=True),  # Mid-B temple block
        _box(595, 120, 745, 210, 18, 60, 'temple', 1),       # CT-A monument
        _box(165, 185, 290, 315, 16, 56, 'wall', 1),         # B North ruins
        _cyl(755, 315, 22, 18, 56, 'sand_hi', 2),            # A Pillar
        _cyl(755, 315, 24, 54, 60, 'lapis', 2),              # A Pillar lapis crown
        _cyl(285, 415, 22, 16, 54, 'sand_hi', 2),            # B Pillar
        _cyl(285, 415, 24, 52, 58, 'lapis', 2),
        _box(225, 350, 265, 390, 16, 36, 'wood', 2),         # B E-Box
        _box(430, 610, 480, 645, 6,  18, 'wood', 1),         # Canal Boat

        # Bombsites
        _plane(675, 260, 825, 395, 19, 'site', 1, alpha=85, outline='#f87171'),
        _plane(215, 355, 355, 490, 17, 'site', 1, alpha=85, outline='#f87171'),
        _site(750, 330, 26, 22, 'A'),
        _site(285, 420, 26, 20, 'B'),
    ]
    labels = [
        _lbl(750, 330, 64, 'A包点', 'site'),
        _lbl(285, 420, 62, 'B包点', 'site'),
        _lbl(685, 235, 68, 'A天堂'),
        _lbl(765, 575, 28, 'A厅'),
        _lbl(510, 410, 32, '中路'),
        _lbl(505, 585, 42, '中路桥'),
        _lbl(565, 665, 18, '水下运河'),
        _lbl(265, 635, 28, 'B厅'),
        _lbl(360, 280, 32, '神殿'),
        _lbl(505, 845, 28, 'T匪家', 'spawn'),
        _lbl(505, 175, 30, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_anubis', 'zh': '阿努比斯 Anubis', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -22.0}


def _build_train() -> dict:
    """Soviet industrial rail yard featuring iconic color-coded 3D railcars (Red/Green/Yellow/Blue)."""
    pal = {
        'bg_top': '#12171e', 'bg_bot': '#090c11', 'sun_tint': '#d6e6f5',
        'slab': '#2e3640', 'slab_edge': '#6e7e8f', 'ground': '#1c2229',
        'yard': '#68737d', 'yard_hi': '#7c8791', 'yard_lo': '#525b63',
        'brick': '#8f5848', 'concrete': '#838c94', 'steel': '#596570',
        'train_red': '#b83c3c', 'train_green': '#3d7d52',
        'train_yellow': '#c99c2e', 'train_blue': '#386b99',
        'site': '#ef4444', 'track': '#3c434a',
    }
    prims = [
        # Rail yard ground & halls
        _box(110, 140, 280, 330, 0, 12, 'yard_hi', 0),       # T Spawn
        _box(450, 255, 800, 575, 0, 10, 'yard', 0),          # Bombsite A Rail Yard
        _box(275, 330, 455, 455, 0, 12, 'yard_lo', 0),       # A Main / T Main
        _box(450, 140, 805, 255, 0, 12, 'yard_hi', 0),       # Ivy (绿通)
        _box(565, 570, 685, 680, 0, 10, 'yard_lo', 0),       # Z-Connector
        _box(350, 465, 460, 580, 0, 10, 'yard_lo', 0),       # Popdog / Ladder
        _box(415, 665, 755, 885, 0, 10, 'yard', 0),          # Bombsite B Hall
        _box(185, 575, 420, 755, 0, 28, 'concrete', 1),      # Upper B Halls (B二楼)
        _box(795, 535, 925, 745, 0, 12, 'yard_hi', 0),       # CT Spawn

        # Rail tracks (dark recessed strips)
        _plane(465, 315, 785, 332, 11, 'track', 0),
        _plane(465, 405, 785, 422, 11, 'track', 0),
        _plane(465, 495, 785, 512, 11, 'track', 0),
        _plane(440, 725, 735, 742, 11, 'track', 0),
        _plane(440, 805, 735, 822, 11, 'track', 0),

        # Sloped B Lower Ramp
        _ramp(345, 745, 435, 835, 10, 28, 'W', 'concrete', 1),

        # Factory brick walls & Heaven catwalk
        _box(280, 145, 450, 325, 12, 62, 'brick', 1, roof_line=True),     # T-Ivy brick hall
        _box(795, 255, 885, 520, 12, 64, 'brick', 1, roof_line=True),     # A East depot
        _box(735, 445, 800, 530, 44, 62, 'steel', 2),                     # Heaven (高台)
        _box(465, 575, 565, 665, 10, 54, 'concrete', 1),                  # A-B divider wall
        _box(685, 575, 795, 665, 10, 54, 'brick', 1),                     # Z-East divider

        # ICONIC COLOR-CODED 3D TRAINS (A Yard + B Hall)!
        # Red Train (红车)
        _box(500, 295, 650, 345, 12, 46, 'train_red', 2, roof_line=True),
        # Green Train (绿车)
        _box(665, 295, 765, 345, 12, 46, 'train_green', 2, roof_line=True),
        # Yellow Train / Olof (黄车)
        _box(515, 388, 675, 436, 12, 46, 'train_yellow', 2, roof_line=True),
        # Blue Train (蓝车)
        _box(495, 478, 645, 526, 12, 46, 'train_blue', 2, roof_line=True),
        # B Hall Trains
        _box(485, 705, 675, 755, 12, 48, 'train_red', 2, roof_line=True),
        _box(495, 788, 665, 836, 12, 48, 'train_blue', 2, roof_line=True),

        # Bombsites
        _plane(525, 345, 675, 480, 11, 'site', 1, alpha=80, outline='#f87171'),
        _plane(515, 735, 655, 845, 11, 'site', 1, alpha=80, outline='#f87171'),
        _site(600, 412, 26, 52, 'A', tier=3),
        _site(585, 780, 26, 54, 'B', tier=3),
    ]
    labels = [
        _lbl(600, 412, 72, 'A包点(红/黄/蓝车)', 'site'),
        _lbl(585, 780, 72, 'B包点', 'site'),
        _lbl(630, 195, 28, '绿通'),
        _lbl(365, 390, 28, 'A匪口'),
        _lbl(768, 485, 70, '天堂'),
        _lbl(625, 625, 26, 'Z连接'),
        _lbl(405, 520, 28, '梯子房'),
        _lbl(295, 665, 40, 'B二楼'),
        _lbl(195, 235, 28, 'T匪家', 'spawn'),
        _lbl(860, 640, 28, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_train', 'zh': '列车停放站 Train', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -22.0}


def _build_cache() -> dict:
    pal = {
        'bg_top': '#141918', 'bg_bot': '#0a0d0c', 'sun_tint': '#e3f0e4',
        'slab': '#373e3a', 'slab_edge': '#7c8a80', 'ground': '#202623',
        'concrete': '#8d948f', 'concrete_hi': '#a2aaa4', 'concrete_lo': '#717873',
        'sage': '#6f8270', 'rust': '#9c4e3e', 'yellow': '#cfa22e',
        'white_box': '#ced6dc', 'steel': '#5e6b73', 'site': '#c94a3c',
    }
    prims = [
        # Industrial Pripyat lanes
        _box(780, 390, 925, 600, 0, 12, 'concrete_hi', 0),   # T Spawn
        _box(115, 400, 270, 600, 0, 12, 'concrete_hi', 0),   # CT Spawn
        _box(330, 150, 575, 370, 0, 12, 'concrete', 0),      # Bombsite A
        _box(575, 200, 765, 340, 0, 12, 'concrete_lo', 0),   # A Main
        _box(280, 365, 455, 470, 0, 12, 'concrete', 0),      # Highway
        _box(450, 415, 725, 585, 0, 12, 'concrete', 0),      # Mid
        _box(270, 470, 445, 575, 0, 12, 'concrete_lo', 0),   # Z-Connector
        _box(335, 635, 565, 860, 0, 12, 'concrete', 0),      # Bombsite B
        _box(565, 665, 770, 820, 0, 12, 'concrete_lo', 0),   # B Main / Halls
        _box(210, 615, 335, 755, 0, 12, 'concrete', 0),      # Tree Room

        # Weathered Chernobyl sage walls & factory roofs
        _box(575, 340, 750, 415, 12, 60, 'sage', 1, roof_line=True),      # A-Mid wall
        _box(575, 585, 750, 665, 12, 60, 'sage', 1, roof_line=True),      # Mid-B wall
        _box(145, 155, 325, 360, 12, 58, 'sage', 1, roof_line=True),      # CT-A warehouse
        _box(145, 640, 210, 845, 12, 56, 'sage', 1),                      # B West wall
        _box(340, 635, 430, 710, 36, 58, 'steel', 2),                     # B Heaven (B二楼天堂)
        _box(450, 585, 550, 645, 12, 40, 'concrete_lo', 1, alpha=210),    # Checkers / Vents

        # Iconic landmarks: Red Container, Quad, Yellow Forklift, White Box, Generator
        _box(415, 225, 475, 265, 12, 42, 'rust', 2),         # A Red Container (红箱)
        _box(350, 175, 395, 220, 12, 40, 'steel', 2),        # A Quad
        _box(500, 275, 540, 315, 12, 34, 'yellow', 2),       # Forklift (叉车)
        _box(535, 475, 575, 515, 12, 38, 'white_box', 2),    # Mid White Box (白箱)
        _box(435, 730, 480, 775, 12, 38, 'yellow', 2),       # B Generator / Default
        _box(360, 770, 405, 815, 12, 34, 'rust', 2),         # B Headshot

        # Bombsites
        _plane(365, 185, 515, 325, 13, 'site', 1, alpha=85, outline='#f87171'),
        _plane(385, 695, 520, 825, 13, 'site', 1, alpha=85, outline='#f87171'),
        _site(440, 255, 26, 16, 'A'),
        _site(455, 760, 26, 16, 'B'),
    ]
    labels = [
        _lbl(440, 255, 50, 'A包点', 'site'),
        _lbl(455, 760, 46, 'B包点', 'site'),
        _lbl(665, 270, 28, 'A厅'),
        _lbl(520, 295, 42, '叉车'),
        _lbl(565, 495, 44, '中路白箱'),
        _lbl(365, 415, 28, '高速路'),
        _lbl(385, 670, 64, 'B天堂'),
        _lbl(665, 740, 28, 'B厅'),
        _lbl(850, 495, 28, 'T匪家', 'spawn'),
        _lbl(195, 500, 28, 'CT警家', 'spawn'),
    ]
    return {'name': 'de_cache', 'zh': '死城之谜 Cache', 'palette': pal, 'primitives': prims, 'labels': labels, 'default_yaw': -22.0}


_MAP_BUILDERS = {
    'de_mirage': _build_mirage,
    'de_inferno': _build_inferno,
    'de_dust2': _build_dust2,
    'de_nuke': _build_nuke,
    'de_vertigo': _build_vertigo,
    'de_overpass': _build_overpass,
    'de_ancient': _build_ancient,
    'de_anubis': _build_anubis,
    'de_train': _build_train,
    'de_cache': _build_cache,
}

_MODEL_CACHE: dict[str, dict] = {}


def get_map_3d_model(map_name: str | None) -> dict | None:
    m = normalize_map_name(map_name)
    if m in _MODEL_CACHE:
        return _MODEL_CACHE[m]
    builder = _MAP_BUILDERS.get(m)
    if not builder:
        return None
    model = builder()
    _MODEL_CACHE[m] = model
    return model


def list_3d_maps() -> list[tuple[str, str]]:
    out = []
    for m in MAP_ORDER:
        cfg = RADAR_CONFIG.get(m, {})
        out.append((m, cfg.get('zh', m)))
    return out


def player_radar_z(map_name: str | None, world_z: float | None, z_range: dict | None) -> float:
    """Convert real CS2 world Z coordinate into 3D radar elevation units."""
    m = normalize_map_name(map_name)
    model = get_map_3d_model(m)
    if world_z is None:
        return 14.0
    if model and model.get('dual_deck'):
        split = float(model.get('z_split', 0.0))
        return 62.0 if float(world_z) >= split else 14.0
    if z_range:
        lo = float(z_range.get('min_z', 0.0))
        hi = float(z_range.get('max_z', 100.0))
        span = max(hi - lo, 25.0)
        zn = max(0.0, min(1.0, (float(world_z) - lo) / span))
        return 10.0 + zn * 52.0
    return 14.0


# ─────────────────────────────────────────────────────────────────────────────
#  True 3D Pillow Renderer (supports 3d_model & 3d_radar fusion)
# ─────────────────────────────────────────────────────────────────────────────

def _load_font(size: int, bold: bool = False):
    from PIL import ImageFont
    sz = max(10, int(size))
    cands = (
        ['msyhbd.ttc', 'simhei.ttf', 'DejaVuSans-Bold.ttf']
        if bold else
        ['msyh.ttc', 'simhei.ttf', 'DejaVuSans.ttf']
    )
    for fp in cands:
        try:
            return ImageFont.truetype(fp, sz)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_box_3d(draw, cam: Camera3D, p: dict, base_rgb: tuple[int, int, int], sun_tint: tuple[int, int, int], alpha_mul: float = 1.0):
    u0, v0, u1, v1 = p['u0'], p['v0'], p['u1'], p['v1']
    z0, z1 = p['z0'], p['z1']
    a = max(25, min(255, int(p.get('a', 255) * alpha_mul)))

    # 8 corners: bottom (b0..b3) and top (t0..t3) in CCW order: (u0,v0), (u1,v0), (u1,v1), (u0,v1)
    b0 = cam.project(u0, v0, z0)
    b1 = cam.project(u1, v0, z0)
    b2 = cam.project(u1, v1, z0)
    b3 = cam.project(u0, v1, z0)
    t0 = cam.project(u0, v0, z1)
    t1 = cam.project(u1, v0, z1)
    t2 = cam.project(u1, v1, z1)
    t3 = cam.project(u0, v1, z1)

    edge_col = (*_shade_rgb(base_rgb, 0.42), min(255, int(a * 0.85)))
    if p.get('ol'):
        edge_col = (*_hex_to_rgb(p['ol']), min(255, a))

    # Vertical faces: North (0,-1), East (1,0), South (0,1), West (-1,0)
    sides = [
        ((0.0, -1.0), [b0, b1, t1, t0]),
        ((1.0,  0.0), [b1, b2, t2, t1]),
        ((0.0,  1.0), [b2, b3, t3, t2]),
        ((-1.0, 0.0), [b3, b0, t0, t3]),
    ]
    vis_sides = []
    for (nx, ny), pts in sides:
        if cam.is_vertical_face_visible(nx, ny):
            avg_d = sum(pt[2] for pt in pts) * 0.25
            vis_sides.append((avg_d, nx, ny, pts))
    vis_sides.sort(key=lambda item: item[0])

    for _, nx, ny, pts in vis_sides:
        sh = cam.face_shade(nx, ny, 0.0)
        col = (*_shade_rgb(base_rgb, sh, sun_tint), a)
        draw.polygon([(pt[0], pt[1]) for pt in pts], fill=col, outline=edge_col)

    # Top face (normal 0, 0, 1)
    top_sh = cam.face_shade(0.0, 0.0, 1.0)
    top_col = (*_shade_rgb(base_rgb, top_sh, sun_tint), a)
    top_poly = [(t0[0], t0[1]), (t1[0], t1[1]), (t2[0], t2[1]), (t3[0], t3[1])]
    draw.polygon(top_poly, fill=top_col, outline=edge_col)

    # Subtle architectural parapet / roof ridge line for extra 3D crispness
    if p.get('rl') and (u1 - u0) > 40 and (v1 - v0) > 40:
        ins = 10.0
        r0 = cam.project(u0 + ins, v0 + ins, z1 + 1.5)
        r1 = cam.project(u1 - ins, v0 + ins, z1 + 1.5)
        r2 = cam.project(u1 - ins, v1 - ins, z1 + 1.5)
        r3 = cam.project(u0 + ins, v1 - ins, z1 + 1.5)
        hi_col = (*_shade_rgb(base_rgb, 1.18, sun_tint), min(255, int(a * 0.72)))
        draw.line([(r0[0], r0[1]), (r1[0], r1[1]), (r2[0], r2[1]), (r3[0], r3[1]), (r0[0], r0[1])], fill=hi_col, width=1)


def _draw_plane_3d(draw, cam: Camera3D, p: dict, base_rgb: tuple[int, int, int], sun_tint: tuple[int, int, int], alpha_mul: float = 1.0):
    u0, v0, u1, v1, z = p['u0'], p['v0'], p['u1'], p['v1'], p['z']
    a = max(20, min(255, int(p.get('a', 255) * alpha_mul)))
    pts = [
        cam.project(u0, v0, z),
        cam.project(u1, v0, z),
        cam.project(u1, v1, z),
        cam.project(u0, v1, z),
    ]
    col = (*_shade_rgb(base_rgb, 1.04, sun_tint), a)
    ol = (*_hex_to_rgb(p['ol']), min(255, a + 80)) if p.get('ol') else None
    draw.polygon([(pt[0], pt[1]) for pt in pts], fill=col, outline=ol)
    if ol:
        poly_c = [(pt[0], pt[1]) for pt in pts] + [(pts[0][0], pts[0][1])]
        draw.line(poly_c, fill=ol, width=2)


def _draw_ramp_3d(draw, cam: Camera3D, p: dict, base_rgb: tuple[int, int, int], sun_tint: tuple[int, int, int], alpha_mul: float = 1.0):
    u0, v0, u1, v1 = p['u0'], p['v0'], p['u1'], p['v1']
    z0, z1 = p['z0'], p['z1']
    d = p['dir']
    a = max(25, min(255, int(p.get('a', 255) * alpha_mul)))

    # Heights of the 4 top vertices: (u0,v0), (u1,v0), (u1,v1), (u0,v1)
    if d == 'N':
        zh = [z1, z1, z0, z0]
        sn = (0.0, 0.35, 0.93)
    elif d == 'S':
        zh = [z0, z0, z1, z1]
        sn = (0.0, -0.35, 0.93)
    elif d == 'E':
        zh = [z0, z1, z1, z0]
        sn = (-0.35, 0.0, 0.93)
    else:  # 'W'
        zh = [z1, z0, z0, z1]
        sn = (0.35, 0.0, 0.93)

    bs = [cam.project(u0, v0, z0), cam.project(u1, v0, z0), cam.project(u1, v1, z0), cam.project(u0, v1, z0)]
    ts = [cam.project(u0, v0, zh[0]), cam.project(u1, v0, zh[1]), cam.project(u1, v1, zh[2]), cam.project(u0, v1, zh[3])]
    edge_col = (*_shade_rgb(base_rgb, 0.45), a)

    side_defs = [
        ((0.0, -1.0), [bs[0], bs[1], ts[1], ts[0]]),
        ((1.0,  0.0), [bs[1], bs[2], ts[2], ts[1]]),
        ((0.0,  1.0), [bs[2], bs[3], ts[3], ts[2]]),
        ((-1.0, 0.0), [bs[3], bs[0], ts[0], ts[3]]),
    ]
    for (nx, ny), pts in side_defs:
        if cam.is_vertical_face_visible(nx, ny):
            sh = cam.face_shade(nx, ny, 0.0)
            draw.polygon([(pt[0], pt[1]) for pt in pts], fill=(*_shade_rgb(base_rgb, sh, sun_tint), a), outline=edge_col)

    slope_sh = cam.face_shade(*sn)
    draw.polygon([(pt[0], pt[1]) for pt in ts], fill=(*_shade_rgb(base_rgb, slope_sh, sun_tint), a), outline=edge_col)

    # Draw subtle stair tread lines along slope
    steps = 5
    for k in range(1, steps):
        t = k / float(steps)
        if d in ('N', 'S'):
            vv = v0 + (v1 - v0) * t
            zz = (z1 + (z0 - z1) * t) if d == 'N' else (z0 + (z1 - z0) * t)
            p1 = cam.project(u0, vv, zz + 0.5)
            p2 = cam.project(u1, vv, zz + 0.5)
        else:
            uu = u0 + (u1 - u0) * t
            zz = (z0 + (z1 - z0) * t) if d == 'E' else (z1 + (z0 - z1) * t)
            p1 = cam.project(uu, v0, zz + 0.5)
            p2 = cam.project(uu, v1, zz + 0.5)
        draw.line([(p1[0], p1[1]), (p2[0], p2[1])], fill=(*_shade_rgb(base_rgb, 0.65), min(255, int(a * 0.7))), width=1)


def _draw_cyl_3d(draw, cam: Camera3D, p: dict, base_rgb: tuple[int, int, int], sun_tint: tuple[int, int, int], alpha_mul: float = 1.0):
    u, v, r = p['u'], p['v'], p['r']
    z0, z1 = p['z0'], p['z1']
    segs = int(p.get('segs', 12))
    a = max(25, min(255, int(p.get('a', 255) * alpha_mul)))

    ring_b = []
    ring_t = []
    angles = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / segs
        angles.append(ang)
        cu = u + r * math.cos(ang)
        cv = v + r * math.sin(ang)
        ring_b.append(cam.project(cu, cv, z0))
        ring_t.append(cam.project(cu, cv, z1))

    quads = []
    for i in range(segs):
        j = (i + 1) % segs
        mid_ang = (angles[i] + (angles[j] if j > 0 else 2.0 * math.pi)) * 0.5
        nx, ny = math.cos(mid_ang), math.sin(mid_ang)
        if cam.is_vertical_face_visible(nx, ny):
            pts = [ring_b[i], ring_b[j], ring_t[j], ring_t[i]]
            avg_d = sum(pt[2] for pt in pts) * 0.25
            quads.append((avg_d, nx, ny, pts))
    quads.sort(key=lambda it: it[0])

    edge_col = (*_shade_rgb(base_rgb, 0.45), min(255, int(a * 0.7)))
    for _, nx, ny, pts in quads:
        sh = cam.face_shade(nx, ny, 0.0)
        draw.polygon([(pt[0], pt[1]) for pt in pts], fill=(*_shade_rgb(base_rgb, sh, sun_tint), a))

    top_sh = cam.face_shade(0.0, 0.0, 1.0)
    draw.polygon([(pt[0], pt[1]) for pt in ring_t], fill=(*_shade_rgb(base_rgb, top_sh, sun_tint), a), outline=edge_col)


def _draw_site_beacon(draw, cam: Camera3D, p: dict, font_scale: float):
    u, v, r, z = p['u'], p['v'], p['r'], p['z']
    rgb = _hex_to_rgb(p.get('c', '#ef4444'))
    ring = []
    for i in range(16):
        ang = 2.0 * math.pi * i / 16.0
        pt = cam.project(u + r * math.cos(ang), v + r * math.sin(ang), z + 1.0)
        ring.append((pt[0], pt[1]))
    draw.polygon(ring, fill=(*rgb, 56), outline=(*rgb, 215))
    draw.line(ring + [ring[0]], fill=(*rgb, 230), width=2)


def _prim_sort_key(cam: Camera3D, p: dict) -> tuple[int, float]:
    t = p['t']
    if t in ('box', 'ramp'):
        cu = (p['u0'] + p['u1']) * 0.5
        cv = (p['v0'] + p['v1']) * 0.5
        cz = (p['z0'] + p['z1']) * 0.5
    elif t == 'plane':
        cu = (p['u0'] + p['u1']) * 0.5
        cv = (p['v0'] + p['v1']) * 0.5
        cz = p['z']
    elif t == 'cyl':
        cu, cv, cz = p['u'], p['v'], (p['z0'] + p['z1']) * 0.5
    else:
        cu, cv, cz = p['u'], p['v'], p['z']
    _, _, depth = cam.project(cu, cv, cz)
    return (int(p.get('tier', 1)), depth)


def render_3d_map_pillow(
    map_name: str | None,
    size: int,
    yaw_deg: float = -22.0,
    pitch_deg: float = 48.0,
    radar_path: Path | None = None,
    fusion_radar: bool = False,
    font_scale: float = 1.15,
    terrain_pts: list | None = None,
    z_range: dict | None = None,
    bounds: dict | None = None,
    theme: str = 'realistic',
) -> tuple[Any, bool, Camera3D]:
    """Render true 3D realistic-colored architectural map (or 3D radar fusion).

    Returns (PIL.Image RGBA, used_radar: bool, cam: Camera3D).
    """
    from PIL import Image, ImageDraw

    model = get_map_3d_model(map_name)
    cam = Camera3D(size, yaw_deg=yaw_deg, pitch_deg=pitch_deg)

    if model:
        pal = resolve_palette(model, theme)
        bg_top = _hex_to_rgb(pal['bg_top'])
        bg_bot = _hex_to_rgb(pal['bg_bot'])
        sun_tint = _hex_to_rgb(pal.get('sun_tint', '#ffe8c2'))
        slab_rgb = _hex_to_rgb(pal['slab'])
        slab_edge = _hex_to_rgb(pal['slab_edge'])
        ground_rgb = _hex_to_rgb(pal['ground'])
    else:
        pal = {}
        bg_top, bg_bot = (13, 21, 34), (8, 12, 20)
        sun_tint = (210, 232, 255)
        slab_rgb, slab_edge, ground_rgb = (36, 48, 66), (86, 114, 150), (22, 31, 44)

    # 1. Atmospheric gradient background
    img = Image.new('RGBA', (size, size), (*bg_bot, 255))
    draw = ImageDraw.Draw(img, 'RGBA')
    bands = 24
    for i in range(bands):
        t = i / float(bands - 1)
        rc = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
        gc = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
        bc = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
        y0 = int(size * i / bands)
        y1 = int(size * (i + 1) / bands) + 1
        draw.rectangle([0, y0, size, y1], fill=(rc, gc, bc, 255))

    # 2. Ground drop-shadow + 3D architectural plinth slab (52..972)
    sh_pts = [
        cam.project(45, 45, -42), cam.project(979, 45, -42),
        cam.project(979, 979, -42), cam.project(45, 979, -42),
    ]
    draw.polygon([(pt[0] + 8, pt[1] + 12) for pt in sh_pts], fill=(2, 4, 8, 175))

    slab_box = {'u0': 48.0, 'v0': 48.0, 'u1': 976.0, 'v1': 976.0, 'z0': -30.0, 'z1': 0.0, 'a': 255, 'ol': pal.get('slab_edge', '#587294')}
    _draw_box_3d(draw, cam, slab_box, slab_rgb, sun_tint, alpha_mul=1.0)

    # Top recessed base surface
    g_pts = [cam.project(60, 60, 0.5), cam.project(964, 60, 0.5), cam.project(964, 964, 0.5), cam.project(60, 964, 0.5)]
    draw.polygon([(pt[0], pt[1]) for pt in g_pts], fill=(*ground_rgb, 255))

    # Subtle architectural coordinate grid on base plate
    for step in range(128, 960, 128):
        p1, p2 = cam.project(step, 64, 0.8), cam.project(step, 960, 0.8)
        p3, p4 = cam.project(64, step, 0.8), cam.project(960, step, 0.8)
        draw.line([(p1[0], p1[1]), (p2[0], p2[1])], fill=(*slab_edge, 38), width=1)
        draw.line([(p3[0], p3[1]), (p4[0], p4[1])], fill=(*slab_edge, 38), width=1)

    # 3. Optional 3D Radar Fusion: warp official Valve 1024x1024 radar directly onto the tilted 3D floor!
    used_radar = False
    if fusion_radar and radar_path and radar_path.is_file():
        try:
            with Image.open(radar_path) as rad_im:
                rad_sq = rad_im.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
                src_corners = [(0.0, 0.0), (float(size), 0.0), (float(size), float(size)), (0.0, float(size))]
                dst_corners = [
                    cam.project(0.0, 0.0, 2.0)[:2],
                    cam.project(1024.0, 0.0, 2.0)[:2],
                    cam.project(1024.0, 1024.0, 2.0)[:2],
                    cam.project(0.0, 1024.0, 2.0)[:2],
                ]
                H_inv = _compute_homography(dst_corners, src_corners)
                warped = rad_sq.transform((size, size), Image.Transform.PERSPECTIVE, H_inv, resample=Image.Resampling.BICUBIC)
                mask = Image.new('L', (size, size), 0)
                ImageDraw.Draw(mask).polygon(dst_corners, fill=235)
                img.paste(warped, (0, 0), mask)
                draw = ImageDraw.Draw(img, 'RGBA')
                used_radar = True
        except Exception:
            used_radar = False

    # 4. Draw 3D architectural geometry (Painter's Algorithm by tier + camera depth)
    if model:
        prims = sorted(model['primitives'], key=lambda pr: _prim_sort_key(cam, pr))
        for pr in prims:
            # In radar fusion mode, skip flat floor boxes (tier 0) so official radar stays crystal clear,
            # while extruding translucent 3D walls, boxes, silos, trains, and dual-decks right above it!
            if used_radar and pr['t'] == 'box' and pr.get('tier', 1) == 0 and (pr['z1'] - pr['z0']) <= 20:
                continue
            alpha_mul = 0.56 if (used_radar and pr['t'] in ('box', 'ramp', 'cyl')) else 1.0
            c_key = pr.get('c', 'slab')
            hex_c = pal.get(c_key, c_key if str(c_key).startswith('#') else '#8899aa')
            rgb = _hex_to_rgb(hex_c)

            t = pr['t']
            if t == 'box':
                _draw_box_3d(draw, cam, pr, rgb, sun_tint, alpha_mul=alpha_mul)
            elif t == 'plane':
                _draw_plane_3d(draw, cam, pr, rgb, sun_tint, alpha_mul=alpha_mul)
            elif t == 'ramp':
                _draw_ramp_3d(draw, cam, pr, rgb, sun_tint, alpha_mul=alpha_mul)
            elif t == 'cyl':
                _draw_cyl_3d(draw, cam, pr, rgb, sun_tint, alpha_mul=alpha_mul)
            elif t == 'site':
                _draw_site_beacon(draw, cam, pr, font_scale)

        # 5. Crisp 3D callout labels
        f_site = _load_font(int(size * 0.024 * min(font_scale, 1.25)), bold=True)
        f_place = _load_font(int(size * 0.0175 * min(font_scale, 1.25)), bold=True)
        lbls = sorted(model['labels'], key=lambda lb: cam.project(lb['u'], lb['v'], lb['z'])[2])
        for lb in lbls:
            sx, sy, _ = cam.project(lb['u'], lb['v'], lb['z'])
            kind = lb.get('kind', 'place')
            font = f_site if kind == 'site' else f_place
            txt = lb['text']
            bb = draw.textbbox((0, 0), txt, font=font)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            px, py = sx - tw * 0.5, sy - th * 0.5
            if kind == 'site':
                bg_c = (153, 27, 27, 220)
                ol_c = (252, 165, 165, 235)
                fg_c = (255, 241, 242, 255)
            elif kind == 'spawn':
                bg_c = (15, 23, 42, 200)
                ol_c = (100, 116, 139, 190)
                fg_c = (203, 213, 225, 245)
            else:
                bg_c = (12, 18, 28, 185)
                ol_c = (*slab_edge, 145)
                fg_c = (241, 245, 249, 235)
            pad_x = 6 if kind == 'site' else 4
            pad_y = 3 if kind == 'site' else 2
            draw.rounded_rectangle(
                [px - pad_x, py - pad_y, px + tw + pad_x, py + th + pad_y],
                radius=5, fill=bg_c, outline=ol_c, width=1,
            )
            draw.text((sx, sy), txt, fill=fg_c, font=font, anchor='mm')

    elif terrain_pts and bounds:
        # Fallback for custom/workshop maps: extrude 3D voxel columns from demo terrain_points
        min_x, max_x = bounds['min_x'], bounds['max_x']
        min_y, max_y = bounds['min_y'], bounds['max_y']
        span = max(max_x - min_x, max_y - min_y, 1.0)
        lo_z = (z_range or {}).get('min_z', 0.0)
        hi_z = (z_range or {}).get('max_z', 100.0)
        z_span = max(hi_z - lo_z, 25.0)
        cols = []
        for tp in terrain_pts[:900]:
            u = 96.0 + ((tp[0] - min_x) / span) * 832.0
            v = 96.0 + ((max_y - tp[1]) / span) * 832.0
            zn = max(0.0, min(1.0, (tp[2] - lo_z) / z_span))
            h = 8.0 + zn * 54.0
            rgb = (int(66 + zn * 72), int(84 + zn * 68), int(108 + zn * 52))
            cols.append((cam.project(u, v, h * 0.5)[2], u, v, h, rgb))
        cols.sort(key=lambda x: x[0])
        for _, u, v, h, rgb in cols:
            _draw_box_3d(draw, cam, {'u0': u - 14, 'v0': v - 14, 'u1': u + 14, 'v1': v + 14, 'z0': 0.0, 'z1': h, 'a': 235}, rgb, sun_tint)

    # 6. Subtle compass / north arrow badge in bottom-right corner
    cx_c, cy_c = size - 42, size - 42
    draw.ellipse([cx_c - 22, cy_c - 22, cx_c + 22, cy_c + 22], fill=(10, 15, 24, 195), outline=(100, 116, 139, 170), width=1)
    yr = math.radians(cam.yaw_deg)
    nx_a = cx_c + math.sin(yr) * 14
    ny_a = cy_c - math.cos(yr) * 14
    draw.line([(cx_c, cy_c), (nx_a, ny_a)], fill=(248, 113, 113, 255), width=2)
    f_comp = _load_font(11, bold=True)
    draw.text((cx_c, cy_c + 12), f"{int(cam.yaw_deg) % 360}°", fill=(148, 163, 184, 230), font=f_comp, anchor='mm')

    return img, used_radar, cam


def export_map_3d_dict(map_name: str | None) -> dict | None:
    """Return JSON-serializable 3D map geometry (with dual palettes) for interactive browser HTML report."""
    model = get_map_3d_model(map_name)
    if not model:
        return None
    out = dict(model)
    out['palette_tactical'] = build_tactical_palette(model['palette'])
    return out
