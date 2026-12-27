"""Data for the problem-buildings map (docs/, served by GitHub Pages). Same definitions as pest_problems.py / mold_problems.py;
heat from problem_buildings.parquet. NYCHA excluded.

data.json   bg: every apartment building's point (lon/lat x 1e4). b: buildings on any list, as
            [lon, lat, address, borough, apts, heat/pest/mold 3-year minimum (list membership),
             heat latest heating-season year (Oct 2025 - Sep 2026), pests/mold calendar 2025].
            boro: apartment buildings per borough (all, incl. those without a point).
search.json every mapped building, in the same order as bg, for the address search (loaded on first use):
            a = addresses joined by newline, r = borough digit per building, n = apartments,
            v = [index, heat, pests, mold] for buildings with any latest-year number, l = [index, position in b].
"""
import json
from pathlib import Path
import duckdb

con = duckdb.connect()
# coordinates: HPD building point where known, else the tax lot's PLUTO point
con.sql("""create table pop as select p.building_id, p.apts, p.address, least(d1,d2,d3) heat_min, d3 heat_last,
    case left(cast(p.bbl as varchar),1) when '1' then 'MANHATTAN' when '2' then 'BRONX' when '3' then 'BROOKLYN'
      when '4' then 'QUEENS' when '5' then 'STATEN ISLAND' end borough,
    coalesce(b.lat, g.lat) lat, coalesce(b.lon, g.lon) lon
  from 'data/problem_buildings.parquet' p left join 'data/buildings.parquet' b using(building_id)
  left join (select cast(try_cast(bbl as double) as bigint) bbl, try_cast(any_value(latitude) as double) lat,
             try_cast(any_value(longitude) as double) lon from read_csv('data/raw/pluto_geo.csv', all_varchar=true) group by 1) g
    on g.bbl = p.bbl
  where p.mp <> 'NYCHA'""")
print("no coordinates:", con.sql("select count(*) from pop where lat is null").fetchall()[0][0])
boro = {k.title(): v for k, v in con.sql("select borough, count(*) from pop group by 1").fetchall()}
con.sql("delete from pop where not (lat between 40.4 and 41 and lon between -74.3 and -73.6) or lat is null")
APT = "nullif(upper(regexp_replace(coalesce(apartment,''),'[^A-Za-z0-9]','','g')),'')"
YR = "year(cast(inspectiondate as date))"
for t in ["pest", "mold"]:
    con.sql(f"""create table {t} as select building_id, case when count(distinct yr)=3 then least(
        count(distinct apt) filter(where yr=2023), count(distinct apt) filter(where yr=2024), count(distinct apt) filter(where yr=2025)) else 0 end m,
        count(distinct apt) filter(where yr=2025) last
      from (select cast(buildingid as bigint) building_id, {YR} yr, {APT} apt from read_csv('data/raw/{t}_violations.csv', all_varchar=true)
            where cast(inspectiondate as date) between '2023-01-01' and '2025-12-31') group by 1""")
df = con.sql("""select p.*, coalesce(pe.m,0) pest_min, coalesce(mo.m,0) mold_min, coalesce(pe.last,0) pest_last, coalesce(mo.last,0) mold_last from pop p
  left join pest pe using(building_id) left join mold mo using(building_id)""").df()
q = lambda s: [round(v * 10000) for v in s]
bg = df[["lon", "lat"]]
hit = df[(df.heat_min >= 5) | (df.pest_min >= 2) | (df.mold_min >= 2)]
out = {
    "bg": {"lon": q(bg.lon), "lat": q(bg.lat)},
    "b": [[round(r.lon, 5), round(r.lat, 5), r.address.title(), r.borough.title(), int(r.apts),
           int(r.heat_min), int(r.pest_min), int(r.mold_min),
           int(r.heat_last), int(r.pest_last), int(r.mold_last)] for r in hit.itertuples()],
    "boro": boro,
}
d = Path("docs"); d.mkdir(parents=True, exist_ok=True)
(d / "data.json").write_text(json.dumps(out, separators=(",", ":")))
BD = {"MANHATTAN": "1", "BRONX": "2", "BROOKLYN": "3", "QUEENS": "4", "STATEN ISLAND": "5"}
pos = {i: k for k, i in enumerate(hit.index)}
nz = df[(df.heat_last > 0) | (df.pest_last > 0) | (df.mold_last > 0)]
srch = {"a": "\n".join(df.address.str.title()), "r": "".join(df.borough.map(BD)), "n": [int(x) for x in df.apts],
        "v": [int(x) for r in nz.itertuples() for x in (r.Index, r.heat_last, r.pest_last, r.mold_last)],
        "l": [int(x) for i in hit.index for x in (i, pos[i])]}
(d / "search.json").write_text(json.dumps(srch, separators=(",", ":")))
print("search.json", round((d / "search.json").stat().st_size / 1e6, 2), "MB;", len(nz), "with latest-year numbers")
print(len(df), "buildings;", len(hit), "on a list;", round((d / "data.json").stat().st_size / 1e6, 2), "MB")
print("heat", (hit.heat_min >= 5).sum(), "pest", (hit.pest_min >= 2).sum(), "mold", (hit.mold_min >= 2).sum(),
      "all3", ((hit.heat_min >= 5) & (hit.pest_min >= 2) & (hit.mold_min >= 2)).sum())
print(out["boro"])
