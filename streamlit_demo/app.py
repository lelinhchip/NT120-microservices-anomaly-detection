"""Interactive NT120 detector and service ranking demo."""
from hashlib import sha256
from html import escape
import json
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from engine import CASES, METHODS, K, T, Y, REF, V2_METHODS, sample, truth, parse, prepare, analyze
from rca_compare import show_comparison

st.set_page_config(page_title="NT120 · Phân tích sự cố",layout="wide",initial_sidebar_state="expanded")
st.markdown("""
<style>
.block-container {max-width:1380px;padding-top:2.5rem}
h1,h2,h3 {color:#102c49;letter-spacing:-.025em}
[data-testid="stSidebar"] {background:#f2f7fa}
[data-testid="stMetric"] {padding:12px 16px;border:1px solid #dce7ed;border-radius:12px}
[data-testid="stMetricValue"] {font-weight:650;color:#0c716a}
.eyebrow {font-weight:750;color:#08796e;font-size:.8rem;letter-spacing:.12em;text-transform:uppercase}
.rankline {display:flex;align-items:center;gap:12px;padding:12px 14px;margin-bottom:6px;
border-radius:9px;background:#f2f6fa;color:#132f49}
.rankline.top {color:#075f56;background:#e1f5ee}
.rankline strong {flex:1;overflow-wrap:anywhere}
.rankline span {font-variant-numeric:tabular-nums;font-weight:650}
.rankline small {opacity:.75}
</style>""",unsafe_allow_html=True)

