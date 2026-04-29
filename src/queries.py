import pandas as pd
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from . import models

def upload_orders_from_dataframe(db: Session, df_full: pd.DataFrame):
    """
    엑셀 상단에서 '고객사' 키워드를 찾아 제목 행을 자동으로 결정합니다.
    (사용자 엑셀 8행 근처를 지능적으로 탐색)
    """
    header_idx = 7 # 기본값 (8행)
    for i in range(min(20, len(df_full))):
        row_str = " ".join([str(x) for x in df_full.iloc[i].values])
        if '고객사' in row_str:
            header_idx = i
            break
            
    try:
        headers = [str(x).strip() for x in df_full.iloc[header_idx].values]
        df = df_full.iloc[header_idx + 1:].copy()
        df.columns = headers
    except Exception as e:
        print(f"DEBUG Header Error: {e}")
        return 0

    # 2. 기존 데이터 초기화 (전체 교체)
    db.query(models.Order).delete()
    db.commit()
    
    saved_count = 0
    today = datetime.now().date()
    pjt_seen = set()
    
    for index, row in df.iterrows():
        # 컬럼 유연 매칭
        def get_v(kws, default=''):
            col = next((c for c in df.columns if any(k in str(c) for k in kws)), None)
            if col is None: return default
            val = row.get(col)
            return str(val).strip() if pd.notna(val) else default

        raw_customer = get_v(['고객사'])
        raw_site = get_v(['사이트', '공장'])
        raw_pjt = get_v(['PJT Code', 'PJT'])
        raw_temp = get_v(['임시코드'])
        
        # 데이터가 아예 없는 행 스킵 (고객사/사이트/PJT 모두 없으면 스킵)
        if raw_customer in ['', 'nan'] and raw_site in ['', 'nan'] and raw_pjt in ['', 'nan', '0']:
            continue

        # PJT Code 결정
        pjt_code = ''
        if raw_pjt not in ['', 'nan', '0']:
            pjt_code = raw_pjt
        elif raw_temp not in ['', 'nan']:
            pjt_code = raw_temp
            
        # 중복 방지 (공란 제외)
        if pjt_code and pjt_code in pjt_seen: continue
        if pjt_code: pjt_seen.add(pjt_code)

        customer_factory = f"{raw_customer} {raw_site}".strip() or 'Unknown'
        substrate_size = get_v(['기판', '사이즈'], '-')
        
        equipment_process = f"{get_v(['장비명'])} {get_v(['공정'])}".strip() or '-'
        
        # 날짜 처리
        mi_val = row.get(next((c for c in df.columns if any(k in str(c) for k in ['MI', 'FOB'])), ''))
        try: mi_fob = pd.to_datetime(mi_val).date() if pd.notna(mi_val) else today
        except: mi_fob = today
            
        start_val = row.get(next((c for c in df.columns if '제작' in str(c) and '시작' in str(c)), ''))
        try: prod_start = pd.to_datetime(start_val).date() if pd.notna(start_val) else mi_fob - timedelta(days=80)
        except: prod_start = mi_fob - timedelta(days=80)
            
        def get_n(name):
            col = next((c for c in df.columns if name.upper() in str(c).upper()), None)
            val = row.get(col, 0)
            try: return int(float(val)) if pd.notna(val) else 0
            except: return 0

        new_order = models.Order(
            pjt_code=pjt_code,
            customer_factory=customer_factory,
            substrate_size=substrate_size,
            equipment_process=equipment_process,
            lum_qty=get_n('LUM'), trm_qty=get_n('TRM'), rtm_qty=get_n('RTM'),
            prm_qty=get_n('PRM'), bum_qty=get_n('BUM'), hcm_qty=get_n('HCM'),
            etc_qty=get_n('기타'),
            probability=get_v(['확도'], '100%'),
            production_start=prod_start,
            mi_fob=mi_fob,
            lead_time=(mi_fob - prod_start).days,
            status='대기'
        )
        db.add(new_order)
        saved_count += 1
            
    db.commit()
    return saved_count

def get_all_orders(db: Session):
    """DB에 저장된 모든 수주 목록을 가져옵니다."""
    return db.query(models.Order).all()
