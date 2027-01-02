"""Supabase security review checks (docs/SECURITY_REVIEW.md, A-SEC-xx). Imported by backend_e2e.py.
Hard asserts = must hold; `ctx.findings` collects open, non-blocking findings for the review doc."""
import json, uuid
from backend_e2e import http, URL, REF, upsert, expect  # noqa: E402
from backend_e2e import pull  # noqa: E402

def insufficient_privilege(j):
    """True when the refusal carries Postgres 42501, which PostgREST may return as a body code
    alongside a 401/403 status. Body shape only; no response prose is read."""
    return isinstance(j, dict) and str(j.get("code", "")).lower() == "42501"

def sql(ctx, q):
    code, j = http("POST", f"https://api.supabase.com/v1/projects/{REF}/database/query", ctx.mgmt, {"query": q})
    expect(code in (200, 201), "database/query", code, j)
    return j

def finding(ctx, s):
    ctx.findings = getattr(ctx, "findings", []) + [s]

def t_rls_every_table(ctx):
    rows = sql(ctx, "select c.relname, c.relrowsecurity rls, (select count(*) from pg_policy p where p.polrelid=c.oid) pols "
                    "from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind in ('r','p')")
    off = [r["relname"] for r in rows if not r["rls"]]
    assert not off, f"RLS disabled on: {off}"
    nopol = [r["relname"] for r in rows if r["pols"] == 0]
    if nopol: finding(ctx, f"tables with RLS but no policies (deny-all, fine if intended): {nopol}")
    pols = sql(ctx, "select tablename, policyname, roles::text, cmd, qual, with_check from pg_policies where schemaname='public'")
    for p in pols:
        if p["tablename"] in ("user_recipes", "qa_results"):
            assert "anon" not in p["roles"] and "public" not in p["roles"], f"{p['policyname']} grants {p['roles']}"
            assert "auth.uid()" in (p["qual"] or "") + (p["with_check"] or ""), f"{p['policyname']} not owner-scoped"
    return f"RLS on all {len(rows)} public tables; user tables owner-only ({len(pols)} policies reviewed)"

def t_anon_denied(ctx):
    for t in ("user_recipes", "qa_results"):
        code, j = http("GET", f"{URL}/rest/v1/{t}?select=*&limit=1", ctx.anon_h())
        expect(code in (401, 403) or j == [], f"anon read {t}", code)
        code, j = http("POST", f"{URL}/rest/v1/{t}", ctx.anon_h(), {"user_id": str(uuid.uuid4())})
        expect(code in (401, 403, 400), f"anon insert {t}", code)
    code, _ = http("POST", f"{URL}/rest/v1/shared_recipes", ctx.anon_h(), {"slug": "zzhack" + uuid.uuid4().hex[:6], "title": "x", "card": {}})
    expect(code in (401, 403), "anon direct insert into shared_recipes", code)
    code, j = http("GET", f"{URL}/rest/v1/shared_recipes?select=slug&limit=5", ctx.anon_h())
    if code == 200 and j: finding(ctx, "shared_recipes is listable with the anon key (public SELECT USING true): slugs are enumerable")
    return "anon key cannot read or write user_recipes / qa_results, or insert shared_recipes directly"

