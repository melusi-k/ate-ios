"""Exact imported-source review-state inverse, not a native qualification."""
from pathlib import Path
import hashlib,json
FIXTURE_SHA='d849048543257a45cda3fe52c9c6fa96cb5fa8071b91302e3f09b44f37634f56'
def restore(path,raw):
 payload=Path(__file__).with_name('source_review_state_inverse.json').read_bytes()
 assert hashlib.sha256(payload).hexdigest()==FIXTURE_SHA
 c=json.loads(payload).get(path)
 if c is None:return raw
 binary=isinstance(raw,bytes);text=raw.decode() if binary else raw
 if hashlib.sha256(text.encode()).hexdigest()==c['parent_sha']:return raw
 assert hashlib.sha256(text.encode()).hexdigest()==c['current_sha'],'unrelated source review state delta: '+path
 for f in c['fragments']:
  assert text.count(f['new'])==1
  text=text.replace(f['new'],f['old'],1)
 assert hashlib.sha256(text.encode()).hexdigest()==c['parent_sha']
 return text.encode() if binary else text
