"""Mechanical checks for CODING_STANDARDS.md. Run from the repo root by the pre-push hook."""
import ast
import io
import pathlib
import sys
import tokenize

MAX_FUNCTION_LINES = 30 # CODING_STANDARDS.md: functions stay small
MAX_COMMENT_BLOCK_LINES = 2  # code is the source of truth; a longer comment block is a doc that belongs elsewhere
MAX_DOCSTRING_LINES = 2
FALLBACK_ARGS = 2  # dict.get(key, fallback)
ALLOWED_NUMBERS = {0, 1, -1}
ALLOWED_SHORT_NAMES = {"_"}
SKIP_PARTS = {"migrations", "tests", ".venv", "venv", ".git"}
SKIP_FILES = {"settings.py", "manage.py"}  # settings are configuration, not logic: no number or length checks
SELF_DESCRIBING_KEYWORDS = {"max_length", "max_digits", "decimal_places"}  # the keyword names the number

VAGUE_NAMES = {"best", "data", "tmp", "temp", "res", "ret", "val", "info", "stuff", "thing", "foo", "bar", "qs", "cand", "resp", "req"}  # a role name says more; `obj` stays allowed, Django's admin signatures use it

BANNED_NAME_SUFFIXES = ("_re", "_RE")  # name a pattern by what it matches, not by its type: ISO_DURATION_PATTERN
LOGGER_NAMES = {"log", "logger", "logging"}  # an except clause's first statement calls one of these


def source_files():
    for path in sorted(pathlib.Path(".").rglob("*.py")):
        if not SKIP_PARTS & set(path.parts):
            yield path


def constant_assignment_nodes(tree):
    """Nodes inside a module-level NAME = ... assignment (the named constants) or a self-describing keyword."""
    ids = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            ids.update(id(child) for child in ast.walk(node))
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg in SELF_DESCRIBING_KEYWORDS:
            ids.update(id(child) for child in ast.walk(node))
    return ids


def check_logic(path, tree):
    in_constant = constant_assignment_nodes(tree)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            length = node.end_lineno - node.lineno + 1
            if length > MAX_FUNCTION_LINES:
                yield f"{path}:{node.lineno}: function {node.name} is {length} lines (max {MAX_FUNCTION_LINES})"
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
            and node.value not in ALLOWED_NUMBERS
            and id(node) not in in_constant
        ):
            yield f"{path}:{node.lineno}: magic number {node.value}: name it as a constant with a comment"


def bound_names(tree):
    """(name, line) for every variable, argument and caught-exception name the code binds."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.id, node.lineno
        elif isinstance(node, ast.arg):
            yield node.arg, node.lineno
        elif isinstance(node, ast.ExceptHandler) and node.name:
            yield node.name, node.lineno


def check_names(path, tree):
    for name, line in bound_names(tree):
        if len(name) == 1 and name not in ALLOWED_SHORT_NAMES:
            yield f"{path}:{line}: name {name!r} says nothing: name it by its role"
        if name.endswith(BANNED_NAME_SUFFIXES):
            yield f"{path}:{line}: name {name!r} ends in _re: call it a pattern and say what it matches"
        if name in VAGUE_NAMES:
            yield f"{path}:{line}: name {name!r} is vague: name it by its role (for example top_post_by_id)"


def is_log_call(node):
    """True for a statement like log.error(...), logger.warning(...) or logging.exception(...)."""
    call = node.value if isinstance(node, ast.Expr) else None
    func = call.func if isinstance(call, ast.Call) else None
    return isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in LOGGER_NAMES


def check_except_logs(path, tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and not is_log_call(node.body[0]):
            yield f"{path}:{node.lineno}: first statement of an except clause must log the error"


def is_zero(node):
    return isinstance(node, ast.Constant) and node.value == 0 and not isinstance(node.value, bool)


def check_zero_defaults(path, tree):
    """0 as a fallback value (`.get(key, 0)`, `x or 0`) is a magic number: name what none means."""
    for node in ast.walk(tree):
        is_get_default = (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                          and node.func.attr == "get" and len(node.args) == FALLBACK_ARGS and is_zero(node.args[1]))
        is_or_default = isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and is_zero(node.values[-1])
        if is_get_default or is_or_default:
            yield f"{path}:{node.lineno}: 0 used as a fallback value: name it as a constant that says what none means"


def statement_lists(tree):
    for node in ast.walk(tree):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield node, block


def is_empty_return(node):
    """True for `return`, `return None`, `return {}`, `return []` and `return ()`."""
    if not isinstance(node, ast.Return):
        return False
    value = node.value
    is_empty_container = isinstance(value, (ast.Dict, ast.List, ast.Tuple)) and not (getattr(value, "keys", None) or getattr(value, "elts", None))
    return value is None or (isinstance(value, ast.Constant) and value.value is None) or is_empty_container


def check_logged_exits(path, tree):
    """A try starts with a log line, and a `return` of nothing or an empty value is preceded by one."""
    for owner, block in statement_lists(tree):
        if isinstance(owner, ast.Try) and block is owner.body and not is_log_call(block[0]):
            yield f"{path}:{owner.lineno}: first statement of a try must log what is about to run"
        for index, node in enumerate(block):
            if is_empty_return(node) and (index == 0 or not is_log_call(block[index - 1])) and len(block) > 1:
                yield f"{path}:{node.lineno}: log why before returning nothing or an empty value"


def comment_blocks(source):
    """(first_line, length) of each run of consecutive full-line comments."""
    lines = sorted(token.start[0] for token in tokenize.generate_tokens(io.StringIO(source).readline) if token.type == tokenize.COMMENT)
    start = previous = None
    for line in lines:
        if previous is None or line != previous + 1:
            if start is not None:
                yield start, previous - start + 1
            start = line
        previous = line
    if start is not None:
        yield start, previous - start + 1


def docstring_nodes(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(node):
            yield node.body[0]


def check_comments(path, tree, source):
    for start, length in comment_blocks(source):
        if length > MAX_COMMENT_BLOCK_LINES:
            yield f"{path}:{start}: comment block is {length} lines (max {MAX_COMMENT_BLOCK_LINES}): the code should say it"
    for doc in docstring_nodes(tree):
        length = doc.end_lineno - doc.lineno + 1
        if length > MAX_DOCSTRING_LINES:
            yield f"{path}:{doc.lineno}: docstring is {length} lines (max {MAX_DOCSTRING_LINES}): the code should say it"


def check(path):
    source = path.read_text()
    tree = ast.parse(source, filename=str(path))
    if path.name not in SKIP_FILES:
        yield from check_logic(path, tree)
        yield from check_except_logs(path, tree)
        yield from check_zero_defaults(path, tree)
        yield from check_logged_exits(path, tree)
    yield from check_names(path, tree)
    yield from check_comments(path, tree, source)


def main():
    problems = [msg for path in source_files() for msg in check(path)]
    for msg in problems:
        print(f"standards: {msg}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
