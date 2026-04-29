import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import func
from . import models

def get_production_priority_edd(db: Session) -> pd.DataFrame:
    """
    Orders 테이블에서 MI(FOB) 날짜가 빠른 순서(EDD)로 
    생산 우선순위를 정렬하여 DataFrame으로 반환합니다.
    """
    # DB에서 상태가 '완료'가 아닌 수주들을 MI(FOB) 오름차순으로 조회
    orders = db.query(models.Order)\
               .filter(models.Order.status != "완료")\
               .order_by(models.Order.mi_fob.asc())\
               .all()
    
    # 조회된 객체 리스트를 딕셔너리 리스트로 변환
    data = []
    for idx, order in enumerate(orders):
        # 1. 확정 여부 판단
        code = str(order.pjt_code).upper() if order.pjt_code else ""
        is_confirmed = "확정" if code.startswith("IEP") else "미확정"
        
        # 2. 납기 구분 (리드타임 기준)
        lt = order.lead_time or 0
        if lt < 60:
            delivery_status = "단납기"
        elif 60 <= lt <= 85:
            delivery_status = "표준 납기"
        else:
            delivery_status = "납기 지연"
            
        # 3. 설비 구성 (요청에 따른 동적 로직)
        config_str = ""
        prm = order.prm_qty or 0
        cam = order.etc_qty or 0 # etc_qty를 CAM으로 활용
        proc_upper = str(order.equipment_process).upper()
        
        if "RC" in proc_upper or "ROTARY" in proc_upper:
            config_str = f"PRM {prm}ch + CAM {cam}ch (RC)"
        elif (order.lum_qty or 0) > 0 or (order.trm_qty or 0) > 0:
            config_str = f"1 SYS + PRM {prm}ch"
        elif prm > 0:
            config_str = f"PRM {prm}ch"
        
        # 4. 장비명 & 공정명 (사이즈 결합)
        prefix = f"[{order.substrate_size}]"
        # 이미 접두어가 포함되어 있는지 확인 (중복 방지)
        if order.substrate_size and order.substrate_size != '-' and prefix not in str(order.equipment_process):
            equipment_display = f"{prefix} {order.equipment_process}"
        else:
            equipment_display = order.equipment_process
        
        data.append({
            "선택": True if order.is_selected else False,
            "납기 구분": delivery_status,
            "확정여부": is_confirmed,
            "PJT Code": order.pjt_code if order.pjt_code else "",
            "고객사&공장": order.customer_factory,
            "장비명&공정": equipment_display,
            "설비 구성": config_str,
            "LUM": order.lum_qty,
            "TRM": order.trm_qty,
            "RTM": order.rtm_qty,
            "PRM": order.prm_qty,
            "CAM": order.etc_qty,
            "BUM": order.bum_qty,
            "HCM": order.hcm_qty,
            "제작시작": order.production_start,
            "MI(FOB)": order.mi_fob,
            "리드타임": order.lead_time,
            "수주확도": order.probability,
            "상태": order.status,
            "id": order.id # 백엔드 동기화를 위한 고유 ID
        })
        
    df = pd.DataFrame(data)
    return df

def calculate_realtime_manhours(db: Session, pjt_code: str = None) -> pd.DataFrame:
    """
    특정 PJT Code(또는 전체)에 대해 누적된 TimeLogs(duration)를 합산하여
    실시간 투입 공수를 계산하고 DataFrame으로 반환합니다.
    """
    # TimeLog와 Order를 조인하여 PJT Code별로 집계
    query = db.query(
        models.Order.pjt_code,
        func.sum(models.TimeLog.duration).label("total_duration")
    ).join(models.TimeLog, models.Order.id == models.TimeLog.order_id)
    
    if pjt_code:
        query = query.filter(models.Order.pjt_code == pjt_code)
        
    # PJT Code별로 그룹화
    results = query.group_by(models.Order.pjt_code).all()
    
    data = []
    for row in results:
        data.append({
            "PJT Code": row.pjt_code,
            "누적_투입공수(시간)": row.total_duration
        })
    
    # 만약 기록이 하나도 없으면 빈 DataFrame 반환
    if not data:
        return pd.DataFrame(columns=["PJT Code", "누적_투입공수(시간)"])
        
    df = pd.DataFrame(data)
    return df
