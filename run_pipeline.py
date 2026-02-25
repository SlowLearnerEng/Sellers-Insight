"""
Pipeline runner — runs both stages end-to-end:
  1. ProductShortlist.py  →  shortlisted_products.csv
  2. matchmaking.py       →  matchmaking_results.csv

Usage:
    python run_pipeline.py
"""

import sys
import time

# Import the entry-point functions directly (no subprocess overhead)
from ProductShortlist import run_process as run_shortlist
from matchmaking import main as run_matchmaking


def main():
    print("=" * 60)
    print("STAGE 1 — Product Shortlisting (IMMS API)")
    print("=" * 60)
    t1 = time.time()
    run_shortlist()
    print(f"Stage 1 done in {time.time() - t1:.1f}s\n")

    print("=" * 60)
    print("STAGE 2 — Matchmaking (Gemini AI)")
    print("=" * 60)
    t2 = time.time()
    run_matchmaking()
    print(f"Stage 2 done in {time.time() - t2:.1f}s\n")

    print("=" * 60)
    print("✅ Pipeline complete!")
    print("=" * 60)


if __name__ == "__main__":
    main()
