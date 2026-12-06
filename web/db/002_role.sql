-- Least-privilege login role for the web app. Replace the password before running;
-- never commit the real one. Connect through the Supabase SESSION pooler (port 5432) as rebalance_app.<project-ref>.
create role rebalance_app login password 'REPLACE_ME' noinherit;
grant usage on schema rebalance to rebalance_app;
grant select, insert, update, delete on all tables in schema rebalance to rebalance_app;
grant usage, select on all sequences in schema rebalance to rebalance_app;
-- Nothing anywhere else.
revoke all on schema public from rebalance_app;

-- Defense in depth: if `rebalance` is ever added to Supabase's exposed API schemas, anon/authenticated
-- get nothing (RLS on, no policy for them). Only rebalance_app has a policy.
do $$
declare t text;
begin
  for t in select tablename from pg_tables where schemaname = 'rebalance' loop
    execute format('alter table rebalance.%I enable row level security', t);
    execute format('drop policy if exists app_all on rebalance.%I', t);
    execute format('create policy app_all on rebalance.%I to rebalance_app using (true) with check (true)', t);
  end loop;
end $$;
