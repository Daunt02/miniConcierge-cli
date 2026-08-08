import xml.etree.ElementTree as ET
from pathlib import Path

def export_dependency_graph(dependencies: dict[str, list[str]], output_path: str = "deps.graphml") -> Path:
    """Exports dependency mappings into a GraphML XML document."""
    out = Path(output_path)
    
    graphml = ET.Element("graphml", xmlns="http://graphml.graphdrawing.org/xmlns")
    graph = ET.SubElement(graphml, "graph", id="G", edgedefault="directed")
    
    nodes = set(dependencies.keys())
    for deps in dependencies.values():
        nodes.update(deps)
        
    for node in sorted(nodes):
        ET.SubElement(graph, "node", id=node)
        
    edge_id = 0
    for source, targets in dependencies.items():
        for target in targets:
            ET.SubElement(graph, "edge", id=f"e{edge_id}", source=source, target=target)
            edge_id += 1
            
    tree = ET.ElementTree(graphml)
    tree.write(out, encoding="utf-8", xml_declaration=True)
    return out

if __name__ == "__main__":
    sample_deps = {
        "miniConcierge": ["miniSLM", "hdc"],
        "miniSLM": ["minibuild"],
        "hdc": ["minibuild"]
    }
    path = export_dependency_graph(sample_deps)
    print(f"Exported dependency graph to {path}")
