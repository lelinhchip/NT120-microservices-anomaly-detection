"""Check persisted models in a new process, blocking training throughout."""
from unittest.mock import patch
from alibaba_if import *
from engine import compare_v2, V2_METHODS

with patch.object(IsolationForest,'fit',side_effect=AssertionError('unexpected training')):
    meta = metadata()
    b = load_bundle(meta)
    print('loaded',model_path(meta),meta)
    full = (DATA/'graph_latency.parquet').is_file() and all(
        (DATA/f'tv3_if_{part}.parquet').is_file() for part in ('test','validation'))
    if not full:
        print('SKIP full comparison: optional TV2 files missing. Checking packaged demo.')
    for part in (['test','validation'] if full else []):
        ref = pd.read_parquet(DATA/('tv3_if_'+part+'.parquet'))
        for k in KEY:
            ref[k] = ref[k].astype(str)
        if part=='test':
            raw=read_input([part])
            predicted=score(b,raw).dropna(subset=['anomaly_score'])
        else:
            # Check only the calibration scores with the persisted trees.
            predicted=ref[COLS].copy()
            for e,idx in predicted.groupby(KEY).indices.items():
                m,med,_ = b['models'][e]
                predicted.loc[idx,'anomaly_score']=predict(m,med,predicted.iloc[idx])
            predicted['is_anomaly']=predicted.anomaly_score>meta['threshold']
        df=ref.merge(predicted,on=KEY+[T],how='outer',validate='one_to_one',indicator=True)
        err=(df.anomaly_score_x-df.anomaly_score_y).abs()
        bad=(df.is_anomaly_x!=df.is_anomaly_y).sum()
        print(part,len(df),df._merge.value_counts().to_dict(),'max diff',err.max(),'different flags',bad,'alerts',predicted.is_anomaly.sum())
        assert df._merge.eq('both').all() and err.max()<1e-10 and bad==0
    demo=demo_input()
    d=score(b,demo)
    print('demo',len(d),d.anomaly_score.count(),d.is_anomaly.sum())
    assert len(d)==67 and d.anomaly_score.count()==67 and d.is_anomaly.sum()==9
    ranks=ranking(b,d)
    assert set(ranks)=={'baseline','graph'}
    for method,r in ranks.items():
        print(method,r[['rank','service_id','score']].head(3).to_string(index=False))
        wanted=['MS_72770','MS_13141','MS_37691'] if method=='baseline' else ['MS_37691','MS_72770','MS_28758']
        assert list(r.service_id.head(3))==wanted
    v2=compare_v2(d,set(b['topology'][FOCUS]),60000,interval=(START,END))
    assert set(v2)==set(V2_METHODS)
    for method,r in v2.items():
        assert set(r.service_id)==set(ranks['graph'].service_id)
        assert r.score.between(0,1).all()
        print(method,r[['rank','service_id','score']].head(3).to_string(index=False))
    assert score(b,demo.assign(caller='new-'+demo.caller)).is_anomaly.isna().all()
    print('PASS: no fit, sample alerts, rankings, unknown edges')
