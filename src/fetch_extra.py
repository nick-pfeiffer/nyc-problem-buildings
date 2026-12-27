"""One-off downloads that were first run ad hoc (Dec 2026), saved here so they can be rebuilt.

Each step skips its output if it already exists. Run after src/fetch.py.
"""
import io
import subprocess
import sys
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
from fetch import fetch_equipment, fetch_ownership_and_enforcement, fetch_socrata  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"

# these two live in fetch.py but are not called by its __main__
fetch_ownership_and_enforcement()  # ACRIS deeds/mortgages, HPD litigation/OMO/HWO/AEP/vacate
fetch_equipment()                  # DOB boiler inspections, DEP CATS, Clean Heat, LL84

# --- building registry, PLUTO, census --------------------------------------------
fetch_socrata("hpd_buildings", "kj4p-ruqc",
              "buildingid,boroid,block,lot,bin,housenumber,streetname,legalclassa,recordstatus,managementprogram")
fetch_socrata("pluto_geo", "64uk-42ks", "bbl,borough,address,unitsres,yearbuilt,latitude,longitude", "unitsres >= 3")
fetch_socrata("pluto_tract", "64uk-42ks", "bbl,borocode,bct2020", "unitsres >= 3")
(D / "raw/census").mkdir(parents=True, exist_ok=True)
for t in ("b19013", "b01001"):  # median household income; age by sex
    out = D / f"raw/census/{t}_2024.dat"
    if not out.exists():
        u = f"https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-{t}.dat"
        subprocess.run(["curl", "-sf", "-o", str(out), u], check=True)

# --- rent stabilization (JustFix / NYCDB scrape of DOF tax bills, 2018-2024) -------
rs = D / "raw/ext/rentstab_2024.csv"
if not rs.exists():
    rs.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["curl", "-sf", "-o", str(rs),
                    "https://s3.amazonaws.com/justfix-data/rentstab_counts_from_doffer_2024.csv"], check=True)

# --- HPD heat violations since Oct 2012 (older records are incomplete) -------------
fetch_socrata("hpd_heat_violations", "wvxf-dwi5", "violationid,buildingid,inspectiondate,class",
              "novdescription like '%27-2029%' and inspectiondate >= '2012-10-01'")
# --- distress / owners -------------------------------------------------------------
fetch_socrata("tax_lien_sale", "9rz4-mjek", "borough,block,lot,month,cycle,water_debt_only,building_class,tax_class_code")
fetch_socrata("acris_lender_parties", "636b-3b5g", "document_id,party_type,name",
              "party_type='2' and (name like '%SIGNATURE BANK%' or name like '%NEW YORK COMMUNITY BANK%' "
              "or name like '%FLAGSTAR%' or name like 'NEW YORK COMMUNITY%')")
fetch_socrata("hpd_registrations", "tesw-yqqr", "registrationid,buildingid,lastregistrationdate,registrationenddate")
fetch_socrata("hpd_reg_contacts", "feu5-w2e2",
              "registrationid,type,contactdescription,corporationname,firstname,lastname,"
              "businesshousenumber,businessstreetname,businesszip")

# --- grouped violations / non-heat complaints, Oct 2023 - Sep 2026 ------------------
WIN = "'2023-10-01T00:00:00' AND {c}<'2026-10-01T00:00:00'"
CAT = ("case(novdescription like '%27-2029%', 'HEAT', upper(novdescription) like '%MOLD%', 'MOLD', "
       "upper(novdescription) like '%ROACH%' OR upper(novdescription) like '%MICE%' OR upper(novdescription) like '% RATS%' "
       "OR upper(novdescription) like '%VERMIN%' OR upper(novdescription) like '%BEDBUG%' OR upper(novdescription) like '%BED BUG%', 'PESTS', "
       "upper(novdescription) like '%LEAK%', 'LEAK', true, 'OTHER')")


def grouped(url, select, where, group, out):
    if out.exists():
        return
    parts, off = [], 0
    while True:
        r = requests.get(url, params={"$select": select, "$where": where, "$group": group, "$order": group,
                                      "$limit": 500000, "$offset": off}, timeout=900)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text))
        parts.append(df)
        if len(df) < 500000:
            break
        off += 500000
    pd.concat(parts).to_parquet(out)


V = "https://data.cityofnewyork.us/resource/wvxf-dwi5.csv"
# by HPD building, class B/C only (used by violations_check.py)
grouped(V, f"buildingid, {CAT} as cat, count(*) as n",
        f"inspectiondate>={WIN.format(c='inspectiondate')} AND class in('B','C')", "buildingid,cat",
        D / "violations_bldg_2023_26.parquet")
# by tax lot and class (earlier, lot-level version; its pest pattern '%RAT%' was too loose)
grouped(V, f"boroid, block, lot, class, {CAT.replace('% RATS%', '%RAT%')} as cat, count(*) as n",
        f"inspectiondate>={WIN.format(c='inspectiondate')}", "boroid,block,lot,class,cat",
        D / "violations_2023_26.parquet")
# non-heat complaints by lot and category
grouped("https://data.cityofnewyork.us/resource/ygpa-z7cr.csv",
        "bbl, case(minor_category in('PESTS','MOLD'), minor_category, true, major_category) as cat, count(distinct complaint_id) as n",
        f"received_date>={WIN.format(c='received_date')} AND major_category<>'HEAT/HOT WATER' AND major_category<>'HEATING'",
        "bbl,cat", D / "other_complaints_2023_26.parquet")
