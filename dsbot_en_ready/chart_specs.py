"""
Charts for review posts of the EN channel.

Each review post gets its own position chart: candles of the ticker over
5 days plus the entry / stop / target levels.
Keys are post ids from posts.json.
"""
SPECS = {
    14: {"sym": "NBIS-USD", "entry": 97.0, "stop": 97.0, "target": None,
         "cap": "NBIS: entry and stop at 97"},
}

def spec_for(post_id):
    try:
        return SPECS.get(int(post_id))
    except Exception:
        return None
