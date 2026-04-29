import re

# 기본 공장 레이아웃 SVG 템플릿
# 설비(Machine)의 고유 ID가 부여되어 있으며, class 속성 관리를 통해 상태를 표시합니다.
BASE_SVG_TEMPLATE = """
<svg width="800" height="600" viewBox="0 0 800 600" xmlns="http://www.w3.org/2000/svg">
    <defs>
        <style>
            /* 기본 설비 스타일 (대기 상태) */
            .machine {{
                fill: #e2e8f0;
                stroke: #475569;
                stroke-width: 2;
                transition: fill 0.3s ease;
            }}
            .machine-text {{
                font-family: Arial, sans-serif;
                font-size: 14px;
                font-weight: bold;
                fill: #333;
                text-anchor: middle;
                dominant-baseline: middle;
            }}
            /* 가동 중(Running) 상태 스타일 */
            .machine.running {{
                fill: #22c55e; /* 녹색 */
                stroke: #166534;
            }}
            /* 에러(Error) 상태 스타일 및 깜빡임 애니메이션 */
            .machine.error {{
                fill: #ef4444; /* 빨간색 */
                stroke: #991b1b;
                animation: blinker 1s linear infinite;
            }}
            @keyframes blinker {{
                50% {{ fill: #fca5a5; }}
            }}
        </style>
    </defs>
    
    <!-- 공장 외벽 -->
    <rect x="10" y="10" width="780" height="580" fill="#f8fafc" stroke="#cbd5e1" stroke-width="4"/>
    <text x="400" y="40" font-family="Arial" font-size="24" font-weight="bold" fill="#64748b" text-anchor="middle">공장 평면도 (Factory Layout)</text>

    <!-- 설비 1 -->
    <g id="M1" transform="translate(100, 100)">
        <rect id="rect-M1" class="machine {M1_status}" width="150" height="100" rx="10"/>
        <text class="machine-text" x="75" y="50">설비 1 (M1)</text>
    </g>

    <!-- 설비 2 -->
    <g id="M2" transform="translate(350, 100)">
        <rect id="rect-M2" class="machine {M2_status}" width="150" height="100" rx="10"/>
        <text class="machine-text" x="75" y="50">설비 2 (M2)</text>
    </g>

    <!-- 설비 3 -->
    <g id="M3" transform="translate(100, 300)">
        <rect id="rect-M3" class="machine {M3_status}" width="150" height="100" rx="10"/>
        <text class="machine-text" x="75" y="50">설비 3 (M3)</text>
    </g>

    <!-- 설비 4 -->
    <g id="M4" transform="translate(350, 300)">
        <rect id="rect-M4" class="machine {M4_status}" width="200" height="200" rx="10"/>
        <text class="machine-text" x="100" y="100">조립 라인 (M4)</text>
    </g>
</svg>
"""

def generate_live_layout_svg(machine_states: dict) -> str:
    """
    설비 상태 딕셔너리를 받아 SVG 템플릿의 클래스를 업데이트하여 반환합니다.
    
    Args:
        machine_states (dict): 설비 ID를 키로, 상태 문자열을 값으로 갖는 딕셔너리
                               예: {"M1": "Running", "M2": "Error", "M3": "Idle"}
                               
    Returns:
        str: 상태가 반영된 렌더링용 SVG 문자열
    """
    # 템플릿에서 치환할 기본 포맷 딕셔너리 생성 (기본값은 빈 문자열, 즉 대기 상태)
    # 지원하는 설비: M1, M2, M3, M4
    format_dict = {
        "M1_status": "",
        "M2_status": "",
        "M3_status": "",
        "M4_status": ""
    }
    
    for m_id, status in machine_states.items():
        key = f"{m_id}_status"
        if key in format_dict:
            # 상태 문자열을 기반으로 CSS 클래스 결정
            class_name = ""
            if status.lower() in ["running", "가동중"]:
                class_name = "running"
            elif status.lower() in ["error", "에러", "고장"]:
                class_name = "error"
            
            format_dict[key] = class_name
            
    # 완성된 SVG 코드 생성
    live_svg = BASE_SVG_TEMPLATE.format(**format_dict)
    
    return live_svg
