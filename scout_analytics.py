"""Evidence-backed team metrics derived only from parsed round data."""
from __future__ import annotations

from collections import Counter, defaultdict
from math import hypot

ZONE_ORDER = ('A', 'Mid', 'B')
SAMPLE_SECONDS = (0, 5, 10, 15, 20, 30)
ECONOMY_TYPES = ('pistol', 'eco', 'force', 'half', 'full', 'unknown')
TRADE_WINDOW_SECONDS = 5.0
ISOLATION_DISTANCE = 1400.0


def _known_counts(players: list[dict]) -> dict[str, int]:
    counts = Counter(p.get('zone', 'Unknown') for p in players)
    return {
        'A': counts.get('A', 0),
        'Mid': counts.get('Mid', 0),
        'B': counts.get('B', 0),
        'Unknown': sum(v for k, v in counts.items() if k not in ZONE_ORDER),
    }


def _direction(counts: dict[str, int]) -> str:
    if sum(counts.get(z, 0) for z in ZONE_ORDER) < 3:
        return 'unknown'
    leader = max(ZONE_ORDER, key=lambda z: counts.get(z, 0))
    if counts[leader] >= 3 and sum(counts[z] for z in ZONE_ORDER if z != leader) < counts[leader]:
        return leader
    return 'spread'


def _snapshot(side_data: dict, second: int) -> list[dict] | None:
    moment = next(
        (m for m in side_data.get('timeline', []) if m.get('sec') == second),
        None,
    )
    return moment.get('players', []) if moment is not None else None


def _formation(players: list[dict] | None) -> str | None:
    if not players:
        return None
    counts = _known_counts(players)
    if sum(counts[z] for z in ZONE_ORDER) < 3:
        return None
    return (
        f"{counts['A']}A-{counts['Mid']}Mid-{counts['B']}B"
        + (f"-{counts['Unknown']}?" if counts['Unknown'] else '')
    )


def _spacing(players: list[dict] | None) -> dict | None:
    positioned = [p for p in (players or []) if p.get('xy') and len(p['xy']) >= 2]
    if len(positioned) < 2:
        return None
    nearest = []
    nearest_by_player = []
    for i, player in enumerate(positioned):
        distances = [
            hypot(player['xy'][0] - other['xy'][0], player['xy'][1] - other['xy'][1])
            for j, other in enumerate(positioned)
            if j != i
        ]
        value = min(distances)
        nearest.append(value)
        nearest_by_player.append({
            'player': player.get('name') or player.get('steamid') or 'Unknown',
            'nearest_teammate_distance': round(value, 1),
            'isolated_candidate': value >= ISOLATION_DISTANCE,
        })
    return {
        'players': len(positioned),
        'mean_nearest_distance': round(sum(nearest) / len(nearest), 1),
        'isolated_candidates': sum(d >= ISOLATION_DISTANCE for d in nearest),
        'nearest_by_player': nearest_by_player,
    }