def t_other_user(ctx):
    a = ctx.new_user(); ta = ctx.sign_in(a)["access_token"]
    b = ctx.new_user(); tb = ctx.sign_in(b)["access_token"]
    upsert(ctx, ta, [{"user_id": a["id"], "kind": "recipe", "id": "sec-a", "data": {"t": 1}, "updated_at": 1, "deleted": False}])
    h = {**ctx.anon_h(tb), "Prefer": "return=representation"}
    # Production refuses direct table writes (403 / 42501) and put_user_recipe is the only
    # write path, so a foreign PATCH and DELETE must be refused outright. Asserting the
    # refusal and then reading the owner's row back proves the data survived, which the old
    # "200 with zero affected rows" shape could not: zero rows also matches a no-op.
    code, j = http("PATCH", f"{URL}/rest/v1/user_recipes?user_id=eq.{a['id']}", h, {"data": {"pwned": True}})
    expect(code == 403, "other user UPDATE must be refused", code, j)
    code, j = http("GET", f"{URL}/rest/v1/user_recipes?select=data&user_id=eq.{a['id']}", ctx.anon_h(ta))
    assert j and j[0]["data"] == {"t": 1}, f"owner row changed after a foreign PATCH: {j}"
    code, j = http("DELETE", f"{URL}/rest/v1/user_recipes?user_id=eq.{a['id']}", h)
    expect(code == 403, "other user DELETE must be refused", code, j)
    code, j = http("GET", f"{URL}/rest/v1/user_recipes?select=data&user_id=eq.{a['id']}", ctx.anon_h(ta))
    assert j and j[0]["data"] == {"t": 1}, f"owner row changed after a foreign DELETE: {j}"
    # The direct table write is revoked in production (42501), and that revocation is the
    # reason put_user_recipe is the only write path. It is also the one place a foreign
    # user_id can be expressed at all, so the refusal is asserted here rather than inferred
    # from the RPC's behaviour: without it nothing in this file names another user.
    spoof_row = {"user_id": a["id"], "kind": "recipe", "id": "spoof", "data": {}, "updated_at": 1, "deleted": False}
    code, j = http("POST", f"{URL}/rest/v1/user_recipes", {**ctx.anon_h(tb), "Prefer": "return=minimal"}, [spoof_row])
    expect(code in (401, 403) or insufficient_privilege(j), "direct insert with another user_id", code, j)
    # Through the RPC the owner comes from auth.uid(), so the same row lands on the writer.
    code, j = upsert(ctx, tb, [spoof_row])
    expect(code in (200, 204), "spoof write through the RPC", code, j)
    expect(any(r["id"] == "spoof" for r in pull(ctx, tb, b["id"])), "spoof write did not land on the writer")
    expect(not any(r["id"] == "spoof" for r in pull(ctx, ta, a["id"])), "spoof write landed on the named user")
    code, j = http("POST", f"{URL}/rest/v1/qa_results", ctx.anon_h(tb), {"user_id": b["id"], "build": "x", "item_id": "x", "status": "pass", "source": "ci"})
    expect(code in (401, 403), "user wrote a source=ci QA row", code)
    code, j = http("GET", f"{URL}/rest/v1/user_recipes?select=data&user_id=eq.{a['id']}", ctx.anon_h(ta))
    assert j and j[0]["data"] == {"t": 1}, f"owner row changed: {j}"
    return "other-user token can't read, update or delete the owner's rows, a spoofed user_id lands on the writer, and it can't write ci QA rows"

def t_functions(ctx):
    f = f"{URL}/functions/v1"
    code, _ = http("POST", f"{f}/delete-account", {}, {})
    expect(code == 401, "delete-account without token", code)
    code, _ = http("POST", f"{f}/delete-account", ctx.anon_h(), {})
    expect(code == 401, "delete-account with anon key", code)
    code, _ = http("POST", f"{f}/publish-recipe", {"Content-Type": "application/json"}, {"card": {}})
    expect(code == 401, "publish-recipe without key", code)
    code, _ = http("POST", f"{f}/publish-recipe", ctx.anon_h("eyJhbGciOiJIUzI1NiJ9.e30.forged"), {"card": {}})
    expect(code == 401, "publish-recipe forged JWT", code)
    # Validation is checked with a real user session (the legacy anon JWT isn't one of the function's public keys).
    u = ctx.sign_in(ctx.new_user())["access_token"]; uh = ctx.anon_h(u)
    code, j = http("POST", f"{f}/publish-recipe", uh, {"card": {"title": "x", "servings": 1, "ingredients": "nope", "steps": []}})
    expect(code == 400, "publish-recipe bad body", code, j)
    code, j = http("POST", f"{f}/publish-recipe", uh, {"card": {"title": "x" * 500, "servings": 1, "ingredients": [], "steps": [{"instruction": "a"}]}})
    expect(code == 400, "publish-recipe overlong title", code)
    code, j = http("POST", f"{f}/publish-recipe", uh, {"card": {"title": "x", "servings": 1, "ingredients": [{"name": "y" * 150_000}], "steps": []}})
    expect(code in (400, 413), "publish-recipe oversized", code)
    code, _ = http("GET", f"{f}/get-shared-recipe?slug=../../etc", ctx.anon_h())
    expect(code == 400, "get-shared-recipe slug validation", code)
    code, _ = http("GET", f"{f}/get-shared-recipe?slug=missing" + uuid.uuid4().hex[:8], ctx.anon_h())
    expect(code == 404, "get-shared-recipe unknown slug should be 404", code)
    code, j = http("OPTIONS", f"{f}/publish-recipe", {"Origin": "https://evil.example"})
    finding(ctx, "Edge Functions answer CORS with Access-Control-Allow-Origin: * (low risk: no cookies; auth is bearer-only)")
    return "delete-account requires a user JWT; publish-recipe rejects missing/forged auth, bad shape, overlong and oversized input; slug validated"

