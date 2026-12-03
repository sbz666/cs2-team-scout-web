"""Per-map CS2 NavMesh last_place_name -> macro zone (A / Mid / B / Spawn) mapper."""
from __future__ import annotations


def _norm(s: str | None) -> str:
    if not s:
        return ''
    return ''.join(ch for ch in str(s).lower() if ch.isalnum())


def normalize_map_name(raw: str | None) -> str:
    if not raw:
        return 'unknown'
    s = str(raw).strip().lower().replace('\\', '/').split('/')[-1]
    if s.endswith('.bsp'):
        s = s[:-4]
    return s


MAP_ZONES: dict[str, dict[str, str]] = {
    'de_mirage': {
        'bombsitea': 'A', 'palace': 'A', 'palacealley': 'A', 'palaceinterior': 'A',
        'aramp': 'A', 'ramp': 'A', 'tetris': 'A', 'stairs': 'A', 'astairs': 'A', 'jungle': 'A',
        'ticket': 'A', 'ticketbooth': 'A', 'scaffolding': 'A', 'balcony': 'A',
        'triple': 'A', 'firebox': 'A', 'sandwich': 'A', 'underbalcony': 'A',
        'ashort': 'A', 'amain': 'A', 'defaulta': 'A', 'default': 'A',
        'ctstairs': 'A', 'a': 'A', 'sitea': 'A', 'asite': 'A',
        'middle': 'Mid', 'mid': 'Mid', 'topofmid': 'Mid', 'topmid': 'Mid',
        'catwalk': 'Mid', 'short': 'Mid', 'window': 'Mid', 'snipersnest': 'Mid',
        'snipernest': 'Mid', 'underpass': 'Mid', 'connector': 'Mid', 'ladder': 'Mid',
        'ladderroom': 'Mid', 'chair': 'Mid', 'boxes': 'Mid', 'tramp': 'Mid',
        'midbox': 'Mid', 'xbox': 'Mid', 'middoors': 'Mid', 'tv': 'Mid',
        'bombsiteb': 'B', 'apartments': 'B', 'bapps': 'B', 'bshort': 'B',
        'market': 'B', 'kitchen': 'B', 'shop': 'B', 'backalley': 'B', 'talley': 'B',
        'truck': 'B', 'van': 'B', 'bench': 'B', 'balley': 'B', 'house': 'B',
        'sidealley': 'B', 'bmain': 'B', 'edward': 'B', 'forest': 'B',
        'backsite': 'B', 'bsite': 'B', 'defaultb': 'B', 'b': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_inferno': {
        'bombsitea': 'A', 'apartments': 'A', 'balcony': 'A', 'pit': 'A',
        'graveyard': 'A', 'library': 'A', 'arch': 'A', 'archside': 'A',
        'quad': 'A', 'longa': 'A', 'shorta': 'A', 'boiler': 'A', 'bridge': 'A',
        'hay': 'A', 'moto': 'A', 'porch': 'A', 'patio': 'A', 'upstairs': 'A',
        'hallway': 'A', 'kitchen': 'A', 'bedroom': 'A', 'a1': 'A', 'a2': 'A',
        'sidealley': 'A', 'truck': 'A', 'lane': 'A',
        'middle': 'Mid', 'mid': 'Mid', 'topofmid': 'Mid', 'secondmid': 'Mid',
        'altmid': 'Mid', 'underpass': 'Mid', 'tstairs': 'Mid', 'tramp': 'Mid',
        'mexico': 'Mid', 'house': 'Mid',
        'bombsiteb': 'B', 'banana': 'B', 'logs': 'B', 'car': 'B', 'coffins': 'B',
        'ruins': 'B', 'construction': 'B', 'church': 'B', 'garden': 'B',
        'newbox': 'B', 'dark': 'B', 'fountain': 'B', 'pool': 'B', 'oranges': 'B',
        'tree': 'B', 'sandbags': 'B', 'wall': 'B', 'b': 'B', 'ct': 'B',
        'well': 'B', 'spools': 'B', 'firstorange': 'B', 'secondorange': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_dust2': {
        'bombsitea': 'A', 'longa': 'A', 'longdoors': 'A', 'short': 'A',
        'catwalk': 'A', 'ashort': 'A', 'aramp': 'A', 'pit': 'A', 'goose': 'A',
        'extendeda': 'A', 'outsidelong': 'A', 'blue': 'A', 'sidealley': 'A',
        'shortstairs': 'A', 'elevator': 'A', 'car': 'A', 'along': 'A', 'ramp': 'A',
        'middle': 'Mid', 'mid': 'Mid', 'topofmid': 'Mid', 'middoors': 'Mid',
        'lowertunnel': 'Mid', 'xbox': 'Mid', 'suicide': 'Mid', 'palm': 'Mid',
        'ctmid': 'Mid', 'midslope': 'Mid',
        'bombsiteb': 'B', 'uppertunnel': 'B', 'bdoors': 'B', 'hole': 'B',
        'window': 'B', 'backplat': 'B', 'fence': 'B', 'outsidetunnel': 'B',
        'tunnels': 'B', 'btunnels': 'B', 'closet': 'B', 'scaffolding': 'B',
        'platform': 'B', 'bplat': 'B', 'tunnelstairs': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_ancient': {
        'bombsitea': 'A', 'amain': 'A', 'aramp': 'A', 'donut': 'A', 'temple': 'A',
        'alley': 'A', 'main': 'A', 'bigbox': 'A', 'triple': 'A', 'aplat': 'A',
        'ahall': 'A', 'sidehall': 'A', 'ruinsa': 'A', 'asite': 'A',
        'middle': 'Mid', 'mid': 'Mid', 'topofmid': 'Mid', 'elbow': 'Mid',
        'house': 'Mid', 'redroom': 'Mid', 'cubby': 'Mid', 'middoors': 'Mid',
        'midhall': 'Mid', 'courtyard': 'Mid',
        'bombsiteb': 'B', 'cave': 'B', 'bmain': 'B', 'bramp': 'B', 'lane': 'B',
        'longb': 'B', 'shortb': 'B', 'backalley': 'B', 'tunnels': 'B', 'water': 'B',
        'construction': 'B', 'bdoors': 'B', 'pillar': 'B', 'ramp': 'B', 'cheetah': 'B',
        'jaguar': 'B', 'ruins': 'B', 'bsite': 'B', 'catwalk': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_anubis': {
        'bombsitea': 'A', 'amain': 'A', 'aramp': 'A', 'walkway': 'A', 'heaven': 'A',
        'camera': 'A', 'plateau': 'A', 'pillar': 'A', 'sniper': 'A', 'asite': 'A',
        'aconnector': 'A', 'fountain': 'A',
        'middle': 'Mid', 'mid': 'Mid', 'bridge': 'Mid', 'canal': 'Mid', 'water': 'Mid',
        'boat': 'Mid', 'middoors': 'Mid', 'doubledoors': 'Mid', 'connector': 'Mid',
        'underpass': 'Mid', 'alley': 'Mid', 'topofmid': 'Mid',
        'bombsiteb': 'B', 'bmain': 'B', 'ruins': 'B', 'street': 'B', 'palace': 'B',
        'temple': 'B', 'cave': 'B', 'backsite': 'B', 'ebox': 'B', 'bsite': 'B',
        'bconnector': 'B', 'outsideb': 'B', 'stairs': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_nuke': {
        'bombsitea': 'A', 'lobby': 'A', 'squeaky': 'A', 'hut': 'A', 'heaven': 'A',
        'rafters': 'A', 'main': 'A', 'mini': 'A', 'trophy': 'A', 'radio': 'A',
        'hell': 'A', 'lockers': 'A', 'roof': 'A', 'asite': 'A', 'mustang': 'A',
        'outside': 'Mid', 'yard': 'Mid', 'silo': 'Mid', 'secret': 'Mid',
        'garage': 'Mid', 'red': 'Mid', 'blue': 'Mid', 'toutside': 'Mid',
        'catwalk': 'Mid', 'marshmallows': 'Mid', 'creditcard': 'Mid', 'middle': 'Mid',
        'bombsiteb': 'B', 'ramp': 'B', 'ramproom': 'B', 'control': 'B',
        'controlroom': 'B', 'dark': 'B', 'decon': 'B', 'tunnels': 'B', 'vents': 'B',
        'backvents': 'B', 'observation': 'B', 'window': 'B', 'toxic': 'B',
        'singledoor': 'B', 'doubledoors': 'B', 'admin': 'B', 'bsite': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_overpass': {
        'bombsitea': 'A', 'longa': 'A', 'bathrooms': 'A', 'toilets': 'A',
        'party': 'A', 'fountain': 'A', 'playground': 'A', 'bank': 'A', 'truck': 'A',
        'dice': 'A', 'flowers': 'A', 'upperpark': 'A', 'park': 'A', 'divider': 'A',
        'long': 'A', 'balloon': 'A', 'picnic': 'A', 'asite': 'A', 'restrooms': 'A',
        'connector': 'Mid', 'middle': 'Mid', 'mid': 'Mid', 'underpass': 'Mid',
        'alley': 'Mid', 'tstairs': 'Mid', 'stairs': 'Mid', 'canal': 'Mid',
        'bombsiteb': 'B', 'monster': 'B', 'tunnels': 'B', 'short': 'B',
        'bshort': 'B', 'water': 'B', 'construction': 'B', 'heaven': 'B',
        'pillar': 'B', 'bridge': 'B', 'track': 'B', 'sandbags': 'B', 'barrels': 'B',
        'graffiti': 'B', 'abc': 'B', 'toxic': 'B', 'pit': 'B', 'sniper': 'B',
        'bsite': 'B', 'sewers': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_vertigo': {
        'bombsitea': 'A', 'aramp': 'A', 'ramp': 'A', 'short': 'A', 'scaffold': 'A',
        'scaffolding': 'A', 'sidewalk': 'A', 'sandbags': 'A', 'crane': 'A',
        'heaven': 'A', 'yellow': 'A', 'astairs': 'A', 'bridge': 'A', 'gap': 'A',
        'topoframp': 'A', 'bottomoframp': 'A', 'asite': 'A', 'headshot': 'A',
        'middle': 'Mid', 'mid': 'Mid', 'elevator': 'Mid', 'elevatorroom': 'Mid',
        'boost': 'Mid', 'tstairs': 'Mid', 'connector': 'Mid', 'window': 'Mid',
        'bombsiteb': 'B', 'bstairs': 'B', 'stairs': 'B', 'backofb': 'B',
        'generator': 'B', 'quad': 'B', 'default': 'B', 'electric': 'B',
        'white': 'B', 'catwalk': 'B', 'tunnels': 'B', 'underpass': 'B', 'bsite': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
    'de_train': {
        'bombsitea': 'A', 'amain': 'A', 'tmain': 'A', 'ivy': 'A', 'oldbomb': 'A',
        'alley': 'A', 'sandwich': 'A', 'electrical': 'A', 'olof': 'A', 'red': 'A',
        'green': 'A', 'yellow': 'A', 'blue': 'A', 'hell': 'A', 'heaven': 'A',
        'backalley': 'A', 'a1': 'A', 'a2': 'A', 'a3': 'A', 'pigeons': 'A', 'asite': 'A',
        'connector': 'Mid', 'zconnector': 'Mid', 'popdog': 'Mid', 'ladder': 'Mid',
        'middle': 'Mid', 'mid': 'Mid', 'yard': 'Mid',
        'bombsiteb': 'B', 'upperb': 'B', 'lowerb': 'B', 'bhalls': 'B', 'halls': 'B',
        'oil': 'B', 'ramp': 'B', 'bramp': 'B', 'tunnels': 'B', 'bsite': 'B',
        'bupper': 'B', 'blower': 'B', 'brownhalls': 'B', 'catwalk': 'B',
        'tspawn': 'Spawn', 'ctspawn': 'Spawn', 'spawn': 'Spawn',
    },
}


def classify_place(map_name: str | None, place_name: str | None) -> str:
    """Return one of: 'A', 'Mid', 'B', 'Spawn', 'Unknown'."""
    norm_place = _norm(place_name)
    if not norm_place:
        return 'Unknown'

    m = normalize_map_name(map_name)
    table = MAP_ZONES.get(m)
    if table:
        if norm_place in table:
            return table[norm_place]
        candidates = [
            (len(k), zone)
            for k, zone in table.items()
            if len(k) >= 4 and (k in norm_place or norm_place in k)
        ]
        if candidates:
            best_len = max(length for length, _ in candidates)
            best_zones = {zone for length, zone in candidates if length == best_len}
            if len(best_zones) == 1:
                return best_zones.pop()

    if 'spawn' in norm_place:
        return 'Spawn'
    if 'bombsitea' in norm_place or norm_place in ('asite', 'a', 'sitea'):
        return 'A'
    if 'bombsiteb' in norm_place or norm_place in ('bsite', 'b', 'siteb'):
        return 'B'
    return 'Unknown'


def infer_plant_site(map_name: str | None, place_name: str | None, raw_site: object = None) -> str | None:
    """Resolve bomb plant site ('A' or 'B') using place_name first, never broken hardcoded entity IDs."""
    p = _norm(place_name)
    if 'bombsitea' in p or p in ('asite', 'sitea', 'a'):
        return 'A'
    if 'bombsiteb' in p or p in ('bsite', 'siteb', 'b'):
        return 'B'

    if raw_site is not None:
        s = _norm(str(raw_site))
        if s in ('a', 'bombsitea', 'sitea'):
            return 'A'
        if s in ('b', 'bombsiteb', 'siteb'):
            return 'B'

    z = classify_place(map_name, place_name)
    if z in ('A', 'B'):
        return z
    return None


# Official CS2 Valve overview calibration (1024x1024 radar pixel space):
# px = (world_x - pos_x) / scale
# py = (pos_y - world_y) / scale
RADAR_CONFIG: dict[str, dict] = {
    'de_mirage':   {'pos_x': -3230.0, 'pos_y': 1713.0, 'scale': 5.0,      'file': 'de_mirage_radar_psd.png',   'zh': '荒漠迷城 Mirage'},
    'de_inferno':  {'pos_x': -2087.0, 'pos_y': 3870.0, 'scale': 4.9,      'file': 'de_inferno_radar_psd.png',  'zh': '炼狱小镇 Inferno'},
    'de_dust2':    {'pos_x': -2476.0, 'pos_y': 3239.0, 'scale': 4.4,      'file': 'de_dust2_radar_psd.png',    'zh': '炙热沙城2 Dust2'},
    'de_ancient':  {'pos_x': -2953.0, 'pos_y': 2164.0, 'scale': 5.0,      'file': 'de_ancient_radar_psd.png',  'zh': '远古遗迹 Ancient'},
    'de_anubis':   {'pos_x': -2796.0, 'pos_y': 3328.0, 'scale': 5.22,     'file': 'de_anubis_radar_psd.png',   'zh': '阿努比斯 Anubis'},
    'de_nuke':     {'pos_x': -3453.0, 'pos_y': 2887.0, 'scale': 7.0,      'file': 'de_nuke_radar_psd.png',     'zh': '核子危机 Nuke'},
    'de_overpass': {'pos_x': -4831.0, 'pos_y': 1781.0, 'scale': 5.2,      'file': 'de_overpass_radar_psd.png', 'zh': '死亡游乐园 Overpass'},
    'de_vertigo':  {'pos_x': -3168.0, 'pos_y': 1762.0, 'scale': 4.0,      'file': 'de_vertigo_radar_psd.png',  'zh': '陨命大厦 Vertigo'},
    'de_train':    {'pos_x': -2308.0, 'pos_y': 2078.0, 'scale': 4.082077, 'file': 'de_train_radar_psd.png',    'zh': '列车停放站 Train'},
    'de_cbble':    {'pos_x': -3615.0, 'pos_y': 2712.0, 'scale': 4.724792, 'file': 'de_cbble_radar_psd.png', 'zh': '古堡激战 Cobblestone'},
    'de_cache':    {'pos_x': -2000.0, 'pos_y': 3250.0, 'scale': 5.5,      'file': 'de_cache_radar_psd.png',    'zh': '死城之谜 Cache'},
}


def get_radar_config(map_name: str | None) -> dict | None:
    return RADAR_CONFIG.get(normalize_map_name(map_name))


PLACE_ZH: dict[str, str] = {
    'bombsitea': 'A包点', 'asite': 'A包点',
    'bombsiteb': 'B包点', 'bsite': 'B包点',
    'middle': '中路', 'mid': '中路', 'topofmid': '中路远点', 'topmid': '中路远点',
    'tspawn': 'T匪家', 'ctspawn': 'CT警家',
    'palace': 'A二楼/宫殿', 'palacealley': '宫殿', 'palaceinterior': '宫殿',
    'aramp': 'A坡', 'ramp': '斜坡', 'jungle': '跳台/拱门', 'stairs': 'A楼梯',
    'connector': '连接', 'window': 'VIP窗口', 'snipersnest': 'VIP窗口', 'snipernest': 'VIP窗口',
    'catwalk': '小道', 'short': '小道', 'underpass': '下水道', 'ladder': '梯子房',
    'apartments': 'B二楼', 'bapps': 'B二楼', 'market': '超市', 'kitchen': '厨房', 'van': '白车',
    'banana': '香蕉道', 'pit': '大坑', 'library': '书房', 'arch': '拱门', 'boiler': '锅炉房',
    'secondmid': '侧道', 'altmid': '侧道', 'coffins': '棺材', 'ruins': '教堂', 'church': '教堂',
    'longa': 'A大', 'longdoors': 'A门', 'ashort': 'A小', 'uppertunnel': 'B洞上层',
    'lowertunnel': 'B洞下层', 'middoors': '中门', 'goose': '鹅位', 'xbox': 'X箱',
    'donut': '甜甜圈', 'cave': '黑屋', 'temple': '神庙', 'amain': 'A厅', 'bmain': 'B厅',
    'canal': '水下', 'water': '水下', 'bridge': '桥上', 'heaven': '天堂/高台',
    'outside': '外场', 'lobby': '大厅', 'hut': '铁门房', 'squeaky': '铁门', 'secret': 'K1密道',
    'monster': '工地长管', 'bathrooms': '厕所', 'toilets': '厕所', 'playground': '游乐场',
    'party': '气球', 'bank': '银行', 'construction': '工地', 'ivy': '绿通', 'popdog': '梯子',
}


def place_label_zh(place_name: str | None) -> str:
    if not place_name:
        return ''
    n = _norm(place_name)
    if n in PLACE_ZH:
        return PLACE_ZH[n]
    for k, zh in PLACE_ZH.items():
        if len(k) >= 4 and k in n:
            return zh
    return str(place_name).strip()[:12]


def radar_image_urls(filename_or_map: str, map_name: str | None = None) -> list[str]:
    """Return prioritized official 1024x1024 Valve CS2 radar URLs across multiple repos & CDNs."""
    m = normalize_map_name(map_name or filename_or_map.replace('_radar_psd.png', '').replace('_radar.png', ''))
    cfg = RADAR_CONFIG.get(m)
    fname = cfg['file'] if cfg else filename_or_map

    cdns = [
        'https://gcore.jsdelivr.net/gh',
        'https://fastly.jsdelivr.net/gh',
        'https://testingcf.jsdelivr.net/gh',
        'https://cdn.jsdelivr.net/gh',
    ]
    repo_paths = [
        # akiver/cs-demo-manager: official Valve CS2 1024x1024 3D-shaded radar renders
        f'akiver/cs-demo-manager@main/static/images/maps/cs2/{m}/radar.png',
        # awpy: official Valve CS2 radar PNGs
        f'pnxenopoulos/awpy@main/awpy/data/map/{m}.png',
        # MurkyYT/cs2-map-icons: official radar psd exports
        f'MurkyYT/cs2-map-icons@main/images/radars/{fname}',
        f'MurkyYT/cs2-map-icons@main/images/radars/{m}_radar.png',
    ]
    urls: list[str] = []
    for rp in repo_paths:
        for cdn in cdns:
            urls.append(f'{cdn}/{rp}')
    # Direct GitHub raw fallbacks
    urls.extend([
        f'https://raw.githubusercontent.com/akiver/cs-demo-manager/main/static/images/maps/cs2/{m}/radar.png',
        f'https://raw.githubusercontent.com/pnxenopoulos/awpy/main/awpy/data/map/{m}.png',
        f'https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/images/radars/{fname}',
    ])
    return urls
