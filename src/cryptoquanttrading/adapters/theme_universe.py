"""Starter observation universe and documented business vocabulary (not memberships)."""

KR = {
    "005930.KS": ("삼성전자", "00126380"), "000660.KS": ("SK하이닉스", "00164779"),
    "042700.KS": ("한미반도체", "00161383"), "240810.KQ": ("원익IPS", "01135941"),
    "012450.KS": ("한화에어로스페이스", "00126566"), "079550.KS": ("LIG넥스원", "00503668"),
    "047810.KS": ("한국항공우주", "00309503"), "267260.KS": ("HD현대일렉트릭", "01205851"),
    "298040.KS": ("효성중공업", "01316245"), "015760.KS": ("한국전력", "00159193"),
    "052690.KS": ("한전기술", "00159209"), "034020.KS": ("두산에너빌리티", "00159616"),
    "373220.KS": ("LG에너지솔루션", "01515323"), "006400.KS": ("삼성SDI", "00126362"),
    "005380.KS": ("현대차", "00164742"), "000270.KS": ("기아", "00106641"),
    "009540.KS": ("HD한국조선해양", "00164830"), "010140.KS": ("삼성중공업", "00126478"),
    "042660.KS": ("한화오션", "00111704"), "454910.KS": ("두산로보틱스", "01105153"),
    "277810.KQ": ("레인보우로보틱스", "01261644"), "207940.KS": ("삼성바이오로직스", "00877059"),
    "068270.KS": ("셀트리온", "00413046"), "105560.KS": ("KB금융", "00688996"),
    "055550.KS": ("신한지주", "00382199"),
}
US = {
    "NVDA": ("엔비디아", 1045810), "AMD": ("AMD", 2488), "MU": ("마이크론", 723125),
    "AMAT": ("어플라이드 머티어리얼즈", 6951), "LRCX": ("램리서치", 707549), "KLAC": ("KLA", 319201),
    "LMT": ("록히드마틴", 936468), "NOC": ("노스럽 그러먼", 1133421), "RTX": ("RTX", 101829),
    "GEV": ("GE 버노바", 1996810), "ETN": ("이튼", 1551182), "PWR": ("콴타 서비스", 1050915),
    "CEG": ("콘스텔레이션 에너지", 1868275), "NEE": ("넥스트에라 에너지", 753308),
    "DUK": ("듀크 에너지", 1326160), "BWXT": ("BWX 테크놀로지스", 1486957),
    "SMR": ("뉴스케일 파워", 1822966), "CCJ": ("카메코", 1009001), "UEC": ("우라늄 에너지", 1334933),
    "LEU": ("센트러스 에너지", 1065059), "TSLA": ("테슬라", 1318605), "GM": ("제너럴 모터스", 1467858),
    "F": ("포드", 37996), "HII": ("헌팅턴 잉걸스", 1501585), "GD": ("제너럴 다이내믹스", 40533),
    "ISRG": ("인튜이티브 서지컬", 1035267), "TER": ("테라다인", 97210),
    "ABBV": ("애브비", 1551152), "AMGN": ("암젠", 318154), "MRNA": ("모더나", 1682852),
    "JPM": ("JP모건", 19617), "BAC": ("뱅크오브아메리카", 70858), "WFC": ("웰스파고", 72971),
    "AAPL": ("애플", 320193),
}

