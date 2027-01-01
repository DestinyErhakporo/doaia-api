"""Writes docs/python-sdk/reference.mdx from the SDK's source code.

It reads the source with the ast module and never imports the SDK, so it needs nothing beyond
the standard library and runs the same in CI as on a laptop. Method signatures, docstrings,
exception classes and model fields come straight from the code, so this page can't drift from it.

    python3 scripts/generate_sdk_reference.py           write the page
    python3 scripts/generate_sdk_reference.py --check   fail if the page is out of date
"""

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "sdk" / "python" / "src" / "doaia"
OUTPUT = ROOT / "docs" / "python-sdk" / "reference.mdx"

# Public models, in the order they appear on the page. Everything else in models/ is plumbing.
RESPONSE_MODELS = [
    "Workflow", "WorkflowSummary", "WorkflowList", "Run", "RunWithResult",
    "RunResult", "RunList", "RunFailure", "Pagination", "ErrorDetail", "Reference",
]
REQUEST_MODELS = ["WorkflowCreateRequest", "WorkflowUpdateRequest", "RunCreateRequest"]
STEP_FUNCTIONS = ["ref", "ai_generate", "ai_summarize", "data_transform"]
TYPE_NAMES = {"StrictStr": "str", "StrictInt": "int", "StrictBool": "bool", "Timestamp": "datetime"}


def parse(relative: str) -> ast.Module:
    return ast.parse((SRC / relative).read_text(encoding="utf-8"))


def classes(tree: ast.Module) -> dict[str, ast.ClassDef]:
    return {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}


def functions(node: ast.AST) -> dict[str, ast.FunctionDef]:
    body = getattr(node, "body", [])
    return {item.name: item for item in body if isinstance(item, ast.FunctionDef)}


def docstring(node: ast.AST) -> str:
    return (ast.get_docstring(node) or "").strip()  # type: ignore[arg-type]


def aliases() -> dict[str, str]:
    """Type aliases such as WorkflowType, written out so the page shows the real values."""
    found: dict[str, str] = {}
    for module in ("models/workflows.py", "models/runs.py", "resources/workflows.py", "steps.py"):
        for node in parse(module).body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                is_literal = isinstance(node.value, ast.Subscript) and ast.unparse(node.value.value) == "Literal"
                if is_literal or name == "Value":
                    found[name] = ast.unparse(node.value)
    return found


ALIASES = aliases()


def simple_types(text: str) -> str:
    for old, new in {**TYPE_NAMES, **ALIASES}.items():
        text = re.sub(rf"\b{old}\b", new, text)
    return text


def signature(fn: ast.FunctionDef, name: str) -> str:
    args = fn.args
    parts: list[str] = []
    positional = [a for a in args.args if a.arg != "self"]
    defaults = [None] * (len(args.args) - len(args.defaults)) + list(args.defaults)
    defaults = defaults[len(args.args) - len(positional):]
    for arg, default in zip(positional, defaults, strict=True):
        parts.append(param(arg, default))
    if args.kwonlyargs:
        parts.append("*")
        for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True):
            parts.append(param(arg, default))
    returns = f" -> {simple_types(ast.unparse(fn.returns))}" if fn.returns and fn.name != "__init__" else ""
    one_line = f"{name}({', '.join(parts)}){returns}"
    if len(one_line) <= 88:
        return one_line
    body = "".join(f"    {item},\n" for item in parts)
    return f"{name}(\n{body}){returns}"


def param(arg: ast.arg, default: ast.expr | None) -> str:
    text = arg.arg
    if arg.annotation is not None:
        text += f": {simple_types(ast.unparse(arg.annotation))}"
    if default is not None:
        text += f" = {ast.unparse(default)}"
    return text


def check_mdx_safe(text: str, where: str) -> None:
    """MDX reads braces and angle brackets as code, so they must sit inside code spans."""
    plain = re.sub(r"```.*?```", "", text, flags=re.S)
    plain = re.sub(r"`[^`]*`", "", plain)
    for bad in "{}<>":
        if bad in plain:
            raise SystemExit(f"{where}: a '{bad}' outside a code span would break the MDX page.")


def method_section(owner: str, fn: ast.FunctionDef) -> list[str]:
    text = docstring(fn)
    check_mdx_safe(text, f"{owner}.{fn.name} docstring")
    return [
        f"### `{owner}.{fn.name}`",
        "",
        "```python",
        signature(fn, f"{owner}.{fn.name}"),
        "```",
        "",
        text,
        "",
    ]


def public_methods(cls: ast.ClassDef) -> list[ast.FunctionDef]:
    return [fn for name, fn in functions(cls).items() if not name.startswith("_")]


def client_section() -> list[str]:
    cls = classes(parse("client.py"))["DoaiaClient"]
    init = functions(cls)["__init__"]
    text = docstring(cls)
    check_mdx_safe(text, "DoaiaClient docstring")
    lines = ["## DoaiaClient", "", "```python", signature(init, "DoaiaClient"), "```", "", text, ""]
    lines += ["`close()` releases the connection. You can also use the client in a `with` block.", ""]
    return lines


def resource_section(title: str, module: str, class_name: str, owner: str) -> list[str]:
    cls = classes(parse(module))[class_name]
    lines = [f"## {title}", ""]
    for fn in public_methods(cls):
        lines += method_section(owner, fn)
    return lines


