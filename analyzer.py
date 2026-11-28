"""Evidence-first CS2 demo analytics. No fictional actions or invented round judgments."""
from __future__ import annotations
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EVENTS = ("player_death", "player_hurt", "round_end", "bomb_planted", "bomb_defused")


def rows(df):
    if df is None or getattr(df, 'empty', True):
        return []
    return df.where(df.notna(), None).to_dict('records')


def col(r, *names):
    for name in names:
        if name in r and r[name] is not None and str(r[name]) != '':
            return r[name]
    return None


def key(value):
    return str(value).strip() if value is not None else ''


def actor(r, prefix):
    if prefix == 'victim':
        return key(col(r, 'user_steamid', 'victim_steamid', 'steamid', 'user_name', 'victim_name'))
    return key(col(r, prefix + '_steamid', prefix + '_name'))


def actor_name(r, prefix):
    if prefix == 'victim':
        return key(col(r, 'user_name', 'victim_name', 'name', 'user_steamid'))
    return key(col(r, prefix + '_name', prefix + '_steamid'))


def round_id(r):
    return col(r, 'total_rounds_played', 'round', 'round_num', 'round_number')


def tick(r):
    v = col(r, 'tick', 'game_tick')
    try:
        return int(v)
    except (ValueError, TypeError):
        return None


def to_int(v, default=0):
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return default


def truthy(v):
    return str(v).lower() in ('1', 'true', 'yes') if not isinstance(v, bool) else v


def load_demo(path, progress=lambda text: None):
    from demoparser2 import DemoParser
    p = Path(path)
    if p.suffix.lower() != '.dem':
        raise ValueError('请选择 .dem 文件。压缩包请先解压。')
    if not p.is_file():
        raise FileNotFoundError(path)
    progress('正在读取 Demo ...')
    parser = DemoParser(str(p))
    data = {}
    problems = {}
    for event in EVENTS:
        try:
            progress('解析事件: ' + event)
            df = parser.parse_event(event, other=['total_rounds_played'])
            data[event] = rows(df)
        except Exception:
            try:
                df = parser.parse_event(event)
                data[event] = rows(df)
            except Exception as e2:
                data[event] = []
                problems[event] = str(e2)
    if not data['player_death']:
        raise ValueError('无法读取击杀事件。Demo 可能为空、损坏或不兼容当前 demoparser2 版本。')
    return data, problems


def players_from_data(data):
    unique = {}
    for r in data.get('player_death', []):
        for role in ('victim', 'attacker'):
            ident, name = actor(r, role), actor_name(r, role)
            if ident and ident not in ('0', 'None'):
                unique[ident] = name or ident
    return sorted(unique.items(), key=lambda x: x[1].lower())
