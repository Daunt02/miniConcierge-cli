import zipfile
from pathlib import Path

def extract_manifest(tubz_path: str, dest_path: str) -> None:
    tubz = Path(tubz_path)
    dst = Path(dest_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tubz, 'r') as z:
        manifest = z.read('TUB_MANIFEST.json')
        dst.write_bytes(manifest)

if __name__ == '__main__':
    import sys
    if len(sys.argv) < 3:
        print('Usage: python scripts/extract_manifest.py <tubz> <dest_json>')
        sys.exit(2)
    extract_manifest(sys.argv[1], sys.argv[2])
    print('Wrote', sys.argv[2])
