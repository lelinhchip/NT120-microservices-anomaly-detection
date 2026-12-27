"""NT120. Compute fresh scores from latency windows, using the team's code."""
import sys
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import json
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.detection.median_mad import detect_median_mad
from src.detection.isolation_forest import detect_isolation_forest
from src.localization.ranking import edge_evidence, graph_components, rank_candidates
from src.localization.ranking_v2 import rank_incidents_v2

K = ['caller','callee']
T = 'window_start_ms'
Y = 'latency_median'
REF = ROOT/'results'/'rcaeval'/'test'/'RCAEval_TV3_TEST_ba5485c17301.zip'
CASES = ('RCA_0006','RCA_0012','RCA_0005')
METHODS = ['Median/MAD','Isolation Forest']
PHASES = ['train','calibration','test']
V2_METHODS = ('v2_temporal', 'v2_coverage', 'v2_combined')


def compare_v2(scores, topology, window_ms, incident_id='session', *, interval=None):
    """Compare V2 variants for the same interval, detector and reference graph.

    The supplied bounds come from the input/test selection, not a root label.
    Missing scores are not imputed as zero. V1 still uses its original pipeline.
    """
    require(isinstance(window_ms, int) and window_ms > 0, 'Cửa sổ phải là số nguyên ms dương.')
    if scores.empty:
        return {method: pd.DataFrame() for method in V2_METHODS}
    part = scores.copy()
    part['window_start'] = part[T].astype('int64')
    # Reject mixed grids rather than silently treating a 60s series as 5s.
    require(part.window_start.mod(window_ms).eq(0).all(),
            'Mốc dữ liệu không cùng lưới thời gian. Chọn đúng độ dài cửa sổ.')
    start, end = interval if interval is not None else (int(part[T].min()), int(part[T].max()) + window_ms)
    episodes = pd.DataFrame([(incident_id, start, end)], columns=['incident_id', 'start_time', 'end_time'])
    ranking = rank_incidents_v2(part, episodes, topology, alpha=.6, window_ms=window_ms, methods=V2_METHODS)
    return {m: ranking.loc[ranking.method.eq(m)].reset_index(drop=True) for m in V2_METHODS}


def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def sample(case):
    require(case in CASES, 'Mã ca không hợp lệ.')
    with ZipFile(REF) as z:
        b = BytesIO(z.read(case+'/latency_windows.parquet'))
        audit = json.loads(z.read(case+'/preparation_audit.json'))
    df = pd.read_parquet(b,columns=K+[T,Y,'phase'])
    df = df[df[T]+5000<=audit['eval_end_ms']].copy()
    df['phase'] = df.phase.replace({'fault':'test'})
    return df, audit['eval_start_ms']

def truth(case):
    require(case in CASES, 'Mã ca không hợp lệ.')
    with ZipFile(REF) as z:
        return pd.read_csv(BytesIO(z.read(case+'/labels.csv'))).iloc[0]['root_cause_service']

