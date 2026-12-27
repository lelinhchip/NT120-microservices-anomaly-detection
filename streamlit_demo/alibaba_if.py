"""Rebuild, persist and replay TV2's Alibaba Isolation Forest experiment."""
import hashlib
import json
import os
import tempfile
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd
import joblib
import sklearn
from sklearn.ensemble import IsolationForest
from engine import ROOT, K, T, Y, require, edge_evidence, graph_components, rank_candidates

DATA = ROOT / 'results' / 'full_dataset_detection'
HERE = Path(__file__).resolve().parent
BUNDLED = HERE / 'models'
STORE = HERE / '.local_models'
INDEX = STORE / 'current.json'
SAMPLE = HERE / 'examples' / 'Alibaba_IF_180s.csv'
TRAIN_FILES = ('graph_latency.parquet', 'call_graph.parquet', 'experiment_config.json')

def active_index():
    return INDEX if INDEX.is_file() else BUNDLED / 'current.json'

def can_train():
    return all((DATA / name).is_file() for name in TRAIN_FILES)

KEY = ['service'] + K
COLS = KEY + [T, Y]
FOCUS = 'S_119467097'
START = 1112100000
END = 1112280000

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''):
            h.update(block)
    return h.hexdigest()

def read_input(parts):
    df = pd.read_parquet(DATA/'graph_latency.parquet', columns=COLS,
                         filters=[('valid_latency','=',True), ('split','in',list(parts))])
    for k in KEY:
        df[k] = df[k].astype(str)
    require(not df.duplicated(KEY+[T]).any(), 'Trùng cạnh và cửa sổ.')
    require(np.isfinite(df[Y]).all() and df[Y].ge(0).all(), 'Độ trễ không hợp lệ.')
    return df.sort_values(KEY+[T]).reset_index(drop=True)

def predict(model, median, rows):
    scores = -model.score_samples(rows[[Y]])
    return np.where(rows[Y].to_numpy() > median, scores, 0.)

def build(progress=None):
    cfg = json.loads((DATA/'experiment_config.json').read_text(encoding='utf-8'))
    params = cfg['isolation_forest']
    split = cfg['split']
    train = read_input(['train'])
    val = read_input(['validation'])
    require(train[T].max() < split['train_end_ms'] <= val[T].min()
            and val[T].max() < split['validation_end_ms'], 'Sai mốc train/validation.')
    val_groups = val.groupby(KEY,sort=False).indices
    graph = pd.read_parquet(DATA/'call_graph.parquet')
    topology = {str(app):list(g[K].itertuples(index=False,name=None))
                for app,g in graph.groupby('service',observed=True)}
    allowed = set(graph.loc[graph.eligible,KEY].itertuples(index=False,name=None))
    models, cal = {}, []
    for edge, g in train.groupby(KEY,sort=False):
        if len(g) < params['min_samples']:
            continue
        model = IsolationForest(n_estimators=params['n_estimators'], contamination='auto',
                                random_state=params['random_state'])
        model.fit(g[[Y]])
        med = float(g[Y].median())
        models[edge] = (model, med, len(g))
        if edge in val_groups:
            cal.append(predict(model, med, val.iloc[val_groups[edge]]))
        if progress and (len(models)%5==0 or len(models)==len(allowed)):
            progress(len(models), len(allowed))
    require(set(models)==allowed and len(models)==cfg['eligible_edges'], 'Sai tập cạnh đủ lịch sử.')
    scores = np.concatenate(cal)
    threshold = float(np.quantile(scores, cfg['calibration']['quantile']))
    require(np.isfinite(threshold), 'Không tính được ngưỡng.')
    meta = dict(created=datetime.now().isoformat(timespec='seconds'), sklearn=sklearn.__version__,
                threshold=threshold, original_threshold=params['threshold'], trees=params['n_estimators'],
                seed=params['random_state'], train=sum(v[2] for v in models.values()),
                validation=len(scores), n=len(models), window_ms=cfg['window_ms'],
                start_ms=split['validation_end_ms'], apps={s:sum(k[0]==s for k in models) for s in topology})
    STORE.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STORE) as folder:
        path = Path(folder)/'payload.joblib'
        joblib.dump(dict(meta=meta, models=models, topology=topology),path,compress=1)
        sha = digest(path)
        item = dict(meta, sha256=sha, size=path.stat().st_size)
        index = Path(folder)/'index.json'
        index.write_text(json.dumps(item,indent=2),encoding='utf-8')
        os.replace(path, STORE / model_filename(item))
        os.replace(index, INDEX)
    return item

