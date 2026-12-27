"""Pest complaints and pest violations, building level, from Jan 1, 2023.

pest_complaints.csv   HPD complaint problems with minor_category PESTS (one row per problem)
pest_violations.csv   HPD violations class B/C whose description mentions roaches, mice, rats, vermin or bedbugs,
                      with a pest type derived from the text (class A pest violations are mostly the annual
                      bedbug-report paperwork, so they are excluded)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fetch import fetch_socrata  # noqa: E402

fetch_socrata("pest_complaints", "ygpa-z7cr",
              "complaint_id,problem_id,building_id,apartment,received_date,problem_code,complaint_status,problem_status,status_description",
              "minor_category='PESTS' and received_date >= '2023-01-01'")
U = "upper(novdescription)"
fetch_socrata("pest_violations", "wvxf-dwi5",
              f"violationid,buildingid,apartment,story,inspectiondate,class,currentstatus,"
              f"case({U} like '%BEDBUG%' or {U} like '%BED BUG%', 'BED BUGS', {U} like '%ROACH%', 'ROACHES', "
              f"{U} like '%MICE%', 'MICE', {U} like '% RATS%', 'RATS', true, 'OTHER') as pest",
              f"inspectiondate >= '2023-01-01' and class in('B','C') and ({U} like '%ROACH%' or {U} like '%MICE%' "
              f"or {U} like '% RATS%' or {U} like '%VERMIN%' or {U} like '%BEDBUG%' or {U} like '%BED BUG%')")
