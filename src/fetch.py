"""Download raw data.

1. HPD "Housing Maintenance Code Complaints and Problems" (NYC Open Data ygpa-z7cr),
   restricted to heat-related problems, one CSV per calendar year.
2. NOAA GHCN-Daily for Central Park (USW00094728): daily TMAX / TMIN in °F.

Re-running skips files that already exist (delete a file to refresh it).
"""
from pathlib import Path
import sys
import requests

ROOT = Path(__file__).resolve().parent.parent
HPD_DIR = ROOT / "data/raw/hpd"
NOAA_DIR = ROOT / "data/raw/noaa"

HPD_URL = "https://data.cityofnewyork.us/resource/ygpa-z7cr.csv"
COLS = ",".join([
    "received_date", "complaint_id", "problem_id", "building_id", "bbl", "bin",
    "borough", "house_number", "street_name", "post_code", "apartment",
    "major_category", "minor_category", "problem_code", "problem_duplicate_flag",
    "latitude", "longitude",
])
PAGE = 500_000


def fetch_hpd(year: int) -> None:
    out = HPD_DIR / f"{year}.csv"
    if out.exists():
        return
    where = (
        f"major_category in('HEATING','HEAT/HOT WATER') "
        f"AND received_date >= '{year}-01-01T00:00:00' "
        f"AND received_date < '{year + 1}-01-01T00:00:00'"
    )
    parts, offset = [], 0
    while True:
        r = requests.get(HPD_URL, params={
            "$select": COLS, "$where": where, "$order": "problem_id",
            "$limit": PAGE, "$offset": offset,
        }, timeout=600)
        r.raise_for_status()
        lines = r.text.splitlines(keepends=True)
        body = lines[1:]
        parts.append(r.text if offset == 0 else "".join(body))
        print(f"  hpd {year}: +{len(body):,} rows", file=sys.stderr)
        if len(body) < PAGE:
            break
        offset += PAGE
    tmp = out.with_suffix(".part")
    tmp.write_text("".join(parts))
    tmp.rename(out)


def fetch_noaa() -> None:
    out = NOAA_DIR / "central_park.csv"
    r = requests.get("https://www.ncei.noaa.gov/access/services/data/v1", params={
        "dataset": "daily-summaries", "stations": "USW00094728",
        "dataTypes": "TMAX,TMIN,PRCP,AWND", "startDate": "2002-01-01",
        "endDate": "2026-12-31", "format": "csv", "units": "standard",
    }, timeout=600)
    r.raise_for_status()
    out.write_text(r.text)
    print(f"  noaa: {len(r.text.splitlines()) - 1:,} days", file=sys.stderr)


def fetch_socrata(name: str, dataset: str, select: str, where: str | None = None) -> None:
    """Generic paged CSV pull from NYC Open Data into data/raw/<name>.csv."""
    out = ROOT / "data/raw" / f"{name}.csv"
    if out.exists():
        return
    parts, offset = [], 0
    while True:
        params = {"$select": select, "$limit": PAGE, "$offset": offset, "$order": ":id"}
        if where:
            params["$where"] = where
        r = requests.get(f"https://data.cityofnewyork.us/resource/{dataset}.csv", params=params, timeout=600)
        r.raise_for_status()
        body = r.text.splitlines(keepends=True)[1:]
        parts.append(r.text if offset == 0 else "".join(body))
        print(f"  {name}: +{len(body):,} rows", file=sys.stderr)
        if len(body) < PAGE:
            break
        offset += PAGE
    out.write_text("".join(parts))


if __name__ == "__main__":
    HPD_DIR.mkdir(parents=True, exist_ok=True)
    NOAA_DIR.mkdir(parents=True, exist_ok=True)
    fetch_noaa()
    for y in range(2003, 2027):
        fetch_hpd(y)
    # Building attributes (tax-lot level)
    fetch_socrata("pluto", "64uk-42ks", "bbl,unitsres,yearbuilt,bldgclass,numbldgs")
    # Boiler permits: legacy DOB BIS (subtype BL) and DOB NOW ("Boiler Equipment").
    # Only building id, dates and job info -- no owner/contractor personal fields.
    fetch_socrata("dob_bis_boiler", "ipu4-2q9a",
                  "bin__ as bin,job__ as job,job_type,work_type,permit_status,filing_status,issuance_date,job_start_date",
                  "permit_subtype='BL'")
    fetch_socrata("dob_now_boiler", "rbx6-tga4",
                  "bin,bbl,job_filing_number,filing_reason,issued_date,job_description,estimated_job_costs",
                  "work_type='Boiler Equipment'")


def fetch_ownership_and_enforcement() -> None:
    """ACRIS (sales/mortgages) for apartment-type lots, plus HPD enforcement datasets."""
    fetch_socrata("acris_legals", "8h5j-fqxa", "document_id,borough,block,lot,property_type",
                  "property_type in('AP','D3','D4','D5','D6','F4','F5','FS','MU','HC')")
    fetch_socrata("acris_master", "bnx9-e6tj", "document_id,doc_type,document_date,document_amt",
                  "doc_type in('DEED','MTGE') AND document_date>='2000-01-01'")
    fetch_socrata("hpd_litigation", "59kj-x8nc", "litigationid,buildingid,casetype,caseopendate,casestatus,findingofharassment")
    fetch_socrata("hpd_omo", "mdbu-nrqn", "omoid,buildingid,worktypegeneral,omocreatedate,omoawardamount,isaep")
    fetch_socrata("hpd_hwo", "sbnd-xujn", "hwoid,buildingid,worktypegeneral,hwocreatedate")
    fetch_socrata("hpd_aep", "hcir-3275", "building_id,aep_start_date,discharge_date,current_status,aep_round")

    fetch_socrata("hpd_vacate", "tb8q-a3ar", "building_id,vacate_type,primary_vacate_reason,vacate_effective_date,actual_rescind_date,number_of_vacated_units")


def fetch_equipment() -> None:
    """Boiler inspections (DOB), boiler/burner fuel registrations (DEP CATS),
    Clean Heat boiler install years (historical), LL84 energy benchmarking (latest year)."""
    fetch_socrata("dob_boiler_inspections", "52dp-yji6",
                  "bin_number,boiler_id,inspection_date,report_type,inspection_type,defects_exist,lff_45_days,lff_180_days,pressure_type,boiler_make,report_status")
    fetch_socrata("dep_cats", "f4rp-2kvy", "bin,requesttype,status,issuedate,expirationdate,make,model,burnermake,primaryfuel,secondaryfuel,quantity")
    fetch_socrata("clean_heat", "8isn-pgv3", "bin,bbl,boiler_installation_date,boiler_age_range,primary_fuel,of_identical_boilers,total_units,year_built")
    fetch_socrata("ll84_2025", "5zyy-y8am",
                  "report_year,nyc_building_identification,nyc_borough_block_and_lot,primary_property_type,year_built,"
                  "fuel_oil_2_use_kbtu,fuel_oil_4_use_kbtu,fuel_oil_5_6_use_kbtu,district_steam_use_kbtu,natural_gas_use_kbtu,"
                  "electricity_use_grid_purchase,site_energy_use_kbtu", "report_year='2025'")
