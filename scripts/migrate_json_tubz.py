"""
One-off migration utility to transform legacy JSON inline TUBz blobs into binary .tubz files.
"""

import os
import glob
import json
import uuid
from typing import Dict, Any

from miniHDC.tubz import write_tubz, U64_PER_VECTOR


def migrate_manifests(root_dir: str = ".", out_dir: str = "resources/tubz", index_path: str = "tubz_index.json") -> int:
    os.makedirs(out_dir, exist_ok=True)

    index_map: Dict[str, str] = {}
    if os.path.exists(index_path):
        try:
            with open(index_path, "r") as f:
                index_map = json.load(f)
        except Exception:
            index_map = {}

    converted_count = 0
    manifest_files = glob.glob(os.path.join(root_dir, "**/*_plan.json"), recursive=True) + glob.glob(os.path.join(root_dir, "**/*_manifest.json"), recursive=True)

    for manifest_path in manifest_files:
        try:
            with open(manifest_path, "r") as f:
                data = json.load(f)

            if isinstance(data, dict) and "tubz" in data and isinstance(data["tubz"], dict):
                tubz_data = data["tubz"]
                bundle_uuid_str = tubz_data.get("uuid", str(uuid.uuid4()))
                tick = tubz_data.get("tick", 1)
                raw_vectors = tubz_data.get("vectors", [])

                # Standardize vector word count
                converted_vectors = []
                for vec in raw_vectors:
                    if len(vec) < U64_PER_VECTOR:
                        vec = vec + [0] * (U64_PER_VECTOR - len(vec))
                    elif len(vec) > U64_PER_VECTOR:
                        vec = vec[:U64_PER_VECTOR]
                    converted_vectors.append(vec)

                if not converted_vectors:
                    converted_vectors = [[0] * U64_PER_VECTOR]

                tubz_filename = f"{bundle_uuid_str}.tubz"
                binary_tubz_path = os.path.join(out_dir, tubz_filename)

                write_tubz(
                    bundle_uuid=bundle_uuid_str,
                    tick=tick,
                    vectors=converted_vectors,
                    out_path=binary_tubz_path,
                )

                # Update manifest
                del data["tubz"]
                data["tubz_file"] = os.path.relpath(binary_tubz_path)
                data["tubz_uuid"] = bundle_uuid_str

                with open(manifest_path, "w") as f:
                    json.dump(data, f, indent=2)

                index_map[bundle_uuid_str] = binary_tubz_path
                converted_count += 1
        except Exception as e:
            print(f"Error migrating {manifest_path}: {e}")

    with open(index_path, "w") as f:
        json.dump(index_map, f, indent=2)

    return converted_count


if __name__ == "__main__":
    count = migrate_manifests()
    print(f"Migration completed. Converted {count} legacy JSON TUBz manifests into binary .tubz files.")
