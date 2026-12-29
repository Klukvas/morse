"""Tell heredoc text that is only data from text that may run. When unsure, nothing changes."""

import ast
import os
import re
import shlex
from dataclasses import dataclass, field

# Without any of these words the guard has nothing to find in a body. A folder change counts
# too, because source reads a body into the current shell.
GUARDED = re.compile(
    r"\b(?:git|gh|deploy|ship\.sh|integrate\.sh|cd|chdir|pushd|popd)\b", re.IGNORECASE
)
DELIMITER = re.compile(r"<<(-?)[ \t]*(?:'([\w.-]+)'|\"([\w.-]+)\"|([\w.-]+))(?=[ \t\n;&|()<>]|\Z)")
PLAIN_EXPANSION = re.compile(r"\$\{\w+(?::?-[\w./ -]*)?\}")
DOCUMENT = re.compile(r"\.(?:md|mdx|txt|rst|csv|tsv|log)$|^/dev/null$", re.IGNORECASE)
NOT_A_DOCUMENT = re.compile(
    r"(?:^|/)(?:\.(?:git|husky|claude/(?!worktrees/))|CMakeLists\.txt$)", re.IGNORECASE
)
# Names that a shell or a tool reads or changes by itself.
SPECIAL = re.compile(
    r"_|PATH|IFS|ENV|ZDOTDIR|PAGER|EDITOR|VISUAL|HOME|PWD|OLDPWD|CDPATH|FPATH|NULLCMD|READNULLCMD"
    r"|DIRSTACK|GROUPS|FUNCNAME|S?RANDOM|SECONDS|LINENO|E?UID|E?GID|PPID|SHLVL|HISTCMD|PROMPT\w*|PS\d"
    r"|(?:GIT|GH|PYTHON|BASH|LD|DYLD|XDG|LC|COMP|EPOCH|ZSH)_?\w*"
    r"|path|fpath|cdpath|status|argv|pipestatus|options|commands|aliases|functions|parameters"
)
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
PLAIN_PATH = re.compile(r"/[^$`*?\[\]{}()\\\"'<>|&;~]*")
CHANGES_VARIABLES = re.compile(
    r"\b(?:eval|source|declare|typeset|local|read|mapfile|readarray|getopts|vared|zparseopts)\b"
    r"|(?:^|[\s;&|(])\.\s|\bprintf\s+-v|\bexport\s[^;&|\n]*\$"
)
MAX_VARIABLES = 20
LEADING = {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
LOOPS = {"for", "foreach", "while", "until", "repeat", "select", "function"}
BLOCKS = LEADING | LOOPS | {"case", "fi", "done", "esac", "end", "}"}
BEFORE_FOLDER_CHANGE = BLOCKS | {"time", "command", "builtin", "noglob", "nocorrect", "-p", "]]"}
REDIRECTION = re.compile(r"\d*(?:&>|[<>])[<>&|]*")
FOLDER_CHANGES = {"cd", "chdir", "pushd", "popd"}
MAX_FOLDERS = 16
GH_TEXT = {("pr", "create"), ("pr", "edit"), ("pr", "comment"), ("issue", "create"), ("issue", "comment")}

# Commands that only read, print, or hand text to Git and GitHub.
READS_ONLY = {"cat", "echo", "printf", "ls", "head", "tail", "wc", "grep", "pwd", "true", "cd", "mkdir"}
GIT_TEXT = {"status", "log", "diff", "show", "add", "commit", "push", "rev-parse", "ls-files"}
RUNS_OR_WRITES = ("-O", "-o", "--ou", "--op", "--ext", "--exec", "--rec", "--textconv", "-v")

PYTHON_IMPORTS = {"json", "re", "sys", "pathlib", "collections", "datetime", "textwrap", "csv", "math"}
PYTHON_FROM = {
    "Path", "datetime", "date", "timedelta", "timezone", "Counter", "defaultdict", "deque",
    "dedent", "indent",
}
PYTHON_NAMES_OUT = {
    "exec", "eval", "compile", "getattr", "setattr", "delattr", "globals", "locals", "vars",
    "breakpoint", "input", "help", "type", "object", "super", "classmethod",
}
PYTHON_ATTRIBUTES = set(
    "Path read_text write_text read write readlines splitlines split rsplit partition rpartition"
    " strip lstrip rstrip replace join format startswith endswith lower upper title count index"
    " find rfind isdigit encode decode append extend insert pop remove sort reverse items keys"
    " values get setdefault update add discard clear most_common loads dumps load dump sub"
    " subn search match fullmatch findall finditer compile escape group groups start end span"
    " MULTILINE DOTALL IGNORECASE M S I X VERBOSE exit argv stdin stdout stderr exists is_file"
    " is_dir name stem suffix reader writer writerow writerows DictReader now today isoformat"
    " strftime dedent indent Counter defaultdict datetime date timedelta timezone utc ceil floor"
    " close".split()
)


@dataclass
class Heredoc:
    start: int
    end: int
    body: str
    is_literal: bool


@dataclass
class Command:
    text: str = ""
    heredocs: list = field(default_factory=list)


class Unclear(ValueError):
    """The text uses shell syntax that this small reader does not follow."""


class Reader:
    """Splits shell text into simple commands, substitutions included, and finds real heredocs."""

    def __init__(self, text):
        self.text = text
        self.at = 0
        self.commands = []
        self.stack = [Command()]  # a Command for each open level, '"' for an open quote
        self.pending = []
        self.escape_end = -1

    @property
    def command(self):
        return next(level for level in reversed(self.stack) if level != '"')

    def add(self, length):
        self.command.text += self.text[self.at : self.at + length]
        self.at += length

    def flush(self):
        self.commands.append(self.command)
        self.stack[-1] = Command()

    def read(self):
        while self.at < len(self.text):
            if not self.expansion():
                (self.quoted if self.stack[-1] == '"' else self.plain)()
        if len(self.stack) != 1 or self.pending:
            raise Unclear("unfinished quote, substitution or heredoc")
        self.flush()
        return self.commands

    def expansion(self):
        rest = self.text[self.at : self.at + 3]
        # The last three are zsh forms that can read the value as a pattern.
        if rest[:1] == "`" or rest.startswith(("$((", "$[", "$~", "$=", "$^")):
            raise Unclear("old substitution, arithmetic or zsh expansion")
        if rest[:1] == "\\":
            if rest[1:2] == "\n":
                self.at += 2
            else:
                self.add(2)
                self.escape_end = self.at
        elif rest.startswith("$("):
            self.command.text += "$SUBSTITUTION"
            self.stack.append(Command())
            self.at += 2
        elif rest.startswith("${"):
            found = PLAIN_EXPANSION.match(self.text, self.at)
            if not found:
                raise Unclear("complex expansion")
            self.add(len(found[0]))
        else:
            return False
        return True

    def quoted(self):
        char = self.text[self.at]
        if char == "\n" and self.pending:
            raise Unclear("heredoc starts inside a quote")
        if char == '"':
            self.stack.pop()
        self.add(1)

    def plain(self):
        char = self.text[self.at]
        before = self.text[self.at - 1] if self.at else "\n"
        after = self.text[self.at + 1 : self.at + 2]
        if char == "'":
            self.single_quote(before)
        elif char == '"':
            self.add(1)
            self.stack.append('"')
        elif char == "#" and before in " \t\n;&|()" and self.at != self.escape_end:
            end = self.text.find("\n", self.at)
            self.at = len(self.text) if end < 0 else end
        elif char == "<" and after == "<":
            self.heredoc()
        elif char == "\n":
            self.flush()
            self.at += 1
            self.bodies()
        elif char == "(":
            if after == "(":
                raise Unclear("arithmetic")
            self.command.text += "$SUBSTITUTION"
            self.stack.append(Command())
            self.at += 1
        elif char == ")":
            self.close()
        elif char == ";" or (char in "&|" and before not in "<>" and not (char == "&" and after == ">")):
            self.flush()
            self.at += 1
        else:
            self.add(1)

    def single_quote(self, before):
        end = self.text.find("'", self.at + 1)
        if before == "$" or end < 0:
            raise Unclear("special or unfinished quote")
        if self.pending and "\n" in self.text[self.at : end]:
            raise Unclear("heredoc starts inside a quote")
        self.add(end + 1 - self.at)

    def close(self):
        if len(self.stack) == 1 or self.pending:
            raise Unclear("unexpected end of a substitution")
        self.flush()
        self.stack.pop()
        self.at += 1

    def heredoc(self):
        if self.text.startswith("<<<", self.at):
            self.add(3)
            return
        found = DELIMITER.match(self.text, self.at)
        if not found:
            raise Unclear("unusual heredoc")
        self.pending.append((self.command, len(self.stack), found))
        self.command.text += " "
        self.at = found.end()

    def bodies(self):
        waiting, self.pending = self.pending, []
        for command, depth, found in waiting:
            if depth != len(self.stack):
                raise Unclear("heredoc starts inside a substitution")
            strips_tabs, single, double, bare = found.groups()
            name = single or double or bare
            start, lines = self.at, []
            while True:
                end = self.text.find("\n", self.at)
                line = self.text[self.at :] if end < 0 else self.text[self.at : end]
                self.at = len(self.text) if end < 0 else end + 1
                if (line.lstrip("\t") if strips_tabs else line) == name:
                    break
                if end < 0 or (bare and line.endswith("\\")):
                    raise Unclear("heredoc without a clear end")
                lines.append(line)
            body = "\n".join(lines)
            is_literal = not bare or not re.search(r"\$\(|`", body)
            command.heredocs.append(Heredoc(start, self.at, body, is_literal))


def opens_document(call):
    """True for open() or Path() on one fixed document, or for open() that only reads."""
    first = call.args[0] if call.args else None
    is_fixed = isinstance(first, ast.Constant) and isinstance(first.value, str)
    if is_fixed and is_document(first.value):
        return call.func_name == "open" or len(call.args) == 1
    return call.func_name == "open" and len(call.args) == 1 and not call.keywords


def is_inert_python(source):
    """True if the code starts no program and writes only documents named in the code itself."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    nodes = list(ast.walk(tree))
    calls = [node for node in nodes if isinstance(node, ast.Call)]
    for call in calls:
        call.func_name = getattr(call.func, "id", getattr(call.func, "attr", ""))
    called = {id(call.func) for call in calls}
    attributes = {node.attr for node in nodes if isinstance(node, ast.Attribute)}
    if not attributes <= PYTHON_ATTRIBUTES:
        return False
    is_writing = "write_text" in attributes
    if is_writing and any(isinstance(node, ast.Div) for node in nodes):
        return False
    for node in nodes:
        name = getattr(node, "id", getattr(node, "attr", ""))
        if isinstance(node, ast.Import):
            if any(item.name not in PYTHON_IMPORTS for item in node.names):
                return False
        elif isinstance(node, ast.ImportFrom):
            if node.module not in PYTHON_IMPORTS or any(
                item.name not in PYTHON_FROM or item.asname for item in node.names
            ):
                return False
        elif isinstance(node, ast.Name) and (name in PYTHON_NAMES_OUT or name.startswith("__")):
            return False
        elif type(node).__name__ == "Match":
            return False
        # These may only be called directly, so that every use of them is visible here.
        if name in ("open", "Path", "replace", "write_text") and id(node) not in called:
            return False
    for call in calls:
        # Path.replace takes one argument and renames the file. str.replace takes two.
        is_starred = any(isinstance(argument, ast.Starred) for argument in call.args)
        if call.func_name == "replace" and (is_starred or len(call.args) < 2):
            return False
        if call.func_name == "open" or (call.func_name == "Path" and is_writing):
            if not opens_document(call):
                return False
    return True


def split_redirections(text):
    """Return the words and the files written to, or None for an unusual redirection."""
    parser = shlex.shlex(text, posix=True, punctuation_chars="<>&|")
    parser.whitespace_split = True
    parser.commenters = ""
    tokens, words, files = list(parser), [], []
    while tokens:
        token = tokens.pop(0)
        if not re.fullmatch(r"[<>&|]+", token):
            words.append(token)
            continue
        if not tokens or token not in ("<", "<<<", ">", ">>", ">|", "&>", "&>>", ">&"):
            return None
        target = tokens.pop(0)
        if words and words[-1] in ("0", "1", "2"):
            words.pop()
        if token == ">&" and target not in ("1", "2"):
            return None
        if token.startswith((">", "&>")) and token != ">&":
            files.append(target)
    return words, files


def is_document(path):
    return bool(DOCUMENT.search(path)) and not NOT_A_DOCUMENT.search(path)


def keeps_text_as_data(command):
    """True if this command runs nothing it is given and writes only plain documents."""
    parts = split_redirections(command.text)
    if parts is None or not all(map(is_document, parts[1])):
        return False
    words = parts[0]
    while words and words[0] in LEADING:
        words = words[1:]
    if not words:
        # A lone redirection runs a program in zsh.
        return not command.heredocs and not re.search(r"[<>]", command.text)
    if ASSIGNMENT.match(words[0]):
        return all(ASSIGNMENT.match(w) and not SPECIAL.fullmatch(w.split("=")[0]) for w in words)
    program, *args = words
    if program == "tee":
        return all(a == "-a" or is_document(a) for a in args)
    if program == "gh":
        return tuple(args[:2]) in GH_TEXT
    if re.fullmatch(r"python3?(?:\.\d+)?", program):
        return (
            len(command.heredocs) == 1
            and all(a in ("-", "-I", "-B", "-u", "-E", "-s") for a in args)
            and is_inert_python(command.heredocs[0].body)
        )
    if any(a.startswith(RUNS_OR_WRITES) for a in args):
        return False
    if program == "git":
        while args[:1] == ["-C"]:
            args = args[2:]
        return bool(args) and args[0] in GIT_TEXT
    return program in READS_ONLY and (program == "cat" or not command.heredocs)


def names_guarded(body):
    # The shell joins a word split by quotes or backslashes. Elsewhere \n ends a word.
    joined = re.sub(r"\\\n|[\\'\"]", "", body)
    spaced = re.sub(r"\\[a-z]", " ", body)
    return any(map(GUARDED.search, (body, joined, spaced)))


def without_data(command):
    """Drop the heredoc bodies that cannot run a guarded command. Return the rest unchanged."""
    if "<<" not in command:
        return command
    try:
        commands = Reader(command).read()
        heredocs = [h for c in commands for h in c.heredocs]
        is_all_data = all(keeps_text_as_data(c) for c in commands)
    except ValueError:
        return command
    kept, at = [], 0
    for item in sorted(heredocs, key=lambda h: h.start):
        if names_guarded(item.body) and not (is_all_data and item.is_literal):
            continue
        kept.append(command[at : item.start])
        at = item.end
    return "".join(kept) + command[at:]


def plain_variables(command, segments, separators):
    """Paths set once, before anything else runs: W=/path; cd "$W"."""
    if CHANGES_VARIABLES.search(command) or CHANGES_VARIABLES.search(re.sub(r"[\\'\"]", "", command)):
        return {}
    found, examined = {}, 0
    for segment, separator in zip(segments, separators):
        if separator not in (";", "&&") or examined > MAX_VARIABLES:
            break
        if not segment:
            continue
        # After "cd x &&" an assignment only happens if the folder exists.
        if segment[0] == "cd" and separator == ";" and not any("$" in word for word in segment):
            continue
        if segment[0] == "set" and all(w[0] in "-+" or w == "pipefail" for w in segment[1:] if w):
            continue
        if not all(ASSIGNMENT.match(word) for word in segment):
            break
        for word in segment:
            examined += 1
            if examined > MAX_VARIABLES:
                return found
            name, value = word.split("=", 1)
            if SPECIAL.fullmatch(name) or not PLAIN_PATH.fullmatch(value):
                continue
            mentions = re.findall(rf"(?<![\w$])(?<!\$\{{){name}\b", command)
            has_unquoted_space = " " in value and re.search(rf"(?<!\")\$\{{?{name}\b", command)
            if len(mentions) == 1 and not has_unquoted_space:
                found[name] = value
    return found


def expand(word, variables):
    found = re.fullmatch(r"\$(?:(\w+)|\{(\w+)\})((?:/[^$`]*)?)", word)
    name = found and (found[1] or found[2])
    return variables[name] + found[3] if name in variables else word


def enter(folders, path, variables):
    path = os.path.expanduser(expand(path, variables))
    return tuple(dict.fromkeys((folder / path).resolve() for folder in folders))


def may_precede_folder_change(segment, i):
    before = segment[i - 1]
    return (
        before in BEFORE_FOLDER_CHANGE
        or before.isdigit()
        or bool(ASSIGNMENT.match(before) or REDIRECTION.match(before))
        or (i > 1 and bool(REDIRECTION.fullmatch(segment[i - 2])))
    )


def folder_change(segment):
    """Return a cd in this segment with its arguments, also after then, do or {. Else None."""
    for i, word in enumerate(segment):
        name = word.lstrip("{")
        if name in FOLDER_CHANGES and (i == 0 or may_precede_folder_change(segment, i)):
            rest = segment[i + 1 :]
            return [name] + (rest[:-1] if rest[-1:] == ["}"] else rest)
    return None


def block_words(segment):
    """The keywords this segment starts with, and braces anywhere: zsh allows if [[ x ]] { cd y }."""
    found = {word for word in segment if word in ("{", "}")}
    for word in segment:
        if word.startswith("{"):
            found.add("{")
        if word in BLOCKS:
            found.add(word)
        elif word not in ("time", "-p"):
            break
    return found


def possible_folders(segments, separators, start, variables):
    """For each segment, every folder it may run in, and whether some folder is unknown.

    Only a plain cd outside a block surely moves the rest of the command. Any other folder change
    may or may not hold later, so its folder is added to the earlier ones.
    """
    current, by_segment = (start,), []
    is_lost, is_block, loop_start = False, False, None
    for i, segment in enumerate(segments):
        before = separators[i - 1] if i else ""
        is_function = "()" in before or (separators[max(i - 2, 0) : i] == ["(", ")"] and not segments[i - 1])
        words = block_words(segment)
        is_block |= bool(words or set("()") & set(before))
        if loop_start is None and (LOOPS & words or is_function):
            loop_start = i
        change = folder_change(segment)
        if change:
            path = change[-1]
            moved = enter(current, path, variables)
            is_certain = segment[0] == "cd" and not is_block and before != "||"
            current = moved if is_certain else tuple(dict.fromkeys(current + moved))
            is_relative = not expand(path, variables).startswith(("/", "~"))
            is_lost |= change[0] == "popd" or (loop_start is not None and is_relative)
            is_lost |= len(current) > MAX_FOLDERS
            current = current[:MAX_FOLDERS]
        by_segment.append(current)
    if loop_start is not None:
        # The next round, or a later call, starts where the last one ended.
        by_segment[loop_start:] = [current] * (len(segments) - loop_start)
    return by_segment, is_lost
