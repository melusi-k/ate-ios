"""Reverse only the #498 fail-closed merge-publish decode before unchanged historical pins."""
from pathlib import Path
import hashlib
import json
FIXTURE_SHA = '83e62aa416c345b1fea6297142517787f6bd056dbacce03f5824e59a9257478a'

def contract():
    payload = Path(__file__).with_name('sync_merge_publish_safety_inverse.json').read_bytes()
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
    assert digest == entry['current_sha256'], 'unrelated merge-publish delta: ' + path
    for fragment in reversed(entry['fragments']):
        assert text.count(fragment['new']) == 1
        text = text.replace(fragment['new'], fragment['old'], 1)
    assert hashlib.sha256(text.encode()).hexdigest() == entry['parent_sha256']
    return text.encode() if binary else text
