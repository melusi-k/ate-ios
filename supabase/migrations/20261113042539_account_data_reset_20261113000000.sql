-- Records the write-model boundary that production has enforced since 2026-11-13.
--
-- Applied to production as migration 20261113042539
-- (account_data_reset_20261113000000). The statement that ran there also created
-- public.account_data_generation, the user_recipes.data_generation column, the delete
-- and generation fences and the put_user_recipe / account_data_snapshot /
-- clear_account_data functions. None of those objects are recorded in this repository
-- yet; that remaining gap is tracked in issue #694. This file records the write-model
-- statements only, taken from docs/implementation/clear-all/account_data_reset.sql
-- lines 23-26.
--
-- State after this file, matching production: authenticated keeps REFERENCES, SELECT,
-- TRIGGER and TRUNCATE on public.user_recipes; the only policy left is
-- "user_recipes select own" (SELECT, auth.uid() = user_id); every client write goes
-- through public.put_user_recipe.
--
-- Idempotent: revoke and drop policy if exists are no-ops once applied. Adding this
-- file changes no database; it makes the repository describe what production already
-- enforces.

revoke insert, update, delete on public.user_recipes from authenticated;

drop policy if exists "user_recipes insert own" on public.user_recipes;
drop policy if exists "user_recipes update own" on public.user_recipes;
drop policy if exists "user_recipes delete own" on public.user_recipes;
