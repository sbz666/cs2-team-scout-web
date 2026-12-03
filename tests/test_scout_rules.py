import unittest

from coach import build_coach_findings
from deep import (
    _assign_half_labels,
    _clean_live_rounds,
    _classify_economy,
    _is_pistol_round,
    _team,
    read_deep,
    summaries,
)
from map_zones import classify_place
from scout_analytics import summarize_team_evidence
from team_report import build_match_report
from upload_utils import unique_uploads
from visual_report import _ct_formation, _round_badge, _t_direction


class SyntheticUpload:
    def __init__(self, name, content):
        self.name = name
        self.content = content

    def getbuffer(self):
        return memoryview(self.content)


def synthetic_parsed_input():
    snapshots = []
    round_defs = (
        (1, 100, 'team_1', 'team_2', 'A', 900),
        (2, 1100, 'team_2', 'team_1', 'B', 1900),
    )
    places = {
        'CT': ('Ticket', 'Stairs', 'Connector', 'Market', 'Window'),
        'T': ('A Ramp', 'Palace', 'Tetris', 'A Main', 'Jungle'),
    }
    for round_number, freeze_tick, ct_roster, t_roster, t_direction, end_tick in round_defs:
        for sec in (0, 15):
            for side, roster, id_prefix in (
                ('CT', ct_roster, 'ct'),
                ('T', t_roster, 't'),
            ):
                for player_index in range(5):
                    place = places[side][player_index] if sec == 15 else 'T Spawn' if side == 'T' else 'CT Spawn'
                    if side == 'T':
                        place = places['T'][player_index] if sec == 15 and t_direction == 'A' else (
                            ('B Apartments', 'Market', 'B Site', 'Back Site', 'Bench')[player_index]
                            if sec == 15 else 'T Spawn'
                        )
                    snapshots.append({
                        '_rnum': round_number,
                        '_sec': sec,
                        'tick': freeze_tick + sec * 64,
                        'steamid': f'{roster}_{player_index}',
                        'name': f'{roster}_player_{player_index}',
                        'team_name': side,
                        'team_clan_name': f'Synthetic {roster}',
                        'current_equip_value': 1200,
                        'active_weapon_name': 'weapon_glock',
                        'X': player_index * 100.0,
                        'Y': player_index * 75.0,
                        'last_place_name': place,
                    })
    return {
        'demo_file': 'synthetic_test.dem',
        'map_name': 'de_mirage',
        'ticks_per_sec': 64,
        'windows': [
            {'round_idx': 1, 'round_num': 1, 'freeze_tick': 100, 'end_tick': 900, 'complete': True},
            {'round_idx': 2, 'round_num': 2, 'freeze_tick': 1100, 'end_tick': 1900, 'complete': True},
        ],
        'events': {
            'round_end': [
                {'tick': 900, 'winner': 'CT'},
                {'tick': 1900, 'winner': 'CT'},
            ],
            'bomb_planted': [
                {'tick': 800, 'last_place_name': 'Bombsite B', 'site': 'B', 'X': 200, 'Y': 150},
            ],
        },
        'snapshots': snapshots,
        'duel_snapshots': [],
        'terrain_snapshots': [],
        'warnings': {},
        'sample_warnings': [],
    }


