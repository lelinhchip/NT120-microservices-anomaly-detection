from engine import *
from pathlib import Path
import tempfile

def main():
    for case in CASES:
        a,_=sample(case)
        # Upload equivalent CSV or Parquet regardless of the saved detector results
        buf=BytesIO()
        a.to_parquet(buf,index=False)
        x=parse(buf.getvalue(),"new.parquet")
        df=prepare(x,byphase=True)
        out,profile=analyze(df)
        with ZipFile(REF) as z:
            ranks=pd.read_csv(BytesIO(z.read(case+'/root_cause_ranking.csv')))
            th=json.loads(z.read(case+'/thresholds.json'))
            for name,det in zip(METHODS,['median_mad','isolation_forest']):
                d=out[name]
                assert np.isclose(th[det],d['threshold'],atol=1e-8,rtol=0)
                saved=pd.read_parquet(BytesIO(z.read(case+'/'+det+'_scores.parquet')))
                checked=d['score'].merge(saved,how='left',on=K+[T],validate='1:1',suffixes=('_calc','_saved'))
                assert np.allclose(checked.anomaly_score_calc,checked.anomaly_score_saved,atol=1e-8,rtol=0)
                assert (checked.is_anomaly_calc==checked.is_anomaly_saved).all()
                for m in ('baseline','graph'):
                    r=ranks[(ranks.detector==det)&(ranks.method==m)].sort_values('rank')
                    assert list(r.service_id)==list(d[m].service_id)
                    assert np.allclose(r.score,d[m].score,atol=1e-8,rtol=0)
                for m in V2_METHODS:
                    assert set(d[m].service_id)==set(d['graph'].service_id)
                    assert d[m].score.between(0,1).all()
                    assert d[m].incoming_coverage.between(0,1).all()
                print(case,det,len(checked),d['score'].is_anomaly.sum(),d['graph'].service_id.head(3).tolist())
        if case=='RCA_0006':
            csv=a.to_csv(index=False).encode()
            x=parse(csv,'test.csv')
            hist=x[x.phase!='test']
            new=x[x.phase=='test']
            sep=prepare(new,hist)
            assert (sep.phase==df.phase).all()
            out2,_=analyze(sep)
            for n in METHODS:assert np.allclose(out2[n]['score'].anomaly_score,out[n]['score'].anomaly_score)
            try:prepare(new,new)
            except ValueError:pass
            else:raise AssertionError("overlapping history")
    # Previously unseen input, first stable then a sustained latency jump
    toy=pd.DataFrame(dict(caller='Shop',callee='Bank',timestamp_ms=np.arange(150)*5000,latency_ms=20))
    fresh=parse(toy.to_csv(index=False).encode(),'new.csv')
    o,_=analyze(prepare(fresh))
    assert all(v[m].empty for v in o.values() for m in ('graph', *V2_METHODS))
    fresh.loc[fresh.index[-5:],Y]=500
    unseen=fresh.tail(5).assign(callee='Other')
    o,h=analyze(prepare(pd.concat([fresh,unseen])))
    assert h.eligible.sum()==1 and all(len(v['graph'])==2 for v in o.values())
    print('PASS - parquet, csv history/new, raw calls, stable series, new edge, changed data')
if __name__=='__main__':main()
