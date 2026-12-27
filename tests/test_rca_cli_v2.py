"""V1 remains default; V2 is opt-in for identical aligned scored windows."""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.localization.cli import main


class CLIV2Test(unittest.TestCase):
    def test_opt_in_and_same_candidates(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)
            scores = pd.DataFrame([
                (0, 'a', 'b', .9, 1), (0, 'b', 'c', .6, 1),
                (5000, 'a', 'b', .2, 0), (5000, 'b', 'c', .7, 1),
            ], columns=['window_start', 'caller', 'callee', 'anomaly_score', 'is_anomaly'])
            scores.to_csv(f/'scores.csv', index=False)
            scores[['caller','callee']].drop_duplicates().to_csv(f/'graph.csv', index=False)
            opts = ['--scores', str(f/'scores.csv'), '--graph', str(f/'graph.csv'), '--window-ms', '5000']
            main([*opts, '--output-dir', str(f/'v1')])
            main([*opts, '--output-dir', str(f/'v2'), '--include-v2'])
            v1 = pd.read_csv(f/'v1/root_cause_ranking.csv')
            v2 = pd.read_csv(f/'v2/root_cause_ranking.csv')
            self.assertEqual(set(v1.method), {'baseline', 'graph'})
            self.assertEqual(set(v2.method), {'baseline','graph','v2_temporal','v2_coverage','v2_combined'})
            pd.testing.assert_frame_equal(v1, v2.loc[v2.method.isin(v1.method), v1.columns].reset_index(drop=True))
            for _, rows in v2.groupby('method'):
                self.assertEqual(set(rows.service_id), set(v1.service_id))
            self.assertTrue(json.loads((f/'v2/run_metadata.json').read_text())['include_v2'])

    def test_unaligned_episode_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)
            (f/'scores.csv').write_text('window_start,caller,callee,anomaly_score,is_anomaly\n0,a,b,1,1\n')
            (f/'graph.csv').write_text('caller,callee\na,b\n')
            (f/'episodes.csv').write_text('incident_id,start_time,end_time\ni,0,4500\n')
            with self.assertRaises(SystemExit):
                main(['--scores',str(f/'scores.csv'),'--graph',str(f/'graph.csv'),'--window-ms','5000',
                      '--episodes',str(f/'episodes.csv'),'--output-dir',str(f/'out'),'--include-v2'])
            self.assertFalse((f/'out').exists())
