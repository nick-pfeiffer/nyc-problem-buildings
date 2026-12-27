"""Does the city's response work?

Three HPD actions:
  heat_lawsuit   HPD sues the owner in housing court (case type Heat and Hot Water / Heat Supplemental)
  heat_repair    HPD makes an emergency heat repair itself, fuel deliveries included (OMO or handyman order, work type HEAT)
  aep            the building enters the Alternative Enforcement Program

Year = Oct 1 - Sep 30, labelled by its starting year.

Part A: which of today's problem buildings got what, Oct 2023 - Sep 2026.

Part B: before and after.
  Treated: a building with 5+ complaint days in year t-1 AND in year t, that got the action in year t
           and had not had it in t-3..t-1.
  Comparison: buildings with 5+ complaint days in t-1 and t that did NOT get the action in t-3..t+2.
  The comparison is reweighted to match the treated on: year t, building size, and complaint days in
  t-1 and in t (binned). Both groups therefore start from the same complaint history; the question is
  whether the treated fall further in t+1 and t+2.
"""
import duckdb
import pandas as pd

con = duckdb.connect()
con.sql("create table byr as select * from 'data/building_years.parquet'")
YR = "case when month(d)>=10 then year(d) else year(d)-1 end"
con.sql(f"""create table act as select distinct building_id, yr, a from (
  select cast(buildingid as bigint) building_id, {YR} yr, 'heat_lawsuit' a
    from (select *, cast(caseopendate as date) d from read_csv('data/raw/hpd_litigation.csv', all_varchar=true))
    where casetype in ('Heat and Hot Water','Heat Supplemental Cases')
  union all select cast(buildingid as bigint), {YR}, 'heat_repair'
    from (select buildingid, cast(omocreatedate as date) d from read_csv('data/raw/hpd_omo.csv', all_varchar=true) where worktypegeneral='HEAT'
          union all select buildingid, cast(hwocreatedate as date) from read_csv('data/raw/hpd_hwo.csv', all_varchar=true) where worktypegeneral='HEAT')
  union all select cast(building_id as bigint), {YR}, 'aep'
    from (select building_id, cast(aep_start_date as date) d from read_csv('data/raw/hpd_aep.csv', all_varchar=true))
) where yr is not null""")
ACTIONS = ["heat_lawsuit", "heat_repair", "aep"]
pd.set_option("display.width", 200)

# ---- Part A ------------------------------------------------------------------
con.sql("create table pb as select building_id, least(d1,d2,d3) mp from 'data/problem_buildings.parquet'")
con.sql("""create table a3 as select pb.building_id,
  case when mp>=15 then 'worst (15+)' when mp>=5 then 'problem (5-14)' else 'all other' end grp,
  bool_or(a='heat_lawsuit') law, bool_or(a='heat_repair') rep, bool_or(a='aep') aep
  from pb left join act on act.building_id=pb.building_id and act.yr between 2023 and 2025 group by all""")
print("Part A: share of buildings that got each action, Oct 2023 - Sep 2026")
print(con.sql("""select grp, count(*) n,
  round(100*avg(law::int),1) heat_lawsuit, round(100*avg(rep::int),1) heat_repair, round(100*avg(aep::int),1) aep,
  round(100*avg((law or rep or aep)::int),1) any_of_them, round(100*avg((not (law or rep or aep))::int),1) none
  from (select building_id, grp, coalesce(law,false) law, coalesce(rep,false) rep, coalesce(aep,false) aep from a3)
  group by 1 order by 1"""))

# ---- Part B ------------------------------------------------------------------
# Heat violations (HPD, Admin Code 27-2029). Complete only from the Oct 2012 heat season on.
con.sql(f"""create table hv as select cast(buildingid as bigint) building_id, {YR} yr, count(distinct d) vdays
  from (select buildingid, cast(inspectiondate as date) d from read_csv('data/raw/hpd_heat_violations.csv', all_varchar=true))
  group by 1,2""")