def build_team_round_evidence(parsed: dict, team_id: str) -> list[dict]:
    """Create one evidence row per attributed team-round; omit unassigned rounds."""
    out = []
    demo = str(parsed.get('demo_file', ''))
    for round_data in parsed.get('rounds', []):
        side = next(
            (
                side_name
                for side_name in ('CT', 'T')
                if round_data.get(f'{side_name.lower()}_team_id') == team_id
            ),
            None,
        )
        if side is None:
            continue

        side_data = round_data['sides'][side]
        snapshots = {
            sec: _snapshot(side_data, sec)
            for sec in SAMPLE_SECONDS
        }
        distributions = {
            str(sec): _known_counts(players)
            for sec, players in snapshots.items()
            if players is not None
        }
        directions = {
            sec: _direction(counts)
            for sec, counts in distributions.items()
        }
        formation_sec = next(
            (sec for sec in (15, 10, 20) if snapshots.get(sec) is not None),
            None,
        )
        formation = _formation(snapshots[formation_sec]) if formation_sec is not None else None
        movement = []
        if side == 'CT':
            for start_sec, end_sec in ((5, 10), (10, 15), (15, 20), (20, 30)):
                starts = {
                    p.get('steamid') or p.get('name'): p
                    for p in (snapshots.get(start_sec) or [])
                    if p.get('xy') and (p.get('steamid') or p.get('name'))
                }
                ends = {
                    p.get('steamid') or p.get('name'): p
                    for p in (snapshots.get(end_sec) or [])
                    if p.get('xy') and (p.get('steamid') or p.get('name'))
                }
                for player_id in sorted(starts.keys() & ends.keys()):
                    before, after = starts[player_id], ends[player_id]
                    displacement = hypot(
                        after['xy'][0] - before['xy'][0],
                        after['xy'][1] - before['xy'][1],
                    )
                    movement.append({
                        'player': after.get('name') or before.get('name') or player_id,
                        'from_second': start_sec,
                        'to_second': end_sec,
                        'distance': round(displacement, 1),
                        'zone_changed': before.get('zone') != after.get('zone'),
                    })

        plants = sorted(round_data.get('plants', []), key=lambda p: p.get('tick') or 0)
        known_plants = [p.get('site') for p in plants if p.get('site') in ('A', 'B')]
        start_counts = {
            round_data.get(f'{side_name.lower()}_team_id'): len(_snapshot(round_data['sides'][side_name], 0) or [])
            for side_name in ('CT', 'T')
            if round_data.get(f'{side_name.lower()}_team_id')
        }
        kills = sorted(round_data.get('kills', []), key=lambda k: k.get('tick') or 0)
        first_kill = kills[0] if kills else None

        rush_second = None
        split_second = None
        if side == 'T':
            for sec in (5, 10):
                counts = distributions.get(str(sec))
                if counts and max(counts[z] for z in ZONE_ORDER) >= 4:
                    rush_second = sec
                    break
            for sec in (15, 20):
                counts = distributions.get(str(sec))
                if counts and sum(counts[z] >= 2 for z in ZONE_ORDER) >= 2:
                    split_second = sec
                    break

        utility = []
        for event in round_data.get('utility', []):
            if event.get('team_id') != team_id:
                continue
            event_type = event.get('type', '')
            if 'smoke' in event_type:
                kind = 'smoke'
            elif 'flash' in event_type:
                kind = 'flash'
            elif 'hegrenade' in event_type:
                kind = 'he'
            elif 'molo' in event_type or 'inferno' in event_type:
                kind = 'fire'
            else:
                kind = 'unknown'
            utility.append({
                'kind': kind,
                'zone': event.get('zone') or 'Unknown',
                'elapsed_s': event.get('elapsed_s'),
                'tick': event.get('tick'),
                'place': event.get('place'),
            })
        damage = [
            hit for hit in round_data.get('damage', [])
            if hit.get('attacker_team_id') == team_id or hit.get('victim_team_id') == team_id
        ]
        blinds = [
            blind for blind in round_data.get('blinds', [])
            if blind.get('attacker_team_id') == team_id or blind.get('victim_team_id') == team_id
        ]
        winner_team_id = round_data.get('winner_team_id')
        out.append({
            'demo': demo,
            'round': round_data.get('round'),
            'half': round_data.get('half', '未知'),
            'side': side,
            'economy': side_data.get('economy', 'unknown'),
            'team_id': team_id,
            'ct_team_id': round_data.get('ct_team_id'),
            't_team_id': round_data.get('t_team_id'),
            'start_counts': start_counts,
            'won': winner_team_id == team_id if winner_team_id else None,
            'winner_known': winner_team_id is not None,
            'team_assignment_source': round_data.get('team_assignment_source', 'unknown'),
            'samples': distributions,
            'directions': directions,
            'opening_direction_15s': directions.get('15', 'unknown'),
            'formation': formation,
            'formation_second': formation_sec,
            'plant_sites': known_plants,
            'rush_candidate_second': rush_second,
            'split_candidate_second': split_second,
            'observed_movement': movement,
            'first_kill_team_id': (
                first_kill.get('attacker_team_id') if first_kill else None
            ),
            'first_death_team_id': (
                first_kill.get('victim_team_id') if first_kill else None
            ),
            'kills': kills,
            'utility': utility,
            'damage': damage,
            'blinds': blinds,
            'spacing_15s': _spacing(snapshots.get(15)),
            'round_end_tick': round_data.get('round_end_tick'),
            'ticks_per_sec': round_data.get('ticks_per_sec', 64),
        })
    return out


