import pathlib, re
base = pathlib.Path(r"c:\Users\kiaba\Documents\Bens Work\miniConcierge-cli\src\mini_concierge\cli\core")
pats = ["EventLog", "event_log", "append", "compute_run_hash", "event_log_hash",
        "seal_ledger_record", "trace_hash", "RunReceipt", "run_receipt", "RunReceipt"]
for p in sorted(base.glob("*.py")):
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        print(p.name, "READ-ERR", e)
        continue
    hits = [n for n in pats if re.search(re.escape(n), text)]
    print(p.name + ": " + (",".join(hits) if hits else "-"))