# Reviewed equivalent product/segment phrases, matched only in official business sections.
KR_TERMS = {
    "메모리 반도체": r"메모리\s*반도체.{0,30}사업|DRAM.{0,42}NAND.{0,36}메모리|메모리\s*반도체\s*(?:제품|부문)",
    "반도체 제조 장비": r"반도체\s*(?:전공정|제조용?|공정)\s*(?:용\s*)?장비|반도체\s*장비\s*사업",
    "방위사업": r"방산\s*(?:사업\s*부문|부문|사업|제품)|방위산업\s*부문|군수\s*사업(?:\s*부문|의 대부분)",
    "송배전 설비": r"전력\s*변압기|초고압\s*변압기|배전용\s*변압기",
    "전력 판매": r"전력\s*판매\s*(?:사업|부문)|전기\s*판매\s*사업",
    "전력 생산": r"전력\s*생산\s*및\s*판매|발전\s*사업\s*부문",
    "원전 설비": r"원자력\s*(?:발전\s*)?주기기|원자력발전소\s*설계|원자력\s*설계\s*사업|원전\s*종합\s*설계|원자로\s*계통\s*설계|원전의 핵심 설비",
    "이차전지 제조": r"(?:이차전지|2차전지)\s*(?:제조|사업|생산)|전기차\s*배터리\s*(?:부문|제조)",
    "선박 건조": r"선박\s*(?:및\s*해양\S*\s*)?건조\s*사업|조선\s*(?:사업\s*부문|부문)",
    "바이오의약품": r"바이오\s*의약품\s*(?:위탁\s*)?(?:생산|제조|개발)|바이오시밀러\s*(?:개발|제품)",
    "은행업": r"은행(?:업)?\s*부문|은행업.{0,15}(?:영위|업무|사업)",
}
US_TERMS = {
    "메모리 반도체": r"DRAM.{0,100}(?:NAND|memory products)",
    "반도체 제조 장비": r"semiconductor manufacturing equipment|wafer fabrication equipment|semiconductor process equipment",
    "반도체 검사 장비": r"semiconductor test (?:equipment|systems)|semiconductor process control equipment",
    "국방 사업": r"defense (?:and (?:space|intelligence)|systems business|contractor)|government defense customers|aerospace and defense company",
    "송배전 설비": r"power transformers|electric grid systems|electrical distribution and control products",
    "전력망 시공": r"electric power infrastructure (?:solutions|services)|electric power transmission and distribution infrastructure",
    "원전 설비": r"commercial nuclear power (?:components|plants)|commercial nuclear (?:power generation|operations|segment)",
    "원자로 설계·공급": r"small modular reactor technology|design and manufacture.{0,40}nuclear reactor",
    "민간 원전 연료 공급": r"supply of low[- ]enriched uranium|nuclear fuel for commercial",
    "우라늄 채굴": r"uranium mining and (?:processing|production)|uranium extraction and processing",
    "선박 건조": r"shipbuilding (?:segment|business|operations)|ship construction, repair",
    "산업용 로봇": r"industrial automation group|industrial robotics segment|collaborative robots \(cobots\)",
    "수술 로봇": r"robotic-assisted surgical systems|robotic-assisted surgery platforms",
}

# SEC's series ID deduplicates share classes/listings. Flows are at series level.
FUNDS = {
    "XAR": ("defense", 1064642, "S000012318"), "ITA": ("defense", 1100663, "S000009423"),
    "GRID": ("grid", 1364608, "S000026919"), "XLU": ("power", 1064641, "S000006416"),
    "NLR": ("nuclear", 1137360, "S000018475"), "URA": ("uranium", 1432353, "S000029442"),
    "SMH": ("semi", 1137360, "S000034411"), "SOXX": ("semi", 1100663, "S000004354"),
    "LIT": ("battery", 1432353, "S000029441"), "BOTZ": ("robot", 1432353, "S000054693"),
    "IBB": ("bio", 1100663, "S000004350"), "KBWB": ("bank", 1378872, "S000034530"),
}