con.sql("""create table w as select b.building_id, b.yr t,
  case when apts<=10 then 1 when apts<=19 then 2 when apts<=49 then 3 when apts<=99 then 4 when apts<=199 then 5 else 6 end size,
  lag(cdays,1) over p cm1, cdays c0, lead(cdays,1) over p cp1, lead(cdays,2) over p cp2,
  lag(v,1) over p vm1, v v0, lead(v,1) over p vp1, lead(v,2) over p vp2
  from (select byr.*, coalesce(hv.vdays,0) v from byr left join hv using(building_id, yr)) b
  window p as (partition by building_id order by yr)""")
BIN = lambda c: f"case when {c}<7 then 1 when {c}<10 then 2 when {c}<15 then 3 when {c}<20 then 4 when {c}<30 then 5 when {c}<50 then 6 else 7 end"
VBIN = lambda c: f"least({c},2)"
METRICS = {"complaint_days": ("cm1", "c0", "cp1", "cp2"), "violation_days": ("vm1", "v0", "vp1", "vp2")}


CBIN = lambda c: f"case when {c}<10 then 1 when {c}<20 then 2 else 3 end"


def compare(a, first, last, match_violations, coarse=False):
    # coarse: fewer complaint groups and no size match, so more sued buildings find a match
    strata = ("t, bm1, b0" if coarse else "t, size, bm1, b0") + (", vb1, vb0" if match_violations else "")
    B = CBIN if coarse else BIN
    con.sql(f"""create or replace table g as select *,
        case when got and not prior then 1 when not got and not prior and not later then 0 end trt from (
      select w.*, {B('cm1')} bm1, {B('c0')} b0, {VBIN('vm1')} vb1, {VBIN('v0')} vb0,
        exists(select 1 from act where act.building_id=w.building_id and act.a='{a}' and act.yr=w.t) got,
        exists(select 1 from act where act.building_id=w.building_id and act.a='{a}' and act.yr between w.t-3 and w.t-1) prior,
        exists(select 1 from act where act.building_id=w.building_id and act.a='{a}' and act.yr between w.t+1 and w.t+2) later
      from w where t between {first} and {last} and cm1>=5 and c0>=5)""")
    out = []
    for m, cols in METRICS.items():
        aggs = ", ".join(f"avg({c}) filter(where trt=1) {c}_1, avg({c}) filter(where trt=0) {c}_0" for c in cols)
        wsum = ", ".join(f"sum(n1*{c}_1)/sum(n1), sum(n1*{c}_0)/sum(n1)" for c in cols)
        r = con.sql(f"""with s as (select {strata}, count(*) filter(where trt=1) n1, count(*) filter(where trt=0) n0, {aggs}
              from g where trt is not null group by all)
            select sum(n1), sum(n0), {wsum} from s where n1>0 and n0>0""").fetchall()[0]
        for grp, off in (("got it", 0), ("matched, didn't", 1)):
            out.append(dict(action=a, measure=m, group=grp, n=r[0] if off == 0 else r[1],
                            yr_before=r[2+off], yr_of=r[4+off], after_1=r[6+off], after_2=r[8+off]))
    return out


pd.set_option("display.width", 200)
for label, first, last, mv, co in [("A: matched on complaints only, 2006-2023", 2006, 2023, False, False),
                               ("B: matched on complaints only, 2013-2023 (violation era)", 2013, 2023, False, False),
                               ("C: matched on complaints AND heat violations, 2013-2023", 2013, 2023, True, False),
                               ("D: as C, coarser groups (better coverage)", 2013, 2023, True, True)]:
    rows = [r for a in ACTIONS for r in compare(a, first, last, mv, co)]
    df = pd.DataFrame(rows)
    df.to_parquet(f"data/city_response_{label[0]}.parquet")
    print(f"\n=== {label}")
    print(df.round(2).to_string(index=False))