class ScoutRuleTests(unittest.TestCase):
    def test_round_windows_end_at_round_end_and_support_overtime(self):
        events = {
            'round_freeze_end': [
                {'tick': 100, 'total_rounds_played': 1},
                {'tick': 200, 'total_rounds_played': 2},
                {'tick': 300, 'total_rounds_played': 3},
            ],
            'round_end': [{'tick': 180}, {'tick': 280}],
            'player_death': [{'tick': 350}],
        }

        rounds = _clean_live_rounds(events)

        self.assertEqual([(r['freeze_tick'], r['end_tick'], r['complete']) for r in rounds], [
            (100, 180, True),
            (200, 280, True),
            (300, 350, False),
        ])

    def test_side_swap_and_overtime_labels(self):
        rounds = [
            {'ct_team_id': 'team_1' if index < 12 else 'team_2'}
            for index in range(24)
        ]
        rounds.extend({'ct_team_id': 'team_1'} for _ in range(6))

        assignments = _assign_half_labels(rounds)

        self.assertTrue(all(row['half'] == '上半场' for row in rounds[:12]))
        self.assertTrue(all(row['half'] == '下半场' for row in rounds[12:24]))
        self.assertTrue(all(row['is_overtime'] for row in rounds[24:]))
        self.assertEqual(assignments[12], (True, 2))
        self.assertEqual(rounds[24]['half'], '加时赛')

    def test_missing_round_boundaries_and_invalid_upload_fail_explicitly(self):
        with self.assertRaisesRegex(ValueError, 'round_freeze_end'):
            _clean_live_rounds({})
        with self.assertRaisesRegex(ValueError, '有效 .dem'):
            read_deep('missing_test_upload.txt')

    def test_team_and_economy_unknowns_are_not_guessed(self):
        self.assertEqual(_team(3.0), 'CT')
        self.assertEqual(_team('2.0'), 'T')
        self.assertIsNone(_team('unknown'))
        self.assertEqual(_classify_economy(None, False), 'unknown')
        self.assertEqual(_classify_economy(1800, False), 'half')
        self.assertEqual(_classify_economy(1200, False), 'eco')
        self.assertEqual(_classify_economy(None, False, 1), 'force')

    def test_pistol_classification_requires_actual_equipment_evidence(self):
        self.assertFalse(_is_pistol_round(0, False, 1, None, None, 0, 0))
        self.assertFalse(_is_pistol_round(0, False, 1, 1200, 1600, 0, 0))
        self.assertTrue(_is_pistol_round(0, False, 1, 1200, 1300, 0, 0))
        self.assertTrue(_is_pistol_round(12, True, 2, 1200, 1300, 0, 0))
        self.assertFalse(_is_pistol_round(13, False, 2, 1200, 1300, 0, 0))

    def test_mirage_regions_and_unrecognized_places(self):
        self.assertEqual(classify_place('de_mirage', 'Palace Interior'), 'A')
        self.assertEqual(classify_place('de_mirage', 'Underpass'), 'Mid')
        self.assertEqual(classify_place('de_mirage', 'B Apartments'), 'B')
        self.assertEqual(classify_place('de_mirage', 'Unmapped Landmark'), 'Unknown')
        self.assertEqual(classify_place('de_inferno', 'Banana'), 'B')

    def test_visual_report_does_not_guess_unknown_economy_or_setup(self):
        unknown_round = {
            'is_pistol': False,
            'sides': {
                'CT': {'economy': 'unknown', 'timeline': []},
                'T': {'economy': 'unknown', 'timeline': []},
            },
        }

        self.assertEqual(_round_badge(unknown_round)[0], '经济状态未知')
        self.assertEqual(_ct_formation(unknown_round), '未知')
        self.assertEqual(_t_direction(unknown_round), '未知')

    def test_synthetic_round_schema_flows_through_team_report(self):
        parsed = summaries(synthetic_parsed_input())
        report = build_match_report(parsed)

        self.assertEqual(parsed['round_count'], 2)
        self.assertEqual(parsed['rounds'][0]['sides']['T']['economy'], 'pistol')
        self.assertEqual(parsed['rounds'][1]['half'], '下半场')
        team_two = report['teams']['team_2']
        self.assertEqual(team_two['t']['opening_plant_mismatch']['count'], 1)
        self.assertEqual(
            team_two['t']['opening_plant_mismatch']['rounds'],
            ['synthetic_test.dem R1'],
        )
        self.assertEqual(team_two['analytics']['opening_directions']['A']['count'], 1)

    def test_trade_and_first_man_advantage_use_round_evidence(self):
        starting_counts = {'team_1': 5, 'team_2': 5}
        evidence = [{
            'demo': 'synthetic_test.dem',
            'round': 1,
            'side': 'T',
            'team_id': 'team_1',
            'won': True,
            'economy': 'pistol',
            'start_counts': starting_counts,
            'round_end_tick': 2000,
            'ticks_per_sec': 64,
            'opening_direction_15s': 'A',
            'directions': {'5': 'A', '10': 'A', '15': 'A'},
            'samples': {},
            'first_kill_team_id': 'team_1',
            'first_death_team_id': 'team_2',
            'kills': [
                {
                    'tick': 1000, 'elapsed_s': 10.0,
                    'attacker_team_id': 'team_2', 'victim_team_id': 'team_1',
                },
                {
                    'tick': 1050, 'elapsed_s': 10.8,
                    'attacker_team_id': 'team_1', 'victim_team_id': 'team_2',
                },
            ],
            'utility': [],
            'damage': [],
            'blinds': [],
        }]

        first = summarize_team_evidence(evidence)
        second = summarize_team_evidence(evidence)

        self.assertEqual(
            {key: first['trade_success'][key] for key in ('wins', 'samples', 'rate')},
            {'wins': 1, 'samples': 1, 'rate': 1.0},
        )
        self.assertEqual(first['trade_success']['rounds'], ['synthetic_test.dem R1 death@+10.0s'])
        self.assertEqual(first['man_advantage'], second['man_advantage'])
        self.assertEqual(starting_counts, {'team_1': 5, 'team_2': 5})
        self.assertEqual(first['opening_directions']['A']['rounds'], ['synthetic_test.dem R1'])

    def test_first_team_man_advantage_is_counted(self):
        evidence = [{
            'demo': 'synthetic_test.dem',
            'round': 1,
            'side': 'T',
            'team_id': 'team_1',
            'won': True,
            'economy': 'full',
            'start_counts': {'team_1': 5, 'team_2': 5},
            'kills': [{'victim_team_id': 'team_2'}],
            'utility': [],
            'damage': [],
            'blinds': [],
        }]

        metric = summarize_team_evidence(evidence)['man_advantage']['5v4']
        self.assertEqual(
            {key: metric[key] for key in ('wins', 'samples', 'rate')},
            {'wins': 1, 'samples': 1, 'rate': 1.0},
        )
        self.assertEqual(metric['rounds'], ['synthetic_test.dem R1'])

    def test_first_opponent_advantage_is_not_misreported_as_ours(self):
        evidence = [{
            'demo': 'synthetic_test.dem',
            'round': 2,
            'side': 'CT',
            'team_id': 'team_1',
            'won': False,
            'economy': 'full',
            'start_counts': {'team_1': 5, 'team_2': 5},
            'kills': [
                {'victim_team_id': 'team_1'},
                {'victim_team_id': 'team_2'},
            ],
            'utility': [],
            'damage': [],
            'blinds': [],
        }]

        self.assertEqual(summarize_team_evidence(evidence)['man_advantage'], {})

    def test_duplicate_uploads_are_deduplicated_by_content(self):
        uploads = [
            SyntheticUpload('a.dem', b'synthetic demo data'),
            SyntheticUpload('copy.dem', b'synthetic demo data'),
            SyntheticUpload('b.dem', b'different synthetic data'),
        ]

        unique = unique_uploads(uploads)

        self.assertEqual([upload.name for upload, _ in unique], ['a.dem', 'b.dem'])
        self.assertEqual(len({digest for _, digest in unique}), 2)

    def test_coach_output_is_evidence_bounded(self):
        profile = {
            'evidence_rounds': [{
                'demo': 'synthetic_test.dem',
                'round': 3,
                'side': 'T',
                'team_id': 'team_1',
                'won': True,
                'economy': 'pistol',
                'opening_direction_15s': 'B',
                'directions': {},
                'samples': {},
                'formation': None,
                'formation_second': None,
                'first_death_team_id': 'team_2',
                'observed_movement': [],
                'utility': [],
            }],
        }

        findings = build_coach_findings(profile)

        self.assertEqual(len(findings), 10)
        self.assertIn('synthetic_test.dem R3', findings[0]['rounds'])
        self.assertEqual(findings[2]['samples'], 0)
        self.assertTrue(all('synthetic_test.dem' in ref for ref in findings[0]['rounds']))


if __name__ == '__main__':
    unittest.main()
