import json
import os
import concurrent.futures
import pandas as pd
from tqdm import tqdm
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential_jitter,
    retry_if_exception
)

# --- Load configuration from .env ---
load_dotenv()

API_KEY              = os.getenv("GEMINI_API_KEY")
MODEL_ID             = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
INPUT_CSV            = os.getenv("MATCHMAKING_INPUT_CSV", "shortlisted_products.csv")
OUTPUT_CSV           = os.getenv("MATCHMAKING_OUTPUT_CSV", "matchmaking_results.csv")
PROMPT_FILE          = os.getenv("MATCHMAKING_PROMPT_FILE", "matchmaking_prompt.txt")
MAX_WORKERS          = int(os.getenv("MATCHMAKING_WORKERS", "3"))


# --- Load system prompt from file ---
def load_system_prompt(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        raise FileNotFoundError(
            f"System prompt file '{path}' not found. "
            f"Set MATCHMAKING_PROMPT_FILE in .env or create the file."
        )

SYSTEM_PROMPT = load_system_prompt(PROMPT_FILE)


# --- Gemini client ---
client = genai.Client(api_key=API_KEY)


# --- Retry strategy ---
def is_retryable_error(exception):
    if isinstance(exception, APIError):
        return exception.code in [429, 500, 502, 503, 504]
    return False

gemini_retry_strategy = retry(
    retry=retry_if_exception(is_retryable_error),
    wait=wait_exponential_jitter(initial=2, max=60),
    stop=stop_after_attempt(5),
    reraise=True
)

@gemini_retry_strategy
def call_gemini_api(input_text: str):
    return client.models.generate_content(
        model=MODEL_ID,
        contents=input_text,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json"
        )
    )


# --- Build the input text sent to Gemini for each row ---
def build_input_text(row: dict) -> tuple[str, str]:
    """
    Constructs the identifier and the LLM input string from a
    shortlisted_products.csv row.

    Returns:
        (identifier, input_text)
    """
    seller_glid  = str(row.get("seller_glid", "")).strip()
    file_id      = str(row.get("file_id", "")).strip()
    product_name = str(row.get("product_name", "")).strip()
    specs_raw    = str(row.get("specs", "")).strip()
    price_raw    = row.get("price", None)
    currency     = str(row.get("currency", "")).strip()

    # Unique identifier for resume logic
    identifier = f"{seller_glid}_{file_id}_{product_name}"

    # Build call_product JSON
    spec_list = []
    if specs_raw and specs_raw.lower() not in ("", "nan"):
        for part in specs_raw.split("|"):
            part = part.strip()
            if ":" in part:
                k, v = part.split(":", 1)
                spec_list.append({k.strip(): v.strip()})
            else:
                spec_list.append({"spec": part})

    prices_discussed = []
    if price_raw and str(price_raw).strip() not in ("", "nan"):
        prices_discussed.append({
            "initial_price": float(price_raw),
            "currency": currency
        })

    call_product = {
        "product_id":        file_id,
        "product_name":      product_name,
        "specification":     spec_list,
        "prices_discussed":  prices_discussed
    }

    # catalog_products comes from the API Shortlist column
    api_shortlist_raw = row.get("API Shortlist", "[]")
    try:
        catalog_products = json.loads(api_shortlist_raw)
    except (json.JSONDecodeError, TypeError):
        catalog_products = []

    input_text = (
        f"seller_glid: {seller_glid}\n"
        f"Call JSON: {json.dumps(call_product)}\n"
        f"Catalog JSON: {json.dumps(catalog_products)}"
    )

    return identifier, input_text


