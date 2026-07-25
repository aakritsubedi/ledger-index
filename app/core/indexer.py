from datetime import datetime
from typing import Dict, List

def group_by_week(data_rows: List[dict], statement_year: int | str | None = None) -> Dict[str, List[dict]]:
    weekly_buckets = {}
    
    for row in data_rows:
        # 1. Grab the correct key from your Universal Schema
        raw_date = row.get("transaction_date", "")
        
        try:
            # 2. Normalize the date string
            # This splits "2026-07-02 00:00:00" and takes just "2026-07-02"
            # It also works perfectly for strings that are already "2026-07-01"
            clean_date_str = raw_date.split(" ")[0].strip()
            
            # 3. Parse the standardized YYYY-MM-DD string
            dt = datetime.strptime(clean_date_str, "%Y-%m-%d")
            
            # 4. Generate the bucket key (e.g., "2026-W27")
            year, week, _ = dt.isocalendar()
            week_key = f"{year}-W{week:02d}"
            
        except (ValueError, AttributeError, IndexError):
            # If the date is completely missing or mangled (e.g., a blank row)
            week_key = "Unknown_Date"
            
        if week_key not in weekly_buckets:
            weekly_buckets[week_key] = []
            
        weekly_buckets[week_key].append(row)
        
    return weekly_buckets