def _rate(wins: int, samples: int) -> dict:
    return {
        'wins': wins,
        'samples': samples,
        'rate': round(wins / samples, 4) if samples else None,
    }


def summarize_team_evidence(evidence_rounds: list[dict]) -> dict:
    """Calculate rates with explicit denominators and evidence references."""
    side_metrics = {}
    economy_metrics = {}
    site_metrics = {}
    formations = Counter()
    formation_wins = Counter()
    formation_rounds = defaultdict(list)
    economy_round_refs = defaultdict(list)
    movement_refs = []
    directions = Counter()
    direction_rounds = defaultdict(list)
    route_patterns = Counter()
    route_rounds = defaultdict(list)
    rush_rounds = []
    split_rounds = []
    zone_presence = Counter()
    zone_presence_refs = defaultdict(list)
    utility_types = Counter()
    utility_zones = Counter()
    utility_times = Counter()
    damage_total = 0
    damage_samples = 0
    damage_refs = []
    blind_events = 0
    blind_durations = []
    blind_refs = []
    death_zones = Counter()
    death_zone_rounds = defaultdict(list)
    first_death_zones = Counter()

    for side in ('T', 'CT'):
        selected = [r for r in evidence_rounds if r['side'] == side]
        completed = [r for r in selected if r['won'] is not None]
        side_metrics[side] = _rate(
            sum(bool(r['won']) for r in completed),
            len(completed),
        )

        for economy in ECONOMY_TYPES:
            econ_rounds = [r for r in completed if r['economy'] == economy]
            economy_metrics[f'{side}_{economy}'] = _rate(
                sum(bool(r['won']) for r in econ_rounds),
                len(econ_rounds),
            )
            economy_round_refs[f'{side}_{economy}'] = [
                f"{r['demo']} R{r['round']}" for r in econ_rounds
            ]

        if side == 'T':
            for r in selected:
                direction = r.get('opening_direction_15s', 'unknown')
                if direction in ('A', 'B', 'Mid'):
                    directions[direction] += 1
                    direction_rounds[direction].append(f"{r['demo']} R{r['round']}")
                route = [
                    r.get('directions', {}).get(str(sec), 'unknown')
                    for sec in (5, 10, 15, 20, 30)
                ]
                route = [zone for zone in route if zone in ZONE_ORDER]
                route = [
                    zone for idx, zone in enumerate(route)
                    if zone in ZONE_ORDER and (idx == 0 or zone != route[idx - 1])
                ]
                if len(route) >= 2:
                    route_key = ' → '.join(route)
                    route_patterns[route_key] += 1
                    route_rounds[route_key].append(f"{r['demo']} R{r['round']}")
                if r.get('rush_candidate_second') is not None:
                    rush_rounds.append({
                        'demo': r['demo'],
                        'round': r['round'],
                        'second': r['rush_candidate_second'],
                    })
                if r.get('split_candidate_second') is not None:
                    split_rounds.append({
                        'demo': r['demo'],
                        'round': r['round'],
                        'second': r['split_candidate_second'],
                    })
                for site in r.get('plant_sites', []):
                    site_metrics.setdefault(site, {'wins': 0, 'samples': 0, 'rounds': []})
                    if r['won'] is not None:
                        site_metrics[site]['samples'] += 1
                        site_metrics[site]['wins'] += int(bool(r['won']))
                    site_metrics[site]['rounds'].append(f"{r['demo']} R{r['round']}")

        if side == 'CT':
            for r in selected:
                if r.get('formation'):
                    formations[r['formation']] += 1
                    formation_rounds[r['formation']].append(f"{r['demo']} R{r['round']}")
                    if r['won'] is not None:
                        formation_wins[(r['formation'], bool(r['won']))] += 1
                for sec in ('5', '10', '15'):
                    counts = r.get('samples', {}).get(sec, {})
                    for zone in ZONE_ORDER:
                        zone_presence[zone] += counts.get(zone, 0)
                        if counts.get(zone, 0):
                            zone_presence_refs[zone].append({
                                'demo': r['demo'],
                                'round': r['round'],
                                'second': int(sec),
                                'players': counts[zone],
                            })
                movement_refs.extend(
                    {
                        'demo': r['demo'],
                        'round': r['round'],
                        **move,
                    }
                    for move in r.get('observed_movement', [])
                )

    first_kill_samples = Counter()
    first_kill_wins = Counter()
    first_kill_rounds = defaultdict(list)
    first_kill_win_rounds = defaultdict(list)
    first_death_samples = Counter()
    first_death_losses = Counter()
    first_death_rounds = defaultdict(list)
    first_death_loss_rounds = defaultdict(list)
    side_round_refs = defaultdict(list)
    spacing_samples = []
    for r in evidence_rounds:
        if r.get('spacing_15s'):
            spacing_samples.append((r, r['spacing_15s']))
        if r['won'] is None:
            continue
        ref = f"{r['demo']} R{r['round']}"
        side_round_refs[r['side']].append(ref)
        if r.get('first_kill_team_id') == r.get('team_id'):
            first_kill_samples[r['side']] += 1
            first_kill_rounds[r['side']].append(ref)
            first_kill_wins[r['side']] += int(bool(r['won']))
            if r['won']:
                first_kill_win_rounds[r['side']].append(ref)
        if r.get('first_death_team_id') == r.get('team_id'):
            first_death_samples[r['side']] += 1
            first_death_rounds[r['side']].append(ref)
            first_death_losses[r['side']] += int(not r['won'])
            if not r['won']:
                first_death_loss_rounds[r['side']].append(ref)

    for r in evidence_rounds:
        for hit in r.get('damage', []):
            if hit.get('attacker_team_id') == hit.get('victim_team_id'):
                continue
            if hit.get('victim_team_id') == hit.get('team_id'):
                damage_samples += 1
                damage_total += max(0, hit.get('damage', 0) or 0)
                damage_refs.append(f"{r['demo']} R{r['round']} (+{hit.get('elapsed_s')}s)")
        for blind in r.get('blinds', []):
            if blind.get('victim_team_id') == blind.get('team_id'):
                blind_events += 1
                blind_refs.append(f"{r['demo']} R{r['round']} (+{blind.get('elapsed_s')}s)")
                if blind.get('duration_s') is not None:
                    blind_durations.append(blind['duration_s'])
        for u in r.get('utility', []):
            utility_types[u.get('kind', 'unknown')] += 1
            utility_zones[u.get('zone', 'Unknown')] += 1
            elapsed = u.get('elapsed_s')
            if elapsed is not None:
                bucket = '0-10s' if elapsed <= 10 else '10-30s' if elapsed <= 30 else '30s+'
                utility_times[bucket] += 1
        for kill in r.get('kills', []):
            if kill.get('victim_team_id') == r.get('team_id'):
                zone = kill.get('victim_zone')
                if zone and zone != 'Unknown':
                    death_zones[zone] += 1
                    death_zone_rounds[zone].append(f"{r['demo']} R{r['round']}")
        if r.get('first_kill_team_id') != r.get('team_id') and r.get('first_kill_team_id'):
            first_kill = next(iter(r.get('kills', [])), None)
            if first_kill and first_kill.get('victim_team_id') == r.get('team_id'):
                zone = first_kill.get('victim_zone')
                if zone and zone != 'Unknown':
                    first_death_zones[zone] += 1

    trade_denominator = 0
    traded_deaths = 0
    trade_refs = []
    traded_refs = []
    advantage = Counter()
    advantage_wins = Counter()
    advantage_refs = defaultdict(list)
    advantage_win_refs = defaultdict(list)
    for r in evidence_rounds:
        kills = r.get('kills', [])
        if r['won'] is None:
            continue
        for idx, kill in enumerate(kills):
            if kill.get('victim_team_id') == r.get('team_id'):
                tick_now = kill.get('tick')
                end_tick = r.get('round_end_tick')
                remaining = (
                    (end_tick - tick_now) / r.get('ticks_per_sec', 64)
                    if tick_now is not None and end_tick is not None
                    else None
                )
                later = kills[idx + 1:]
                if remaining is None:
                    continue
                if remaining >= TRADE_WINDOW_SECONDS or any(
                    next_k.get('elapsed_s') is not None
                    and kill.get('elapsed_s') is not None
                    and next_k['elapsed_s'] - kill['elapsed_s'] <= TRADE_WINDOW_SECONDS
                    for next_k in later
                ):
                    trade_denominator += 1
                    trade_ref = (
                        f"{r['demo']} R{r['round']} death@+{kill.get('elapsed_s')}s"
                    )
                    trade_refs.append(trade_ref)
                    for next_k in later:
                        elapsed_gap = (
                            next_k.get('elapsed_s') - kill.get('elapsed_s')
                            if next_k.get('elapsed_s') is not None and kill.get('elapsed_s') is not None
                            else None
                        )
                        if (
                            elapsed_gap is not None
                            and 0 <= elapsed_gap <= TRADE_WINDOW_SECONDS
                            and next_k.get('attacker_team_id') == r.get('team_id')
                            and next_k.get('victim_team_id') not in (None, r.get('team_id'))
                        ):
                            traded_deaths += 1
                            traded_refs.append(trade_ref)
                            break

        alive = dict(r.get('start_counts', {}))
        if len(alive) == 2 and all(count == 5 for count in alive.values()):
            for kill in kills:
                victim_team = kill.get('victim_team_id')
                if victim_team in alive and alive[victim_team] > 0:
                    alive[victim_team] -= 1
                if len(set(alive.values())) > 1:
                    advantaged = max(alive, key=alive.get)
                    if advantaged == r.get('team_id'):
                        situation = f"{alive[advantaged]}v{min(alive.values())}"
                        advantage[situation] += 1
                        advantage_wins[situation] += int(bool(r['won']))
                        ref = f"{r['demo']} R{r['round']}"
                        advantage_refs[situation].append(ref)
                        if r['won']:
                            advantage_win_refs[situation].append(ref)
                    break

    for side in ('T', 'CT'):
        side_metrics[side]['rounds'] = side_round_refs[side]

    formation_rates = {}
    for formation, count in formations.items():
        wins = formation_wins[(formation, True)]
        samples = wins + formation_wins[(formation, False)]
        formation_rates[formation] = _rate(wins, samples)
        formation_rates[formation]['occurrences'] = count
        formation_rates[formation]['rounds'] = formation_rounds[formation]
    for metric, refs in economy_round_refs.items():
        economy_metrics[metric]['rounds'] = refs

    for site, values in site_metrics.items():
        site_metrics[site] = {
            **_rate(values['wins'], values['samples']),
            'rounds': values['rounds'],
        }

    return {
        'rounds': len(evidence_rounds),
        'side_win_rates': side_metrics,
        'economy_win_rates': economy_metrics,
        'metric_definitions': {
            'side_win_rate': '已知结果的该阵营回合胜场 / 已知结果的该阵营回合数。',
            'opening_direction': '在 +15 秒采样中，至少 3 名可识别玩家集中于一个区域时记录该区；否则不归类。',
            'plant_site_win_rate': '实际记录到该包点的回合胜场 / 有明确该包点下包且结果已知的回合数；不等于进攻意图。',
            'rush_candidate': '仅当 +5 秒或 +10 秒采样中至少 4 名 T 方玩家位于同一已识别大区时标记为候选。',
            'split_candidate': '仅当 +15 秒或 +20 秒采样中至少两个大区各有至少 2 名 T 方玩家时标记为候选。',
            'first_kill_conversion': '本队取得首杀并获胜的回合数 / 本队首杀且结果已知的回合数。',
            'first_death_loss_rate': '本队先减员后输掉的回合数 / 本队先减员且结果已知的回合数。',
            'trade_success': '5 秒内有本队反杀的可评估本队死亡数 / 可评估本队死亡数；不代表所有补枪机会。',
            'man_advantage': '仅计起始采样为双方各 5 人、且首个可识别人数优势属于本队的回合；按首个优势人数和已知胜负统计。',
            'spacing': f'15 秒样本的最近队友距离；≥{ISOLATION_DISTANCE:.0f} world units 仅标为间距候选，不推断视线或掩体。',
            'utility': '仅计解析到坐标的道具爆炸/燃烧事件；时间为回合开始后的事件时间，不是投掷时间或效果。',
            'damage_received': 'player_hurt 事件中归属本队的有效事件数与伤害字段合计；不是独立交火次数。',
            'blind_events_received': 'player_blind 事件中归属本队的事件数；致盲时长仅在解析器返回该字段时汇总。',
        },
        'macro_zone_sequences': {
            route: {'count': count, 'rounds': route_rounds[route]}
            for route, count in route_patterns.most_common()
        },
        'opening_directions': {
            zone: {
                'count': count,
                'rounds': direction_rounds[zone],
            }
            for zone, count in directions.most_common()
        },
        'opening_direction_coverage': {
            'classified_rounds': sum(directions.values()),
            'eligible_rounds': sum(r['side'] == 'T' for r in evidence_rounds),
            'unknown_rounds': [
                f"{r['demo']} R{r['round']}" for r in evidence_rounds
                if r['side'] == 'T' and r.get('opening_direction_15s') not in ('A', 'B', 'Mid')
            ],
        },
        'plant_site_win_rates': site_metrics,
        'rush_candidates': rush_rounds,
        'split_candidates': split_rounds,
        'ct_formations': formation_rates,
        'ct_zone_presence_samples_5_10_15': dict(zone_presence),
        'ct_zone_presence_evidence': dict(zone_presence_refs),
        'ct_observed_movement': movement_refs,
        'first_kill_conversion': {
            side: {
                **_rate(first_kill_wins[side], first_kill_samples[side]),
                'rounds': first_kill_rounds[side],
                'win_rounds': first_kill_win_rounds[side],
            }
            for side in ('T', 'CT')
        },
        'first_death_loss_rate': {
            side: {
                **_rate(first_death_losses[side], first_death_samples[side]),
                'rounds': first_death_rounds[side],
                'loss_rounds': first_death_loss_rounds[side],
            }
            for side in ('T', 'CT')
        },
        'trade_success': {
            **_rate(traded_deaths, trade_denominator),
            'rounds': trade_refs,
            'success_rounds': traded_refs,
        },
        'man_advantage': {
            situation: {
                **_rate(advantage_wins[situation], count),
                'rounds': advantage_refs[situation],
                'win_rounds': advantage_win_refs[situation],
            }
            for situation, count in advantage.items()
        },
        'repeated_death_zones': {
            zone: {'count': count, 'rounds': death_zone_rounds[zone]}
            for zone, count in death_zones.most_common()
        },
        'first_death_zones': dict(first_death_zones.most_common()),
        'team_spacing_15s': {
            'samples': len(spacing_samples),
            'players_observed': sum(item['players'] for _, item in spacing_samples),
            'mean_nearest_distance': (
                round(sum(item['mean_nearest_distance'] for _, item in spacing_samples) / len(spacing_samples), 1)
                if spacing_samples else None
            ),
            'isolated_candidates': sum(item['isolated_candidates'] for _, item in spacing_samples),
            'rounds': [f"{r['demo']} R{r['round']}" for r, _ in spacing_samples],
        },
        'player_spacing_15s': [
            {
                'demo': r['demo'],
                'round': r['round'],
                **player,
            }
            for r, spacing in spacing_samples
            for player in spacing.get('nearest_by_player', [])
        ],
        'utility': {
            'by_type': dict(utility_types.most_common()),
            'by_zone': dict(utility_zones.most_common()),
            'by_elapsed_bucket': dict(utility_times),
        },
        'observed_damage_received': {
            'total': damage_total,
            'events': damage_samples,
            'rounds': damage_refs,
        },
        'observed_blind_events_received': {
            'events': blind_events,
            'mean_duration_s': (
                round(sum(blind_durations) / len(blind_durations), 2)
                if blind_durations else None
            ),
            'duration_samples': len(blind_durations),
            'rounds': blind_refs,
        },
    }
