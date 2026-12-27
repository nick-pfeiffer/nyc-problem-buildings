# NYC problem buildings

Which New York City apartment buildings have chronic heat, pest or mold problems, building by building,
from public NYC Open Data.

A building is on a list when the problem shows up in **every one of the last three years**:

| List | Rule (each of 3 years) | Years |
|---|---|---|
| Heat | No-heat complaints to HPD on 5+ different days (worst: 15+) | Heating seasons, Oct–Sep: Oct 2023 – Sep 2026 |
| Pests | HPD class B/C violations for roaches, mice, rats, vermin or bed bugs in 2+ different apartments (worst: 3+) | Calendar years 2023–2025 |
| Mold | HPD mold violations of any class in 2+ different apartments (worst: 3+) | Calendar years 2023–2025 |

"Apartment building" means an active building in HPD's registry with 3+ legal apartments; public housing (NYCHA)
is excluded because NYCHA tenants report to NYCHA, not HPD.

## What's here

- `docs/`: an interactive map of the three lists over every apartment building, with address search
  (published with GitHub Pages). It loads its data with `fetch`, so to view it locally serve the folder
  (`python -m http.server` inside it) rather than opening the file directly.
- `src/`: the pipeline (Python + DuckDB). Heat scripts at the top level, pests, mold and the map data in
  `src/conditions/`.
- `METHODS.md`: rebuild order, exact definitions, how each number was made, and data quirks.

## Rebuilding

Requires [uv](https://docs.astral.sh/uv/). Data downloads to `data/` (not committed, about 2.5 GB).

```sh
uv sync
uv run python src/fetch.py         # HPD heat complaints 2003-2026, NOAA, PLUTO, ...
uv run python src/fetch_extra.py   # registry, census, enforcement, violations, ...
```

then run the scripts in the order listed in `METHODS.md`.

## Data sources

NYC Open Data (HPD Housing Maintenance Code Complaints and Problems, Violations, Buildings Subject to HPD
Jurisdiction, Registrations, Litigation; DOF/ACRIS; MapPLUTO; tax lien sale lists), US Census ACS 2020–24,
NOAA daily weather, and the JustFix rent-stabilization dataset.

## License

MIT (code). The data belongs to its publishers.
