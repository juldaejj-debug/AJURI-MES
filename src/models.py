from sqlalchemy import Column, Integer, String, Float, Date, ForeignKey, Text
from sqlalchemy.orm import relationship
from .database import Base

class Order(Base):
    __tablename__ = "orders"
    
    id = Column(Integer, primary_key=True, autoincrement=True) # 고유 ID 추가
    pjt_code = Column(String, index=True, nullable=True)     # PJT Code (공란 허용을 위해 PK 해제)
    customer_factory = Column(String, index=True)          # 고객사 & 공장명
    substrate_size = Column(String)                        # 기판 사이즈
    equipment_process = Column(String)                     # 장비명 & 공정

    
    # 설비 구성 (모듈 수량)
    lum_qty = Column(Integer, default=0)
    trm_qty = Column(Integer, default=0)
    rtm_qty = Column(Integer, default=0)
    prm_qty = Column(Integer, default=0)
    bum_qty = Column(Integer, default=0)
    hcm_qty = Column(Integer, default=0)
    etc_qty = Column(Integer, default=0)
    
    probability = Column(String)                           # 수주확도
    production_start = Column(Date)                        # 제작 시작
    mi_fob = Column(Date, index=True, nullable=False)      # MI(FOB) (기존의 납기일/due_date 대응)
    lead_time = Column(Integer)                            # LEAD TIME
    
    status = Column(String, default="대기")                 # 수주 상태
    is_selected = Column(Integer, default=0)               # 생산 관리 선정 여부 (0: 미선정, 1: 선정)
    
    # 한 수주에 여러 공수 기록이 얽힐 수 있도록 1:N 관계 설정
    time_logs = relationship("TimeLog", back_populates="order", cascade="all, delete")

class Machine(Base):
    __tablename__ = "machines"
    
    machine_id = Column(String, primary_key=True, index=True)
    status = Column(String, default="대기")  # 설비 상태 (예: 대기, 가동중, 수리중)
    width = Column(Float, nullable=False)    # 가로 크기
    height = Column(Float, nullable=False)   # 세로 크기
    capacity = Column(Float, nullable=True)  # 생산 능력 (옵션)

class Inventory(Base):
    __tablename__ = "inventory"
    
    part_id = Column(String, primary_key=True, index=True)
    stock = Column(Integer, default=0)             # 현재 재고량
    safety_threshold = Column(Integer, default=0) # 안전 재고량 (발주 기준점)

class TimeLog(Base):
    __tablename__ = "time_logs"
    
    log_id = Column(Integer, primary_key=True, autoincrement=True)
    worker_id = Column(String, index=True, nullable=False) # 작업자 사번/이름
    order_id = Column(Integer, ForeignKey("orders.id"))   # Order 고유 ID (외래키)
    duration = Column(Float, nullable=False)               # 투입 시간 (예: 시간 단위)
    
    # Order 테이블과의 관계 매핑
    order = relationship("Order", back_populates="time_logs")

class Layout(Base):
    """
    이미지 설계도의 내용을 반영한 배치(Layout) 이력 관리 테이블
    """
    __tablename__ = "layouts"
    
    layout_id = Column(String, primary_key=True, index=True)
    json_coords = Column(Text) # 좌표계 등을 담은 JSON 기반 문자열
    svg_code = Column(Text)    # 직접 렌더링에 사용할 SVG 코드

class UISetting(Base):
    """
    사용자의 UI 설정(컬럼 표시 여부 등)을 저장하는 테이블
    """
    __tablename__ = "ui_settings"
    key = Column(String, primary_key=True, index=True)
    value = Column(Text) # JSON 문자열 형태로 저장
