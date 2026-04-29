import streamlit as st
import pandas as pd
from src.database import engine, get_db
from src.models import Base
from src.queries import upload_orders_from_dataframe, get_all_orders

# 1. 앱을 실행할 때마다 DB 구동 처리 및 테이블 자동 생성
# (models.py에 정의된 테이블들이 DB에 존재하지 않으면 자동으로 만들어줍니다)
Base.metadata.create_all(bind=engine)

# UI 기본 설정
st.set_page_config(page_title="H&IRUJA MES", page_icon="🏭", layout="wide")
st.title("🏭 생산관리 시스템 (MES) 데이터 연동 테스트")
st.markdown("수주(Order) 엑셀 데이터를 업로드하고 데이터베이스로 바로 저장하는 기능을 테스트합니다.")
st.write("---")

# 2. 엑셀 업로드 UI 파트
st.subheader("1. 엑셀 수주 데이터 업로드")
st.caption("주의: 엑셀 파일에는 가급적 '수주번호', '고객사', '납기일' 컬럼이 포함되어 있어야 매핑이 원활합니다.")

uploaded_file = st.file_uploader("수주 정보가 담긴 엑셀 파일을 여기에 끌어다 놓으세요 (.xlsx)", type=["xlsx"])

if uploaded_file is not None:
    try:
        # 판다스로 엑셀 읽기
        df = pd.read_excel(uploaded_file)
        
        st.write("📊 엑셀 데이터 미리보기:")
        st.dataframe(df.head(), use_container_width=True)
        
        if st.button("🚀 데이터베이스에 저장하기", type="primary"):
            # DB 세션 확보 후 저장 함수 호출
            db = next(get_db())
            saved_count = upload_orders_from_dataframe(db, df)
            
            if saved_count > 0:
                st.success(f"성공! {saved_count}건의 새로운 수주 데이터가 DB에 등록되었습니다.")
            else:
                st.info("새로 저장된 데이터가 없거나, 이미 동일한 수주번호가 DB에 모두 존재합니다.")
                
    except Exception as e:
        st.error(f"파일을 읽는 중 문제가 발생했습니다: {e}")

st.write("---")

# 3. DB에 저장된 데이터 조회 파트
st.subheader("2. DB 저장 현황 (Orders 테이블)")
st.caption("새로고침(R) 하거나 파일을 업로드하면 항상 DB의 최신 정보를 불러옵니다.")

db = next(get_db())
orders = get_all_orders(db)

if orders:
    # 화면 출력을 위해 DB 객체 목록을 DataFrame으로 변환
    orders_display_df = pd.DataFrame([{
        "수주 ID": o.id,
        "고객사": o.customer_factory,
        "납기일": o.mi_fob,
        "상태": o.status
    } for o in orders])
    st.dataframe(orders_display_df, use_container_width=True)
else:
    st.info("DB가 아직 비어있습니다. 위에서 엑셀 파일을 업로드해서 데이터를 채워주세요.")
