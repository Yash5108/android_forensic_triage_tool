#!/usr/bin/env python3
"""
graphify_code.py — builds a code-structure graph of the real SAKSHYA package.

Scope (deliberately excluded, per request — these are not the working code):
    - tests/                       (unit/integration test suite)
    - fixtures/                    (sample/demo case data)
    - New folder/                  (scratch notes)
    - top-level verify_*.py / validate_*.py / benchmark_*.py / generate_*.py
      (one-off manual verification & demo-data scripts, not part of the package)

In scope: every real module under sakshya/ — the package that actually ships
and runs (acquisition, analyze, collab, enrich, entities, fusion, recovery,
report, triage, plus the top-level cli/config/models/hashing/etc.).

Produces two graphs, written as JSON matching {nodes, edges} so they can be
dropped straight into graph3d.html:

    1. module_graph  — one node per .py module, edges = "imports"
    2. call_graph    — one node per top-level function/method, edges = "calls"
                       (only calls that resolve to another function *defined
                       in this package* are kept — stdlib/third-party calls
                       are not graphed, since they add noise, not structure)

Both graphs are grouped by subpackage (acquisition, analyze, report, ...) so
the visualizer can color/cluster nodes by architectural layer.
"""
import ast
import json
import os
import sys
from collections import defaultdict

PKG_ROOT = "sakshya"
EXCLUDE_DIR_NAMES = {"tests", "fixtures", "New folder", "__pycache__", ".git"}
EXCLUDE_TOP_LEVEL_PREFIXES = ("verify_", "validate_", "benchmark_", "generate_")

LAYER_ORDER = [
    "root", "acquisition", "analyze", "collab", "enrich",
    "entities", "fusion", "recovery", "report", "triage",
]


def module_name_for(path, repo_root):
    rel = os.path.relpath(path, repo_root)
    rel = rel[:-3] if rel.endswith(".py") else rel
    return rel.replace(os.sep, ".")


def layer_for(mod_name):
    parts = mod_name.split(".")
    if len(parts) >= 2:
        return parts[1]
    return "root"


def collect_modules(repo_root):
    modules = {}
    pkg_path = os.path.join(repo_root, PKG_ROOT)
    for dirpath, dirnames, filenames in os.walk(pkg_path):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIR_NAMES]
        for fn in filenames:
            if not fn.endswith(".py"):
                continue
            full = os.path.join(dirpath, fn)
            mod = module_name_for(full, repo_root)
            with open(full, "r", encoding="utf-8-sig", errors="replace") as fh:
                src = fh.read()
            try:
                tree = ast.parse(src, filename=full)
            except SyntaxError as e:
                print(f"  ! skipping unparsable file {full}: {e}", file=sys.stderr)
                continue
            modules[mod] = {"path": full, "tree": tree, "src": src}
    return modules


def build_module_graph(modules):
    """Nodes = modules. Edges = import relationships (within the package only)."""
    mod_names = set(modules.keys())
    nodes = {}
    edges = []
    fanin = defaultdict(int)
    fanout = defaultdict(int)

    for mod, info in modules.items():
        layer = layer_for(mod)
        loc = info["src"].count("\n") + 1
        n_funcs = sum(1 for n in ast.walk(info["tree"]) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)))
        n_classes = sum(1 for n in ast.walk(info["tree"]) if isinstance(n, ast.ClassDef))
        nodes[mod] = {
            "id": mod, "label": mod.replace("sakshya.", ""), "layer": layer,
            "loc": loc, "functions": n_funcs, "classes": n_classes,
            "fan_in": 0, "fan_out": 0,
        }

    for mod, info in modules.items():
        targets = set()
        for node in ast.walk(info["tree"]):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    targets.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module is None:
                    continue
                if node.level and node.level > 0:
                    # relative import — resolve against current package path
                    pkg_parts = mod.split(".")[:-1]
                    base = pkg_parts[: len(pkg_parts) - (node.level - 1)] if node.level > 1 else pkg_parts
                    resolved = ".".join(base + node.module.split(".")) if node.module else ".".join(base)
                    targets.add(resolved)
                else:
                    targets.add(node.module)

        for t in targets:
            # match either exact module or a package prefix (e.g. sakshya.analyze -> pick submodules)
            direct = t if t in mod_names else None
            if direct is None:
                # try matching any module that starts with this dotted path
                candidates = [m for m in mod_names if m == t or m.startswith(t + ".")]
                if len(candidates) == 1:
                    direct = candidates[0]
            if direct and direct != mod:
                edges.append({"source": mod, "target": direct, "weight": 1, "kind": "import"})
                fanout[mod] += 1
                fanin[direct] += 1

    for mod in nodes:
        nodes[mod]["fan_in"] = fanin[mod]
        nodes[mod]["fan_out"] = fanout[mod]

    return {"nodes": list(nodes.values()), "edges": edges}


# Attribute calls (obj.name()) can't be type-resolved statically, so a call to
# dict.get() or list.append() looks identical to a call to some class's own
# .get()/.append() method. Names this generic are almost always the builtin,
# not an internal method — excluding them removes noise, not signal.
GENERIC_METHOD_NAMES = {
    "get", "add", "append", "extend", "update", "remove", "pop", "popitem",
    "keys", "values", "items", "join", "split", "rsplit", "strip", "lstrip",
    "rstrip", "replace", "format", "encode", "decode", "read", "write",
    "close", "sort", "copy", "load", "loads", "dump", "dumps", "index",
    "count", "find", "rfind", "startswith", "endswith", "lower", "upper",
    "match", "search", "sub", "group", "groups", "seek", "tell", "flush",
    "run", "execute", "send", "recv", "acquire", "release", "wait",
    "__init__", "__enter__", "__exit__", "__repr__", "__str__",
}