# Facts checked against the company's published report/segment, not a hand-picked theme tag.
# A current official filing supersedes these as it becomes available.
REVIEWED_BUSINESS = {
    "005930.KS": ("2026-03-10", "삼성전자 사업보고서 · DS 부문", "https://www.samsung.com/sec/ir/reports-disclosures/public-disclosure/3753/", ("메모리 반도체",)),
    "000660.KS": ("2026-03-17", "DART 사업보고서 · 주요 제품", "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20260317000635", ("메모리 반도체",)),
    "GEV": ("2026-12-03", "GE Vernova 사업부문 · 확인일", "https://www.gevernova.com/grid-solutions/", ("송배전 설비",)),
    "LMT": ("2026-12-03", "Lockheed Martin 사업 소개 · 확인일", "https://www.lockheedmartin.com/en-us/who-we-are.html", ("국방 사업",)),
    "CCJ": ("2026-12-03", "Cameco 우라늄 사업 · 확인일", "https://www.cameco.com/businesses/uranium-operations", ("우라늄 채굴",)),
    "SMR": ("2026-02-26", "NuScale 연간 실적 · 사업 내용", "https://www.nuscalepower.com/press-releases/2026/nuscale-power-reports-fourth-quarter-and-full-year-2025-results", ("원자로 설계·공급",)),
    "UEC": ("2026-09-29", "Uranium Energy 연간 실적 · 채굴·생산", "https://www.uraniumenergy.com/news/releases/2026/index.php?content_id=1141", ("우라늄 채굴",)),
    "LEU": ("2026-02-11", "Centrus 연차보고서 · LEU 사업부문", "https://investors.centrusenergy.com/static-files/041ae8e1-9caf-4792-92c6-03b41c0fb9fa", ("민간 원전 연료 공급",)),
}

IEA = "https://www.iea.org/news/impacts-of-middle-east-conflict-set-to-reshape-energy-investment-plans-as-disruptions-put-focus-on-security"
SIPRI = "https://www.sipri.org/media/press-release/2026/global-military-spending-rise-continues-european-and-asian-expenditures-surge"
EIA = "https://www.eia.gov/uranium/marketing/"
STRUCTURAL = {
    "defense": [("2026-04-27", "2025년", "집행 통계", "세계 · 유럽", "SIPRI",
                 "세계 군사비 2조 8,870억 달러. 전년보다 실질 2.9% 증가했고 유럽은 14% 늘었어요. 방산 기업의 수주액은 아니에요.", SIPRI)],
    "grid": [("2026-05-28", "2026년", "전망 발표", "세계", "IEA",
              "전력망 투자 약 5,500억 달러 전망. 설비 단가 상승과 실제 착공·준공의 증가를 구분해 봐야 해요.", IEA)],
    "power": [("2026-05-28", "2026년", "전망 발표", "세계", "IEA",
               "전력 공급·기반시설 투자 약 1조 6,000억 달러 전망. 개별 기업에 집행된 금액이 아니에요.", IEA)],
    "nuclear": [("2026-05-28", "보고서 발표 기준", "건설 중", "세계", "IEA",
                 "15개국에서 약 80GW의 신규 원전 설비 용량이 건설 중이에요. 건설 중인 용량은 상업 운전 실적과 달라요.", IEA)],
    "uranium": [("2026-08-13", "2025년", "조달 실적 · 개정본", "미국", "EIA",
                 "미국 민간 원전 사업자의 우라늄 인도 물량은 4,690만 파운드(U₃O₈ 환산)였고, 87%가 장기계약 물량이었어요.", EIA)],
    "battery": [("2026-05-28", "2026년", "전망 발표", "세계", "IEA",
                 "전력망용 배터리 저장 투자가 1,000억 달러를 넘을 전망이에요. 전기차 배터리 투자는 이 금액에 포함되지 않아요.", IEA)],
}
REVIEW = {
    "defense": "승인된 예산이 실제 조달·계약·납품으로 이어지는지 확인해요.",
    "grid": "장비 가격을 빼고도 착공·송전 용량·설비 인도가 늘어나는지 확인해요.",
    "power": "예상 수요가 전력 판매·설비 가동·확정 투자로 이어지는지 확인해요.",
    "nuclear": "인허가·최종 투자 결정 후 착공과 상업 운전 일정이 지켜지는지 확인해요.",
    "uranium": "장기 계약이 실제 인도로 이어지는지, 공급과 인도 공백이 어떻게 바뀌는지 확인해요.",
    "battery": "공개된 저장장치 투자가 착공·설비 출하로 이어지는지 확인해요.",
}
