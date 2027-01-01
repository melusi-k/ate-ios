"""#511 promo grounding: a pasted advert is refused before the source gate, and the dish
question proposes only names the input itself supports.

Tolerant newer-era pre-pass. This era only strips its own additions, and only when the
bytes it is handed are this era's own current bytes; any other content is returned
unchanged so the calling era asserts against its own pins.
"""
from pathlib import Path
import hashlib, json

def _entry(path):
    return json.loads(Path(__file__).with_name('promo_grounding_inverse.json').read_text()).get(path)

def restore(path, raw):
    entry = _entry(path)
    if entry is None: return raw
    binary = isinstance(raw, bytes)
    text = raw.decode() if binary else raw
    if hashlib.sha256(text.encode()).hexdigest() != entry['current_sha']: return raw
    for fragment in entry['fragments']:
        found, expected = text.count(fragment['new']), fragment.get('count', 1)
        # An earlier fragment can already carry an identical line away; the parent hash
        # below still pins the end state, so a no-op here cannot hide a wrong inverse.
        if found == 0: continue
        assert found == expected, 'duplicated promo grounding fragment'
        text = text.replace(fragment['new'], fragment['old'])
    assert hashlib.sha256(text.encode()).hexdigest() == entry['parent_sha'], 'promo grounding inverse mismatch'
    return text.encode() if binary else text
