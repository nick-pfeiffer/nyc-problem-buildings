"""Mold complaints and mold violations (all classes), Jan 2023+. Same pattern as fetch_pests.py."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fetch import fetch_socrata  # noqa: E402

fetch_socrata("mold_complaints", "ygpa-z7cr",
              "complaint_id,problem_id,building_id,apartment,received_date,major_category,minor_category,problem_code,"
              "complaint_status,problem_status,status_description",
              "minor_category='MOLD' and received_date >= '2023-01-01'")
fetch_socrata("mold_violations", "wvxf-dwi5",
              "violationid,buildingid,apartment,story,inspectiondate,class,currentstatus,novdescription",
              "inspectiondate >= '2023-01-01' and upper(novdescription) like '%MOLD%'")
