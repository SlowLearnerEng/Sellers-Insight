import os
import pandas as pd
import requests
import time
import json
from tqdm import tqdm
from dotenv import load_dotenv

# --- Load configuration from .env ---
load_dotenv()

API_URL         = os.getenv("API_URL", "http://35.200.204.52:8984/misc-search/imms")
INPUT_CSV       = os.getenv("INPUT_CSV", "Input_data.csv")
OUTPUT_CSV      = os.getenv("OUTPUT_CSV", "shortlisted_products.csv")
TOP_N_RESULTS   = int(os.getenv("TOP_N_RESULTS", "30"))
REQUEST_DELAY   = float(os.getenv("REQUEST_DELAY", "0.3"))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "15"))

# --- Load search query template from prompt.txt ---
def load_query_template(path="prompt.txt"):
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("QUERY_TEMPLATE="):
                    return line[len("QUERY_TEMPLATE="):]
        # Fallback: use plain {query}
        return "{query}"
    except FileNotFoundError:
        return "{query}"

QUERY_TEMPLATE = load_query_template()


def build_query(product_name: str, specs: str) -> str:
    """
    Combine product_name and specs into a single search string.
    specs may be empty or NaN, so we handle that gracefully.
    """
    parts = [str(product_name).strip()]
    if specs and str(specs).strip() and str(specs).strip().lower() != "nan":
        parts.append(str(specs).strip())
    raw_query = " ".join(parts)
    return QUERY_TEMPLATE.format(query=raw_query)


def extract_shortlist(json_data: dict) -> str:
    """
    Extracts the first TOP_N_RESULTS products from the 'results' array.
    Keeps only: original_title, datarefid, isq, itemprice2.
    Returns a JSON string (for the CSV cell).
    """
    try:
        results = json_data.get("results", [])
        if not results:
            return "[]"

        shortlist = []
        for item in results[:TOP_N_RESULTS]:
            product_entry = {
                "variant_name":  item.get("original_title", ""),
                "pc_item_id":    item.get("datarefid", ""),
                "specification": item.get("isq", []),
                "price":         item.get("itemprice2", ""),
            }
            shortlist.append(product_entry)

        return json.dumps(shortlist)
    except Exception:
        return "[]"


def run_process():
    # --- Load input data ---
    try:
        # seller_glid read as string to prevent scientific notation
        df = pd.read_csv(INPUT_CSV, dtype={"seller_glid": str})
    except FileNotFoundError:
        print(f"Error: '{INPUT_CSV}' not found. Make sure the file is in the script directory.")
        return

    final_rows = []
    print(f"VPN Connected. Starting extraction for {len(df)} rows...")

    for index, row in tqdm(df.iterrows(), total=len(df), desc="API Progress", unit="row"):
        seller_glid  = str(row.get("seller_glid", "")).strip()
        product_name = str(row.get("product_name", "")).strip()
        specs        = row.get("specs", "")

        # Build the search query from product name + specs
        query = build_query(product_name, specs)

        params = {
            "q":                              query,
            "options.filters.glusrid.data":   seller_glid,
            "source":                         "mdc.search",
        }

        try:
            response = requests.get(API_URL, params=params, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            api_shortlist_str = extract_shortlist(response.json())
        except Exception:
            api_shortlist_str = "[]"

        output_row = row.to_dict()
        output_row["Search Query"]  = query
        output_row["API Shortlist"] = api_shortlist_str
        final_rows.append(output_row)

        time.sleep(REQUEST_DELAY)

    output_df = pd.DataFrame(final_rows)
    output_df.to_csv(OUTPUT_CSV, index=False)
    print(f"\n✅ Shortlisting complete! {len(output_df)} rows saved to: {OUTPUT_CSV}")


if __name__ == "__main__":
    run_process()