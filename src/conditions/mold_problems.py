"""Mold problem buildings: list size, complaint outcomes, overlap with heat and pests.

Population: same apartment buildings as the heat work (active HPD, 3+ apartments), NYCHA excluded.
Years = calendar years 2023, 2024, 2025 (Jan 2023 - Dec 2025). (Heat uses Oct-Sep heating-season years.)

Mold violation = HPD violation of ANY class (A, B, C) whose description mentions mold (fetch_mold.py).
Unlike pests, class A mold is a real condition (a small patch), and buildings with class A mold in several
apartments see mold return as often as those with B/C, so all classes count.
Apartment = normalized apartment label; violations with no apartment (common areas) don't count toward apartments.

Mold problem building = 2+ different apartments cited in EACH of the three years. Worst = 3+.
Overlap with heat (5+ / 15+ complaint days each year) and pests (rule B / C, pest_problems.py).
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 200)
con = duckdb.connect()
con.sql("create table pop as select building_id, apts, bbl, least(d1,d2,d3) heat_min from 'data/problem_buildings.parquet' where mp <> 'NYCHA'")
W = "between '2023-01-01' and '2025-12-31'"
YR = "year(cast({c} as date))"
APT = "nullif(upper(regexp_replace(coalesce(apartment,''),'[^A-Za-z0-9]','','g')),'')"


def min_apts(table, src, date_col, bid):
    con.sql(f"""create table {table} as select building_id, count(*) viol,
      coalesce(least(count(distinct apt) filter(where yr=2023), count(distinct apt) filter(where yr=2024),
                     count(distinct apt) filter(where yr=2025)),0) min_apts, count(distinct yr) nyr
      from (select cast({bid} as bigint) building_id, {YR.format(c=date_col)} yr, {APT} apt from {src}
            where cast({date_col} as date) {W}) x
      where building_id in (select building_id from pop) group by 1""")


min_apts("mold", "read_csv('data/raw/mold_violations.csv', all_varchar=true)", "inspectiondate", "buildingid")
min_apts("pest", "read_csv('data/raw/pest_violations.csv', all_varchar=true)", "inspectiondate", "buildingid")
con.sql("""create table m as select p.*, coalesce(mo.viol,0) mold_viol,
  coalesce(mo.min_apts,0)*(mo.nyr=3)::int mold_min, coalesce(pe.min_apts,0)*(pe.nyr=3)::int pest_min
  from pop p left join mold mo using(building_id) left join pest pe using(building_id)""")

print("1. Mold problem buildings (calendar 2023-2025, all classes)")
print(con.sql("""with t as (select sum(mold_viol) tv, count(*) tb from m)
  select tier, count(*) buildings, round(100*count(*)/any_value(tb),2) pct_buildings, sum(apts) apartments,
    round(100*sum(mold_viol)/any_value(tv),0) pct_of_mold_violations, median(apts) median_size
  from (select '2+ apts every year' tier, * from m where mold_min>=2 union all select '3+ apts every year', * from m where mold_min>=3), t
  group by 1 order by 1""").df().to_string(index=False))
print("Buildings with any mold violation in the 3 years:",
      con.sql("select count(*), round(100*count(*)/(select count(*) from pop),1) from m where mold_viol>0").fetchall()[0])
print(con.sql("""select class, count(*) n, round(100*count(*)/sum(count(*)) over (),0) pct
  from read_csv('data/raw/mold_violations.csv', all_varchar=true)
  where cast(inspectiondate as date) between '2023-01-01' and '2025-12-31' group by 1 order by 1""").df().to_string(index=False))

print("\n2. What happens to a mold complaint (HPD outcome text)")
print(con.sql("""select outcome, count(*) n, round(100*count(*)/sum(count(*)) over (),1) pct from (
  select case
    when status_description like '%Violations were issued%' then '1 violation issued'
    when status_description like '%Violations were previously issued%' then '2 violation previously issued'
    when status_description like '%No violations were issued%' or status_description like '%did not violate%' then '3 inspected, no violation'
    when status_description like '%not able to gain access%' or status_description like '%unable to complete%'
      or status_description like '%did not have enough time%' then '4 no access / not completed'
    when status_description like '%called the telephone%' or status_description like '%contacted an occupant%'
      or status_description like '%contacted a tenant%' then '5 phone: said corrected'
    when status_description like '%still open%' then '6 still open' else '7 other' end outcome
  from read_csv('data/raw/mold_complaints.csv', all_varchar=true)
  where cast(received_date as date) between '2023-01-01' and '2025-12-31'
    and cast(building_id as bigint) in (select building_id from pop)) group by 1 order by 1""").df().to_string(index=False))

print("\n3. Overlap (expected = by chance, same size x neighborhood income mix)")
con.sql("""create table pt as select cast(try_cast(bbl as double) as bigint) bbl,
  case borocode when '1' then '36061' when '2' then '36005' when '3' then '36047' when '4' then '36081' when '5' then '36085' end cty,
  substr(bct2020,2,6) tract from read_csv('data/raw/pluto_tract.csv', all_varchar=true)""")
con.sql("""create table inc as select substr(GEO_ID,10,5) cty, substr(GEO_ID,15,6) tract, try_cast(B19013_E001 as int) inc
  from read_csv('data/raw/census/b19013_2024.dat', delim='|', header=true, all_varchar=true) where GEO_ID like '1400000US36%'""")
con.sql("""create table s as select m.*,
  case when apts<=10 then 1 when apts<=19 then 2 when apts<=49 then 3 when apts<=99 then 4 when apts<=199 then 5 else 6 end size,
  coalesce(case when i.inc<40000 then 1 when i.inc<60000 then 2 when i.inc<80000 then 3 when i.inc<100000 then 4
    when i.inc<150000 then 5 when i.inc>0 then 6 end, 0) band
  from m left join pt using(bbl) left join inc i using(cty,tract)""")
for label, a, b in [("Mold vs heat (problem)", "mold_min>=2", "heat_min>=5"), ("Mold vs pests (problem)", "mold_min>=2", "pest_min>=2"),
                    ("Mold vs heat (worst)", "mold_min>=3", "heat_min>=15"), ("Mold vs pests (worst)", "mold_min>=3", "pest_min>=3")]:
    r = con.sql(f"""with t as (select size, band, ({a}) x, ({b}) y from s),
      g as (select size, band, count(*) n, sum(x::int) nx, sum(y::int) ny, sum((x and y)::int) nb from t group by 1,2)
      select sum(nx), sum(ny), sum(nb), round(100*sum(nb)/sum(nx),0), round(100*sum(nb)/sum(ny),0), sum(nx*ny/n), sum(nb)/sum(nx*ny/n) from g""").fetchall()[0]
    print(f"  {label}: mold {r[0]:,}, other {r[1]:,}, both {r[2]:,} ({r[3]:.0f}% of mold list, {r[4]:.0f}% of other list); "
          f"expected {r[5]:,.0f} -> {r[6]:.1f}x")
r = con.sql("""select sum((mold_min>=2)::int), sum((mold_min>=2 and (heat_min>=5 or pest_min>=2))::int),
  sum((mold_min>=2 and heat_min>=5 and pest_min>=2)::int), sum((heat_min>=5 or pest_min>=2 or mold_min>=2)::int) from s""").fetchall()[0]
print(f"  Mold problem buildings also on heat or pest list: {r[1]:,} of {r[0]:,} ({100*r[1]/r[0]:.0f}%); on all three lists: {r[2]:,}")
print(f"  On at least one of the three lists: {r[3]:,}")
