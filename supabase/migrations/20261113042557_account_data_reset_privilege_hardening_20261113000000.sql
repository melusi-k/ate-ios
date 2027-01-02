-- Applied to production as migration 20261113042557
-- (account_data_reset_privilege_hardening_20261113000000). The anon role loses every
-- grant on public.user_recipes, so an unauthenticated caller cannot read or write it.
--
-- This is the applied statement (a single line there, split here for readability).
-- Idempotent: revoking a privilege a role does not hold is a no-op. Adding this file
-- changes no database; it makes the repository describe what production already
-- enforces.

begin;

revoke all on public.user_recipes from anon;

commit;
