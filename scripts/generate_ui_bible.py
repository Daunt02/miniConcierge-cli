"""UI Bible Generator (Item 19).

Scans frontend components directory and extracts metadata to build the UI Bible.
"""
from __future__ import annotations
import os
import re

def generate_ui_bible(components_dir: str, output_path: str) -> None:
    """Scans all Vue components and writes a structured Markdown UI Bible."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    bible_content = [
        "# miniConcierge UI Bible",
        "Generated Automatically from frontend source tree.",
        "",
        "## Component Catalog",
        ""
    ]
    
    if not os.path.exists(components_dir):
        bible_content.append("No frontend components directory found.")
    else:
        for file in sorted(os.listdir(components_dir)):
            if file.endswith(".vue"):
                file_path = os.path.join(components_dir, file)
                bible_content.append(f"### {file}")
                bible_content.append(f"- **Path:** [components/{file}](file:///{file_path.replace(os.sep, '/')})")
                
                with open(file_path, "r", encoding="utf-8") as f:
                    content = f.read()
                    
                # Basic parsing for props, events, and templates
                props = re.findall(r"const\s+(\w+)\s*=\s*defineProps", content)
                events = re.findall(r"const\s+(\w+)\s*=\s*defineEmits", content)
                
                bible_content.append("- **Properties:** " + (", ".join(props) if props else "None"))
                bible_content.append("- **Emitted Events:** " + (", ".join(events) if events else "None"))
                bible_content.append("")
                
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(bible_content))

if __name__ == "__main__":
    generate_ui_bible("frontend/src/components", "docs/ui_bible/v2.40.0-full-hardening.md")
