-- METRO PULSE TAIPEI 2.0 — Supabase cloud schema
-- Run this entire file once in Supabase Dashboard > SQL Editor.

create table if not exists public.od_station_hour_profiles (
  station_id text not null,
  metric text not null check (metric in ('entry', 'arrival')),
  month smallint not null check (month between 0 and 12), -- 0 = all-year baseline
  weekday smallint not null check (weekday between 0 and 6), -- Sunday = 0
  hour smallint not null check (hour between 0 and 23),
  sample_days integer not null default 0 check (sample_days >= 0),
  p25 numeric not null default 0,
  median numeric not null default 0,
  p75 numeric not null default 0,
  mean numeric not null default 0,
  updated_at timestamptz not null default now(),
  primary key (station_id, metric, month, weekday, hour)
);

create index if not exists od_profiles_query_idx
  on public.od_station_hour_profiles (month, weekday, hour, metric, station_id);

create table if not exists public.od_import_status (
  id smallint primary key default 1 check (id = 1),
  available boolean not null default false,
  source_dataset text not null,
  source_index text not null,
  coverage_start text,
  coverage_end text,
  processed_months integer not null default 0,
  profile_rows integer not null default 0,
  raw_rows bigint not null default 0,
  valid_od_rows bigint not null default 0,
  route_matched_od_rows bigint not null default 0,
  mapped_od_rows bigint not null default 0,
  route_match_rate numeric,
  unknown_station_names jsonb not null default '{}'::jsonb,
  entry_backtest jsonb not null default '{}'::jsonb,
  arrival_backtest jsonb not null default '{}'::jsonb,
  hour_bands jsonb not null default '{}'::jsonb,
  arrival_method text,
  route_time_model text,
  note text,
  updated_at timestamptz not null default now()
);

alter table public.od_station_hour_profiles enable row level security;
alter table public.od_import_status enable row level security;

-- The profile table is not directly readable through the REST table endpoint.
-- Public visitors can only call the bounded date-slice RPC below.
revoke all on public.od_station_hour_profiles from anon, authenticated;
grant all on public.od_station_hour_profiles to service_role;

-- Import status is public, but read-only to website visitors.
drop policy if exists "Public can read OD import status" on public.od_import_status;
create policy "Public can read OD import status"
  on public.od_import_status for select
  to anon, authenticated
  using (true);
revoke insert, update, delete on public.od_import_status from anon, authenticated;
grant select on public.od_import_status to anon, authenticated;
grant all on public.od_import_status to service_role;

create or replace function public.get_od_profiles_for_dates(p_dates date[])
returns jsonb
language plpgsql
stable
security definer
set search_path = public, pg_temp
as $$
declare
  result jsonb;
begin
  if p_dates is null or cardinality(p_dates) = 0 then
    return '[]'::jsonb;
  end if;
  if cardinality(p_dates) > 7 then
    raise exception 'At most 7 dates may be requested';
  end if;

  with requested_dates as (
    select distinct d::date as d
    from unnest(p_dates) as x(d)
    where d is not null
  ), requested_keys as (
    select distinct m.month, extract(dow from d.d)::smallint as weekday
    from requested_dates d
    cross join lateral unnest(array[
      0,
      extract(month from d.d)::integer,
      ((extract(month from d.d)::integer + 10) % 12) + 1,
      (extract(month from d.d)::integer % 12) + 1
    ]) as m(month)
  )
  select coalesce(
    jsonb_agg(jsonb_build_object(
      'station', p.station_id,
      'metric', p.metric,
      'month', p.month,
      'weekday', p.weekday,
      'hour', p.hour,
      'n', p.sample_days,
      'p25', p.p25,
      'median', p.median,
      'p75', p.p75,
      'mean', p.mean
    ) order by p.station_id, p.metric, p.month, p.weekday, p.hour),
    '[]'::jsonb
  )
  into result
  from public.od_station_hour_profiles p
  join requested_keys k
    on k.month = p.month and k.weekday = p.weekday;

  return result;
end;
$$;

revoke all on function public.get_od_profiles_for_dates(date[]) from public;
grant execute on function public.get_od_profiles_for_dates(date[]) to anon, authenticated, service_role;

-- Private bucket for resumable aggregation state used only by GitHub Actions.
insert into storage.buckets (id, name, public, file_size_limit)
values ('metro-od-admin-state', 'metro-od-admin-state', false, 104857600)
on conflict (id) do nothing;

comment on table public.od_station_hour_profiles is
  'Aggregated historical Taipei Metro OD profiles derived exclusively from official monthly CSV files.';
comment on function public.get_od_profiles_for_dates(date[]) is
  'Returns only the month/weekday profile slices needed for the requested travel dates; raw OD rows are never exposed to the browser.';
