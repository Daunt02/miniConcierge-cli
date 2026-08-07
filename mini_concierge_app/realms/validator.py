import json
import os
import sys

REQUIRED_KEYS = {"realm", "purpose", "agents", "scheduling", "retention_days"}


def validate_profile(obj, filename):
    errors = []
    keys = set(obj.keys())
    missing = REQUIRED_KEYS - keys
    if missing:
        errors.append(f"missing required keys: {sorted(list(missing))}")
    if "agents" in obj and not isinstance(obj["agents"], list):
        errors.append("'agents' must be a list")
    if "retention_days" in obj:
        if not isinstance(obj["retention_days"], int):
            errors.append("'retention_days' must be an integer")
        elif obj["retention_days"] < 0:
            errors.append("'retention_days' must be non-negative")
    # basic scheduling check
    if "scheduling" in obj and not isinstance(obj["scheduling"], dict):
        errors.append("'scheduling' must be an object/dict")
    return errors


def main(path="config/realms"):
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        print(f"Error: path not found or not a directory: {path}")
        return 2
    had_errors = False
    profiles = []
    for fname in sorted(os.listdir(path)):
        if not fname.lower().endswith(".json"):
            continue
        fpath = os.path.join(path, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                obj = json.load(f)
        except Exception as e:
            print(f"{fname}: JSON parse error: {e}")
            had_errors = True
            continue
        errs = validate_profile(obj, fname)
        if errs:
            had_errors = True
            print(f"{fname}: VALIDATION ERRORS")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"{fname}: OK")
            profiles.append(obj.get("realm"))
    print(f"Loaded profiles: {profiles}")
    return 1 if had_errors else 0


if __name__ == "__main__":
    exit_code = main(*(sys.argv[1:] or []))
    sys.exit(exit_code)
