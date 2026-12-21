"""
Привязка постов-разборов к графикам позиций.

Каждый разбор получает свой график: свечи по тикеру за ТОЧНЫЙ отрезок сделки
(from_ts/to_ts, epoch UTC) и уровни входа / стопа / цели. Ключ — id поста.

Символы — тикеры Yahoo Finance (NBIS-USD, ANT, 1000NOT, SPY).
"""
# id поста -> параметры графика
SPECS = {
    11: {"sym": "NBIS-USD", "entry": 97.0, "stop": 97.0, "target": null, "from_ts": 1796536800, "to_ts": 1796716800, "cap": "NBIS: вход и стоп на 97"},
    13: {"sym": "SPY", "entry": 702.35, "stop": 758.39, "target": 667.09, "from_ts": 1796947200, "to_ts": 1797066000, "cap": "SPY: шорт 5x, вход $702,35"},
    16: {"sym": "ANT", "entry": 77.47, "stop": 73.85, "target": 116.6, "from_ts": 1795478400, "to_ts": 1796256000, "cap": "ANT 10x: вход, минимум, цель"},
    31: {"sym": "1000NOT", "entry": 0.0002263, "stop": 0.0002153, "target": 0.0004819, "from_ts": 1797379200, "to_ts": 1797487200, "cap": "NOT: вход и пик на листинге Upbit"},
}

def spec_for(post_id):
    try:
        return SPECS.get(int(post_id))
    except Exception:
        return None
