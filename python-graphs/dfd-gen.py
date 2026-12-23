import ast
import json
import re
import traceback
from collections import Counter
from pathlib import Path

import gast
from python_graphs import program_graph
from graphviz import Digraph


PROJECT_DIR = Path(".").resolve()
OUTPUT_DIR = PROJECT_DIR / "dfg-out"

# Only this edge type is treated as a data-flow relationship.
DATA_FLOW_TYPES = {
    "COMPUTED_FROM",
    "LAST_READ",
    "LAST_WRITE",
}

SUPPORTED_SUFFIXES = {".py"}


def clean_text(value, limit=100):
    """Make labels readable and prevent oversized graph nodes."""
    if value is None:
        return ""

    value = str(value)
    value = re.sub(r"\s+", " ", value).strip()

    if len(value) > limit:
        value = value[:limit - 3] + "..."

    return value


def node_label(node, source):
    """Build a readable label from a python-graphs node."""
    ast_node = getattr(node, "ast_node", None)

    if ast_node is not None:
        try:
            standard_node = gast.gast_to_ast(ast_node)

            segment = ast.get_source_segment(source, standard_node)
            if segment:
                return clean_text(segment)

            return clean_text(ast.unparse(standard_node))

        except Exception:
            pass

    for attribute in ("syntax", "ast_value", "instruction"):
        value = getattr(node, attribute, None)

        if value:
            if isinstance(value, str):
                return clean_text(value)

            try:
                return clean_text(ast.unparse(value))
            except Exception:
                return clean_text(value)

    ast_type = getattr(node, "ast_type", None)

    if ast_type:
        return clean_text(ast_type)

    return "Unknown syntax"


def edge_type_name(edge):
    edge_type = getattr(edge, "type", None)

    if hasattr(edge_type, "name"):
        return edge_type.name

    return str(edge_type)


def get_line_number(node):
    ast_node = getattr(node, "ast_node", None)

    if ast_node is not None:
        return getattr(ast_node, "lineno", None)

    return None


