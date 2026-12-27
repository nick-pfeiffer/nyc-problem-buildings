"""Pest problem buildings: list size, complaint outcomes, overlap with heat.

Population: same apartment buildings as the heat work (active HPD, 3+ apartments), NYCHA excluded.
Years = calendar years 2023, 2024, 2025 (Jan 2023 - Dec 2025). (Heat uses Oct-Sep heating-season years.)

Pest violation = HPD class B/C violation whose description mentions roaches, mice, rats, vermin or bed bugs
(fetch_pests.py). Class A is left out: it is mostly the annual bedbug-report paperwork.
Apartment = normalized apartment label (letters/digits only, upper case); violations with no apartment
(common areas) don't count toward apartments.

Pest problem building (rule B) = 2+ different apartments cited in EACH of the three years.
Worst pest building (rule C)  = 3+ different apartments cited in each year.
"""
import duckdb
import pandas as pd

pd.set_option("display.width", 200)
con = duckdb.connect()
con.sql("create table pop as select building_id, apts, bbl from 'data/problem_buildings.parquet' where mp <> 'NYCHA'")
con.sql("""create table heat as select building_id, least(d1,d2,d3) heat_min from 'data/problem_buildings.parquet' where mp <> 'NYCHA'""")
con.sql("""create table v as select cast(buildingid as bigint) building_id,
  year(cast(inspectiondate as date)) yr,
  nullif(upper(regexp_replace(coalesce(apartment,''),'[^A-Za-z0-9]','','g')),'') apt
  from read_csv('data/raw/pest_violations.csv', all_varchar=true)
  where cast(inspectiondate as date) between '2023-01-01' and '2025-12-31'
    and cast(buildingid as bigint) in (select building_id from pop)""")
con.sql("""create table pb as select p.building_id, p.apts, p.bbl,
  coalesce(n,0) viol, coalesce(least(a23,a24,a25),0) min_apts, coalesce(nyr,0) years_with
  from pop p left join (select building_id, count(*) n, count(distinct yr) nyr,
      count(distinct apt) filter(where yr=2023) a23, count(distinct apt) filter(where yr=2024) a24,
      count(distinct apt) filter(where yr=2025) a25 from v group by 1) using(building_id)""")

print("1. Pest problem buildings (calendar 2023-2025)")
print(con.sql("""with t as (select sum(viol) tv, count(*) tb, sum(apts) ta from pb)
  select tier, count(*) buildings, round(100*count(*)/any_value(tb),1) pct_buildings, sum(apts) apartments,
    round(100*sum(viol)/any_value(tv),0) pct_of_pest_violations, median(apts) median_size,
    round(100*avg((apts<=10)::int),0) pct_3_10_apts
  from (select 'B: 2+ apts every year' tier, * from pb where min_apts>=2 and years_with=3
        union all select 'C: 3+ apts every year', * from pb where min_apts>=3 and years_with=3), t
  group by 1 order by 1""").df().to_string(index=False))
print("All buildings, share 3-10 apts:", con.sql("select round(100*avg((apts<=10)::int),0) from pb").fetchall()[0][0], "%")

print("\n2. What happens to a pest complaint (HPD outcome text, per complaint problem)")
print(con.sql("""select outcome, count(*) n, round(100*count(*)/sum(count(*)) over (),1) pct from (
  select case
    when status_description like '%Violations were issued%' then '1 violation issued'
    when status_description like '%Violations were previously issued%' then '2 violation previously issued'
    when status_description like '%No violations were issued%' or status_description like '%did not violate%' then '3 inspected, no violation'
    when status_description like '%not able to gain access%' or status_description like '%unable to complete%'
      or status_description like '%did not have enough time%' then '4 no access / not completed'
    when status_description like '%called the telephone%' or status_description like '%contacted an occupant%'
      or status_description like '%contacted a tenant%' then '5 phone: said corrected'
    when status_description like '%still open%' then '6 still open'
    else '7 other' end outcome
  from read_csv('data/raw/pest_complaints.csv', all_varchar=true)
  where cast(received_date as date) between '2023-01-01' and '2025-12-31'
    and cast(building_id as bigint) in (select building_id from pop)) group by 1 order by 1""").df().to_string(index=False))

print("\n3. Overlap with heat problem buildings (heat: 5+ complaint days each year; worst 15+)")
con.sql("""create table pt as select cast(try_cast(bbl as double) as bigint) bbl,
  case borocode when '1' then '36061' when '2' then '36005' when '3' then '36047' when '4' then '36081' when '5' then '36085' end cty,
  substr(bct2020,2,6) tract from read_csv('data/raw/pluto_tract.csv', all_varchar=true)""")
con.sql("""create table inc as select substr(GEO_ID,10,5) cty, substr(GEO_ID,15,6) tract, try_cast(B19013_E001 as int) inc
  from read_csv('data/raw/census/b19013_2024.dat', delim='|', header=true, all_varchar=true) where GEO_ID like '1400000US36%'""")
con.sql("""create table m as select pb.*, h.heat_min,
  case when apts<=10 then 1 when apts<=19 then 2 when apts<=49 then 3 when apts<=99 then 4 when apts<=199 then 5 else 6 end size,
  coalesce(case when i.inc<40000 then 1 when i.inc<60000 then 2 when i.inc<80000 then 3 when i.inc<100000 then 4
    when i.inc<150000 then 5 when i.inc>0 then 6 end, 0) band
  from pb join heat h using(building_id) left join pt using(bbl) left join inc i using(cty,tract)""")
for label, heat_n, pest_n in [("Problem: heat 5+ vs pest B", 5, 2), ("Worst: heat 15+ vs pest C", 15, 3)]:
    r = con.sql(f"""with t as (select size, band, (heat_min>={heat_n}) h, (min_apts>={pest_n} and years_with=3) p from m),
      s as (select size, band, count(*) n, sum(h::int) nh, sum(p::int) np, sum((h and p)::int) nb from t group by 1,2)
      select sum(nh), sum(np), sum(nb), round(100*sum(nb)/sum(nh),0), round(100*sum(nb)/sum(np),0),
        round(sum(nh*np/n),0), round(sum(nb)/sum(nh*np/n),1) from s""").fetchall()[0]
    print(f"  {label}: heat {r[0]:,}, pest {r[1]:,}, both {r[2]:,} ({r[3]:.0f}% of heat list, {r[4]:.0f}% of pest list); "
          f"expected by chance (same size x income mix) {r[5]:,.0f} -> {r[6]}x")
print("  Share that are pest problem (B): heat problem buildings",
      con.sql("select round(100*avg((min_apts>=2 and years_with=3)::int),1) from m where heat_min>=5").fetchall()[0][0],
      "% vs other buildings", con.sql("select round(100*avg((min_apts>=2 and years_with=3)::int),1) from m where heat_min<5").fetchall()[0][0], "%")
