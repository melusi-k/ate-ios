"""Pin the UI-only Journal selection and its explicit full-unit coverage delta."""
from pathlib import Path
import hashlib
import json
FIXTURE_SHA = 'cdfe15114909d5ea1d63e4676fd72f48770adb2a03f2f90f590d90e64fbaea10'

def contract():
    data = Path(__file__).with_name('journal_ui_host_handoff_inverse.json').read_bytes()
    assert hashlib.sha256(data).hexdigest() == FIXTURE_SHA
    return json.loads(data)

def restore(path, source):
    from sync_permission_delta import restore as restore_sync_permission
    source = restore_sync_permission(path, source)
    from promo_grounding_delta import restore as restore_promo_grounding
    source = restore_promo_grounding(path, source)
    c = contract()['files'][path]
    digest = hashlib.sha256(source.encode()).hexdigest()
    if digest == c['parent_sha256']:
        return source
    assert digest == c['current_sha256']
    for fragment in reversed(c['fragments']):
        assert source.count(fragment['new']) == 1
        source = source.replace(fragment['new'], fragment['old'], 1)
    assert hashlib.sha256(source.encode()).hexdigest() == c['parent_sha256']
    return source
