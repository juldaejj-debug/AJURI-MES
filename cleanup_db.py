import re
from src.database import SessionLocal
from src.models import Order

def cleanup_prefixes():
    db = SessionLocal()
    try:
        orders = db.query(Order).all()
        updated_count = 0
        for order in orders:
            # 패턴: [숫자.숫자G] 또는 [숫자G] 형태의 반복되는 접두어 제거
            # 예: "[6G] [6G] Sputter" -> "Sputter"
            if order.equipment_process:
                original = order.equipment_process
                # 모든 [*G] 형태의 대괄호 접두어를 제거
                cleaned = re.sub(r'\[\d+(\.\d+)?G\]\s*', '', original).strip()
                if cleaned != original:
                    order.equipment_process = cleaned
                    updated_count += 1
        db.commit()
        print(f"Cleanup complete. Updated {updated_count} records.")
    except Exception as e:
        print(f"Error during cleanup: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    cleanup_prefixes()
