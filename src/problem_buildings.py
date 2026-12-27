"""Problem buildings at the level of individual buildings (HPD building IDs).

Population: active HPD buildings with 3+ legal apartments (legalclassa).
Year = Oct 1 - Sep 30 (one full heat season each): 2023-24, 2024-25, 2025-26.
Unit = complaint day: a day with at least one "no heat" complaint for that building.
Problem building: >= 5 complaint days in each of the three years. Worst: >= 15.
"""
import duckdb

con = duckdb.connect()
con.sql("""create table bld as select cast(buildingid as bigint) building_id, try_cast(legalclassa as int) apts,
  cast(boroid as bigint)*1000000000 + try_cast(block as bigint)*10000 + try_cast(lot as bigint) bbl,
  housenumber || ' ' || streetname address, managementprogram mp
  from read_csv('data/raw/hpd_buildings.csv', all_varchar=true)
  where recordstatus='Active' and try_cast(legalclassa as int) >= 3""")
con.sql("""create table ev as select building_id, date, n_complaints,
  case when month(date)>=10 then year(date) else year(date)-1 end yr
  from 'data/events.parquet' where date >= '2023-10-01' and date < '2026-10-01'""")
con.sql("""create table y as select building_id, yr, count(*) as days, sum(n_complaints) as calls from ev group by 1,2""")
con.sql("""create table b as select bld.*,
  coalesce(y1.days,0) d1, coalesce(y2.days,0) d2, coalesce(y3.days,0) d3,
  coalesce(y1.calls,0)+coalesce(y2.calls,0)+coalesce(y3.calls,0) calls
  from bld left join y y1 on y1.building_id=bld.building_id and y1.yr=2023
           left join y y2 on y2.building_id=bld.building_id and y2.yr=2024
           left join y y3 on y3.building_id=bld.building_id and y3.yr=2025""")
con.sql("copy b to 'data/problem_buildings.parquet' (format parquet)")

matched = con.sql("""select round(100.0*sum(n_complaints) filter(where building_id in (select building_id from bld))/sum(n_complaints),1) from ev""").fetchall()[0][0]
print(f"Share of all no-heat complaints (Oct 2023-Sep 2026) that fall in these buildings: {matched}%")
print(con.sql("select count(*) as buildings, sum(apts) as apartments, sum(d1+d2+d3) as complaint_days, sum(calls) as complaints from b"))
print(con.sql("""select N as at_least_days_every_year, count(*) filter(where least(d1,d2,d3)>=N) buildings,
  round(100*avg((least(d1,d2,d3)>=N)::int),1) pct_bldgs, sum(apts) filter(where least(d1,d2,d3)>=N) apartments,
  round(100.0*sum(d1+d2+d3) filter(where least(d1,d2,d3)>=N)/sum(d1+d2+d3),0) pct_complaint_days,
  round(100.0*sum(calls) filter(where least(d1,d2,d3)>=N)/sum(calls),0) pct_complaints,
  median(apts) filter(where least(d1,d2,d3)>=N) median_apts, round(avg(apts) filter(where least(d1,d2,d3)>=N)) mean_apts,
  max(apts) filter(where least(d1,d2,d3)>=N) max_apts
  from b, (values (1),(3),(5),(10),(15)) v(N) group by N order by N"""))
print(con.sql("""with L as (select *, row_number() over(order by apts desc) rk from b where least(d1,d2,d3)>=5)
  select round(100.0*sum(apts) filter(where rk<=50)/sum(apts),1) pct_apts_in_50_largest, min(apts) filter(where rk<=50) smallest_of_50 from L"""))
print(con.sql("select mp, count(*) bldgs, count(*) filter(where least(d1,d2,d3)>=5) problem from b group by 1 order by 2 desc"))
