import streamlit as st
import pandas as pd
import plotly.express as px
from datetime import datetime, timedelta
import io
import time
import json
from sqlalchemy import func

from src.database import SessionLocal, engine, Base
from src.engine import get_production_priority_edd, calculate_realtime_manhours
from src.layout_view import generate_live_layout_svg
from src.queries import upload_orders_from_dataframe
from src.models import Order, TimeLog, Machine, UISetting

# --- 페이지 설정 및 프리미엄 스타일링 ---
st.set_page_config(
    page_title="H&IRUJA Integrated MES Dashboard",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 커스텀 CSS 주입 (고급스러운 디자인을 위해)
st.markdown("""
    <style>
        /* 프리미엄 미드나잇 테마 베이스 */
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;800&display=swap');
        
        .main {
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%) !important;
            color: #f8fafc;
            font-family: 'Inter', 'Pretendard', sans-serif;
        }
        
        [data-testid="stAppViewContainer"] {
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%) !important;
        }

        /* 글래스모피즘 지표 카드 */
        .stMetric {
            background: rgba(255, 255, 255, 0.03) !important;
            backdrop-filter: blur(10px) !important;
            -webkit-backdrop-filter: blur(10px) !important;
            border: 1px solid rgba(255, 255, 255, 0.1) !important;
            padding: 25px !important;
            border-radius: 20px !important;
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37) !important;
            transition: transform 0.3s ease !important;
        }
        .stMetric:hover {
            transform: translateY(-5px) !important;
            background: rgba(255, 255, 255, 0.07) !important;
        }
        
        /* 지표 텍스트 감성 컬러링 */
        [data-testid="stMetricValue"] > div {
            color: #38bdf8 !important; /* 밝은 하늘색 */
            font-weight: 800 !important;
            font-size: 2.2rem !important;
            letter-spacing: -1px !important;
        }
        [data-testid="stMetricLabel"] > div {
            color: #94a3b8 !important;
            font-weight: 400 !important;
            text-transform: uppercase !important;
            letter-spacing: 1.5px !important;
            font-size: 0.8rem !important;
        }

        /* 사이드바 감성 스타일링 */
        [data-testid="stSidebar"] {
            background-color: rgba(15, 23, 42, 0.95) !important;
            border-right: 1px solid rgba(255, 255, 255, 0.05) !important;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {
            color: #e2e8f0 !important;
            font-weight: 400 !important;
        }
        
        /* 알림 센터 카드 */
        .notification-card {
            background: rgba(255, 255, 255, 0.03) !important;
            border: 1px solid rgba(255, 255, 255, 0.1) !important;
            border-radius: 12px !important;
            padding: 15px !important;
            margin-bottom: 10px !important;
            border-left: 4px solid #38bdf8 !important;
        }
        .info-card { border-left-color: #38bdf8 !important; }
        .warning-card { border-left-color: #fbbf24 !important; background: rgba(251, 191, 36, 0.05) !important; }
        .error-card { border-left-color: #ef4444 !important; background: rgba(239, 68, 68, 0.05) !important; }
        
        /* 테이블 헤더 및 데이터 에디터 감성 */
        .stDataFrame {
            background: rgba(255, 255, 255, 0.01) !important;
            border-radius: 15px !important;
            overflow: hidden !important;
        }
    </style>
""", unsafe_allow_html=True)

# ---------------- 전역 상태 초기화 ----------------
if 'machine_states' not in st.session_state:
    st.session_state.machine_states = {'M1': 'Idle', 'M2': 'Idle', 'M3': 'Idle', 'M4': 'Idle'}

if 'notifications' not in st.session_state:
    st.session_state.notifications = []

# DB 테이블 생성
Base.metadata.create_all(bind=engine)

# ---------------- 유틸리티 함수 ----------------
def get_dashboard_metrics():
    db = SessionLocal()
    try:
        # 전체 데이터 중에서 '완료'가 아닌 항목
        base_query = db.query(Order).filter(Order.status != "완료")
        total_active_db = base_query.count()
        
        # 현재 화면에 표시될 대상 (선택된 필터 기준)
        # Session state에 저장된 필터 로직과 동일하게 개수 산출 (대략적으로)
        # 하지만 더 정확하게 DataFrame에서 직접 세는 것이 좋음 (아래에서 수정)
        
        total_manhours = db.query(func.sum(TimeLog.duration)).scalar() or 0
        running_count = sum(1 for s in st.session_state.machine_states.values() if s == 'Running')
        error_count = sum(1 for s in st.session_state.machine_states.values() if s == 'Error')
        
        today = datetime.now().date()
        upcoming_deadlines = db.query(Order).filter(
            Order.status != "완료",
            Order.mi_fob <= today + timedelta(days=3)
        ).count()
        
        return {
            'total_active_db': total_active_db,
            'total_manhours': round(total_manhours, 1),
            'running_machines': running_count,
            'error_machines': error_count,
            'urgent_orders': upcoming_deadlines
        }
    finally:
        db.close()

def update_notifications():
    notes = []
    # 설비 에러 체크
    for m_id, state in st.session_state.machine_states.items():
        if state == 'Error':
            notes.append({'type': 'error', 'msg': f'🚨 설비 경고: {m_id} 장비에서 에러 발생!', 'time': datetime.now().strftime('%H:%M:%S')})
    
    # 납기 임박 체크
    db = SessionLocal()
    try:
        today = datetime.now().date()
        urgent = db.query(Order).filter(Order.status != "완료", Order.mi_fob <= today + timedelta(days=3)).all()
        for o in urgent:
            notes.append({'type': 'warning', 'msg': f'⚠️ 납기 임박: {o.pjt_code} (3일 이내)', 'time': '현재'})
    finally:
        db.close()
    
    if not notes:
        notes.append({'type': 'info', 'msg': '✅ 현재 특이사항 없음', 'time': '-'})
    
    st.session_state.notifications = notes

# ---------------- 공통 필터링 함수 ----------------
def apply_global_filters(df):
    """Session State에 저장된 필터(수주확정여부, 연도)를 Dataframe에 일관되게 적용합니다."""
    if df.empty: return df
    filtered_df = df.copy()
    
    # 1. 상태 통합 필터
    filter_status = st.session_state.get('main_filter_radio', '수주확정 전체 보기')
    
    if filter_status == "전체 선택 (집중 관리)":
        filtered_df = filtered_df[filtered_df['선택'] == True]
    elif filter_status == "수주확정 전체 보기":
        filtered_df = filtered_df[filtered_df['PJT Code'].str.startswith('IEP', na=False)]
    elif filter_status == "수주확정 (선택 항목)":
        filtered_df = filtered_df[(filtered_df['PJT Code'].str.startswith('IEP', na=False)) & (filtered_df['선택'] == True)]
    elif filter_status == "수주 미확정 전체 보기":
        filtered_df = filtered_df[filtered_df['PJT Code'].str.startswith('ITP', na=False)]
    elif filter_status == "수주 미확정 (선택 항목)":
        filtered_df = filtered_df[(filtered_df['PJT Code'].str.startswith('ITP', na=False)) & (filtered_df['선택'] == True)]
        
    # 2. 연도 필터
    selected_years = st.session_state.get('selected_years', [2025, 2026, 2027])
    if selected_years:
        filtered_df = filtered_df[filtered_df['MI(FOB)'].apply(lambda x: x.year if pd.notnull(x) else None).isin(selected_years)]
        
    # 3. 글로벌 포커스 필터 (사이드바 체크박스)
    if st.session_state.get('global_focus_checkbox', False):
         filtered_df = filtered_df[filtered_df['선택'] == True]
         
    return filtered_df

# ---------------- UI 설정 로드/저장 ----------------
def load_ui_settings():
    """DB에서 UI 설정을 로드하여 session_state에 반영 (최초 1회)"""
    db = SessionLocal()
    try:
        # 종합 현황 컬럼 로드
        if "summary_cols" not in st.session_state:
            sum_setting = db.query(UISetting).filter(UISetting.key == "summary_cols").first()
            if sum_setting:
                st.session_state.summary_cols = json.loads(sum_setting.value)
            else:
                st.session_state.summary_cols = ["선택", "납기 구분", "PJT Code", "고객사&공장", "장비명&공정", "제작시작", "MI(FOB)", "리드타임"]
        
        # 수주 현황 컬럼 로드
        if "order_cols" not in st.session_state:
            ord_setting = db.query(UISetting).filter(UISetting.key == "order_cols").first()
            if ord_setting:
                st.session_state.order_cols = json.loads(ord_setting.value)
            else:
                # [전역 컬럼 명단]
                all_view_cols = ["선택", "납기 구분", "확정여부", "PJT Code", "고객사&공장", "장비명&공정", "설비 구성", "LUM", "TRM", "RTM", "PRM", "CAM", "BUM", "HCM", "제작시작", "MI(FOB)", "리드타임", "수주확도", "상태"]
                st.session_state.order_cols = all_view_cols.copy()
    finally:
        db.close()

def save_ui_setting(key, value_list):
    """UI 설정을 DB에 영구 저장"""
    db = SessionLocal()
    try:
        setting = db.query(UISetting).filter(UISetting.key == key).first()
        if not setting:
            setting = UISetting(key=key)
            db.add(setting)
        setting.value = json.dumps(value_list, ensure_ascii=False)
        db.commit()
    finally:
        db.close()

# ---------------- 필터 콜백 함수 ----------------
def sync_filter_selection():
    """상세 통합 필터가 변경될 때만 실행되는 일괄 선택 로직"""
    if 'main_filter_radio' not in st.session_state:
        return
    
    new_val = st.session_state.main_filter_radio
    db_action = SessionLocal()
    try:
        if new_val == "수주확정 전체 보기":
            db_action.query(Order).filter(Order.pjt_code.like('IEP%')).update({"is_selected": 1}, synchronize_session=False)
            db_action.commit()
        elif new_val == "수주 미확정 전체 보기":
            db_action.query(Order).filter(Order.pjt_code.like('ITP%')).update({"is_selected": 1}, synchronize_session=False)
            db_action.commit()
    finally:
        db_action.close()

# ---------------- 사이드바 내비게이션 ----------------
with st.sidebar:
    st.image("https://img.icons8.com/wired/128/40C0E0/factory.png", width=80)
    st.title("생산관리 시스템")
    st.markdown("---")
    menu = st.radio(
        "메뉴 선택",
        ["종합 현황", "수주 현황", "공수 산정", "생산 스케줄", "실시간 도면", "소모품 관리"],
        index=0
    )
    st.markdown("---")
    st.subheader("🚀 전사 생산 관리")
    global_focus = st.checkbox("🔍 집중 관리 수주만 보기", value=False, help="체크된 항목들만 모든 탭에서 필터링하여 보여줍니다.", key="global_focus_checkbox")
    
    # 전역 컬럼 명단
    all_view_cols = ["선택", "납기 구분", "확정여부", "PJT Code", "고객사&공장", "장비명&공정", "설비 구성", "LUM", "TRM", "RTM", "PRM", "CAM", "BUM", "HCM", "제작시작", "MI(FOB)", "리드타임", "수주확도", "상태"]
    
    # [설정 로드]
    load_ui_settings()
    
    # [1. 종합 현황 컬럼 관리]
    with st.popover("⚙️ 종합 현황 컬럼 설정", use_container_width=True):
        st.caption("종합 현황 탭의 표에 표시할 항목을 선택하세요.")
        temp_sum = []
        c1, c2 = st.columns(2)
        with c1:
            for col in all_view_cols[:10]:
                if st.toggle(col, value=(col in st.session_state.summary_cols), key=f"sum_{col}"):
                    temp_sum.append(col)
        with c2:
            for col in all_view_cols[10:]:
                if st.toggle(col, value=(col in st.session_state.summary_cols), key=f"sum_{col}"):
                    temp_sum.append(col)
        
        if st.session_state.summary_cols != temp_sum:
            st.session_state.summary_cols = temp_sum
            save_ui_setting("summary_cols", temp_sum) # DB에 즉시 저장

    # [2. 수주 현황 컬럼 관리]
    with st.popover("⚙️ 수주 현황 컬럼 설정", use_container_width=True):
        st.caption("수주 현황 탭의 표에 표시할 항목을 선택하세요.")
        temp_ord = []
        c1, c2 = st.columns(2)
        with c1:
            for col in all_view_cols[:10]:
                if st.toggle(col, value=(col in st.session_state.order_cols), key=f"ord_{col}"):
                    temp_ord.append(col)
        with c2:
            for col in all_view_cols[10:]:
                if st.toggle(col, value=(col in st.session_state.order_cols), key=f"ord_{col}"):
                    temp_ord.append(col)
        
        if st.session_state.order_cols != temp_ord:
            st.session_state.order_cols = temp_ord
            save_ui_setting("order_cols", temp_ord) # DB에 즉시 저장

    # 컬럼 구성 생성 함수 (인자 추가)
    def get_tab_column_config(visible_list, base_config=None):
        config = {"id": None}
        if base_config:
            config.update(base_config)
            
        for col in all_view_cols:
            if col not in visible_list:
                config[col] = None 
        return config

    st.markdown("---")
    st.caption(f"최근 동기화: {datetime.now().strftime('%H:%M:%S')}")
    
    # [비밀번호 보호 데이터 새로고침]
    pwd = st.text_input("🔐 관리자 비밀번호", type="password", help="보안 기능 사용을 위해 1234를 입력하세요")
    col_r1, col_r2 = st.columns(2)
    with col_r1:
        if st.button("🔄 새로고침"):
            if pwd == "1234": st.rerun()
            else: st.error("PW 오류")
    with col_r2:
        if st.button("🗑️ 초기화", help="모든 수주 데이터를 삭제합니다"):
            if pwd == "1234":
                db = SessionLocal()
                try:
                    db.query(Order).delete()
                    db.commit()
                    st.success("데이터가 초기화되었습니다.")
                    time.sleep(1)
                    st.rerun()
                finally: db.close()
            else: st.error("PW 오류")

# ---------------- 메인 화면 로직 및 실시간 동기화 엔진 ----------------
# 탭 전환 시 데이터 동기화 및 분석 수행
def sync_and_analyze_data():
    with st.spinner('🔄 데이터 동기화 및 무결성 검사 중...'):
        db = SessionLocal()
        try:
            # 모든 주문의 ID와 선택 상태를 조합한 해시값으로 변화 감지
            current_state = db.query(Order.id, Order.is_selected).all()
            state_hash = hash(str(current_state))
            
            # 상태가 변했거나 메뉴가 바뀌었을 때 토스트 알림
            if 'last_state_hash' in st.session_state and st.session_state.last_state_hash != state_hash:
                st.toast("✅ 수주 현황의 변경사항이 실시간으로 반영되었습니다.", icon="✨")
            
            st.session_state.last_state_hash = state_hash
            # 강제로 세션 초기화하여 최신 데이터 보장
            if 'edd_cache' in st.session_state:
                del st.session_state.edd_cache
                
            time.sleep(0.2)
        finally:
            db.close()

# 메뉴 변경 시 무조건 동기화 실행
if 'last_menu' not in st.session_state or st.session_state.last_menu != menu:
    st.session_state.last_menu = menu
    sync_and_analyze_data()

if menu == "종합 현황":
    st.header("📊 H&IRUJA Integrated MES Dashboard")
    
    metrics = get_dashboard_metrics()
    update_notifications()
    
    # ---------------- 상단 요약 및 지표 ----------------
    with st.container():
        def render_grid_schedule(df):
            if df.empty:
                return "<p style='color:gray;'>표시할 데이터가 없습니다.</p>"
            
            # 1. 날짜 범위 계산
            all_dates = []
            for _, r in df.iterrows():
                if r['제작시작']: all_dates.append(r['제작시작'])
                if r['MI(FOB)']: all_dates.append(r['MI(FOB)'])
            
            if not all_dates:
                return "<p style='color:gray;'>날짜 정보가 부족합니다.</p>"
            
            min_date = min(all_dates)
            max_date = max(all_dates)
            
            # 연도/월 리스트 생성
            months = []
            curr = datetime(min_date.year, min_date.month, 1)
            end = datetime(max_date.year, max_date.month, 1)
            while curr <= end:
                months.append((curr.year, curr.month))
                if curr.month == 12:
                    curr = datetime(curr.year + 1, 1, 1)
                else:
                    curr = datetime(curr.year, curr.month + 1, 1)
            
            # 연도별 Month 개수 (Header 1용)
            years_span = {}
            for y, m in months:
                years_span[y] = years_span.get(y, 0) + 1
            
            # 2. HTML 생성
            html = """
            <style>
                .schedule-container {
                    overflow-x: auto;
                    width: 100%;
                    border: 1px solid #e0e0e0;
                    border-radius: 8px;
                    background: white;
                }
                .grid-table {
                    width: 100%;
                    border-collapse: collapse;
                    font-size: 12px;
                    font-family: 'Pretendard', sans-serif;
                }
                .grid-table th, .grid-table td {
                    border: 1px solid #eee;
                    padding: 8px 4px;
                    text-align: center;
                    min-width: 45px; /* 약간 축소하여 더 많이 보이도록 */
                }
                .sticky-col {
                    position: sticky;
                    left: 0;
                    background: #f8f9fa;
                    z-index: 10;
                    min-width: 100px !important; /* 압축 */
                    box-shadow: 2px 0 5px rgba(0,0,0,0.05);
                }
                .sticky-col-2 { left: 100px; min-width: 130px !important; }
                .sticky-col-3 { left: 230px; min-width: 180px !important; border-right: 2px solid #ddd !important; }
                
                .header-year { background: #E3F2FD; font-weight: bold; color: #1565C0; height: 30px; }
                .header-month { background: #f1f3f4; font-weight: 600; color: #5f6368; }
                
                .cell-s { background-color: #C8E6C9 !important; color: #2E7D32; font-weight: bold; border-radius: 4px; }
                .cell-f { background-color: #BBDEFB !important; color: #1565C0; font-weight: bold; border-radius: 4px; }
                .cell-p { background-color: #FFF9C4 !important; } /* 제작 기간 */
                .cell-sf { background: linear-gradient(135deg, #C8E6C9 50%, #BBDEFB 50%) !important; font-weight: bold; }
                
                .pjt-text { font-weight: bold; color: #333; }
                .meta-text { color: #666; font-size: 11px; }
            </style>
            <div class="schedule-container">
                <table class="grid-table">
                    <thead>
                        <tr class="header-year">
                            <th colspan="3" class="sticky-col" style="z-index:11;">프로젝트 정보</th>
            """
            
            # 연도 헤더
            for y, span in years_span.items():
                html += f'<th colspan="{span}">{y}년</th>'
            html += "</tr><tr class=\"header-month\">"
            html += "<th class=\"sticky-col\">PJT No.</th><th class=\"sticky-col sticky-col-2\">고객사+공장</th><th class=\"sticky-col sticky-col-3\">장비명+공정</th>"
            
            # 월 헤더
            for y, m in months:
                html += f'<th>{m}월</th>'
            html += "</tr></thead><tbody>"
            
            # 데이터 행
            for _, r in df.iterrows():
                html += "<tr>"
                html += f'<td class="sticky-col pjt-text">{r["PJT Code"]}</td>'
                html += f'<td class="sticky-col sticky-col-2 meta-text">{r["고객사&공장"]}</td>'
                html += f'<td class="sticky-col sticky-col-3 meta-text">{r["장비명&공정"]}</td>'
                
                start = r['제작시작']
                fob = r['MI(FOB)']
                
                for y, m in months:
                    cell_class = ""
                    cell_text = ""
                    is_start = start and (start.year == y and start.month == m)
                    is_fob = fob and (fob.year == y and fob.month == m)
                    
                    # 기간 여부 (S ~ F 사이)
                    is_during = False
                    if start and fob:
                        curr_m = datetime(y, m, 1).date()
                        s_m = datetime(start.year, start.month, 1).date()
                        f_m = datetime(fob.year, fob.month, 1).date()
                        if s_m <= curr_m <= f_m:
                            is_during = True
                    
                    if is_start and is_fob:
                        cell_class = "cell-sf"
                        cell_text = f"S{start.day} F{fob.day}"
                    elif is_start:
                        cell_class = "cell-s"
                        cell_text = f"S {start.day}"
                    elif is_fob:
                        cell_class = "cell-f"
                        cell_text = f"F {fob.day}"
                    elif is_during:
                        cell_class = "cell-p"
                    
                    html += f'<td class="{cell_class}">{cell_text}</td>'
                html += "</tr>"
            
            html += "</tbody></table></div>"
            return html

        # KPI 카드 (균형 잡힌 배치)
        c1, c2, c3, c4, c5 = st.columns(5)
        
        # 활성 수주 숫자를 현재 화면(필터 적용)에 맞게 표시
        db = SessionLocal()
        try:
            full_df = get_production_priority_edd(db)
            filtered_full_df = apply_global_filters(full_df)
            # 수주 현황에서 선택한 항목들의 수
            current_active_count = len(filtered_full_df[filtered_full_df['선택'] == True]) if not filtered_full_df.empty else 0
        finally:
            db.close()
            
        with c1: st.metric("활성 수주 (선택됨)", f"{current_active_count} 건")
        with c2: st.metric("누적 공수", f"{metrics['total_manhours']} h")
        with c3: st.metric("납기 주의", f"{metrics['urgent_orders']} 건", delta_color="inverse")
        with c4: st.metric("설비 가동", f"{metrics['running_machines']} / 4")
        with c5: st.metric("치명적 에러", f"{metrics['error_machines']} 건", delta=-metrics['error_machines'])

        st.markdown("---")
        
        # [수주 요약 및 알림 센터 - 공간 효율 최적화]
        col_summary, col_notes = st.columns([3, 1]) # 비율 조정하여 테이블 면적 확대
        
        with col_summary:
            st.subheader("📋 집중 관리 수주 요약")
            db = SessionLocal()
            try:
                edd_df = get_production_priority_edd(db)
                # 수주 현황과 완벽히 동일한 필터 기준 적용
                filtered_base_df = apply_global_filters(edd_df)
                # 요약표이므로 필터링된 결과 중에서 '선택'된 것만 표시
                display_df = filtered_base_df[filtered_base_df['선택'] == True]
                
                if not display_df.empty:
                    summary_config = get_tab_column_config(st.session_state.summary_cols, {
                        "선택": st.column_config.CheckboxColumn("선택", width="small")
                    })
                    st.dataframe(display_df, hide_index=True, use_container_width=True, column_config=summary_config)
                else:
                    st.info("💡 현재 [수주 현황] 탭에서 관리 대상을 선택해 주세요.")
            finally:
                db.close()

        with col_notes:
            st.subheader("🔔 알림 센터")
            # 알림 카드를 더 컴팩트하게 디자인
            for note in st.session_state.notifications[:5]:
                card_class = f"{note['type']}-card"
                st.markdown(f"""
                    <div class="notification-card {card_class}" style="padding: 0.7rem; margin-bottom: 0.4rem; font-size: 0.9rem;">
                        <strong>{note['msg']}</strong><br>
                        <small style="opacity: 0.7;">{note['time']}</small>
                    </div>
                """, unsafe_allow_html=True)

        # ---------------- 📅 제작 일정 (Full Width) ----------------
        st.markdown("---")
        st.subheader("📅 제작 일정 (Monthly Schedule)")
        db = SessionLocal()
        try:
            edd_df_gantt = get_production_priority_edd(db)
            filtered_gantt_df = apply_global_filters(edd_df_gantt)
            display_grid = filtered_gantt_df[filtered_gantt_df['선택'] == True]
            if not display_grid.empty:
                # 넓은 화면을 위해 컨테이너 외부에서 렌더링
                st.markdown(render_grid_schedule(display_grid), unsafe_allow_html=True)
            else:
                st.warning("스케줄을 표시할 집중 관리 데이터가 없습니다.")
        finally:
            db.close()

elif menu == "수주 현황":
    st.header("📋 수주 현황 및 데이터 동기화")
    
    with st.expander("📁 엑셀 데이터 업로드", expanded=True):
        uploaded_file = st.file_uploader("수주 정보(xlsx) 파일을 업로드하세요", type=["xlsx"])
        if uploaded_file:
            df = pd.read_excel(uploaded_file, header=None)
            if st.button("🚀 데이터베이스 동기화 실행", type="primary"):
                db = SessionLocal()
                try:
                    saved_count = upload_orders_from_dataframe(db, df)
                    st.success(f"성공! {saved_count}건의 데이터가 처리되었습니다.")
                    time.sleep(1)
                    st.rerun()
                except Exception as e:
                    st.error(f"저장 중 오류: {e}")
                finally:
                    db.close()

    st.subheader("🏢 전체 수주 목록")
    
    db = SessionLocal()
    try:
        edd_df = get_production_priority_edd(db)
        
        if not edd_df.empty:
            # [필터링 UI 부문]
            col_f1, col_f2 = st.columns([3, 1.5])
            with col_f1:
                filter_status = st.radio(
                    "📌 상세 통합 필터",
                    [
                        "전체 선택 (집중 관리)", 
                        "수주확정 전체 보기", "수주확정 (선택 항목)", 
                        "수주 미확정 전체 보기", "수주 미확정 (선택 항목)"
                    ],
                    index=1, 
                    horizontal=True,
                    key="main_filter_radio", # 상태 유지를 위해 key 고정
                    on_change=sync_filter_selection # 메뉴를 클릭할 때만 실행
                )
            
            with col_f2:
                available_years = [2025, 2026, 2027]
                selected_years = st.multiselect(
                    "📅 조회 연도 (MI/FOB)",
                    available_years,
                    default=available_years,
                    key="selected_years"
                )
            
            # 필터링 로직 적용 (통합 필터 함수 사용)
            filtered_df = apply_global_filters(edd_df)
            
            # 개별(수주 현황용) 컬럼 설정 적용
            order_config = get_tab_column_config(st.session_state.order_cols, {
                "선택": st.column_config.CheckboxColumn("선택", help="생산 관리 대상 선정", default=False, width="small")
            })
            
            # st.data_editor를 사용하여 체크박스 및 자유로운 수정 구현
            edited_df = st.data_editor(
                filtered_df,
                hide_index=True,
                use_container_width=True,
                column_config=order_config,
                num_rows="dynamic",
                key="order_editor"
            )

            # [변경 사항 자동 저장 로직]
            if not edited_df.equals(filtered_df):
                db = SessionLocal()
                try:
                    for index, row in edited_df.iterrows():
                        order_id = row.get('id')
                        if not order_id: continue # 신규 생성 행 등 예외 처리
                        
                        db_order = db.query(Order).filter(Order.id == order_id).first()
                        if db_order:
                            # 기본 필드 업데이트
                            db_order.pjt_code = row['PJT Code']
                            db_order.customer_factory = row['고객사&공장']
                            
                            # [접두어 제거 로직 후 저장] - 장비명&공정에 사이즈 접두어가 있으면 제거하고 순수 장비명만 저장
                            import re
                            raw_name = str(row['장비명&공정'])
                            clean_name = re.sub(r'\[\d+(\.\d+)?G\]\s*', '', raw_name).strip()
                            db_order.equipment_process = clean_name
                            
                            db_order.lum_qty = row['LUM']
                            db_order.trm_qty = row['TRM']
                            db_order.prm_qty = row['PRM']
                            db_order.etc_qty = row['CAM'] # CAM -> etc_qty 매핑
                            db_order.is_selected = 1 if row['선택'] else 0
                            
                            # 날짜 업데이트 및 리드타임 자동 계산
                            new_start = row['제작시작']
                            new_mi = row['MI(FOB)']
                            
                            # 날짜 형식 변환 (필요시)
                            if isinstance(new_start, str): new_start = datetime.strptime(new_start, '%Y-%m-%d').date()
                            if isinstance(new_mi, str): new_mi = datetime.strptime(new_mi, '%Y-%m-%d').date()
                            
                            db_order.production_start = new_start
                            db_order.mi_fob = new_mi
                            
                            # 리드타임 재계산
                            if new_start and new_mi:
                                db_order.lead_time = (new_mi - new_start).days
                            
                    db.commit()
                    st.toast("변경 사항이 자동으로 저장되었습니다.", icon="💾")
                    time.sleep(0.5)
                    st.rerun() # 변경된 데이터(리드타임 등) 반영을 위해 리런
                except Exception as e:
                    st.error(f"저장 중 오류 발생: {e}")
                finally:
                    db.close()
        else:
            st.info("조회할 수 있는 수주 데이터가 없습니다.")
    finally:
        db.close()

elif menu == "공수 산정":
    st.header("⏳ 실시간 작업 공수 조회")
    db = SessionLocal()
    try:
        mh_df = calculate_realtime_manhours(db)
        
        # 선택된 항목에 대해서만 공수 조회 (글로벌 필터 연동)
        if not mh_df.empty:
            full_orders = get_production_priority_edd(db)
            filtered_orders = apply_global_filters(full_orders)
            selected_pjts = filtered_orders[filtered_orders['선택'] == True]['PJT Code'].tolist()
            # 필터링된 PJT Code에 해당하는 공수만 남김
            mh_df = mh_df[mh_df['PJT Code'].isin(selected_pjts)]
            
        if not mh_df.empty:
            st.dataframe(mh_df, use_container_width=True, hide_index=True)
        else:
            st.info("조회된 공수 데이터가 없거나 모든 항목이 해제되었습니다.")
    finally:
        db.close()

elif menu == "생산 스케줄":
    st.header("📅 전사 생산 스케줄 (Gantt Chart)")
    db = SessionLocal()
    try:
        edd_df = get_production_priority_edd(db)
        
        # 글로벌 필터 및 선택 기준 적용
        filtered_edd_df = apply_global_filters(edd_df)
        edd_df = filtered_edd_df[filtered_edd_df['선택'] == True]
            
        if not edd_df.empty:
            today = datetime.now().date()
            gantt_data = []
            for _, row in edd_df.iterrows():
                mi_fob = row['MI(FOB)'] or (today + timedelta(days=7))
                start_date = row['제작시작'] or (mi_fob - timedelta(days=80))
                gantt_data.append(dict(작업=row['PJT Code'], 시작=start_date, 종료=mi_fob, 고객사=row['고객사&공장']))
            
            fig = px.timeline(pd.DataFrame(gantt_data), x_start="시작", x_end="종료", y="작업", color="고객사", template="plotly_white")
            fig.update_yaxes(autorange="reversed")
            fig.update_layout(height=600)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.warning("스케줄을 표시할 데이터가 없습니다.")
    finally:
        db.close()

elif menu == "실시간 도면":
    st.header("📺 실시간 공장 레이아웃")
    
    col_ctrl, col_map = st.columns([1, 3])
    
    with col_ctrl:
        st.subheader("💡 설비 상태 제어")
        status_options = ['Idle', 'Running', 'Error']
        
        for m_id in ['M1', 'M2', 'M3', 'M4']:
            new_status = st.selectbox(
                f"설비 {m_id}",
                status_options,
                index=status_options.index(st.session_state.machine_states[m_id]),
                key=f"select_{m_id}"
            )
            if new_status != st.session_state.machine_states[m_id]:
                st.session_state.machine_states[m_id] = new_status
                st.rerun()

    with col_map:
        st.subheader("Visual Floorplan")
        svg_code = generate_live_layout_svg(st.session_state.machine_states)
        st.components.v1.html(svg_code, height=650, scrolling=True)

elif menu == "소모품 관리":
    st.header("📦 소모품 관리")
    st.info("소모품 관리 모듈은 현재 개발 준비 중입니다.")