# --- Worker: process a single row ---
def process_single_row(row_tuple):
    index, row = row_tuple
    row_dict = row.to_dict()

    # Pre-define output columns
    row_dict.update({
        "identifier": None,
        "input_token_count": 0,
        "output_token_count": 0,
        "error_log": None,
        "pc_item_id": None,
        "variant_name_matched": None,
        "match_score": None,
        "match_justification": None,
        "initial_price": None,
        "discounted_initial_price": None,
        "catalog_price": None,
        "absolute_discrepancy_initial_price": None,
        "percentage_discrepancy_initial_price": None,
        "absolute_discrepancy_discounted_final_price": None,
        "percentage_discrepancy_discounted_final_price": None,
        "tied_products_count": 0,
        "tied_products_items": None,
        "derivation_logs": None,
    })

    try:
        identifier, input_text = build_input_text(row_dict)
        row_dict["identifier"] = identifier

        response = call_gemini_api(input_text)

        row_dict["input_token_count"]  = response.usage_metadata.prompt_token_count
        row_dict["output_token_count"] = response.usage_metadata.candidates_token_count

        result_json = json.loads(response.text)

        if isinstance(result_json, dict):
            row_dict["derivation_logs"] = json.dumps(result_json.get("derivation_logs", []))

            fm = result_json.get("final_match") or {}
            row_dict["pc_item_id"]          = fm.get("pc_item_id")
            row_dict["variant_name_matched"] = fm.get("variant_name")
            row_dict["match_score"]          = fm.get("score")
            row_dict["match_justification"]  = fm.get("match_justification")

            pa = result_json.get("price_analysis") or {}
            for field in [
                "initial_price", "discounted_initial_price", "catalog_price",
                "absolute_discrepancy_initial_price",
                "percentage_discrepancy_initial_price",
                "absolute_discrepancy_discounted_final_price",
                "percentage_discrepancy_discounted_final_price",
            ]:
                row_dict[field] = pa.get(field)

            tp = result_json.get("tied_products") or {}
            row_dict["tied_products_count"] = tp.get("count", 0)
            row_dict["tied_products_items"] = json.dumps(tp.get("items", []))

    except Exception as e:
        row_dict["error_log"] = str(e)

    return row_dict


# --- Main ---
def main():
    if not os.path.exists(INPUT_CSV):
        print(f"Error: '{INPUT_CSV}' not found.")
        return

    df = pd.read_csv(INPUT_CSV, dtype={"seller_glid": str, "file_id": str})
    df.columns = df.columns.str.strip()

    # Drop rows with an empty API Shortlist (nothing to match)
    df = df[df["API Shortlist"].notna() & (df["API Shortlist"].str.strip() != "[]")]
    print(f"Rows with candidates to match: {len(df)}")

    # Resume Logic — skip already-processed identifiers
    if os.path.exists(OUTPUT_CSV):
        existing_df = pd.read_csv(OUTPUT_CSV, dtype={"seller_glid": str, "file_id": str})
        if "identifier" in existing_df.columns:
            done_ids = set(existing_df["identifier"].dropna().astype(str))
            df["_id_temp"] = df.apply(
                lambda r: f"{str(r.get('seller_glid','')).strip()}_{str(r.get('file_id','')).strip()}_{str(r.get('product_name','')).strip()}",
                axis=1
            )
            df = df[~df["_id_temp"].isin(done_ids)].drop(columns=["_id_temp"])
            print(f"Resuming: {len(df)} rows left to process.")

    if df.empty:
        print("Nothing left to process. ✅")
        return

    rows_to_process = list(df.iterrows())
    results = []

    print(f"🚀 Processing {len(df)} rows with {MAX_WORKERS} parallel workers...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(process_single_row, r) for r in rows_to_process]

        for i, future in enumerate(tqdm(concurrent.futures.as_completed(futures), total=len(futures))):
            results.append(future.result())

            # Flush every 10 rows to avoid data loss
            if (i + 1) % 10 == 0:
                chunk = pd.DataFrame(results)
                write_header = not os.path.exists(OUTPUT_CSV)
                chunk.to_csv(OUTPUT_CSV, mode="a", header=write_header, index=False)
                results = []

    if results:
        chunk = pd.DataFrame(results)
        write_header = not os.path.exists(OUTPUT_CSV)
        chunk.to_csv(OUTPUT_CSV, mode="a", header=write_header, index=False)

    print(f"\n✅ Done! Results saved to: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()