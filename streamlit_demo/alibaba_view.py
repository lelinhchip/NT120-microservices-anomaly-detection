"""Streamlit page for the saved Alibaba detector."""
import time
import streamlit as st
import pandas as pd
from hashlib import sha256
from engine import parse, require, T, Y, K, compare_v2
from rca_compare import show_comparison
import alibaba_if as ai

def show(draw_rank, csv_bytes):
    st.subheader('Alibaba · Isolation Forest')
    st.caption('Mỗi cạnh gọi của từng ứng dụng có một mô hình riêng. Cửa sổ 60 giây, độ trễ theo đơn vị gốc.')
    with st.expander('Huấn luyện và lưu mô hình',expanded=not ai.active_index().exists()):
        st.write('Đọc graph_latency.parquet của TV2. Chỉ fit trên train, sau đó lấy phân vị 95% của điểm validation làm ngưỡng chung cho cả ba ứng dụng. Dữ liệu test không tham gia hai bước này.')
        if not ai.can_train():
            st.info('Mô hình và mẫu test có sẵn. Muốn huấn luyện lại, hãy lấy ba tệp TV2 theo README trong streamlit_demo.')
        else:
            st.caption('Phiên bản huấn luyện lại sẽ được ưu tiên trên máy này. Mô hình đi kèm repo được giữ nguyên.')
        if st.button('Huấn luyện và lưu trên máy',key='ali_train',disabled=not ai.can_train()):
            bar=st.progress(0)
            with st.spinner('Đang đọc dữ liệu và huấn luyện…'):
                ai.build(lambda n,total:bar.progress(n/total,text=f'Đã huấn luyện {n}/{total} cạnh'))
            bar.empty()
            st.session_state.pop('ali_result',None)
            st.success('Đã lưu mô hình. Có thể nạp lại ngay.')
    if not ai.active_index().exists():
        st.info('Chưa có bộ mô hình. Hãy chạy bước huấn luyện một lần.')
        return
    meta=ai.metadata()
    cols=st.columns(4)
    for c,label,val in zip(cols,['Mô hình đã lưu','Cây mỗi mô hình','Dòng train','Ngưỡng IF'],
                            [meta['n'],meta['trees'],f"{meta['train']:,}".replace(',','.'),f"{meta['threshold']:.6f}"]):
        c.metric(label,val)
    with st.expander('Xem tệp mô hình và cấu hình đã lưu'):
        st.code(str(ai.model_path(meta)),language=None)
        st.caption(f"{meta['created']} · scikit-learn {meta['sklearn']} · {meta['size']/1048576:.1f} MiB · {meta['validation']:,} dòng validation")
        st.dataframe(pd.DataFrame(list(meta['apps'].items()),columns=['Ứng dụng','Số mô hình']),hide_index=True,width='stretch')
        st.caption('Tệp lưu cây đã học, trung vị train cho từng cạnh, ngưỡng và đồ thị tham chiếu. Chỉ nạp tệp do ứng dụng tạo cục bộ.')
        st.code('SHA-256  '+meta['sha256'],language=None)
    if abs(meta['threshold']-meta['original_threshold'])>1e-10:
        st.warning(f"Ngưỡng khác thí nghiệm gốc ({meta['original_threshold']:.6f}).")
    sample_mode,upload_mode='Mẫu test 180 giây','Tải dữ liệu Alibaba mới'
    selected=st.radio('Dữ liệu cần chấm điểm',[sample_mode,upload_mode],horizontal=True,key='ali_input')
    if selected==sample_mode:
        data=ai.demo_input()
        st.markdown(f'**{ai.FOCUS}** · Từ {ai.START} đến trước {ai.END} ms · 3 cửa sổ test')
    else:
        st.caption('CSV hoặc Parquet, một ứng dụng, cùng đơn vị Alibaba. Dùng các cột service, caller, callee, window_start_ms, latency_median. Mốc từ 967680000 ms, chia hết cho 60000. Chọn một khoảng sự cố cho mỗi lần xếp hạng.')
        file=st.file_uploader('Dữ liệu 60 giây',type=['csv','parquet'],key='ali_file')
        if file is None:
            return
        data=parse(file.getvalue(),file.name,60000)
        require(data.service.nunique()==1 and data.service.iloc[0] in meta['apps'],'Cần đúng một mã ứng dụng có mô hình đã lưu.')
        st.write('Ứng dụng',data.service.iloc[0])
    data=data[ai.COLS]
    with st.expander('Xem dữ liệu đầu vào'):
        st.dataframe(data.head(200),hide_index=True,width='stretch')
        st.download_button('Tải dữ liệu đầu vào CSV',csv_bytes(data),'Alibaba_IF.csv','text/csv')
    key=(meta['sha256'],selected,sha256(pd.util.hash_pandas_object(data,index=False).values.tobytes()).hexdigest())
    if st.session_state.get('ali_result',(None,))[0]!=key:
        st.session_state.pop('ali_result',None)
    if st.button('Nạp mô hình và chấm điểm',type='primary',width='stretch',key='ali_predict'):
        st.session_state.pop('ali_result',None)
        start=time.perf_counter()
        with st.spinner('Đang kiểm tra tệp, nạp mô hình và tính điểm…'):
            bundle=ai.load_bundle(meta)
            scored=ai.score(bundle,data)
            ranks=ai.ranking(bundle,scored)
            if ranks:
                ranks.update(compare_v2(scored.dropna(subset=['anomaly_score']),
                                        set(bundle['topology'][data.service.iloc[0]]),
                                        int(meta['window_ms']),incident_id='alibaba',
                                        interval=(int(data[T].min()),int(data[T].max())+int(meta['window_ms']))))
            del bundle
            st.session_state.ali_result=(key,scored,ranks,time.perf_counter()-start)
    if 'ali_result' not in st.session_state:
        st.info('Nhấn nút trên để đọc mô hình từ ổ đĩa. Bước này không huấn luyện lại.')
        return
    _,scored,ranks,elapsed=st.session_state.ali_result
    valid=scored.dropna(subset=['anomaly_score'])
    st.success(f'Đã nạp từ ổ đĩa · Không huấn luyện lại · {elapsed:.2f} giây')
    st.write(f"**{len(valid)} / {len(data)}** dòng được chấm · **{len(valid[K].drop_duplicates())}** cạnh có mô hình · **{int(valid.is_anomaly.sum())}** cảnh báo")
    if len(valid)<len(data):
        st.caption(f'{len(data)-len(valid)} dòng thiếu mô hình được để trống và loại khỏi xếp hạng.')
    if ranks:
        st.subheader('Top 3 dịch vụ cần kiểm tra')
        for c,method,title in zip(st.columns(2),['baseline','graph'],['Baseline · Điểm A','Đồ thị · Điểm R']):
            with c:
                st.markdown('**'+title+'**')
                draw_rank(ranks[method])
        st.caption('Graph kết hợp 60% điểm cục bộ và 40% hỗ trợ từ đồ thị. Alibaba chưa có nhãn độc lập để xác nhận nguyên nhân.')
        with st.expander('Giải thích thứ hạng'):
            st.dataframe(ranks['graph'],hide_index=True,width='stretch')
        show_comparison(ranks,draw_rank,key='alibaba_v2')
    else:
        st.info('Không có cảnh báo vượt ngưỡng để xếp hạng.')
    with st.expander('Xem điểm và cảnh báo theo cạnh'):
        st.caption('Chỉ giữ điểm khi độ trễ vượt trung vị train của cạnh. Cảnh báo khi điểm cao hơn ngưỡng chung.')
        st.dataframe(scored.sort_values('anomaly_score',ascending=False).head(500),hide_index=True,width='stretch')
    st.download_button('Tải điểm Isolation Forest',csv_bytes(scored),'Alibaba_scores.csv','text/csv')
    if ranks:
        table=pd.concat([df.assign(method=m) for m,df in ranks.items()])
        st.download_button('Tải thứ hạng Alibaba',csv_bytes(table),'Alibaba_ranking.csv','text/csv')
