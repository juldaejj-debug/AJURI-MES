from nicegui import ui, app
import pandas as pd
import plotly.express as px
from datetime import datetime, timedelta
import asyncio
from sqlalchemy import func
import io

from src.database import SessionLocal, engine, Base
from src.engine import get_production_priority_edd, calculate_realtime_manhours
from src.layout_view import generate_live_layout_svg
from src.queries import upload_orders_from_dataframe
from src.models import Order, TimeLog, Machine

# 애플리케이션 시작 시 데이터베이스 테이블 생성 (스키마 반영)
Base.metadata.create_all(bind=engine)

# --- 전역 상태 및 유틸리티 ---
machine_states = {'M1': 'Idle', 'M2': 'Idle', 'M3': 'Idle', 'M4': 'Idle'}
notifications = []

def get_dashboard_metrics():
    db = SessionLocal()
    try:
        # 1. 수주 지표
        active_orders = db.query(Order).filter(Order.status != "완료").count()
        # 2. 공수 지표
        total_manhours = db.query(func.sum(TimeLog.duration)).scalar() or 0
        # 3. 설비 상태 지표
        running_count = sum(1 for s in machine_states.values() if s == 'Running')
        error_count = sum(1 for s in machine_states.values() if s == 'Error')
        # 4. 납기 임박 (3일 이내)
        today = datetime.now().date()
        upcoming_deadlines = db.query(Order).filter(
            Order.status != "완료",
            Order.mi_fob <= today + timedelta(days=3)
        ).count()
        
        return {
            'active_orders': active_orders,
            'total_manhours': round(total_manhours, 1),
            'running_machines': running_count,
            'error_machines': error_count,
            'urgent_orders': upcoming_deadlines
        }
    finally:
        db.close()

def update_notifications():
    global notifications
    notifications = []
    # 설비 에러 체크
    for m_id, state in machine_states.items():
        if state == 'Error':
            notifications.append({'type': 'error', 'msg': f'🚨 설비 경고: {m_id} 장비에서 에러가 발생했습니다!', 'time': datetime.now().strftime('%H:%M:%S')})
    
    # 납기 임박 체크
    db = SessionLocal()
    try:
        today = datetime.now().date()
        urgent = db.query(Order).filter(Order.status != "완료", Order.mi_fob <= today + timedelta(days=3)).all()
        for o in urgent:
            notifications.append({'type': 'warning', 'msg': f'⚠️ 납기 임박: {o.pjt_code} ({o.customer_factory}) MI(FOB)일이 3일 미만입니다.', 'time': '현재'})
    finally:
        db.close()
    
    if not notifications:
        notifications.append({'type': 'info', 'msg': '✅ 현재 감지된 특이사항이 없습니다.', 'time': '-'})

# --- UI 컴포넌트 ---
def kpi_card(title: str, value: str, icon: str, color: str = 'blue'):
    with ui.card().classes(f'w-full bg-{color}-50 border-l-4 border-{color}-500 shadow-sm'):
        with ui.row().classes('items-center no-wrap h-16 px-4'):
            ui.icon(icon).classes(f'text-3xl text-{color}-500')
            with ui.column().classes('ml-4'):
                ui.label(title).classes('text-xs text-gray-500 uppercase font-bold')
                ui.label(value).classes('text-xl font-black text-gray-800')

