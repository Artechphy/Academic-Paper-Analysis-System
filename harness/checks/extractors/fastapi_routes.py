"""Compare static v2 route declarations and local request fields without importing application code."""
import ast
import json
from pathlib import Path
import sys


def prefix(call):
    return next((ast.literal_eval(k.value) for k in call.keywords if k.arg == "prefix"), "")


def collect(path, parent="", router="router"):
    tree = ast.parse(path.read_bytes())
    imports, routers, schemas = {}, {}, {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app.modules."):
            for name in node.names:
                imports[name.asname or name.name] = (Path("backend", *node.module.split(".")).with_suffix(".py"), name.name)
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "APIRouter":
            routers[ast.unparse(node.targets[0])] = prefix(node.value)
        if isinstance(node, ast.ClassDef):
            schemas[node.name] = [ast.unparse(field) for field in node.body if isinstance(field, ast.AnnAssign)]
    base = parent + routers[router]
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            if ast.unparse(call.func) == router + ".include_router":
                name = ast.unparse(call.args[0])
                source, child = imports.get(name, (path, name))
                yield from collect(source, base + prefix(call), child)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if ast.unparse(decorator.func.value) != router:
                continue
            owner = {"auth": "MOD-AUTH", "tasks": "MOD-TASK", "workspaces": "MOD-SPACE",
                     "issues": "MOD-ISSUE", "reviews": "MOD-REVIEW"}[path.parent.name]
            if owner != request["module"]:
                continue
            method = decorator.func.attr.upper()
            fields = {arg.annotation.id: schemas[arg.annotation.id] for arg in node.args.args
                      if isinstance(arg.annotation, ast.Name) and arg.annotation.id in schemas}
            yield {"kind": "http", "public_name": method + " " + base + ast.literal_eval(decorator.args[0]),
                   "signature": json.dumps([ast.unparse(decorator), ast.unparse(node.args),
                                            ast.unparse(node.returns) if node.returns else "", fields],
                                           sort_keys=True, ensure_ascii=False)}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    try:
        routes = [item for source in request["inputs"] for item in collect(Path(source))]
        # Revisions predating newer modules have no endpoints for those modules.
        before_issues = (request["module"] == "MOD-ISSUE"
                         and request["inputs"] == ["backend/app/api/v2/router.py"]
                         and not Path("backend/app/modules/issues/router.py").exists())
        before_reviews = (request["module"] == "MOD-REVIEW"
                          and request["inputs"] == ["backend/app/api/v2/router.py"]
                          and not Path("backend/app/modules/reviews/router.py").exists())
        if not routes and not (before_issues or before_reviews):
            raise ValueError("No FastAPI routes")
    except (ValueError, OSError, KeyError, SyntaxError, TypeError, IndexError, RecursionError) as error:
        print(json.dumps(dict(exit=3, coverage=[], symbols=[], unresolved=[str(error)])))
        sys.exit(3)
    print(json.dumps(dict(exit=0, coverage=request["inputs"], symbols=routes, unresolved=[])))
