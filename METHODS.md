# Methods log (technical)

Technical log. This file records how every number was produced, the
and the data quirks, so the work can be rerun. Last updated 2026-12-26.

## Rebuild order

```sh
uv run python src/fetch.py           # HPD heat complaints 2003-2026 (per calendar year), NOAA weather, PLUTO
uv run python src/fetch_extra.py     # registry, census, enforcement, violations, owners, ... (some downloads only fed old exploratory work)
uv run python src/build.py           # data/events.parquet (building-day), weather.parquet, buildings.parquet
uv run python src/problem_buildings.py   # data/problem_buildings.parquet  -> heat problem list, key numbers
uv run python src/violations_check.py    # heat: do violations back up complaints?
uv run python src/transitions.py         # building x year grid 2003-2025 (used by city_response)
uv run python src/city_response.py       # heat: city response
uv run python src/owners.py              # heat: owner clustering
uv run python src/conditions/fetch_pests.py      # pest complaints + class B/C pest violations, Jan 2023+
uv run python src/conditions/pest_problems.py    # pest problem list, key numbers
uv run python src/conditions/fetch_mold.py      # mold complaints + mold violations (all classes), Jan 2023+
uv run python src/conditions/mold_problems.py   # mold problem list, key numbers
uv run python src/conditions/map_data.py        # docs/data.json + search.json (the map)
```
`fetch_socrata` skips files that exist: delete a file to refresh it (e.g. `data/raw/hpd/2026.csv` for new complaints).
All of `data/` is git-ignored and local.

## Core definitions (fixed; changing them changes every number)

- **Year** = Oct 1 - Sep 30, labelled by starting year (2023 = Oct 2023 - Sep 2024).
- **Population** = HPD Buildings Subject to Jurisdiction (kj4p-ruqc), `recordstatus` active, `legalclassa` >= 3.
  159,380 buildings. Unit = HPD `buildingid`, not tax lot (lots merged Co-op City, Parkchester, Stuy Town).
- **No-heat complaint** = HPD complaint problem with problem_code in ('NO HEAT', 'NO HEAT& HOT WATER',
  'NO HEAT AND NO HOT WATER') (build.py; hot-water-only excluded).
- **Complaint day** = building-day with >= 1 such complaint.
- **Problem** = >= 5 complaint days in each of 2023, 2024, 2025 (`least(d1,d2,d3) >= 5` in problem_buildings.parquet).
  **Worst** = >= 15. NB column `mp` there is HPD management program (PVT/NYCHA/...), not a count.
- **Comparable** = stratified reweighting on size band (3-10, 11-19, 20-49, 50-99, 100-199, 200+ apts) x
  tract median household income band (<40k, 40-60, 60-80, 80-100, 100-150, 150k+; ACS 2020-24 B19013).
  Weights = the group's count per stratum. violations_check.py compares each tier against buildings below that
  tier's threshold (for worst: everything under 15, problem buildings included).
- **Pest violation** = HPD class B/C violation whose novdescription matches ROACH, MICE, ' RATS', VERMIN, BEDBUG,
  'BED BUG' (fetch_pests.py). **Apartment** = `upper(regexp_replace(apartment,'[^A-Za-z0-9]','','g'))`; blank = common
  area, not counted. **Pests and mold use CALENDAR years** (the Oct-Sep heating-season year only makes sense for heat).
  **Pest problem** (rule B) = 2+ distinct apartments cited in each of calendar 2023, 2024, 2025.
  **Worst pest** (rule C) = 3+. Same population as heat, NYCHA excluded. Fixed 2026-12-26.
- **Mold violation** = HPD violation of ANY class whose novdescription contains MOLD (fetch_mold.py; ~94-99% are
  27-2017.3, rest 27-2011 'cleanse visible mold'). **Mold problem** = 2+ distinct apartments in each of calendar
  2023-2025; **worst** = 3+. Class A kept: A-only buildings with 2+ apts in 2023 had mold in both later years 46% vs
  47% for B/C-only (n=175/255; Oct-Sep version 40% vs 38%). B/C-only rule gave 559 / 208 on Oct-Sep years. Fixed 2026-12-26.
- Tract join: PLUTO `bct2020` -> county FIPS from borocode + `substr(bct2020,2,6)`; ACS GEO_ID `substr(10,5)` cty, `substr(15,6)` tract.

## How each key number was made

| Number | Script / logic |
|---|---|
| 3,560 / 796 buildings, apartments, 53% / 46% shares | problem_buildings.py. "53%" = share of complaints (not days) from apartment buildings; 49% of all citywide. |
| 9x / 25x heat violations, 67% vs 14%, confirmation 4.0 vs 4.2% | violations_check.py on violations_bldg_2023_26 (class B/C, categorized by text: `%27-2029%` = heat). |
| City response | city_response.py. Treated = 5+ days in t-1 and t, action in t, none in t-3..t-1. Controls: none t-3..t+2. Strata t x size x binned cdays(t-1) x binned cdays(t) [x violation days capped at 2]. Variant D (coarse bins, no size) is the one quoted. Action = HPD litigation casetype Heat and Hot Water/Heat Supplemental; OMO/HWO worktypegeneral HEAT; AEP start date. |
| Pests 2,462 / 1,306, 45% / 33% of violations; outcomes 1 in 3 (53% of inspected); overlap 1,229, 3.2x / 263, 4.6x | pest_problems.py. Outcome = HPD status_description text per complaint problem. Expected overlap = sum over size x income strata of n_heat*n_pest/n. |
| Mold 927 / 407, 28% / 17% of violations; 1 in 4 complaints (33% of inspected); overlap pests 782 (6.3x), heat 577 (3.6x), all three 503, any 4,864 | mold_problems.py, same method as pests. |
| Owners 43% vs 23% | owners.py. Person = HeadOfficer/IndividualOwner/JointOwner first+last on the latest registration. Shuffle problem flags within size x income strata, 200 times. Name+ZIP variant: 40% vs 22%. Managers: 28% vs 28%. |

## Data quirks / gotchas

- `events.parquet` building_id may need `::bigint`; DuckDB reserved words bit us (`days`, `by`) — alias with other names.
- NYCHA buildings: 0 problem buildings because NYCHA complaints don't go to HPD. Excluded everywhere.
- HPD violations dataset is incomplete before ~2012 (heat violations by `%27-2029%` usable from the Oct 2012 season).
- HPD registrations are a current snapshot only (no history of owners/managers).
- Pest text matching: use `' RATS'` (plain `RAT` matches "operate", "registration"); class A pest violations are mostly the annual bedbug-report paperwork, so use class B/C.
- ACRIS legals were downloaded only for apartment property types (AP, D3-D6, F4, F5, FS, MU, HC); master only DEED/MTGE since 2000. Refinancings recorded as AGMT (CEMA) are missed.
- Flagstar counted as NYCB only for mortgages dated >= 2022-12-01 (merger); earlier Flagstar = separate home lender.
- Tax lien sale lists exist for 2019-2021 and 2025 (sales paused 2022-24). ACRIS has no lis pendens/foreclosure filings.
- Rent-stab counts (JustFix rentstab_v2, uc2024) are per tax lot; share = uc2024 / PLUTO unitsres.
- weather.parquet holds Oct-May only, through 2026-12-06.
- In SQL `NOT (x = 'a' AND ...)` with NULL x drops rows.