def analyze_file(py_file):
    relative_path = py_file.relative_to(PROJECT_DIR)

    print(f"\nAnalyzing: {relative_path}")

    source = py_file.read_text(encoding="utf-8")

    # IMPORTANT: python-graphs expects gast, not the standard ast module.
    tree = gast.parse(source)

    graph = program_graph.get_program_graph(tree)

    nodes = []
    node_lookup = {}

    for node_id, node in graph.nodes.items():
        label = node_label(node, source)

        node_data = {
            "id": str(node_id),
            "label": label,
            "ast_type": clean_text(
                getattr(node, "ast_type", None)
            ),
            "ast_value": clean_text(
                getattr(node, "ast_value", None)
            ),
            "line": get_line_number(node),
        }

        nodes.append(node_data)
        node_lookup[str(node_id)] = node_data

    edges = []

    for edge in graph.edges:
        source_id = str(edge.id1)
        target_id = str(edge.id2)

        edges.append({
            "source": source_id,
            "target": target_id,
            "type": edge_type_name(edge),
            "field_name": clean_text(
                getattr(edge, "field_name", None)
            ),
        })

    edge_counts = Counter(edge["type"] for edge in edges)

    dfg_edges = [
        edge for edge in edges
        if edge["type"] in DATA_FLOW_TYPES
    ]

    # Keep only nodes participating in data-flow relationships.
    used_node_ids = set()

    for edge in dfg_edges:
        used_node_ids.add(edge["source"])
        used_node_ids.add(edge["target"])

    dfg_nodes = [
        node for node in nodes
        if node["id"] in used_node_ids
    ]

    result = {
        "file": str(relative_path),
        "total_nodes": len(nodes),
        "total_edges": len(edges),
        "data_flow_edges": len(dfg_edges),
        "edge_type_counts": dict(edge_counts),
        "nodes": nodes,
        "edges": edges,
        "dfg_nodes": dfg_nodes,
        "dfg_edges": dfg_edges,
    }

    # Create a unique output filename based on the relative path.
    safe_name = str(relative_path).replace("/", "_").replace("\\", "_")
    safe_name = safe_name.replace(".py", "")

    json_path = OUTPUT_DIR / f"{safe_name}.json"
    dot_path = OUTPUT_DIR / f"{safe_name}_dfg.dot"

    json_path.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8"
    )

    # Build a readable Graphviz DFG.
    dot = Digraph(
        name=safe_name,
        format="png",
        engine="dot"
    )

    dot.attr(
        rankdir="LR",
        bgcolor="white",
        pad="0.3",
        nodesep="0.45",
        ranksep="0.8",
        label=f"Data Flow Graph: {relative_path}",
        labelloc="t",
        fontsize="18",
        fontname="Helvetica"
    )

    dot.attr(
        "node",
        shape="box",
        style="rounded,filled",
        fillcolor="#EAF2F8",
        color="#34495E",
        fontname="Helvetica",
        fontsize="10",
        margin="0.12,0.08"
    )

    dot.attr(
        "edge",
        color="#2471A3",
        penwidth="1.5",
        arrowsize="0.8",
        fontname="Helvetica",
        fontsize="9"
    )

    if not dfg_edges:
        dot.node(
            "no_dfg",
            "No LAST_LEXICAL_USE edges found\n"
            "This file may contain no relationships\n"
            "of this type in the generated graph.",
            shape="note",
            fillcolor="#FCF3CF"
        )

    else:
        for node in dfg_nodes:
            graph_id = "node_" + re.sub(
                r"[^a-zA-Z0-9_]", "_", node["id"]
            )

            label = node["label"]

            if node["line"] is not None:
                label = f"Line {node['line']}: {label}"

            dot.node(graph_id, label=label)

        for edge in dfg_edges:
            source_id = "node_" + re.sub(
                r"[^a-zA-Z0-9_]", "_", edge["source"]
            )
            target_id = "node_" + re.sub(
                r"[^a-zA-Z0-9_]", "_", edge["target"]
            )

            dot.edge(source_id, target_id, label=edge["type"].lower().replace("_", " "))

    dot.save(str(dot_path))

    # Render PNG and SVG versions.
    dot.render(
        filename=safe_name + "_dfg",
        directory=str(OUTPUT_DIR),
        format="png",
        cleanup=True
    )

    dot.render(
        filename=safe_name + "_dfg",
        directory=str(OUTPUT_DIR),
        format="svg",
        cleanup=True
    )

    print(f"  Nodes:          {len(nodes)}")
    print(f"  All edges:      {len(edges)}")
    print(f"  DFG edges:      {len(dfg_edges)}")
    print(f"  JSON:           {json_path}")
    print(f"  Graph:          {OUTPUT_DIR / (safe_name + '_dfg.png')}")


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    python_files = sorted(
        path for path in PROJECT_DIR.rglob("*.py")
        if OUTPUT_DIR not in path.parents
        and path.resolve() != Path(__file__).resolve()
        and ".venv" not in path.parts
        and "venv" not in path.parts
        and "__pycache__" not in path.parts
    )

    print("=" * 60)
    print("AUTOMATED PYTHON DATA-FLOW GRAPH EXTRACTION")
    print("=" * 60)
    print(f"Project: {PROJECT_DIR}")
    print(f"Python files found: {len(python_files)}")

    successful = []
    failed = []

    for py_file in python_files:
        try:
            analyze_file(py_file)
            successful.append(str(py_file.relative_to(PROJECT_DIR)))

        except Exception as error:
            relative_path = str(py_file.relative_to(PROJECT_DIR))

            print(f"  ERROR: {type(error).__name__}: {error}")

            failed.append({
                "file": relative_path,
                "error": str(error),
                "traceback": traceback.format_exc()
            })

    summary = {
        "project": str(PROJECT_DIR),
        "total_files": len(python_files),
        "successful": successful,
        "failed": failed,
    }

    summary_path = OUTPUT_DIR / "summary.json"

    summary_path.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8"
    )

    print("\n" + "=" * 60)
    print("EXTRACTION SUMMARY")
    print("=" * 60)
    print(f"Files found:     {len(python_files)}")
    print(f"Successful:      {len(successful)}")
    print(f"Failed:          {len(failed)}")
    print(f"Output folder:   {OUTPUT_DIR}")

    if failed:
        print("\nFailed files:")
        for item in failed:
            print(f"  {item['file']}: {item['error']}")

    print("\nDone.")


if __name__ == "__main__":
    main()
