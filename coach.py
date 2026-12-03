from __future__ import annotations

from collections import Counter, defaultdict


TOPICS = (
    '对手最常见的 T 方开局方向',
    '手枪局进攻倾向',
    'ECO 局进攻倾向',
    'CT 方常见开局阵型',
    '潜在团队弱点',
    '可观察的 CT 区域移动',
    '针对 T 方进攻的应对建议',
    '针对 CT 防守阵型的突破建议',
    '基于证据的开局准备',
    '值得重点关注的道具区域',
)


def _refs(rows):
    return [f"{r['demo']} R{r['round']}" for r in rows]


def _finding(topic, conclusion, basis, samples, rounds, category='观察事实'):
    return {
        'topic': topic,
        'category': category,
        'conclusion': conclusion,
        'basis': basis,
        'samples': samples,
        'rounds': rounds,
    }


def build_coach_findings(profile: dict, lang: str = 'zh') -> list[dict]:
    """Generate bounded, rule-based advice and retain auditable round references."""
    evidence = profile.get('evidence_rounds', [])
    t_rounds = [r for r in evidence if r.get('side') == 'T']
    ct_rounds = [r for r in evidence if r.get('side') == 'CT']

    def direction_finding(topic, rows, label):
        classified = [
            r for r in rows
            if r.get('opening_direction_15s') in ('A', 'B', 'Mid')
        ]
        counts = Counter(r['opening_direction_15s'] for r in classified)
        if not counts:
            return _finding(topic, '未知（可识别区域样本不足）', '没有达到方向识别阈值的 +15 秒样本。', 0, [])
        zone, count = counts.most_common(1)[0]
        selected = [r for r in classified if r['opening_direction_15s'] == zone]
        advice = (
            f'{label}在 +15 秒样本中以 {zone} 为最多方向（{count}/{len(classified)} 个可分类回合）；'
            '建议在该区域预留交接/补防方案，不代表每回合都会执行。'
        )
        return _finding(
            topic, advice,
            f'+15 秒至少 3 名可识别队员集中于该区域；可分类 {len(classified)}/{len(rows)} 回合。',
            len(selected), _refs(selected), '规则推断',
        )

    findings = [
        direction_finding(TOPICS[0], t_rounds, '对手 T 方'),
    ]

    for idx, label, economy in ((1, '手枪局', 'pistol'), (2, 'ECO 局', 'eco')):
        scoped = [r for r in t_rounds if r.get('economy') == economy]
        findings.append(direction_finding(TOPICS[idx], scoped, f'{label} T 方'))

    formations = defaultdict(list)
    for row in ct_rounds:
        if row.get('formation'):
            formations[row['formation']].append(row)
    if formations:
        formation, selected = max(formations.items(), key=lambda item: len(item[1]))
        findings.append(_finding(
            TOPICS[3],
            f"CT 开局 +{selected[0].get('formation_second') or '?'} 秒最常见区域人数分布为 {formation}。",
            f"按可识别区域统计的阵型出现 {len(selected)} 次；不是视线、交叉火力或防守质量结论。",
            len(selected), _refs(selected),
        ))
    else:
        findings.append(_finding(TOPICS[3], '未知（阵型样本不足）', '缺少可分类的 CT 开局位置样本。', 0, []))

    first_death_rounds = [
        r for r in evidence
        if r.get('won') is not None and r.get('first_death_team_id') == r.get('team_id')
    ]
    first_death_losses = [r for r in first_death_rounds if not r['won']]
    if first_death_rounds:
        findings.append(_finding(
            TOPICS[4],
            f"本队先减员后输掉 {len(first_death_losses)}/{len(first_death_rounds)} 个已知结果回合；仅作为潜在风险信号。",
            '分母为先出现本队首死且比赛结果已知的回合；不说明首死原因或因果关系。',
            len(first_death_rounds), _refs(first_death_rounds), '规则推断',
        ))
    else:
        findings.append(_finding(TOPICS[4], '未知（没有可评估的首死样本）', '需要可识别首杀归属且回合结果已知。', 0, []))

    movements = [
        (r, move) for r in ct_rounds for move in r.get('observed_movement', [])
        if move.get('zone_changed')
    ]
    if movements:
        refs = [f"{r['demo']} R{r['round']} (+{move['from_second']}→+{move['to_second']}s)" for r, move in movements]
        findings.append(_finding(
            TOPICS[5],
            f'检测到 {len(movements)} 次相邻采样间的 CT 区域变化。',
            '仅代表两个采样点的位置/区域不同，不推断移动路径、补防意图或真实到达时间。',
            len(movements), refs,
        ))
    else:
        findings.append(_finding(TOPICS[5], '未知（没有可确认的跨区采样变化）', '需要同一队员在相邻时间点均有有效坐标。', 0, []))

    main_direction = findings[0]
    if main_direction['samples']:
        target = main_direction['conclusion'].split('以 ', 1)[-1].split(' 为', 1)[0]
        findings.append(_finding(
            TOPICS[6],
            f'训练方案候选：复盘 {target} 区域的交接与二次补防，并准备至少一套针对性道具方案。',
            f"依据对手 T 方常见开局区域；该数据不是必然执行预测。{main_direction['basis']}",
            main_direction['samples'], main_direction['rounds'], '战术建议',
        ))
    else:
        findings.append(_finding(TOPICS[6], '暂不生成区域针对建议（方向未知）。', '没有足够证据定位对手常用开局区域。', 0, []))

    ct_zone_totals = Counter()
    ct_zone_rounds = defaultdict(list)
    for row in ct_rounds:
        for sec in ('5', '10', '15'):
            counts = row.get('samples', {}).get(sec, {})
            for zone in ('A', 'Mid', 'B'):
                ct_zone_totals[zone] += counts.get(zone, 0)
                if counts.get(zone, 0):
                    ct_zone_rounds[zone].append(f"{row['demo']} R{row['round']} +{sec}s")
    if ct_zone_totals:
        least_covered = min(ct_zone_totals, key=ct_zone_totals.get)
        findings.append(_finding(
            TOPICS[7],
            f'训练候选：复盘 CT 在 {least_covered} 区较少出现的回合，并演练从另一已占区域转入的执行。',
            f"该区累计 {ct_zone_totals[least_covered]} 个玩家-采样点；统计覆盖 +5/+10/+15 秒，不代表该区实际无人防守。",
            sum(ct_zone_totals.values()), ct_zone_rounds[least_covered], '战术建议',
        ))
    else:
        findings.append(_finding(TOPICS[7], '未知（缺少 CT 区域分布）', '没有可识别的 CT 区域采样。', 0, []))

    if main_direction['samples'] and formations:
        ct_formation, ct_rows = max(formations.items(), key=lambda item: len(item[1]))
        refs = list(dict.fromkeys(main_direction['rounds'] + _refs(ct_rows)))
        findings.append(_finding(
            TOPICS[8],
            f"赛前准备候选：将 T 方 {target} 区域开局，与 CT 常见 {ct_formation} 区域分布一起纳入首回合复盘。",
            '将观察到的进攻方向与防守开局样本并列，不假定双方在同一回合对阵。',
            main_direction['samples'] + len(ct_rows), refs, '战术建议',
        ))
    else:
        findings.append(_finding(TOPICS[8], '未知（进攻方向或 CT 阵型样本不足）', '需要两侧均有可识别开局数据。', 0, []))

    utilities = defaultdict(list)
    for row in evidence:
        for utility in row.get('utility', []):
            zone = utility.get('zone')
            if zone and zone != 'Unknown':
                utilities[zone].append(row)
    if utilities:
        zone, zone_rows = max(utilities.items(), key=lambda item: len(item[1]))
        utility_events = [
            (row, utility)
            for row in evidence
            for utility in row.get('utility', [])
            if utility.get('zone') == zone
        ]
        refs = [f"{row['demo']} R{row['round']} (+{event.get('elapsed_s')}s)" for row, event in utility_events]
        findings.append(_finding(
            TOPICS[9],
            f'解析到的道具爆炸/燃烧事件中，{zone} 区出现次数最多（{len(utility_events)} 次）。',
            '仅含有坐标且可映射区域的事件；不代表投掷意图、烟闪效果或伤害。',
            len(utility_events), refs,
        ))
    else:
        findings.append(_finding(TOPICS[9], '未知（没有可映射区域的道具事件）', '解析器未提供可用的道具事件坐标或区域。', 0, []))

    if lang != 'en':
        return findings

    def direction_en(rows):
        classified = [
            row for row in rows
            if row.get('opening_direction_15s') in ('A', 'B', 'Mid')
        ]
        counts = Counter(row['opening_direction_15s'] for row in classified)
        if not counts:
            return None, 0, len(classified), []
        zone, count = counts.most_common(1)[0]
        selected = [row for row in classified if row['opening_direction_15s'] == zone]
        return zone, count, len(classified), _refs(selected)

    topic_en = [
        'Most common T opening direction',
        'Pistol-round T tendency',
        'Eco-round T tendency',
        'Common CT opening formation',
        'Potential team weakness',
        'Observed CT zone movement',
        'Response to T-side attacks',
        'Approach to CT defense',
        'Evidence-based opening preparation',
        'Utility areas to review',
    ]
    english = []
    for index, finding in enumerate(findings):
        category = {
            '观察事实': 'Observed fact',
            '规则推断': 'Rule-based inference',
            '战术建议': 'Training suggestion',
        }.get(finding['category'], finding['category'])
        if index <= 2:
            economy_rows = t_rounds
            if index == 1:
                economy_rows = [row for row in t_rounds if row.get('economy') == 'pistol']
            elif index == 2:
                economy_rows = [row for row in t_rounds if row.get('economy') == 'eco']
            zone, count, classified_count, refs = direction_en(economy_rows)
            if zone:
                label = ('all T rounds', 'pistol rounds', 'eco rounds')[index]
                conclusion = (
                    f"{label.capitalize()} most often show {zone} at +15s "
                    f"({count}/{classified_count} classifiable rounds). Prepare a response "
                    "for that area; this is not a prediction that every round will execute there."
                )
                basis = (
                    f"Direction requires at least three identified players concentrated in a macro-zone; "
                    f"{classified_count}/{len(economy_rows)} scoped rounds were classifiable."
                )
                finding = _finding(topic_en[index], conclusion, basis, count, refs, category)
            else:
                finding = _finding(topic_en[index], 'Unknown (insufficient classifiable samples).', 'No round met the direction-classification threshold.', 0, [], category)
        elif index == 3:
            if formations:
                formation, selected = max(formations.items(), key=lambda item: len(item[1]))
                finding = _finding(
                    topic_en[index],
                    f"Most common CT +15s macro-zone count pattern: {formation}.",
                    "Counts identified players by macro-zone; this does not establish line of sight, crossfire, or defensive quality.",
                    len(selected), _refs(selected), category,
                )
            else:
                finding = _finding(topic_en[index], 'Unknown (insufficient formation samples).', 'No CT opening setup could be classified.', 0, [], category)
        elif index == 4:
            if first_death_rounds:
                finding = _finding(
                    topic_en[index],
                    f"The team lost {len(first_death_losses)}/{len(first_death_rounds)} rounds with a known result after its first death; treat this only as a risk signal.",
                    "Denominator: rounds where this team had the first identifiable death and the round result was known; no cause or causal claim is inferred.",
                    len(first_death_rounds), _refs(first_death_rounds), category,
                )
            else:
                finding = _finding(topic_en[index], 'Unknown (no evaluable first-death samples).', 'Requires an identifiable first death and a known round result.', 0, [], category)
        elif index == 5:
            if movements:
                refs = [
                    f"{row['demo']} R{row['round']} (+{move['from_second']} to +{move['to_second']}s)"
                    for row, move in movements
                ]
                finding = _finding(
                    topic_en[index],
                    f"Observed {len(movements)} CT zone changes between adjacent sampled positions.",
                    "This is a difference between two snapshots, not a continuous route, rotation intent, or arrival time.",
                    len(movements), refs, category,
                )
            else:
                finding = _finding(topic_en[index], 'Unknown (no verifiable between-zone movement).', 'Requires valid coordinates for the same player at adjacent sample times.', 0, [], category)
        elif index == 6:
            zone, count, classified_count, refs = direction_en(t_rounds)
            if zone:
                finding = _finding(
                    topic_en[index],
                    f"Training suggestion: review handoffs and follow-up defense around {zone}, the most common classified +15s T-side area.",
                    f"Observed in {count}/{classified_count} classifiable T rounds; not a claim that the opponent will always attack there.",
                    count, refs, category,
                )
            else:
                finding = _finding(topic_en[index], 'No area-specific response suggested (direction unknown).', 'Insufficient evidence to identify a common T opening area.', 0, [], category)
        elif index == 7:
            totals = Counter()
            zone_refs = defaultdict(list)
            for row in ct_rounds:
                for sec in ('5', '10', '15'):
                    counts = row.get('samples', {}).get(sec, {})
                    for zone in ('A', 'Mid', 'B'):
                        totals[zone] += counts.get(zone, 0)
                        if counts.get(zone, 0):
                            zone_refs[zone].append(f"{row['demo']} R{row['round']} +{sec}s")
            if totals:
                zone = min(totals, key=totals.get)
                finding = _finding(
                    topic_en[index],
                    f"Training suggestion: review CT rounds with fewer observed players in {zone} and practice an execution from an occupied area.",
                    f"{totals[zone]} player-sample points in this zone across +5/+10/+15s; this does not mean the zone was undefended.",
                    sum(totals.values()), zone_refs[zone], category,
                )
            else:
                finding = _finding(topic_en[index], 'Unknown (insufficient CT zone samples).', 'No classifiable CT macro-zone counts were available.', 0, [], category)
        elif index == 8:
            zone, count, classified_count, refs = direction_en(t_rounds)
            if zone and formations:
                formation, selected = max(formations.items(), key=lambda item: len(item[1]))
                finding = _finding(
                    topic_en[index],
                    f"Preparation suggestion: review T-side {zone} openings alongside the common CT {formation} setup.",
                    "Opening-direction and CT-formation samples are presented together, not asserted to come from the same head-to-head round.",
                    count + len(selected), list(dict.fromkeys(refs + _refs(selected))), category,
                )
            else:
                finding = _finding(topic_en[index], 'Unknown (insufficient opening or CT formation evidence).', 'Both sides need classifiable opening samples.', 0, [], category)
        else:
            if utilities:
                zone, zone_rows = max(utilities.items(), key=lambda item: len(item[1]))
                utility_events = [
                    (row, utility)
                    for row in evidence
                    for utility in row.get('utility', [])
                    if utility.get('zone') == zone
                ]
                refs = [
                    f"{row['demo']} R{row['round']} (+{event.get('elapsed_s')}s)"
                    for row, event in utility_events
                ]
                finding = _finding(
                    topic_en[index],
                    f"Most parsed detonation/burn events with a mapped zone occurred in {zone} ({len(utility_events)} events).",
                    "Counts only events with coordinates mapped to a zone; does not establish throw intent, flash effect, or damage.",
                    len(utility_events), refs, category,
                )
            else:
                finding = _finding(topic_en[index], 'Unknown (no utility events mapped to a zone).', 'The parser did not provide usable utility coordinates or zone names.', 0, [], category)
        english.append(finding)
    return english