@ui.page('/')
def index():
    ui.colors(primary='#2563eb', secondary='#10b981', accent='#8b5cf6')
    
    # 상단 헤더
    with ui.header().classes('row items-center justify-between no-wrap px-6 py-4 bg-white text-slate-800 shadow-md'):
        with ui.row().classes('items-center'):
            ui.button(on_click=lambda: left_drawer.toggle(), icon='menu').props('flat color=primary')
            ui.label('🏭 H&IRUJA Integrated MES Dashboard').classes('text-2xl font-black tracking-tight text-blue-900')
        ui.label(f"최근 갱신: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}").classes('text-sm text-gray-400 font-mono')

    # 좌측 사이드바
    with ui.left_drawer(value=True).classes('bg-slate-900 border-r-0') as left_drawer:
        with ui.column().classes('w-full items-center py-8'):
            ui.icon('factory').classes('text-5xl text-blue-400 mb-2')
            ui.label('생산관리 시스템').classes('text-blue-100 font-bold')
        
        ui.separator().classes('bg-slate-700 mx-4 my-2')
        
        tabs = ui.tabs().props('vertical').classes('w-full text-blue-200')
        with tabs:
            tab_dashboard = ui.tab('종합 현황').props('icon=dashboard')
            tab_order = ui.tab('수주 현황').props('icon=list_alt')
            tab_manhour = ui.tab('공수 산정').props('icon=timer')
            tab_schedule = ui.tab('생산 스케줄').props('icon=event')
            tab_layout = ui.tab('실시간 도면').props('icon=map')
            tab_inventory = ui.tab('소모품 관리').props('icon=inventory')

    # 메인 탭 패널
    with ui.tab_panels(tabs, value=tab_dashboard).classes('w-full bg-slate-50 min-h-screen p-6'):
        
        # ---------------- 0. 종합 현황 (New Dashboard) ----------------
        with ui.tab_panel(tab_dashboard):
            # KPI 카드 구역 전용 리프레시 함수
            @ui.refreshable
            def dashboard_content():
                metrics = get_dashboard_metrics()
                update_notifications()
                
                # 상단 KPI 카드 레이아웃
                with ui.row().classes('w-full no-wrap gap-4 mb-8'):
                    kpi_card('활성 수주', f"{metrics['active_orders']} 건", 'shopping_cart', 'blue')
                    kpi_card('누적 공수', f"{metrics['total_manhours']} h", 'precision_manufacturing', 'emerald')
                    kpi_card('납기 주의', f"{metrics['urgent_orders']} 건", 'priority_high', 'amber')
                    kpi_card('설비 가동', f"{metrics['running_machines']} / 4", 'settings_input_component', 'indigo')
                    kpi_card('치명적 에러', f"{metrics['error_machines']} 건", 'report_problem', 'rose')

                # 하단 2단 구조
                with ui.row().classes('w-full no-wrap gap-6 items-start'):
                    # 좌측 열: 생산 요약 시각화
                    with ui.column().classes('w-2/3 gap-6'):
                        with ui.card().classes('w-full p-6 shadow-sm'):
                            ui.label('📊 생산 우선순위 요약').classes('text-lg font-bold mb-4 flex items-center gap-2')
                            db = SessionLocal()
                            try:
                                edd_df = get_production_priority_edd(db)
                                if not edd_df.empty:
                                    ui.aggrid({
                                        'columnDefs': [{'field': col, 'sortable': True, 'filter': True, 'resizable': True} for col in edd_df.columns],
                                        'rowData': edd_df.to_dict('records'),
                                        'defaultColDef': {'flex': 1, 'minWidth': 100},
                                        'domLayout': 'autoHeight'
                                    }).classes('w-full')
                                else:
                                    ui.label('현재 진행 중인 수주 데이터가 없습니다.').classes('text-gray-400 italic')
                            finally:
                                db.close()
                                
                        with ui.card().classes('w-full p-6 shadow-sm'):
                            ui.label('📅 간트 차트 (미리보기)').classes('text-lg font-bold mb-4')
                            # 간략화된 간트 차트 (상위 5건만)
                            db = SessionLocal()
                            try:
                                edd_df = get_production_priority_edd(db).head(5)
                                if not edd_df.empty:
                                    today = datetime.now().date()
                                    gantt_data = [dict(작업=r['PJT Code'], 시작=r['제작시작'], 종료=r['MI(FOB)'], 고객사=r['고객사&공장']) for _, r in edd_df.iterrows()]
                                    fig = px.timeline(pd.DataFrame(gantt_data), x_start="시작", x_end="종료", y="작업", color="고객사")
                                    fig.update_layout(margin=dict(l=20, r=20, t=10, b=10), height=250)
                                    ui.plotly(fig).classes('w-full')
                            finally:
                                db.close()

                    # 우측 열: 실시간 알림창
                    with ui.column().classes('w-1/3 gap-6'):
                        with ui.card().classes('w-full p-6 bg-slate-800 text-white shadow-xl min-h-[400px]'):
                            with ui.row().classes('items-center justify-between w-full mb-6'):
                                ui.label('🔔 실시간 알림 센터').classes('text-xl font-bold flex items-center gap-2')
                                ui.badge(f"{len(notifications)}", color='red').props('floating')
                            
                            with ui.column().classes('w-full gap-3 overflow-y-auto'):
                                for note in notifications:
                                    bg = 'bg-red-900/30' if note['type']=='error' else 'bg-amber-900/30' if note['type']=='warning' else 'bg-slate-700/50'
                                    txt = 'text-red-200' if note['type']=='error' else 'text-amber-200' if note['type']=='warning' else 'text-blue-200'
                                    with ui.row().classes(f'w-full p-4 rounded-lg {bg} border-l-4 border-current {txt} no-wrap items-start'):
                                        ui.icon('info' if note['type']=='info' else 'warning').classes('mt-1 mr-3')
                                        with ui.column():
                                            ui.label(note['msg']).classes('text-sm font-medium leading-tight')
                                            ui.label(note['time']).classes('text-[10px] opacity-60 font-mono mt-1')

            dashboard_content()
            # 5초마다 대시보드 지표 갱신
            ui.timer(5.0, dashboard_content.refresh)

        # ---------------- 1. 수주 현황 ----------------
        with ui.tab_panel(tab_order):
            ui.label('📋 수주 현황 및 데이터 동기화').classes('text-2xl font-bold mb-4')
            with ui.row().classes('w-full justify-between items-center bg-gray-100 p-4 rounded-lg mb-4 shadow-sm'):
                ui.label("📌 Excel(xlsx) 파일을 올려 수주 데이터를 최신화하세요.").classes('text-gray-700')
                # [수주 업로드 핸들러]
                async def handle_upload(e):
                    try:
                        content = await e.file.read()
                        # queries.py에서 제목 행을 처리하므로 여기서는 header=None으로 전체를 읽습니다.
                        df = pd.read_excel(io.BytesIO(content), header=None)
                        db = SessionLocal()
                        try:
                            saved_count = upload_orders_from_dataframe(db, df)
                            ui.notify(f'성공! {saved_count}건의 수주 데이터가 동기화되었습니다.', type='positive')
                            update_orders_grid()
                        except Exception as ex:
                            ui.notify(f'DB 저장 에러: {ex}', type='negative')
                        finally:
                            db.close()
                    except Exception as err:
                        ui.notify(f'엑셀 파싱 에러: {err}', type='negative')
                
                ui.upload(on_upload=handle_upload, auto_upload=True).props('accept=.xlsx').classes('max-w-xs')

            # [수주 현황 그리드]
            orders_grid = ui.aggrid({
                'columnDefs': [
                    {'field': '우선순위', 'width': 80},
                    {'field': '확정여부', 'width': 100},
                    {'field': 'PJT Code'},
                    {'field': '고객사&공장'},
                    {'field': '장비명&공정'},
                    {'field': 'LUM', 'width': 80}, {'field': 'TRM', 'width': 80},
                    {'field': 'RTM', 'width': 80}, {'field': 'PRM', 'width': 80},
                    {'field': 'BUM', 'width': 80}, {'field': 'HCM', 'width': 80},
                    {'field': '기타', 'width': 80},
                    {'field': '제작시작'},
                    {'field': 'MI(FOB)'},
                    {'field': '리드타임', 'width': 100},
                    {'field': '수주확도', 'width': 100},
                    {'field': '상태', 'width': 100},
                ],
                'rowData': [],
                'defaultColDef': {'sortable': True, 'filter': True, 'resizable': True},
            }).classes('h-96 w-full shadow-md border rounded-lg')

            def update_orders_grid():
                db_sub = SessionLocal()
                try:
                    edd_df = get_production_priority_edd(db_sub)
                    orders_grid.options['rowData'] = edd_df.to_dict('records')
                    orders_grid.update()
                finally:
                    db_sub.close()
            
            # 페이지 진입 시 초기 데이터 로드
            ui.timer(0.5, update_orders_grid, once=True)

        # ---------------- 2. 공수 현황 ----------------
        with ui.tab_panel(tab_manhour):
            ui.label('⏳ 실시간 작업 공수 조회').classes('text-2xl font-bold mb-4')
            db = SessionLocal()
            try:
                mh_df = calculate_realtime_manhours(db)
                if not mh_df.empty:
                    ui.aggrid({'columnDefs': [{'field': col} for col in mh_df.columns],'rowData': mh_df.to_dict('records')}).classes('h-96 w-full')
            finally:
                db.close()

        # ---------------- 3. 생산 스케줄 ----------------
        with ui.tab_panel(tab_schedule):
            ui.label('📅 생산 스케줄 (Gantt Chart)').classes('text-2xl font-bold mb-4')
            db = SessionLocal()
            try:
                edd_df = get_production_priority_edd(db)
                if not edd_df.empty:
                    today = datetime.now().date()
                    gantt_data = []
                    for _, row in edd_df.iterrows():
                        mi_fob = row['MI(FOB)'] or (today + timedelta(days=7))
                        start_date = row['제작시작'] or (mi_fob - timedelta(days=80))
                        gantt_data.append(dict(작업=row['PJT Code'], 시작=start_date, 종료=mi_fob, 고객사=row['고객사&공장'], 우선순위=row['우선순위']))
                    fig = px.timeline(pd.DataFrame(gantt_data), x_start="시작", x_end="종료", y="작업", color="고객사")
                    fig.update_yaxes(autorange="reversed")
                    ui.plotly(fig).classes('w-full h-[600px]')
            finally:
                db.close()

        # ---------------- 4. 실시간 도면 ----------------
        with ui.tab_panel(tab_layout):
            ui.label('📺 실시간 공장 레이아웃').classes('text-2xl font-bold mb-4')
            with ui.row().classes('w-full wrap'):
                with ui.column().classes('w-80 bg-gray-50 p-6 rounded-lg border mr-4'):
                    ui.label('💡 설비 상태 제어기').classes('font-bold text-lg mb-4')
                    status_options = ['Running', 'Error', 'Idle']
                    @ui.refreshable
                    def layout_display():
                        ui.html(generate_live_layout_svg(machine_states))
                    def on_change(m_id, e):
                        machine_states[m_id] = e.value
                        layout_display.refresh()
                        dashboard_content.refresh() # 대시보드 알림 연동
                    for m_id in ['M1', 'M2', 'M3', 'M4']:
                        ui.select(status_options, label=m_id, value=machine_states[m_id], on_change=lambda e, k=m_id: on_change(k, e)).classes('w-full mb-2')
                with ui.column().classes('flex-grow p-4 bg-white border rounded'):
                    layout_display()

        # ---------------- 5. 소모품 관리 ----------------
        with ui.tab_panel(tab_inventory):
            ui.label('📦 소모품 관리').classes('text-2xl font-bold')

# 앱 실행
ui.run(title="H&IRUJA Integrated MES", port=8080, reload=False)
