"""Reverse only the cancel log-pipeline repair before unchanged historical pins."""
from pathlib import Path
import hashlib
import json
FIXTURE_SHA = '347e7090a659d25ccb171e7351fb3b29f095a03362c54b90a40baa3a73ddce1c'

def contract():
    payload = Path(__file__).with_name('cookplan_cancel_log_pipeline_inverse.json').read_bytes()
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
    assert digest == entry['current_sha256'], 'unrelated cancel-log-pipeline delta: ' + path
    for fragment in reversed(entry['fragments']):
        assert text.count(fragment['new']) == 1
        text = text.replace(fragment['new'], fragment['old'], 1)
    assert hashlib.sha256(text.encode()).hexdigest() == entry['parent_sha256']
    return text.encode() if binary else text
