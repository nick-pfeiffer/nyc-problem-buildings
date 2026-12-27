"""Turn raw complaints into analysis tables (data/*.parquet).

events.parquet   one row per (building, date) with >=1 "no heat" complaint
weather.parquet  one row per heat-season day with Central Park temps
buildings.parquet  address / location per building_id

Heat season = Oct 1 .. May 31, labelled by the year it starts in
(season 2024 = Oct 2024 - May 2025).
"""
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"

con = duckdb.connect()
con.sql(f"""
create view raw as
select * from read_csv('{D}/raw/hpd/*.csv', header=true, all_varchar=true)
""")

# Only complaints about heat itself (not hot-water-only, radiator noise, etc.)
con.sql("""
create table heat as
select
  cast(building_id as bigint)            as building_id,
  bbl,
  cast(complaint_id as bigint)           as complaint_id,
  cast(received_date as timestamp)       as ts,
  apartment,
  problem_code
from raw
where problem_code in ('NO HEAT', 'NO HEAT& HOT WATER', 'NO HEAT AND NO HOT WATER')
  and building_id is not null
""")

con.sql(f"""
copy (
  select
    building_id,
    cast(ts as date)                         as date,
    count(distinct complaint_id)             as n_complaints,
    count(distinct coalesce(apartment,'?'))  as n_units
  from heat
  group by 1, 2
) to '{D}/events.parquet' (format parquet)
""")

con.sql(f"""
copy (
  select cast(building_id as bigint) as building_id,
         any_value(bbl) as bbl,
         mode(bin) as bin,
         any_value(borough) as borough,
         any_value(house_number || ' ' || street_name) as address,
         any_value(post_code) as zip,
         avg(cast(latitude as double))  as lat,
         avg(cast(longitude as double)) as lon
  from raw
  where building_id is not null
  group by 1
) to '{D}/buildings.parquet' (format parquet)
""")

con.sql(f"""
copy (
  with w as (
    select cast("DATE" as date) as date,
           cast(TMAX as double) as tmax,
           cast(TMIN as double) as tmin,
           cast(PRCP as double) as prcp,
           cast(AWND as double) as wind
    from read_csv('{D}/raw/noaa/central_park.csv', header=true, all_varchar=true)
  )
  select *,
    (tmax + tmin) / 2                                         as tmean,
    lag(tmin) over (order by date)                            as tmin_prev,
    (tmin + lag(tmin) over (order by date)) / 2               as tmin_2d,
    case when month(date) >= 10 then year(date) else year(date) - 1 end as season
  from w
  qualify month(date) in (10,11,12,1,2,3,4,5)
) to '{D}/weather.parquet' (format parquet)
""")

print(con.sql(f"""
  select count(*) building_days, count(distinct building_id) buildings,
         sum(n_complaints) complaints, min(date), max(date)
  from '{D}/events.parquet'
"""))
