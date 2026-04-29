import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# 데이터베이스 시스템 관련 기본 경로 설정 (src 디렉토리의 상위, 즉 프로젝트 루트 디렉토리 기준)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DB_DIR, "mes_database_v4.db")

# 데이터베이스 파일이 위치할 data 폴더가 없다면 생성
os.makedirs(DB_DIR, exist_ok=True)

# SQLite 데이터베이스 연결 URL 설정
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"

# SQLAlchemy 엔진 생성
# Streamlit과 같이 다중 스레드 환경에서 동작하는 경우 check_same_thread=False 설정이 필수적임
engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)

# 데이터베이스 세션 팩토리
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# ORM 모델 매핑을 위한 Base 클래스
Base = declarative_base()

def get_db():
    """
    데이터베이스 세션을 생성 및 반환하는 제너레이터(Generator).
    각 호출(예: Streamlit 앱 등)마다 독립적인 세션을 보장하고,
    작업 완료 후에는 예외 발생 여부와 상관없이 세션을 안전하게 종료함.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
