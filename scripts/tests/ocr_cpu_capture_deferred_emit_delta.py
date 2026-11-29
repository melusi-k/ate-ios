"""Reverse only the deferred OCR cpu-capture emission before unchanged historical pins."""
from pathlib import Path
import hashlib
import json
FIXTURE_SHA = 'e42c53d1c1753d6542c3996a5260602fbe6a3bc0e2c5c753b39f730418115605'

def contract():
    payload = Path(__file__).with_name('ocr_cpu_capture_deferred_emit_inverse.json').read_bytes()
    assert hashlib.sha256(payload).hexdigest() == FIXTURE_SHA
    return json.loads(payload)

def restore(key, raw):
    path = key.split(':', 1)[-1]
    c = contract()
    if path not in c['files']:
        return raw
    binary = isinstance(raw, bytes)
    text = raw.decode() if binary else raw
    digest = hashlib.sha256(text.encode()).hexdigest()
    entry = c['files'][path]
    if digest == entry['parent_sha256']:
        return raw
    assert digest == entry['current_sha256'], 'unrelated ocr-cpu-capture delta: ' + path
    for fragment in reversed(entry['fragments']):
        assert text.count(fragment['new']) == 1
        text = text.replace(fragment['new'], fragment['old'], 1)
    assert hashlib.sha256(text.encode()).hexdigest() == entry['parent_sha256']
    return text.encode() if binary else text
