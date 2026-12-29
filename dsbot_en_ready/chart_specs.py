"""
Привязка постов-разборов к графикам позиций.

Каждый разбор получает свой график: свечи по тикеру за 5 дней и уровни
входа / стопа / цели. Ключ — id поста в posts.json.

Символы передаются как тикеры Yahoo Finance (NBIS-USD, ANT-USD, NOT-USD, SPY).
"""
# id поста -> параметры графика
SPECS = {
    11: {"sym": "NBIS-USD", "entry": 97.0, "stop": 97.0, "target": None,
         "cap": "NBIS: вход и стоп на 97"},
    13: {"sym": "SPY", "entry": None, "stop": None, "target": None,
         "cap": "SPY: два шорта за день"},
    16: {"sym": "ANT-USD", "entry": 77.47, "stop": 73.85, "target": 116.60,
         "cap": "ANT 10x: вход, минимум, цель"},
    31: {"sym": "NOT-USD", "entry": 0.0002263, "stop": 0.0002153, "target": 0.0004819,
         "cap": "NOT: вход и пик на листинге Upbit"},
    33: {"sym": "ANT", "entry": 154.29, "stop": 149.66, "target": 200.0,
         "from_ts": 1797651256, "to_ts": 1798127000,
         "cap": "ANT: вход $154,29, стоп $149,66, цель $200"},
}

def spec_for(post_id):
    try:
        return SPECS.get(int(post_id))
    except Exception:
        return None