def model_filename(meta):
    sha = meta['sha256']
    require(len(sha)==64 and all(c in '0123456789abcdef' for c in sha), 'Mã tệp không hợp lệ.')
    return 'alibaba_if_'+sha[:16]+'.joblib'

def model_path(meta):
    name = model_filename(meta)
    return (STORE if (STORE / name).is_file() else BUNDLED) / name

def metadata():
    return json.loads(active_index().read_text(encoding='utf-8'))

def load_bundle(meta):
    # Load only the bundled or locally trained model. Never load an uploaded joblib file.
    path = model_path(meta)
    require(meta['sklearn']==sklearn.__version__, 'Khác phiên bản scikit-learn. Cần huấn luyện lại.')
    require(digest(path)==meta['sha256'], 'Tệp mô hình không khớp mã kiểm tra.')
    bundle = joblib.load(path)
    require(all(meta[k]==v for k,v in bundle['meta'].items()), 'Thông tin mô hình không khớp.')
    return bundle

def demo_input(app=FOCUS, start=START, end=END):
    if (app, start, end) == (FOCUS, START, END):
        return pd.read_csv(SAMPLE, usecols=COLS, float_precision='round_trip')
    df = pd.read_parquet(DATA/'graph_latency.parquet',columns=COLS,
        filters=[('service','=',app),('split','=','test'),('valid_latency','=',True),
                 (T,'>=',start),(T,'<',end)])
    for k in KEY:
        df[k] = df[k].astype(str)
    return df.sort_values(KEY+[T]).reset_index(drop=True)

def score(bundle, df):
    meta = bundle['meta']
    require(len(df)>0 and df[T].min()>=meta['start_ms'], 'Chỉ chấp nhận dữ liệu sau validation.')
    require(df[T].mod(meta['window_ms']).eq(0).all(), 'Mốc phải là bội số 60.000 ms.')
    require(not df.duplicated(KEY+[T]).any(), 'Trùng cạnh và cửa sổ.')
    data = df[COLS].reset_index(drop=True).copy()
    a = np.full(len(data),np.nan)
    for edge, idx in data.groupby(KEY,observed=True).indices.items():
        if edge in bundle['models']:
            model, median, _ = bundle['models'][edge]
            a[idx] = predict(model,median,data.iloc[idx])
    data['anomaly_score'] = a
    data['is_anomaly'] = pd.array(a>meta['threshold'],dtype='boolean')
    data.loc[np.isnan(a),'is_anomaly'] = pd.NA
    return data

def ranking(bundle, scored):
    require(scored.service.nunique()==1, 'Chỉ xếp hạng một ứng dụng mỗi lần.')
    part = scored.dropna(subset=['anomaly_score']).copy()
    require(len(part)>0, 'Không có cạnh nào khớp với mô hình.')
    if not part.is_anomaly.any():
        return {}
    part['window_start'] = pd.to_datetime(part[T],unit='ms')
    edges = edge_evidence(part)
    comp,_ = graph_components(edges,set(bundle['topology'][part.service.iloc[0]]))
    return {method:rank_candidates(comp,'alibaba',method,alpha=.6) for method in ['baseline','graph']}

if __name__ == '__main__':
    print(json.dumps(build(lambda n,t:print(n,t) if n%25==0 else None),indent=2))
