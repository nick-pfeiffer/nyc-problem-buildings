"""Do confirmed HPD violations back up the complaint-based problem-building list?

Compares problem buildings (5+ no-heat complaint days in each of the last 3 years)
and worst buildings (15+) against all other buildings of the same size band and
neighbourhood income band (Census tract median household income, ACS 2020-24),
weighting the comparison group to match the problem group's size x income mix.
Violations: class B and C, inspected Oct 2023 - Sep 2026.
"""
import duckdb

con = duckdb.connect()
con.sql("create table b as select * from 'data/problem_buildings.parquet'")
con.sql("""create table inc as select substr(GEO_ID,10,5) cty, substr(GEO_ID,15,6) tract, try_cast(B19013_E001 as int) inc
 from read_csv('data/raw/census/b19013_2024.dat', delim='|', header=true, all_varchar=true) where GEO_ID like '1400000US36%'""")
con.sql("""create table pt as select cast(try_cast(bbl as double) as bigint) bbl,
  case borocode when '1' then '36061' when '2' then '36005' when '3' then '36047' when '4' then '36081' when '5' then '36085' end cty,
  substr(bct2020,2,6) tract from read_csv('data/raw/pluto_tract.csv', all_varchar=true)""")
con.sql("create table v as select cast(buildingid as bigint) building_id, cat, n from 'data/violations_bldg_2023_26.parquet'")
con.sql("""create table m as select b.building_id, b.apts, d1+d2+d3 cdays, least(d1,d2,d3) minyr,
  case when apts<=10 then 1 when apts<=19 then 2 when apts<=49 then 3 when apts<=99 then 4 when apts<=199 then 5 else 6 end size,
  case when i.inc<40000 then 1 when i.inc<60000 then 2 when i.inc<80000 then 3 when i.inc<100000 then 4 when i.inc<150000 then 5 else 6 end band,
  coalesce(sum(v.n) filter(where cat='HEAT'),0) v_heat,
  coalesce(sum(v.n) filter(where cat='MOLD'),0) v_mold, coalesce(sum(v.n) filter(where cat='PESTS'),0) v_pests,
  coalesce(sum(v.n) filter(where cat='LEAK'),0) v_leak, coalesce(sum(v.n) filter(where cat<>'HEAT'),0) v_nonheat
  from b join pt using(bbl) join inc i using(cty,tract) left join v using(building_id)
  where i.inc > 0 group by all""")
print("buildings with income match:", con.sql("select count(*), count(*) filter(where minyr>=5) from m").fetchall())

def compare(N, label):
    print(f"\n=== {label}: {N}+ complaint days every year vs similar buildings (same size & income band) ===")
    for col, name in [("v_heat","Heat violations"),("v_mold","Mold"),("v_pests","Pests"),("v_leak","Leaks"),("v_nonheat","All non-heat")]:
        r = con.sql(f"""with s as (select size, band,
              count(*) filter(where minyr>={N}) np, sum({col}) filter(where minyr>={N}) pv,
              sum(({col}>0)::int) filter(where minyr>={N}) pany,
              avg({col}) filter(where minyr<{N}) ov, avg(({col}>0)::int) filter(where minyr<{N}) oany
            from m group by 1,2)
            select sum(pv)/sum(np)/3, sum(ov*np)/sum(np)/3, sum(pv)/sum(ov*np), 100*sum(pany)/sum(np), 100*sum(oany*np)/sum(np)
            from s where np>0 and ov is not null""").fetchall()[0]
        print(f"  {name:16s} problem {r[0]:6.2f}/yr  similar {r[1]:6.2f}/yr  ratio {r[2]:4.1f}x | any in 3 yrs: problem {r[3]:4.0f}%  similar {r[4]:4.0f}%")
    r = con.sql(f"""with s as (select size, band, sum(v_heat) filter(where minyr>={N}) pv, sum(cdays) filter(where minyr>={N}) pc,
            sum(v_heat) filter(where minyr<{N}) ov, sum(cdays) filter(where minyr<{N}) oc from m group by 1,2)
          select sum(pv)/sum(pc), sum(ov/oc*pc)/sum(pc) from s where pc>0 and oc>0""").fetchall()[0]
    print(f"  Heat violations per no-heat complaint day: problem {r[0]:.3f}  similar {r[1]:.3f}")

compare(5, "Problem buildings")
compare(15, "Worst buildings")
