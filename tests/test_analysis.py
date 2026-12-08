from app.analysis.ast_context import extract_functions
from app.analysis.context import build_contexts
from app.analysis.diff_parser import parse_diff


def diff(*lines):
    return "\n".join(lines) + "\n"


def C(s=""):          # a diff context line: one leading space
    return " " + s


AUTH_SRC = "\n".join([
    "import hashlib",                                              # 1
    "", "",                                                        # 2-3
    "def hash_password(password):",                                # 4
    "    return hashlib.md5(password.encode()).hexdigest()",       # 5
    "", "",                                                        # 6-7
    "class UserStore:",                                            # 8
    "    def __init__(self):",                                     # 9
    "        self.users = {}",                                     # 10
    "",                                                            # 11
    "    def add(self, name, password):",                          # 12
    "        self.users[name] = hash_password(password)",          # 13
    "",                                                            # 14
    "    def check(self, name, password):",                        # 15
    "        return self.users.get(name) == hash_password(password)",  # 16
]) + "\n"

AUTH_DIFF = diff(
    "diff --git a/auth.py b/auth.py",
    "index 1111111..2222222 100644",
    "--- a/auth.py",
    "+++ b/auth.py",
    "@@ -2,7 +2,7 @@ import hashlib",
    C(), C(), C("def hash_password(password):"),
    "-    return hashlib.sha256(password.encode()).hexdigest()",
    "+    return hashlib.md5(password.encode()).hexdigest()",
    C(), C(), C("class UserStore:"),
    "@@ -10,7 +10,7 @@ class UserStore:",
    C("        self.users = {}"),
    C(),
    C("    def add(self, name, password):"),
    "-        self.users[name] = password",
    "+        self.users[name] = hash_password(password)",
    C(),
    C("    def check(self, name, password):"),
    C("        return self.users.get(name) == hash_password(password)"),
)

README_DIFF = diff(
    "diff --git a/README.md b/README.md",
    "index 3333333..4444444 100644",
    "--- a/README.md",
    "+++ b/README.md",
    "@@ -1,2 +1,2 @@",
    C("# Title"),
    "-old",
    "+new",
)

DELETED_DIFF = diff(
    "diff --git a/old.py b/old.py",
    "deleted file mode 100644",
    "index 5555555..0000000",
    "--- a/old.py",
    "+++ /dev/null",
    "@@ -1,2 +0,0 @@",
    "-x = 1",
    "-y = 2",
)

ADDED_DIFF = diff(
    "diff --git a/new.py b/new.py",
    "new file mode 100644",
    "index 0000000..6666666",
    "--- /dev/null",
    "+++ b/new.py",
    "@@ -0,0 +1,3 @@",
    "+a = 1",
    "+b = 2",
    "+c = 3",
)

REMOVAL_DIFF = diff(
    "diff --git a/v.py b/v.py",
    "index 1111111..2222222 100644",
    "--- a/v.py",
    "+++ b/v.py",
    "@@ -1,4 +1,2 @@",
    C("def check(x):"),
    "-    if x is None:",
    "-        raise ValueError",
    C("    return x"),
)


# ---- diff parsing ----
def test_changed_lines_are_new_side_numbers():
    files = parse_diff(AUTH_DIFF)
    assert [f.path for f in files] == ["auth.py"]
    assert files[0].changed_lines == [5, 13]
    assert files[0].status == "modified"


def test_non_python_and_deleted_files_skipped():
    assert parse_diff(README_DIFF) == []
    assert parse_diff(DELETED_DIFF) == []


def test_added_file_status_and_lines():
    f = parse_diff(ADDED_DIFF)[0]
    assert f.status == "added" and f.changed_lines == [1, 2, 3]


def test_deletion_only_change_points_at_enclosing_function():
    assert parse_diff(REMOVAL_DIFF)[0].changed_lines == [1]


# ---- AST extraction ----
def test_only_touched_functions_are_extracted():
    funcs, module_level = extract_functions(AUTH_SRC, [5, 13])
    assert [f.name for f in funcs] == ["hash_password", "UserStore.add"]
    assert module_level == []
    assert funcs[0].changed_lines == [5] and "md5" in funcs[0].code


def test_module_level_change_is_reported():
    funcs, module_level = extract_functions(AUTH_SRC, [1])
    assert funcs == [] and module_level == [1]


def test_innermost_function_wins():
    src = "def outer():\n    def inner():\n        return 1\n    return inner\n"
    funcs, _ = extract_functions(src, [3])
    assert [f.name for f in funcs] == ["outer.inner"]


def test_decorator_change_counts_as_function_change():
    src = '@app.route("/x")\ndef handler():\n    return 1\n'
    funcs, _ = extract_functions(src, [1])
    assert [f.name for f in funcs] == ["handler"]


# ---- full context building ----
def test_build_contexts_end_to_end():
    ctxs = build_contexts(AUTH_DIFF, lambda path: AUTH_SRC)
    assert len(ctxs) == 1
    assert [f.name for f in ctxs[0].functions] == ["hash_password", "UserStore.add"]


def test_missing_file_falls_back_to_hunks():
    ctx = build_contexts(AUTH_DIFF, lambda path: None)[0]
    assert ctx.functions == [] and "not found" in ctx.note and ctx.fallback_snippet


def test_syntax_error_falls_back_to_hunks():
    ctx = build_contexts(AUTH_DIFF, lambda path: "def broken(:\n")[0]
    assert "syntax error" in ctx.note and ctx.fallback_snippet


def test_huge_file_is_skipped():
    ctx = build_contexts(AUTH_DIFF, lambda path: "x = 1\n" * 100_000)[0]
    assert "too large" in ctx.note and ctx.functions == []


def test_eof_newline_only_change_is_ignored():
    d = diff(
        "diff --git a/t.py b/t.py",
        "--- a/t.py",
        "+++ b/t.py",
        "@@ -1,2 +1,5 @@",
        C("def a():"),
        "-    return 1",
        "\\ No newline at end of file",
        "+    return 1",
        "+",
        "+def b():",
        "+    return 2",
    )
    assert parse_diff(d)[0].changed_lines == [4, 5]