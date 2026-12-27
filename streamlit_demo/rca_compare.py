"""Streamlit presentation shared by sample/upload and Alibaba modes."""
import pandas as pd
import streamlit as st

METHOD_LABELS = {
    'baseline': 'Baseline (không graph)',
    'graph': 'Graph V1',
    'v2_temporal': 'V2a · Độ bền bất thường',
    'v2_coverage': 'V2b · Độ phủ graph',
    'v2_combined': 'V2c · Kết hợp',
    'multihop': 'Multi-hop · Thử nghiệm',
}


def comparison_table(ranks):
    """Return comparable ranks by service; missing rankings remain missing."""
    parts = []
    for method, frame in ranks.items():
        if method in METHOD_LABELS and not frame.empty:
            parts.append(frame.set_index('service_id')['rank'].rename(METHOD_LABELS[method]))
    if not parts:
        return pd.DataFrame()
    table = pd.concat(parts, axis=1)
    if 'Graph V1' in table and 'V2c · Kết hợp' in table:
        table['Thay đổi hạng (V1 − V2c)'] = table['Graph V1'] - table['V2c · Kết hợp']
    order = 'V2c · Kết hợp' if 'V2c · Kết hợp' in table else table.columns[0]
    return table.sort_values(order, kind='stable').reset_index()


def show_comparison(ranks, draw_rank, *, key, true_service=None):
    if not ranks or all(frame.empty for frame in ranks.values()):
        return
    st.subheader('So sánh khoanh vùng V1 và V2 · Multi-hop')
    st.caption('Cùng detector, khoảng thời gian và tập dịch vụ ứng viên. V2 và Multi-hop là phương pháp thử nghiệm; điểm không phải xác suất nguyên nhân.')
    ordered = [m for m in METHOD_LABELS if m in ranks]
    graph = ranks.get('graph', pd.DataFrame())
    full = ranks.get('v2_combined', pd.DataFrame())
    if not full.empty:
        for col, title, rows in zip(st.columns(2), ['Graph V1 · Top 3', 'V2c kết hợp · Top 3'], [graph, full]):
            with col:
                st.markdown('**' + title + '**')
                draw_rank(rows)
        if full.score.nunique() == 1:
            st.warning('Các điểm V2 đồng hạng; thứ tự tên dịch vụ không thể hiện mức chắc chắn.')
    if 'multihop' in ranks and not ranks['multihop'].empty:
        st.markdown('**Multi-hop · Top 3**')
        draw_rank(ranks['multihop'])
    table = comparison_table(ranks)
    st.dataframe(table, hide_index=True, width='stretch')
    st.caption('Thay đổi dương nghĩa là dịch vụ được đẩy lên trong V2c, không đồng nghĩa xếp hạng tốt hơn khi chưa biết nhãn thật.')
    if true_service is not None:
        hits = []
        for m in ordered:
            rows = ranks[m]
            hit = rows.loc[rows.service_id.eq(true_service), 'rank'] if not rows.empty else pd.Series(dtype=float)
            hits.append({'Phương pháp': METHOD_LABELS[m], 'Hạng nhãn thật': int(hit.iloc[0]) if len(hit) else None})
        st.write(f'Nhãn RCAEval: **{true_service}**')
        st.dataframe(pd.DataFrame(hits), hide_index=True, width='stretch')
    with st.expander('Giải thích và kiểm tra độ phủ V2'):
        st.write('V2a dùng điểm cực đại, trung bình và tỷ lệ cảnh báo trên các cửa sổ quan sát được. V2b giảm hỗ trợ từ graph khi thiếu các cạnh/cửa sổ dự kiến từ train. V2c kết hợp hai ý tưởng. Không xem dữ liệu thiếu là độ trễ bằng 0.')
        variants = [m for m in ordered if m.startswith('v2_') and not ranks[m].empty]
        if not variants:
            st.info('Không có kết quả V2.')
            return
        m = st.selectbox('Biến thể', variants, format_func=METHOD_LABELS.get, index=len(variants)-1, key=key+'_method')
        r = ranks[m]
        s = st.selectbox('Dịch vụ', r.service_id.tolist(), key=key+'_service_'+m)
        row = r.loc[r.service_id.eq(s)].iloc[0]
        cols = st.columns(3)
        cols[0].metric('Điểm cục bộ A', f'{row.A:.3f}')
        cols[1].metric('Điểm graph P', f'{row.P:.3f}')
        cols[2].metric('Điểm xếp hạng', f'{row.score:.3f}')
        if 'incoming_coverage' in row:
            cols = st.columns(2)
            cols[0].metric('Độ phủ cạnh/cửa sổ đi vào', f'{row.incoming_coverage:.1%}')
            cols[1].metric('Độ phủ cạnh/cửa sổ đi ra', f'{row.outgoing_coverage:.1%}')
            if not bool(row.get('reference_node', True)):
                st.caption('Dịch vụ chưa có trong graph train; không suy ra đây là nút lá hoặc có topology đầy đủ.')
            elif bool(row.get('structural_leaf', False)):
                st.caption('Không có cạnh ra trong graph train (nút lá cấu trúc); không đánh đồng với cạnh ra bị thiếu khi quan sát.')
            elif row.outgoing_coverage < 1:
                st.warning('Có cạnh/cửa sổ đi ra không được chấm điểm. Chênh lệch vào–ra có thể kém tin cậy.')
        st.write(str(row.explanation))
        columns = [c for c in ['rank','service_id','score','A','P','difference','support','P_unadjusted',
                               'expected_in_edges','observed_in_edges','expected_out_edges','observed_out_edges',
                               'incoming_edge_coverage','outgoing_edge_coverage','incoming_coverage','outgoing_coverage',
                               'reference_node','structural_leaf'] if c in r]
        st.dataframe(r[columns], hide_index=True, width='stretch')
