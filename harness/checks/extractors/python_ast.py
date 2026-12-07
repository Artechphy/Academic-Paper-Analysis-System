#!/usr/bin/env python3
"""Extract supported Python public declarations without importing the project."""

import ast
import json
import sys
from pathlib import Path


def signature(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        returns = " -> " + ast.unparse(node.returns) if node.returns else ""
        prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
        decorators = [ast.unparse(item) for item in node.decorator_list]
        return " ".join(f"@{item}" for item in decorators) + (
            " " if decorators else "") + prefix + "(" + ast.unparse(node.args) + ")" + returns
    if isinstance(node, ast.AnnAssign):
        return ast.unparse(node.annotation) + (" = " + ast.unparse(node.value) if node.value else "")
    return ast.unparse(node.value)


def target_names(node):
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [name for child in node.elts for name in target_names(child)]
    return []


class Extractor:
    def __init__(self, root):
        self.root = root
        self.parsed = {}
        self.unresolved = set()

    def load(self, file):
        if file in self.parsed:
            return self.parsed[file]
        if file.resolve() != file or not file.is_file():
            raise ValueError(f"{file.relative_to(self.root)}: missing or unsafe Python input")
        tree = ast.parse(file.read_bytes(), filename=file.relative_to(self.root).as_posix())
        names, imported, export_list = {}, {}, None
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.setdefault(node.name, []).append(node)
                if node.name == "__getattr__":
                    self.unresolved.add(f"{file.name}: dynamic module __getattr__")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for name in [name for target in targets for name in target_names(target)]:
                    if name == "__all__":
                        try:
                            value = ast.literal_eval(node.value)
                            if (not isinstance(value, (list, tuple)) or any(not isinstance(item, str) for item in value)
                                    or len(value) != len(set(value)) or export_list is not None):
                                raise ValueError("invalid static __all__")
                            export_list = value
                        except (ValueError, TypeError):
                            self.unresolved.add(f"{file.name}: dynamic or invalid __all__")
                    else:
                        names[name] = [node]
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "*":
                        self.unresolved.add(f"{file.name}: wildcard re-export")
                    imported[alias.asname or alias.name] = (node, alias.name, alias.asname == alias.name or node.level > 0)
        for node in ast.walk(tree):
            if isinstance(node, ast.AugAssign) and "__all__" in target_names(node.target):
                self.unresolved.add(f"{file.name}: modified __all__")
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "__all__"):
                self.unresolved.add(f"{file.name}: dynamically mutated __all__")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"exec", "globals", "locals"}:
                self.unresolved.add(f"{file.name}: dynamic namespace access")
        static_all = [node for node in tree.body if isinstance(node, (ast.Assign, ast.AnnAssign))]
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "__all__" and isinstance(node.ctx, (ast.Store, ast.Del)):
                if not any(node in ast.walk(statement) for statement in static_all):
                    self.unresolved.add(f"{file.name}: conditional or dynamic __all__")
        if export_list is None:
            controls = (ast.If, ast.Try, ast.For, ast.While, ast.With, ast.AsyncFor, ast.AsyncWith)
            for statement in tree.body:
                if not isinstance(statement, controls):
                    continue
                if isinstance(statement, ast.If) and ast.unparse(statement.test) in {
                        "TYPE_CHECKING", "typing.TYPE_CHECKING", "__name__ == '__main__'"}:
                    continue
                exports = [node for node in ast.walk(statement)
                           if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Name))
                           and ((not isinstance(node, ast.Name) and not node.name.startswith("_"))
                                or isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
                                and not node.id.startswith("_"))]
                if exports:
                    self.unresolved.add(f"{file.name}: conditional public declarations")
        self.parsed[file] = (names, imported, export_list)
        return self.parsed[file]

    def imported_file(self, file, node):
        module = (node.module or "").split(".") if node.module else []
        if node.level:
            parent = file.parent
            for _ in range(node.level - 1):
                parent = parent.parent
            roots = [parent]
        else:
            roots = [self.root, self.root / "src", file.parent]
        for root in roots:
            stem = root.joinpath(*module)
            for candidate in (stem.with_suffix(".py"), stem / "__init__.py") if module else (stem / "__init__.py",):
                if self.root in candidate.parents and candidate.is_file():
                    return candidate
        return None

    def resolve(self, file, name, visited):
        if (file, name) in visited:
            raise ValueError(f"{file.name}: re-export cycle for {name}")
        names, imports, _ = self.load(file)
        if name in names:
            return names[name]
        if name in imports:
            node, source, _ = imports[name]
            target = self.imported_file(file, node)
            if target:
                return self.resolve(target, source, visited | {(file, name)})
        raise ValueError(f"{file.name}: unresolved public export {name}")

    def describe(self, nodes, name, output):
        decorated = [node for node in nodes if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and any(ast.unparse(item).split(".")[-1] == "overload" for item in node.decorator_list)]
        if decorated:
            output.append({"kind": "function", "public_name": name,
                           "signature": " | ".join(signature(node) for node in decorated)})
            return
        node = nodes[-1]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if ast.unparse(decorator) not in {"property", "staticmethod", "classmethod", name.rsplit(".", 1)[-1]+".setter"}:
                    self.unresolved.add(f"{name}: unsupported decorator {ast.unparse(decorator)}")
            kind, value = "function", signature(node)
        elif isinstance(node, ast.ClassDef):
            if node.decorator_list:
                self.unresolved.add(f"{name}: unsupported class decorator")
            kind = "class"
            value = "(" + ", ".join(ast.unparse(item) for item in [*node.bases, *node.keywords]) + ")"
            members = {}
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                        not child.name.startswith("_") or child.name == "__init__"):
                    members.setdefault(child.name, []).append(child)
                elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name) and not child.target.id.startswith("_"):
                    members[child.target.id] = [child]
            for member, group in sorted(members.items()):
                self.describe(group, f"{name}.{member}", output)
        else:
            kind, value = "variable", signature(node)
            if isinstance(node.value, ast.Call):
                self.unresolved.add(f"{name}: dynamic declaration")
        output.append({"kind": kind, "public_name": name, "signature": value})

    def entry(self, file, prefix, symbols):
        names, imports, exports = self.load(file)
        if exports is None:
            exports = [name for name in names if not name.startswith("_")]
            exports += [name for name, (_, _, public) in imports.items()
                        if public and not name.startswith("_") and name not in names]
        for name in sorted(exports):
            self.describe(self.resolve(file, name, set()), prefix + name, symbols)


def main():
    coverage, symbols, unresolved = [], [], set()
    try:
        request = json.load(sys.stdin)
        root = Path(request["root"]).resolve()
        extractor = Extractor(root)
        unresolved = extractor.unresolved
        for raw in request["inputs"]:
            file = root / raw
            try:
                if not file.is_relative_to(root) or ".." in Path(raw).parts:
                    raise ValueError("Input escapes snapshot")
                prefix = (Path(raw).with_suffix("").as_posix().replace("/", ".") + "."
                          if len(request["inputs"]) > 1 else "")
                extractor.entry(file, prefix, symbols)
                coverage.append(raw)
            except (ValueError, OSError, SyntaxError) as error:
                unresolved.add(str(error))
    except (ValueError, TypeError, KeyError) as error:
        unresolved.add(str(error))
    code = 3 if unresolved or not coverage else 0
    print(json.dumps({"exit": code, "coverage": coverage, "symbols": symbols,
                      "unresolved": sorted(unresolved)}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