def steps_section() -> list[str]:
    funcs = functions(parse("steps.py"))
    lines = ["## Step helpers", "", "These build the plain dictionaries the API expects. You can write steps by hand instead.", ""]
    for name in STEP_FUNCTIONS:
        fn = funcs[name]
        text = docstring(fn)
        check_mdx_safe(text, f"{name} docstring")
        lines += [f"### `{name}`", "", "```python", signature(fn, name), "```", ""]
        if text:
            lines += [text, ""]
    return lines


def join_names(names: list[str]) -> str:
    quoted = [f"`{name}`" for name in names]
    if len(quoted) == 1:
        return f"the attribute {quoted[0]}"
    return "the attributes " + ", ".join(quoted[:-1]) + f" and {quoted[-1]}"


def exceptions_section() -> list[str]:
    tree = parse("errors.py")
    paragraphs = docstring(tree).split("\n\n")
    hierarchy, note = paragraphs[1], paragraphs[2]
    check_mdx_safe(note, "errors.py docstring")
    rows = ["| Exception | Extends | When it is raised |", "| --- | --- | --- |"]
    extras: list[str] = []
    for name, cls in classes(tree).items():
        base = ast.unparse(cls.bases[0]) if cls.bases else ""
        first = docstring(cls).split("\n\n")[0].replace("\n", " ")
        check_mdx_safe(first, f"{name} docstring")
        rows.append(f"| `{name}` | `{base}` | {first} |")
        init = functions(cls).get("__init__")
        attributes: list[str] = []
        if init is not None:
            for node in ast.walk(init):
                if isinstance(node, ast.Assign):
                    for target in node.targets:
                        is_self = isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == "self"
                        if is_self and isinstance(target, ast.Attribute):
                            attributes.append(target.attr)
        if attributes:
            extras.append(f"- `{name}` has {join_names(attributes)}.")
    lines = ["## Exceptions", "", "Every exception the SDK raises on purpose extends `DoaiaError`.", "", "```text"]
    lines += [line.removeprefix("    ") for line in hierarchy.splitlines()] + ["```", "", note.replace("\n", " "), ""]
    lines += rows + [""] + extras + [""]
    return lines


def field_rows(cls: ast.ClassDef) -> list[str]:
    rows = ["| Field | Type | Default |", "| --- | --- | --- |"]
    for item in cls.body:
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            kind = simple_types(ast.unparse(item.annotation)).replace("|", "\\|")
            rows.append(f"| `{item.target.id}` | `{kind}` | {default_text(item.value)} |")
    return rows


def default_text(value: ast.expr | None) -> str:
    if value is None:
        return "required"
    if isinstance(value, ast.Call) and ast.unparse(value.func) == "Field":
        for keyword in value.keywords:
            if keyword.arg == "default":
                return f"`{ast.unparse(keyword.value)}`"
        return "required"
    return f"`{ast.unparse(value)}`"


def models_section() -> list[str]:
    found: dict[str, ast.ClassDef] = {}
    for module in ("models/common.py", "models/workflows.py", "models/runs.py"):
        found.update(classes(parse(module)))
    lines = ["## Models", "", "Responses are checked as they arrive. A field with the wrong type raises a Pydantic `ValidationError`. A field the SDK doesn't know about is kept in `model_extra`.", ""]
    lines += ["### Responses", ""]
    for name in RESPONSE_MODELS:
        lines += model_block(name, found[name])
    lines += ["### Requests", "", "The SDK builds these for you and checks them before sending. They live in `doaia.models`.", ""]
    for name in REQUEST_MODELS:
        lines += model_block(name, found[name])
    return lines


def model_block(name: str, cls: ast.ClassDef) -> list[str]:
    text = docstring(cls)
    check_mdx_safe(text, f"{name} docstring")
    lines = [f"#### `{name}`", ""]
    if text:
        lines += [text, ""]
    return lines + field_rows(cls) + [""]


def build() -> str:
    header = [
        "---",
        'title: "Python SDK reference"',
        'description: "Every public method, helper, exception and model in the doaia package."',
        'keywords: ["python sdk", "reference", "DoaiaClient", "exceptions"]',
        "---",
        "",
        'import PrototypeNote from "/snippets/prototype-note.mdx";',
        "",
        "{/* This page is generated from the SDK source by scripts/generate_sdk_reference.py. Don't edit it by hand. */}",
        "",
        "<PrototypeNote />",
        "",
        "This page lists everything in the `doaia` package that you call or catch. Descriptions come from the code, so they match the version in this repository.",
        "",
    ]
    body: list[str] = []
    body += client_section()
    body += resource_section("Workflows", "resources/workflows.py", "WorkflowsResource", "client.workflows")
    body += resource_section("Runs", "resources/runs.py", "RunsResource", "client.runs")
    body += steps_section()
    body += exceptions_section()
    body += models_section()
    return "\n".join(header + body).rstrip("\n") + "\n"


def main() -> int:
    content = build()
    if "--check" in sys.argv:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        if current != content:
            print(f"{OUTPUT.relative_to(ROOT)} is out of date. Run: python3 scripts/generate_sdk_reference.py")
            return 1
        print("The SDK reference is up to date.")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
