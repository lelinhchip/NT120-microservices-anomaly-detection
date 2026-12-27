import json
import unittest
import numpy as np
import pandas as pd

from src.localization.multihop import path_support, rank_all, rank_incidents_multihop, ALL_METHODS, BETA, DECAY
from src.localization.incidents import discover, analyze_interval, explanation, export_ranks, FIRST, RETRO, FULL, method_edges
from src.localization.graph_display import select_graph_edges, graph_dot

STEP=5000


def data():
    rows=[]
    # Two separated alerts on different services. Last one much stronger.
    for t in (0,STEP,2*STEP,3*STEP):
        for i,(u,v) in enumerate([("A","B"),("B","C"),("C","D"),("X","A")]):
            alert=(t in (0,STEP) and i in (0,1)) or (t==3*STEP and i==2)
            score=([9,8,7,6][i] if t==0 else [9,8,7,6][i] if t==STEP
                   else [1,2,3,4][i] if t==2*STEP else [1,2,90,4][i])
            rows.append((t,u,v,float(score),int(alert)))
    return pd.DataFrame(rows,columns=["window_start_ms","caller","callee","anomaly_score","is_anomaly"])


class MultiHopTests(unittest.TestCase):
    def test_simple_paths_and_attenuation(self):
        edges=pd.DataFrame([("A","B",.9,2),("B","C",.8,2),("C","A",.99,2),("C","D",.7,1),
                            ("B","Z",1.,2),("Z","D",1.,2)],
                           columns=["caller","callee","s","observed_windows"])
        comp=pd.DataFrame({"service_id":["A","B","C","D","Z"],"A":[1.,0.,0.,0.,0.]})
        top={("A","B"),("B","C"),("C","A"),("C","D"),("Z","D")}
        best=path_support(edges,comp,top,2)
        self.assertEqual(best["C"][1],("A","B","C"))
        self.assertAlmostEqual(best["C"][0],.8*DECAY)
        self.assertEqual(best["D"][1],("A","B","C","D"))
        self.assertAlmostEqual(best["D"][0],.35*DECAY**2)
        self.assertEqual(best["A"],(0.,()))
        self.assertEqual(best["Z"],(0.,()))

    def test_same_candidates_score_and_fallback(self):
        f=data().rename(columns={"window_start_ms":"window_start"})
        ep=pd.DataFrame([("I",0,2*STEP)],columns=["incident_id","start_time","end_time"])
        topology=set(f[["caller","callee"]].itertuples(index=False,name=None))
        r=rank_all(f,ep,topology,window_ms=STEP)
        self.assertEqual(set(r.method),set(ALL_METHODS))
        self.assertEqual(r.groupby("method").service_id.agg(frozenset).nunique(),1)
        m=r.loc[r.method.eq("multihop")]
        self.assertTrue(m.score.between(0,1).all())
        np.testing.assert_allclose(m.P,m.P_v2+BETA*(m.multi_support-m.P_v2).clip(lower=0))
        np.testing.assert_allclose(m.score,.6*m.A+.4*m.P)
        for p in m.support_path:
            path=json.loads(p)
            self.assertEqual(len(set(path)),len(path))
        zero=rank_incidents_multihop(f,ep,topology,window_ms=STEP,beta=0.)
        old=r.loc[r.method.eq("v2_combined")].reset_index(drop=True)
        self.assertEqual(zero.service_id.tolist(),old.service_id.tolist())
        np.testing.assert_allclose(zero.score,old.score)

    def test_positive_bonus_can_change_rank(self):
        f=pd.DataFrame([(0,"S","A",10.,1),(0,"A","B",10.,1),(0,"B","C",10.,1),
                        (0,"D","E",1.,0)],columns=["window_start","caller","callee","anomaly_score","is_anomaly"])
        ep=pd.DataFrame([("I",0,STEP)],columns=["incident_id","start_time","end_time"])
        topology=set(f[["caller","callee"]].itertuples(index=False,name=None))
        ranks=rank_all(f,ep,topology,window_ms=STEP)
        b=ranks.loc[ranks.method.eq("multihop") & ranks.service_id.eq("B")].iloc[0]
        self.assertEqual(json.loads(b.support_path),["S","A","B"])
        self.assertGreater(b.path_gain,0.)
        prev=ranks.loc[ranks.method.eq("v2_combined") & ranks.service_id.eq("B")].iloc[0]
        self.assertLess(b["rank"],prev["rank"])

    def test_no_alert_no_rank(self):
        f=data().assign(is_anomaly=0).rename(columns={"window_start_ms":"window_start"})
        ep=pd.DataFrame([("I",0,4*STEP)],columns=["incident_id","start_time","end_time"])
        self.assertTrue(rank_all(f,ep,set(),window_ms=STEP).empty)

    def test_unaligned_bounds_only_full_windows(self):
        f=data().rename(columns={"window_start_ms":"window_start"})
        ep=pd.DataFrame([("I",1,STEP+1)],columns=["incident_id","start_time","end_time"])
        self.assertTrue(rank_all(f,ep,set(),window_ms=STEP).empty)


