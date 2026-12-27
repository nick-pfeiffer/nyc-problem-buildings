"""Who owns and manages problem buildings?

Source: HPD Registrations + Registration Contacts (current registrations only; a snapshot as of Dec 2026,
not the owner during every year of 2023-26).

Two separate groupings (no automatic merging between them):
  manager  the managing agent's company name (contact type Agent, corporationname), lightly normalized
  person   the head officer / individual owner / joint owner name (first + last), i.e. the person who
           signs for the owning company. Different people with the same name can be merged by mistake.

For each group: apartment buildings (3+ apts, our population), problem buildings (5+ complaint days each
year 2023-26), and the number EXPECTED if its buildings had the citywide problem rate for their size band x
neighborhood income band.
"""
import duckdb
import pandas as pd

con = duckdb.connect()
con.sql("create table b as select * from 'data/problem_buildings.parquet' where mp <> 'NYCHA'")
con.sql("""create table pt as select cast(try_cast(bbl as double) as bigint) bbl,
  case borocode when '1' then '36061' when '2' then '36005' when '3' then '36047' when '4' then '36081' when '5' then '36085' end cty,
  substr(bct2020,2,6) tract from read_csv('data/raw/pluto_tract.csv', all_varchar=true)""")
con.sql("""create table inc as select substr(GEO_ID,10,5) cty, substr(GEO_ID,15,6) tract, try_cast(B19013_E001 as int) inc
  from read_csv('data/raw/census/b19013_2024.dat', delim='|', header=true, all_varchar=true) where GEO_ID like '1400000US36%'""")
con.sql("""create table m as select b.building_id, b.apts, least(d1,d2,d3) minyr,
  case when apts<=10 then 1 when apts<=19 then 2 when apts<=49 then 3 when apts<=99 then 4 when apts<=199 then 5 else 6 end size,
  coalesce(case when i.inc<40000 then 1 when i.inc<60000 then 2 when i.inc<80000 then 3 when i.inc<100000 then 4 when i.inc<150000 then 5 when i.inc>0 then 6 end, 0) band
  from b left join pt using(bbl) left join inc i using(cty,tract)""")
con.sql("""create table rate as select size, band, avg((minyr>=5)::int) p5, avg((minyr>=15)::int) p15 from m group by 1,2""")
con.sql("create table mm as select m.*, p5, p15 from m join rate using(size, band)")

# current registration per building
con.sql("""create table reg as select cast(buildingid as bigint) building_id, registrationid from (
  select *, row_number() over (partition by buildingid order by lastregistrationdate desc) rn
  from read_csv('data/raw/hpd_registrations.csv', all_varchar=true)) where rn=1""")
NORM = """trim(regexp_replace(regexp_replace(upper({c}), '[.,]', '', 'g'),
          '\\s+(INC|LLC|CORP|CORPORATION|CO|LTD|LP|LLP|MGMT|MANAGEMENT|MANAGEMENT CO|REALTY|ASSOCIATES|GROUP)$', '', 'g'))"""
con.sql(f"""create table ct as select registrationid, type,
  {NORM.format(c='corporationname')} company,
  trim(upper(coalesce(firstname,'')) || ' ' || upper(coalesce(lastname,''))) person
  from read_csv('data/raw/hpd_reg_contacts.csv', all_varchar=true)""")
con.sql("""create table grp as
  select distinct r.building_id, 'manager' kind, c.company g from reg r join ct c using(registrationid)
    where c.type='Agent' and c.company is not null and c.company <> ''
  union
  select distinct r.building_id, 'person', c.person from reg r join ct c using(registrationid)
    where c.type in ('HeadOfficer','IndividualOwner','JointOwner') and length(c.person) > 3""")
con.sql("""create table port as select kind, g, count(*) bldgs, sum(apts) apts,
  sum((minyr>=5)::int) problem, sum(p5) expected, sum((minyr>=15)::int) worst, sum(p15) exp_worst
  from grp join mm using(building_id) group by 1,2""")
con.sql("copy port to 'data/owner_portfolios.parquet' (format parquet)")

pd.set_option("display.width", 220)
pd.set_option("display.max_colwidth", 40)
print(con.sql("""select count(*) buildings, count(r.registrationid) registered,
  count(*) filter(where minyr>=5) problem, count(r.registrationid) filter(where minyr>=5) problem_registered
  from mm left join reg r using(building_id)"""))
for kind in ("manager", "person"):
    print(f"\n===== by {kind}")
    print("How concentrated? Problem buildings by how many problem buildings their group has:")
    print(con.sql(f"""select case when problem>=20 then 'a 20+' when problem>=10 then 'b 10-19' when problem>=5 then 'c 5-9'
          when problem>=2 then 'd 2-4' else 'e 1' end grp_problem_bldgs,
        count(*) groups, sum(problem) problem_bldgs, round(sum(expected),0) expected, sum(bldgs) all_bldgs
        from port where kind='{kind}' and problem>0 group by 1 order by 1""").df().to_string(index=False))
    print("\nGroups with the most problem buildings:")
    print(con.sql(f"""select g, bldgs, apts, problem, round(expected,1) expected, round(problem/expected,1) x_expected,
        round(100.0*problem/bldgs,0) pct_problem, worst
        from port where kind='{kind}' order by problem desc limit 20""").df().to_string(index=False))

# ---- Is the clustering more than chance? --------------------------------------
# Shuffle which buildings are problem buildings, within each size x income group, 200 times.
# Count problem buildings that sit in a group with k+ problem buildings; compare with the real data.
import numpy as np

mmd = con.sql("select building_id, size*10+band stratum, (minyr>=5)::int prob from mm").df()
idx = {b: i for i, b in enumerate(mmd.building_id)}
strata = mmd.groupby("stratum").indices
rng = np.random.default_rng(0)
real = mmd.prob.to_numpy()
print("\n===== clustering vs random shuffle")
for kind in ("manager", "person"):
    g = con.sql(f"select building_id, g from grp where kind='{kind}'").df()
    g = g[g.building_id.isin(idx)]
    bi = g.building_id.map(idx).to_numpy()
    gc = g.g.astype("category").cat.codes.to_numpy()

    def stat(prob, k):
        per = np.bincount(gc, weights=prob[bi])
        return len(np.unique(bi[(per[gc] >= k) & (prob[bi] == 1)]))

    for k in (5, 10):
        sims = []
        for _ in range(200):
            p = real.copy()
            for ix in strata.values():
                p[ix] = rng.permutation(p[ix])
            sims.append(stat(p, k))
        print(f"{kind:8s} problem bldgs in groups with {k}+ problem bldgs: actual {stat(real, k)} "
              f"({100 * stat(real, k) / real.sum():.0f}%) | random avg {np.mean(sims):.0f} ({100 * np.mean(sims) / real.sum():.0f}%), max {max(sims)}")
