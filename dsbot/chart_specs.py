"""
Привязка постов-разборов к графикам позиций.

Каждый разбор получает свой график: свечи по тикеру за ТОЧНЫЙ отрезок сделки
(from_ts/to_ts, epoch UTC) и уровни входа / стопа / цели. Ключ — id поста.

Символы — тикеры Yahoo Finance (NBIS, ANT, 1000NOT, SPY, US100, NVDA).
"""
# id поста -> параметры графика
SPECS = {
    11: {"sym": "NBIS", "entry": 96.45, "stop": 97, "target": None, "from_ts": 1796826600, "to_ts": 1796936400, "cap": "NBIS: вход $96,45 и стоп $97"},
    12: {"sym": "US100", "entry": 26749, "stop": 27300, "target": 25980, "from_ts": 1796644800, "to_ts": 1796936400, "cap": "US100: шорт 10x, вход $26 749, стоп $27 300"},
    13: {"sym": "SPY", "entry": 702.35, "stop": 758.39, "target": 667.09, "from_ts": 1796913000, "to_ts": 1797066000, "cap": "SPY: шорт 5x, вход $702,35"},
    16: {"sym": "ANT", "entry": 77.47, "stop": 73.85, "target": 116.6, "from_ts": 1795564800, "to_ts": 1796428800, "cap": "ANT: вход $77,47, минимум $73,85, цель $116,60"},
    29: {"sym": "NVDA", "entry": 124.45, "stop": 131.5, "target": 112, "from_ts": 1796860800, "to_ts": 1797066000, "cap": "NVDA: шорт 5x, вход $124,45"},
    31: {"sym": "1000NOT", "entry": 0.0002263, "stop": 0.0002153, "target": 0.0004819, "from_ts": 1797379200, "to_ts": 1797508800, "cap": "NOT: вход и пик на листинге Upbit"},
}

def spec_for(post_id):
    try:
        return SPECS.get(int(post_id))
    except Exception:
        return None