class IncidentGraphTests(unittest.TestCase):
    def setUp(self):
        self.f=data()
        self.top=set(self.f[["caller","callee"]].itertuples(index=False,name=None))|{("B","MISSING")}
        self.observed=pd.concat([self.f,self.f.iloc[[0]].assign(callee="UNSCORED",anomaly_score=np.nan,is_anomaly=np.nan)],ignore_index=True)

    def test_separate_episodes_and_first_alert(self):
        e=discover(self.f,STEP)
        self.assertEqual(e[["start_time","end_time"]].to_records(index=False).tolist(),[(0,2*STEP),(3*STEP,4*STEP)])
        first=analyze_interval(self.f,self.observed,self.top,STEP,"I",0,2*STEP,FIRST)
        self.assertEqual(first.end,STEP)
        self.assertTrue(first.scores.window_start.eq(0).all())
        changed=self.f.copy()
        changed.loc[changed.window_start_ms.ge(STEP),"anomaly_score"]=999999.
        second=analyze_interval(changed,self.observed,self.top,STEP,"I",0,2*STEP,FIRST)
        for m in ALL_METHODS:
            pd.testing.assert_frame_equal(first.ranks[m],second.ranks[m])
        retro=analyze_interval(self.f,self.observed,self.top,STEP,"I",0,2*STEP,RETRO)
        self.assertEqual(retro.scores.window_start.nunique(),2)
        later=analyze_interval(self.f,self.observed,self.top,STEP,"II",3*STEP,4*STEP,RETRO)
        self.assertEqual(later.ranks["graph"].iloc[0].service_id,"D")

    def test_missing_expected_new_edge_and_explanation(self):
        result=analyze_interval(self.f,self.observed,self.top,STEP,"I",0,STEP,FIRST)
        edges=result.edges.set_index(["caller","callee"])
        self.assertEqual(edges.loc[("B","MISSING"),"status"],"not_observed")
        self.assertEqual(edges.loc[("A","UNSCORED"),"status"],"observed_unscored")
        self.assertFalse(edges.loc[("A","UNSCORED"),"in_train"])
        self.assertTrue(pd.isna(edges.loc[("A","UNSCORED"),"raw_score"]))
        rank=result.ranks["multihop"]
        v=rank.iloc[0].service_id
        exp=explanation(result,"multihop",v)
        self.assertAlmostEqual(exp["local_contribution"]+exp["graph_contribution"],rank.iloc[0].score)
        export=export_ranks(result,"IF",.5)
        self.assertTrue(export.interval_end_ms.eq(STEP).all())
        self.assertTrue(export.ranking_mode.eq(FIRST).all())
        self.assertEqual(set(export.method),set(ALL_METHODS))
        displayed,n=select_graph_edges(method_edges(result,"multihop"),rank.service_id.head(3).tolist(),v,max_edges=2)
        self.assertLessEqual(len(displayed),2)
        self.assertGreaterEqual(n,len(displayed))
        dot=graph_dot(displayed,rank,focus=v)
        self.assertIn("digraph",dot)
        self.assertIn("#1",dot)
        self.assertIn(" -> ",dot)

    def test_no_alert_and_zero_scored(self):
        r=analyze_interval(self.f.assign(is_anomaly=0),self.observed,self.top,STEP,"FULL",0,4*STEP,FULL)
        self.assertTrue(all(x.empty for x in r.ranks.values()))
        self.assertTrue(discover(self.f.assign(anomaly_score=np.nan,is_anomaly=np.nan),STEP).empty)
        r=analyze_interval(self.f.assign(anomaly_score=np.nan,is_anomaly=np.nan),self.observed,self.top,STEP,"FULL",0,4*STEP,FULL)
        self.assertTrue(all(x.empty for x in r.ranks.values()))
        self.assertEqual(r.edges.scored_windows.sum(),0)

if __name__=="__main__":
    unittest.main()