def build_call_graph(modules):
    """Nodes = qualified function/method defs. Edges = calls resolved to another
    function defined in this package (best-effort, static, no type inference)."""
    func_index = {}       # simple_name -> list of qualified ids (may be ambiguous)
    func_nodes = {}       # qualified id -> node dict
    func_module = {}      # qualified id -> module

    class FuncCollector(ast.NodeVisitor):
        def __init__(self, mod):
            self.mod = mod
            self.stack = []

        def visit_ClassDef(self, node):
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        def _add(self, node):
            qual = ".".join([self.mod] + self.stack + [node.name])
            func_nodes[qual] = {
                "id": qual, "label": (self.stack[-1] + "." if self.stack else "") + node.name,
                "module": self.mod, "layer": layer_for(self.mod),
                "args": len(node.args.args), "calls_out": 0, "calls_in": 0,
            }
            func_module[qual] = self.mod
            func_index.setdefault(node.name, []).append(qual)
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        def visit_FunctionDef(self, node):
            self._add(node)

        def visit_AsyncFunctionDef(self, node):
            self._add(node)

    for mod, info in modules.items():
        FuncCollector(mod).visit(info["tree"])

    edges = []
    edge_seen = set()

    class CallCollector(ast.NodeVisitor):
        def __init__(self, mod):
            self.mod = mod
            self.scope_stack = []

        def _current_scope(self):
            if not self.scope_stack:
                return None
            return ".".join([self.mod] + self.scope_stack)

        def visit_ClassDef(self, node):
            self.scope_stack.append(node.name)
            self.generic_visit(node)
            self.scope_stack.pop()

        def _enter_func(self, node):
            self.scope_stack.append(node.name)
            self.generic_visit(node)
            self.scope_stack.pop()

        def visit_FunctionDef(self, node):
            self._enter_func(node)

        def visit_AsyncFunctionDef(self, node):
            self._enter_func(node)

        def visit_Call(self, node):
            caller = self._current_scope()
            name = None
            is_attr_call = isinstance(node.func, ast.Attribute)
            if isinstance(node.func, ast.Name):
                name = node.func.id
            elif is_attr_call:
                name = node.func.attr
                if name in GENERIC_METHOD_NAMES:
                    name = None  # too ambiguous without type info — drop it
            if caller and name and name in func_index:
                candidates = func_index[name]
                # prefer a same-module match to reduce false positives from common names
                same_mod = [c for c in candidates if func_module[c] == self.mod]
                targets = same_mod if same_mod else candidates
                if len(targets) <= 3:  # skip very generic/ambiguous names (e.g. "run", "get")
                    for callee in targets:
                        if callee == caller:
                            continue
                        key = (caller, callee)
                        if key not in edge_seen:
                            edge_seen.add(key)
                            edges.append({"source": caller, "target": callee, "weight": 1, "kind": "call"})
            self.generic_visit(node)

    for mod, info in modules.items():
        CallCollector(mod).visit(info["tree"])

    calls_out = defaultdict(int)
    calls_in = defaultdict(int)
    for e in edges:
        calls_out[e["source"]] += 1
        calls_in[e["target"]] += 1
    for qid, n in func_nodes.items():
        n["calls_out"] = calls_out[qid]
        n["calls_in"] = calls_in[qid]

    # Trim to functions that actually participate in at least one edge —
    # an isolated leaf function adds clutter without showing "interconnection".
    connected = {e["source"] for e in edges} | {e["target"] for e in edges}
    nodes = [n for qid, n in func_nodes.items() if qid in connected]

    return {"nodes": nodes, "edges": edges}


def main():
    repo_root = sys.argv[1] if len(sys.argv) > 1 else "."
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "."

    print(f"Scanning real package source under {os.path.join(repo_root, PKG_ROOT)} ...")
    modules = collect_modules(repo_root)
    print(f"  -> {len(modules)} modules parsed (tests/fixtures/demo scripts excluded)")

    module_graph = build_module_graph(modules)
    module_graph["graph_type"] = "Module Import Graph"
    module_graph["nodes_count"] = len(module_graph["nodes"])
    module_graph["edges_count"] = len(module_graph["edges"])
    print(f"  module_graph: {module_graph['nodes_count']} nodes / {module_graph['edges_count']} edges")

    call_graph = build_call_graph(modules)
    call_graph["graph_type"] = "Function Call Graph"
    call_graph["nodes_count"] = len(call_graph["nodes"])
    call_graph["edges_count"] = len(call_graph["edges"])
    print(f"  call_graph:   {call_graph['nodes_count']} nodes / {call_graph['edges_count']} edges")

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "code_module_graph.json"), "w", encoding="utf-8") as fh:
        json.dump(module_graph, fh, indent=2)
    with open(os.path.join(out_dir, "code_call_graph.json"), "w", encoding="utf-8") as fh:
        json.dump(call_graph, fh, indent=2)

    print(f"Wrote {out_dir}/code_module_graph.json and {out_dir}/code_call_graph.json")


if __name__ == "__main__":
    main()
