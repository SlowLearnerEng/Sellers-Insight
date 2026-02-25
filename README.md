# Product Shortlisting Script

Fetches IMMS search results for each seller product and saves the top-N shortlisted products to a CSV.

## Input format (`Input_data.csv`)

| Column | Description |
|---|---|
| `seller_glid` | Seller ID (used as `glusrid` filter in API) |
| `seller_name` | Seller name (passed through to output) |
| `file_id` | File/catalogue ID (passed through) |
| `product_name` | Product name used to build search query |
| `in_stock` | Stock status (passed through) |
| `price` | Price (passed through) |
| `currency` | Currency (passed through) |
| `price_unit` | Price unit (passed through) |
| `specs` | Product specifications appended to query (e.g. `Type: rental \| Capacity: 50`) |

## Output (`shortlisted_products.csv`)

All original columns plus:
- `Search Query` — the exact query string sent to the API
- `API Shortlist` — JSON array of top-N matching products from IMMS

## Configuration (`.env`)

Copy `.env.example` to `.env` (or edit `.env` directly) to override defaults:

```ini
API_URL=http://35.200.204.52:8984/misc-search/imms
INPUT_CSV=Input_data.csv
OUTPUT_CSV=shortlisted_products.csv
TOP_N_RESULTS=30
REQUEST_DELAY=0.3
REQUEST_TIMEOUT=15
```

## Query Template (`prompt.txt`)

Edit the `QUERY_TEMPLATE` line in `prompt.txt` to customise how `product_name` and `specs` are combined into a search query.

## Setup & Run

```bash
# 1. Create and activate virtual environment
python -m venv venv
venv\Scripts\activate      # Windows

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run
python prdshrtlst.py
```