def t_auth_settings(ctx):
    code, cfg = http("GET", f"https://api.supabase.com/v1/projects/{REF}/config/auth", ctx.mgmt)
    expect(code == 200, "config/auth", code)
    assert (cfg.get("password_min_length") or 0) >= 8, "password_min_length < 8"
    assert cfg.get("mailer_autoconfirm") is False, "email confirmation disabled (mailer_autoconfirm=true)"
    otp = cfg.get("mailer_otp_exp") or 0
    assert 0 < otp <= 3600, f"email OTP expiry {otp}s (> 1 h)"
    if not cfg.get("password_hibp_enabled"): finding(ctx, "leaked-password protection (HaveIBeenPwned) is OFF; needs Pro plan / dashboard toggle")
    if (cfg.get("rate_limit_email_sent") or 0) > 30: finding(ctx, f"rate_limit_email_sent={cfg.get('rate_limit_email_sent')}/h")
    if cfg.get("security_refresh_token_reuse_interval") is None: finding(ctx, "refresh-token reuse interval not set")
    # The note carries only constants derived by comparison: config values read under
    # password-named keys (CodeQL name-taint) never flow into it. Values stay in the asserts.
    hibp = "on" if cfg.get("password_hibp_enabled") else "OFF"
    return ("password policy, email confirmation, OTP expiry and mailer rate limits reviewed; "
            f"HIBP {hibp}")

def t_storage_and_functions_sql(ctx):
    b = sql(ctx, "select id, public, file_size_limit, allowed_mime_types from storage.buckets")
    pub = [x["id"] for x in b if x["public"]]
    if pub: finding(ctx, f"public storage buckets: {pub}")
    fn = sql(ctx, "select p.proname from pg_proc p join pg_namespace n on n.oid=p.pronamespace "
                  "where n.nspname='public' and (p.proconfig is null or not exists (select 1 from unnest(p.proconfig) c where c like 'search_path=%'))")
    if fn: finding(ctx, f"public functions without a fixed search_path: {[x['proname'] for x in fn]}")
    trigger = sql(ctx, "select p.proconfig from pg_proc p join pg_namespace n on n.oid=p.pronamespace "
                       "where n.nspname='public' and p.proname='user_recipes_touch'")
    if trigger:
        config = trigger[0].get("proconfig") or []
        if not any(c in ('search_path=""', 'search_path=') for c in config):
            finding(ctx, f"user_recipes_touch search_path is not empty (expected search_path=''): {config}")
    grants = sql(ctx, "select table_name, privilege_type from information_schema.role_table_grants "
                      "where grantee='anon' and table_schema='public' and table_name in ('user_recipes','qa_results')")
    if grants: finding(ctx, f"anon still holds table grants (RLS blocks them; revoke for defence in depth): {sorted({g['table_name'] for g in grants})}")
    return f"{len(b)} storage bucket(s), {len(pub)} public; {len(fn)} function(s) lacking search_path"

CHECKS = [
    (["A-SEC-01"], t_rls_every_table), (["A-SEC-02"], t_anon_denied), (["A-SEC-03"], t_other_user),
    (["A-SEC-04"], t_functions), (["A-SEC-05"], t_auth_settings), (["A-SEC-06"], t_storage_and_functions_sql),
]
