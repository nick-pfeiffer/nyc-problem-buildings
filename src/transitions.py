"""When buildings turn chronic, and when they go quiet.

Year = Oct 1 - Sep 30, labelled by the starting year (2003 = Oct 2003 - Sep 2004).
Complaint data is complete from 2003 through 2025 (23 years).

Chronic year: 5+ days with a no-heat complaint.
Onset at year t: years t, t+1, t+2 chronic AND t-3, t-2, t-1 not chronic.
Recovery at year r: years r-3, r-2, r-1 chronic AND r, r+1, r+2 not chronic.
(So onsets/recoveries are detectable for t, r in 2006..2023.)

Population: HPD buildings (active or inactive) with 3+ legal apartments.
Output: data/building_years.parquet, data/transitions.parquet
"""
import duckdb

FIRST, LAST = 2003, 2025
con = duckdb.connect()
con.sql("""create table bld as select cast(buildingid as bigint) building_id, try_cast(legalclassa as int) apts,
  cast(boroid as bigint)*1000000000 + try_cast(block as bigint)*10000 + try_cast(lot as bigint) bbl, recordstatus
  from read_csv('data/raw/hpd_buildings.csv', all_varchar=true) where try_cast(legalclassa as int) >= 3""")
con.sql(f"""create table y as select building_id,
  case when month(date)>=10 then year(date) else year(date)-1 end yr, count(*) cdays
  from 'data/events.parquet' group by 1,2 having yr between {FIRST} and {LAST}""")
# full building x year grid (zeros included)
con.sql(f"""create table byr as select b.building_id, b.apts, b.bbl, g.yr, coalesce(y.cdays,0) cdays, coalesce(y.cdays,0)>=5 chronic
  from bld b cross join range({FIRST}, {LAST}+1) g(yr) left join y on y.building_id=b.building_id and y.yr=g.yr""")
con.sql("copy byr to 'data/building_years.parquet' (format parquet)")
con.sql("""create table w as select *,
  lag(chronic,3) over p c_m3, lag(chronic,2) over p c_m2, lag(chronic,1) over p c_m1,
  lead(chronic,1) over p c_p1, lead(chronic,2) over p c_p2
  from byr window p as (partition by building_id order by yr)""")
con.sql("""create table transitions as
  select building_id, apts, bbl, yr, 'onset' kind from w
   where chronic and c_p1 and c_p2 and not c_m3 and not c_m2 and not c_m1
  union all
  select building_id, apts, bbl, yr, 'recovery' kind from w
   where not chronic and not c_p1 and not c_p2 and c_m3 and c_m2 and c_m1""")
con.sql("copy transitions to 'data/transitions.parquet' (format parquet)")

print(con.sql("select kind, count(*) events, count(distinct building_id) buildings from transitions group by 1"))
print(con.sql("""select yr, count(*) filter(where kind='onset') onsets, count(*) filter(where kind='recovery') recoveries
  from transitions group by 1 order by 1"""))
print(con.sql("""select count(distinct building_id) ever_chronic_3yr_run from w where chronic and c_p1 and c_p2"""))
