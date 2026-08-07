#!/usr/bin/env python3
"""Automation script for scheduling and committing scraping tasks."""
import os
import sys
import subprocess
import time

def schedule_scrape(url: str, interval: int, max_runs: int):
    print(f"Scheduling scrape for {url} every {interval}s (max {max_runs} times)...")
    runs = 0
    while runs < max_runs:
        runs += 1
        print(f"\n--- Run {runs}/{max_runs} ---")
        try:
            # We run the CLI tool command
            # Assuming 'mini_concierge' is installed or runnable
            subprocess.run(["python", "-m", "scripts.mini_concierge_cli", "scrape", "run", url], check=False)
        except Exception as e:
            print(f"Failed to run scrape command: {e}")
            
        if runs < max_runs:
            print(f"Sleeping for {interval} seconds...")
            time.sleep(interval)
            
    print("\nSchedule complete.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python schedule_scrape_commit.py <target_url>")
        sys.exit(1)
        
    target = sys.argv[1]
    schedule_scrape(target, interval=5, max_runs=3)
