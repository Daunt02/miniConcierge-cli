from pathlib import Path
import re
import sys

REPO = Path(__file__).resolve().parent.parent
REF = REPO / "docs" / "cli" / "reference.md"


def extract_namespace_names(source: Path):
    text = source.read_text(encoding="utf-8")
    namespaces = []
    for match in re.finditer(r'app\.add_typer\([^,]+,\s*name="([^"]+)"', text):
        namespaces.append(match.group(1))
    return sorted(dict.fromkeys(namespaces))


def documented_namespaces(text: str):
    return re.findall(r"Namespace: `([^`]+)`", text)


cli_main = REPO / "src" / "mini_concierge" / "cli" / "main.py"
ref_text = REF.read_text(encoding="utf-8") if REF.exists() else ""

expected = extract_namespace_names(cli_main)
actual = documented_namespaces(ref_text)

missing = [ns for ns in expected if ns not in actual]
unknown = [ns for ns in actual if ns not in expected]

print("NAMESPACES:", expected)
print("ACTUAL:", actual)

if missing:
    print("MISSING_IN_DOCS")
    for ns in missing:
        print(f"- {ns}")
else:
    print("NAMESPACES_OK")

if unknown:
    print("UNKNOWN_IN_DOCS")
    for ns in unknown:
        print(f"- {ns}")

sys.exit(1 if (missing or unknown) else 0)