def csv_bytes(df):
    x=df.copy()
    for col in x.select_dtypes(include=['object','string','category']):
        x[col]=x[col].map(lambda s: "'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s)
    return x.to_csv(index=False).encode('utf-8-sig')

def show_error(e):
    st.error('Chưa thể phân tích dữ liệu.')
    st.text(str(e)[:500])
    st.stop()

def fmt(val):
    return f'{val:.4f}'.replace('.',',')

def draw_rank(rows):
    if rows.empty:
        st.caption('Không có ứng viên.')
    for r in rows.head(3).itertuples():
        cls='top' if r.rank==1 else ''
        st.markdown(f'<div class="rankline {cls}"><small>0{r.rank}</small><strong>{escape(str(r.service_id))}</strong><span>{fmt(r.score)}</span></div>',unsafe_allow_html=True)

def draw_chart(pair,outputs,origin):
    fig=make_subplots(rows=3,cols=1,shared_xaxes=True,vertical_spacing=.10,
                      subplot_titles=['Độ trễ trung vị']+METHODS)
    for i,n in enumerate(METHODS):
        d=outputs[n]
        a=d['score']
        a=a[(a.caller==pair[0])&(a.callee==pair[1])].sort_values(T)
        t=(a[T]-origin)/1000
        if i==0:
            fig.add_trace(go.Scatter(x=t,y=a[Y],mode='lines+markers',name='Độ trễ',line_color='#16385a'),row=1,col=1)
        j=i+2
        fig.add_trace(go.Scatter(x=t,y=a.anomaly_score,mode='lines+markers',name=n,line_color='#0b8175'),row=j,col=1)
        m=a.is_anomaly
        fig.add_trace(go.Scatter(x=t[m],y=a.loc[m,'anomaly_score'],mode='markers',name='Cảnh báo',
            marker=dict(color='#cf570a',size=9,line=dict(width=1,color='white'))),row=j,col=1)
        fig.add_hline(y=d['threshold'],line_dash='dash',line_color='#ce5b10',
            annotation_text='Ngưỡng '+fmt(d['threshold']),annotation_position='top right',row=j,col=1)
    fig.update_xaxes(title_text='Giây từ đầu khoảng kiểm tra',row=3,col=1)
    fig.update_yaxes(rangemode='tozero',gridcolor='#e4edf0')
    fig.update_layout(height=580,margin=dict(t=40,b=25,l=15,r=15),hovermode='x unified',showlegend=False)
    st.plotly_chart(fig,use_container_width=True,config={'displaylogo':False})

st.markdown('<div class="eyebrow">NT120 &nbsp; / &nbsp; Microservices</div>',unsafe_allow_html=True)
st.title('Phân tích sự cố dịch vụ')
st.caption('Phát hiện bất thường trên từng cạnh gọi và xếp hạng dịch vụ cần kiểm tra trong một khoảng thời gian.')

with st.sidebar:
    st.header('Dữ liệu đầu vào')
    choices=['Dữ liệu mẫu','Tải tệp mới'] if REF.is_file() else ['Tải tệp mới']
    saved='Alibaba · Mô hình đã lưu'
    choices.append(saved)
    mode=st.radio('Nguồn dữ liệu',choices,label_visibility='collapsed',index=choices.index(saved) if st.query_params.get('mode')=='alibaba' else 0)
    demo=mode==choices[0] and REF.is_file()

if mode==saved:
    try:
        from alibaba_view import show
        show(draw_rank, csv_bytes)
    except Exception as e:
        show_error(e)
    st.stop()

with st.sidebar:
    case=None
    history=None
    origin=None
    pct=20
    eps=.001
    step=5
    byphase=True
    if demo:
        case=st.selectbox('Ca RCAEval',CASES)
        try:
            data,origin=sample(case)
        except Exception as e: show_error(e)
        st.caption('Cửa sổ 5 giây · Độ trễ tính bằng ms. Mẫu chỉ dùng dữ liệu đầu vào và mốc thời gian.')
        st.download_button('Tải CSV mẫu',csv_bytes(data),case+'.csv','text/csv',width='stretch')
    else:
        separate=st.checkbox('Dùng tệp lịch sử riêng')
        upload=st.file_uploader('Dữ liệu mới' if separate else 'Dữ liệu phân tích',type=['csv','parquet'],key='current')
        hist=st.file_uploader('Lịch sử bình thường',type=['csv','parquet'],key='past') if separate else None
        step=st.selectbox('Độ dài cửa sổ (giây)',[5,10,30,60],help='Chọn đúng độ dài của dữ liệu đã chia cửa sổ; với lời gọi thô, cửa sổ này dùng để gộp.')
        if st.checkbox('Dùng sàn MAD bằng 1',help='Dành cho đơn vị gốc Alibaba. Mặc định dùng 0,001 cho ms.'):
            eps=1.
        if upload and (not separate or hist):
            try:
                data=parse(upload.getvalue(),upload.name,step*1000)
                if hist:
                    history=parse(hist.getvalue(),hist.name,step*1000)
                    for x,y in [(data,history),(history,data)]:
                        if set(x.service)=={'default'} and y.service.nunique()==1:
                            x['service']=y.service.iloc[0]
                apps=set(data.service)
                if separate: apps=apps.intersection(history.service)
                if not apps: raise ValueError('Hai tệp không cùng mã service.')
                appid=st.selectbox('Ứng dụng',sorted(apps)) if len(apps)>1 else next(iter(apps))
                data=data[data.service==appid]
                if separate: history=history[history.service==appid]
                byphase=not separate and 'phase' in data and st.checkbox('Chia theo cột phase',value=True)
                if not separate and not byphase:
                    pct=st.slider('Tỷ lệ mốc thời gian cuối để kiểm tra (%)',1,50,20)
            except Exception as e: show_error(e)
        else: data=None
    st.divider()
    st.caption('Mỗi cạnh cần ít nhất 60 cửa sổ train và 20 cửa sổ hiệu chỉnh. Chỉ dùng lịch sử bình thường để thiết lập mốc so sánh.')

if not demo:
    with st.expander('Cấu trúc tệp và cách chia dữ liệu',expanded=data is None):
        st.markdown("""**CSV UTF-8 hoặc Parquet** · Mỗi tệp tối đa 50 MB và 500.000 dòng. Chọn một ứng dụng nếu có cột **service**.

- **Đã chia cửa sổ** gồm caller, callee, window_start_ms, latency_median. Mỗi cạnh có một dòng cho mỗi mốc. Có thể thêm phase theo thứ tự train, calibration, test.
- **Từng lời gọi** gồm caller, callee, timestamp_ms, latency_ms. Ứng dụng gộp theo cửa sổ rồi lấy trung vị. Không dùng phase khi gộp lời gọi thô.
- **Hai tệp** cần cùng đơn vị và cách chia cửa sổ. Toàn bộ lịch sử phải sớm hơn dữ liệu mới. Nếu không chia theo phase, khoảng 2/3 lịch sử dùng để train và phần còn lại để hiệu chỉnh.""")
        st.code("caller,callee,window_start_ms,latency_median,phase\nfrontend,checkout,0,12.5,train\nfrontend,checkout,5000,13.2,train",language='csv')
        st.info('Bạn có thể tải CSV từ Dữ liệu mẫu rồi đưa lại vào đây. Không cần cung cấp điểm, cờ cảnh báo hay nhãn nguyên nhân.')
    if data is None:
        st.session_state.pop('run',None)
        st.stop()

try:
    frame=prepare(data,history,pct,byphase)
except Exception as e: show_error(e)
if origin is None: origin=int(frame.loc[frame.phase=='test',T].min())
sig=sha256(pd.util.hash_pandas_object(frame,index=False).values.tobytes()).hexdigest()
key=(sig,eps,case,step)
cols=st.columns(4)
cols[0].metric('Cạnh gọi',len(frame[K].drop_duplicates()))
for col,phase,label in zip(cols[1:],['train','calibration','test'],['Train','Hiệu chỉnh','Kiểm tra']):
    col.metric(label,f"{frame.phase.eq(phase).sum():,}".replace(',','.'))
st.caption('Số dòng theo từng phần. Một dòng tương ứng với một cạnh trong một cửa sổ thời gian.')
with st.expander('Xem dữ liệu trước khi tính điểm'):
    st.dataframe(frame.drop(columns='window_start').head(200),hide_index=True,width='stretch')
    st.caption('Hiển thị tối đa 200 dòng đầu. Mỗi lần phân tích coi toàn bộ phần kiểm tra là một sự cố.')
clicked=st.button('Chạy cả 2 detector',type='primary',width='stretch')
if st.session_state.get('run',(None,))[0]!=key:
    st.session_state.pop('run',None)
if clicked or (demo and 'run' not in st.session_state):
    st.session_state.pop('run',None)
    try:
        with st.spinner('Đang tính Median/MAD, huấn luyện Isolation Forest và xếp hạng dịch vụ…'):
            outputs,counts=analyze(frame,eps,window_ms=step*1000)
            st.session_state.run=(key,outputs,counts)
    except Exception as e: show_error(e)
if 'run' not in st.session_state:
    st.info('Dữ liệu đã sẵn sàng. Nhấn nút bên trên để tính điểm mới.')
    st.stop()
_,outputs,counts=st.session_state.run
excluded=counts[(~counts.eligible)&(counts.test>0)]
if len(excluded):
    st.warning(f'{len(excluded)} cạnh bị loại vì thiếu lịch sử. Xem chi tiết ở phần kiểm tra dữ liệu.')
with st.expander('Kiểm tra dữ liệu từng cạnh'):
    st.dataframe(counts,hide_index=True,width='stretch')
    st.caption('eligible cho biết cạnh có đủ lịch sử. Các cạnh không có dữ liệu kiểm tra không tham gia xếp hạng.')
for col,n in zip(st.columns(2),METHODS):
    v=outputs[n]
    with col.container(border=True):
        st.subheader(n)
        st.markdown(f"**{int(v['score'].is_anomaly.sum())} cảnh báo** trên {len(v['score'])} cửa sổ theo cạnh")
        st.caption('Ngưỡng phân vị 95% trên tập hiệu chỉnh · '+fmt(v['threshold']))
st.subheader('Top 3 dịch vụ cần kiểm tra')
detector=st.radio('Chọn kết quả',METHODS,index=1,horizontal=True,label_visibility='collapsed')
d=outputs[detector]
rank=d['graph']
if rank.empty:
    st.info('Không có cảnh báo từ detector này nên không xếp hạng dịch vụ.')
else:
    if d['edges'].s.nunique()==1:
        st.warning('Mọi cạnh có cùng điểm sau chuẩn hóa. Các hạng đồng điểm chỉ được sắp theo tên dịch vụ.')
    for col,method,title in zip(st.columns(2),['baseline','graph'],['Baseline · Điểm A','Đồ thị · Điểm R']):
        with col:
            st.markdown('**'+title+'**')
            draw_rank(d[method])
    st.caption('Điểm dùng để xếp thứ tự ưu tiên điều tra. Điểm cao không xác nhận dịch vụ là nguyên nhân. Nếu có ít hơn 3 ứng viên, chỉ hiện các dịch vụ hiện có.')
    target=None
    if demo and st.checkbox('Đối chiếu nhãn thật của ca mẫu',key='label_'+case):
        target=truth(case)
        hit=rank[rank.service_id==target]
        place='ngoài danh sách' if hit.empty else 'hạng '+str(hit.iloc[0]['rank'])
        st.info(f'Nhãn thật là {target} · {place} theo đồ thị.')
    with st.expander('Giải thích từng bước tính A, U, P và R'):
        service=st.selectbox('Dịch vụ cần giải thích',rank.service_id.tolist())
        comp=d['components'].set_index('service_id')
        row=comp.loc[service]
        edges=d['edges']
        incoming=edges[(edges.callee==service)&(edges.caller!=service)].copy()
        incoming=incoming.loc[[p in d['topology'] for p in incoming[K].itertuples(index=False,name=None)]]
        incoming['A(caller)']=incoming.caller.map(comp.A)
        incoming['min(A, s)']=incoming[['A(caller)','s']].min(axis=1)
        st.write('**1. Điểm cạnh** lấy điểm bất thường lớn nhất trên mỗi cạnh trong khoảng kiểm tra rồi chuẩn hóa min–max trên tất cả các cạnh. Nếu mọi điểm bằng nhau, s bằng 0.')
        st.dataframe(edges[(edges.caller==service)|(edges.callee==service)],hide_index=True,width='stretch')
        st.write(f'**2. A = {fmt(row.A)}** lấy s lớn nhất trong các cạnh đi vào. Chỉ khi không có cạnh vào mới lấy s lớn nhất trong các cạnh đi ra.')
        st.write('**3. U** lấy giá trị lớn nhất ở cột cuối trong các caller khác chính dịch vụ đang xét. Nếu không có caller phù hợp, U bằng 0.')
        if not incoming.empty:
            st.dataframe(incoming[['caller','s','A(caller)','min(A, s)']],hide_index=True,width='stretch')
        st.write(f'**U = {fmt(row.support)}**')
        st.write(f'**4. P** = 0,5 × max({fmt(row.incoming)} − {fmt(row.outgoing)}, 0) + 0,5 × {fmt(row.support)} = **{fmt(row.P)}**')
        st.write(f'**5. R** = 0,6 × {fmt(row.A)} + 0,4 × {fmt(row.P)} = **{fmt(.6*row.A+.4*row.P)}**')
        st.caption('Tính với độ chính xác đầy đủ, hiển thị làm tròn 4 chữ số thập phân.')
        st.dataframe(rank[['rank','service_id','score','A','P']],hide_index=True,width='stretch')
    show_comparison({m:d[m] for m in ('baseline','graph',*V2_METHODS)},draw_rank,key='case_'+detector,true_service=target)
st.divider()
st.subheader('Cảnh báo trên từng lời gọi')
summary=pd.concat([outputs[m]['score'].groupby(K).is_anomaly.sum().rename(m) for m in METHODS],axis=1)
summary=summary.loc[summary.sum(axis=1).sort_values(ascending=False).index]
pairs=summary.index.tolist()
special=('recommendationservice','productcatalogservice')
pair=st.selectbox('Cạnh cần xem',pairs,index=pairs.index(special) if special in pairs else 0,
                  format_func=lambda x:' → '.join(x))
st.caption('Chấm cam là cửa sổ vượt ngưỡng. Đường đứt là ngưỡng riêng của từng detector.')
draw_chart(pair,outputs,origin)
with st.expander('Sơ đồ lời gọi và số cảnh báo'):
    st.caption('Nhãn cạnh theo thứ tự Median/MAD và Isolation Forest. Hiển thị tối đa 25 cạnh, ưu tiên cạnh đang chọn và các cạnh có nhiều cảnh báo.')
    subset=[pair]+[p for p in pairs if p!=pair][:24]
    names=sorted({s for p in subset for s in p})
    ids={s:'n'+str(i) for i,s in enumerate(names)}
    dot=['digraph calls {','rankdir=LR;','node [shape=box,style="filled,rounded",color="#0c716a",fontcolor="white"];']
    for s in names:
        dot.append(f'{ids[s]} [label={json.dumps(s,ensure_ascii=False)}];')
    for p in subset:
        c='#d65d10' if p==pair else '#407784'
        label=' / '.join(str(int(e)) for e in summary.loc[p].tolist())
        dot.append(f'{ids[p[0]]} -> {ids[p[1]]} [label="{label}",color="{c}",fontcolor="{c}"];')
    st.graphviz_chart('\n'.join(dot+['}']),width='stretch')
    st.dataframe(summary.reset_index(),hide_index=True,width='stretch')
with st.expander('Điểm và ngưỡng trên cạnh đang chọn'):
    score=outputs[METHODS[0]]['score']
    table=score.loc[(score.caller==pair[0])&(score.callee==pair[1]),[T,Y]].copy()
    table.insert(0,'Giây',(table[T]-origin)/1000)
    for n in METHODS:
        part=outputs[n]['score']
        table=table.merge(part[(part.caller==pair[0])&(part.callee==pair[1])][[T,'anomaly_score','is_anomaly']].rename(columns={'anomaly_score':n,'is_anomaly':'Cảnh báo '+n}),on=T)
    st.dataframe(table.drop(columns=T),hide_index=True,width='stretch')
st.subheader('Xuất kết quả')
a,b=st.columns(2)
all_scores=pd.concat([r['score'][K+[T,Y,'anomaly_score','is_anomaly']].assign(detector=m,threshold=r['threshold']) for m,r in outputs.items()])
all_ranks=pd.concat([r[method].astype({'P':'float64'}).assign(detector=m) for m,r in outputs.items() for method in ('baseline','graph',*V2_METHODS)])
a.download_button('Tải điểm của cả hai detector',csv_bytes(all_scores),'detector_scores.csv','text/csv',width='stretch')
b.download_button('Tải bảng xếp hạng',csv_bytes(all_ranks),'service_ranking.csv','text/csv',width='stretch')
st.caption('Median/MAD dùng tối đa 30 cửa sổ trước đó. Isolation Forest dùng 100 cây trên từng cạnh và chỉ giữ điểm khi độ trễ cao hơn trung vị train. Cả hai dùng điều kiện điểm > ngưỡng.')