def parse(blob,name,step=5000):
    require(0<len(blob)<=50*1024**2,'Mỗi tệp cần có dữ liệu và tối đa 50 MB.')
    if name.lower().endswith('.csv'):
        df = pd.read_csv(BytesIO(blob),encoding='utf-8-sig',float_precision='round_trip',
                         dtype={'caller':'string','callee':'string'},nrows=500001)
    else:
        import pyarrow.parquet as pq
        pf=pq.ParquetFile(BytesIO(blob))
        require(pf.metadata.num_rows<=500000,'Hãy chọn tối đa 500.000 dòng.')
        cols=[n for n in pf.schema_arrow.names if n in K+[T,Y,'timestamp_ms','latency_ms','phase','service']]
        df=pf.read(columns=cols).to_pandas()
    require(0<len(df)<=500000,'Hãy cung cấp từ 1 đến 500.000 dòng.')
    df.columns=[str(n).strip() for n in df.columns]
    require(df.columns.is_unique,'Tên cột bị trùng.')
    require(set(K)<=set(df),'Thiếu cột caller hoặc callee.')
    for k in K:
        df[k]=df[k].astype('string').str.strip()
        require(df[k].notna().all() and df[k].str.len().between(1,100).all(),f'Cột {k} có tên trống hoặc dài hơn 100 ký tự.')
        require(not df[k].str.contains(r'[\x00-\x1f<>]').any(),f'Cột {k} có ký tự không được hỗ trợ.')
        df[k]=df[k].astype(str)
    raw = not {T,Y}<=set(df)
    if raw:
        require({'timestamp_ms','latency_ms'}<=set(df),'Cần window_start_ms và latency_median hoặc timestamp_ms và latency_ms.')
        df[T]=df['timestamp_ms']
        df[Y]=df['latency_ms']
    for k in (T,Y):
        df[k]=pd.to_numeric(df[k],errors='coerce')
        require(np.isfinite(df[k]).all() and df[k].ge(0).all(),f'Cột {k} phải chứa số hữu hạn, không âm.')
    require(df[T].le(9000000000000).all() and df[T].mod(1).eq(0).all(),'Thời gian phải là số nguyên mili giây.')
    df[T]=df[T].astype('int64')
    df[Y]=df[Y].astype(float)
    if 'service' in df:
        require(df.service.notna().all(),'Không để trống cột service.')
        df['service']=df.service.astype(str)
    else:
        df['service']='default'
    if raw:
        df[T]=(df[T]//step)*step
        df=df.groupby(['service']+K+[T],as_index=False,observed=True)[Y].median()
    cols=['service']+K+[T,Y]+(['phase'] if 'phase' in df else [])
    return df[cols].copy()

def train_cal(history):
    history=history.copy()
    ts=np.sort(history[T].unique())
    require(len(ts)>=80,'Lịch sử cần ít nhất 80 mốc thời gian, với ít nhất 60 mốc train và 20 mốc hiệu chỉnh trên một cạnh.')
    cut=ts[max(60,int(len(ts)*2/3))]
    history['phase']=np.where(history[T]<cut,'train','calibration')
    return history

def prepare(frame,history=None,pct=20,byphase=False):
    frame=frame.copy()
    if history is not None:
        require(history[T].max()<frame[T].min(),'Toàn bộ lịch sử phải sớm hơn tệp mới. Kiểm tra trùng cửa sổ và mốc thời gian.')
        frame['phase']='test'
        frame=pd.concat([train_cal(history),frame],ignore_index=True)
    elif byphase:
        require('phase' in frame,'Không tìm thấy cột phase.')
        frame['phase']=frame.phase.astype(str).str.strip().str.lower().replace({'fault':'test','validation':'calibration'})
    else:
        ts=np.sort(frame[T].unique())
        require(len(ts)>=81,'Cần có lịch sử trước khoảng mới. Hãy tải thêm tệp lịch sử hoặc dùng tệp mẫu.')
        cut=ts[int(len(ts)*(100-pct)/100)]
        frame=pd.concat([train_cal(frame[frame[T]<cut]),frame[frame[T]>=cut].assign(phase='test')],ignore_index=True)
    require(set(frame.phase)==set(PHASES),'Cần đủ ba phần train, calibration, test theo thời gian.')
    for a,b in zip(PHASES,PHASES[1:]):
        require(frame.loc[frame.phase==a,T].max()<frame.loc[frame.phase==b,T].min(),'Ba phần thời gian phải theo thứ tự và không được chồng chéo.')
    require(not frame.duplicated(K+[T]).any(),'Khóa caller, callee, window_start_ms bị trùng. Hãy gộp lại theo cạnh và cửa sổ.')
    require('service' not in frame or frame.service.nunique()==1,'Mỗi lần phân tích chỉ chọn một ứng dụng.')
    frame=frame[K+[T,Y,'phase']].sort_values(K+[T]).reset_index(drop=True)
    frame['window_start']=pd.to_datetime(frame[T],unit='ms',utc=True)
    return frame

def analyze(frame,eps=0.001,window_ms=5000):
    require(isinstance(window_ms,int) and window_ms>0, 'Độ dài cửa sổ phải dương.')
    require(frame[T].mod(window_ms).eq(0).all(), 'Mốc dữ liệu không cùng lưới thời gian. Chọn đúng độ dài cửa sổ.')
    counts=frame.groupby(K+['phase']).size().unstack(fill_value=0).reindex(columns=PHASES,fill_value=0)
    counts['eligible']=(counts.train>=60)&(counts.calibration>=20)
    eligible=counts[counts.eligible].index
    require(len(eligible)>0,'Chưa có cạnh đủ 60 cửa sổ train và 20 cửa sổ hiệu chỉnh. Hãy thêm dữ liệu lịch sử.')
    require(len(eligible)<=300,'Chọn tối đa 300 cạnh đủ điều kiện mỗi lần để tránh quá tải máy.')
    df=frame[pd.MultiIndex.from_frame(frame[K]).isin(eligible)].copy()
    require(df.phase.eq('test').any(),'Không có cạnh trong phần mới khớp với các cạnh đủ lịch sử.')
    train=frame[frame.phase.eq('train')]
    topology=set(train[K].itertuples(index=False,name=None))
    cut=df.loc[df.phase=='calibration','window_start'].min()
    mad=detect_median_mad(df,history_size=30,min_samples=20,threshold=np.inf,epsilon=eps)
    forest=detect_isolation_forest(df,train_end=cut,features=[Y],min_samples=60,
                                   n_estimators=100,random_state=42,threshold=np.inf)
    med=train.groupby(K)[Y].median().rename('train_median')
    forest=forest.join(med,on=K,validate='many_to_one')
    raw=forest.anomaly_score.copy()
    forest['anomaly_score']=raw.where(forest[Y]>forest.train_median,0.).where(raw.notna())
    outputs={}
    for name,d in zip(METHODS,[mad,forest]):
        threshold=float(d.loc[d.phase.eq('calibration'),'anomaly_score'].quantile(.95))
        require(np.isfinite(threshold),'Không tính được ngưỡng. Kiểm tra lại phần hiệu chỉnh.')
        part=d.loc[d.phase.eq('test') & d.anomaly_score.notna()].copy()
        part['is_anomaly']=part.anomaly_score>threshold
        edges=edge_evidence(part)
        comp,g=graph_components(edges,topology)
        ranks={method:rank_candidates(comp,'session',method,alpha=.6) for method in ('baseline','graph')}
        test = frame.loc[frame.phase.eq('test'), T]
        interval = (int(test.min()), int(test.max()) + window_ms)
        v2 = compare_v2(part, topology, window_ms, interval=interval)
        outputs[name]=dict(score=part,threshold=threshold,edges=edges,components=comp,topology=topology,**ranks,**v2)
    return outputs,counts.reset_index()
