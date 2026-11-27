"""
SQL expression parser, validator and normaliser.

MetricLens never executes user-typed SQL directly. Every metric expression and
filter is parsed into an AST, validated against a column/function whitelist,
and then re-rendered from the AST. This gives us:

  * safety        - nothing outside the grammar can reach the database
  * normalisation - `a - b` and `-b + a`, `!=` and `<>`, `COALESCE(SUM(x),0)`
                    and `SUM(x)` collapse to one canonical form, so two
                    dashboards that are written differently but mean the same
                    thing are recognised as equivalent
  * features      - aggregates, additive terms and filter predicates are
                    extracted so the divergence engine can explain *what*
                    differs, not just *that* something differs
"""
import re
from collections import Counter


class SQLParseError(ValueError):
    """Raised for malformed or disallowed SQL."""


AGGREGATES = {"SUM", "COUNT", "AVG", "MIN", "MAX"}
SCALARS = {"ROUND", "COALESCE", "ABS", "NULLIF"}
KEYWORDS = {"AND", "OR", "NOT", "IN", "IS", "NULL", "CASE", "WHEN", "THEN", "ELSE",
            "END", "DISTINCT", "BETWEEN", "LIKE"}

_TOKEN_RE = re.compile(
    r"""\s*(?:
        (?P<num>\d+(?:\.\d+)?)
      | (?P<str>'(?:[^']|'')*')
      | (?P<id>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<op><>|!=|<=|>=|=|<|>|\+|-|\*|/|%|\(|\)|,|\.)
    )""",
    re.X,
)

CMP_OPS = {"=", "<>", "!=", "<", ">", "<=", ">="}
FLIP = {"<": ">", ">": "<", "<=": ">=", ">=": "<=", "=": "=", "<>": "<>"}
PREC = {"OR": 1, "AND": 2, "NOT": 3, "cmp": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}


# ───────────────────────── tokenizer ─────────────────────────
def tokenize(text):
    if text is None or not str(text).strip():
        raise SQLParseError("Expression is empty")
    text = str(text)
    if len(text) > 2000:
        raise SQLParseError("Expression is too long (max 2000 characters)")
    pos, out = 0, []
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN_RE.match(text, pos)
        if not m or m.end() == pos:
            bad = text[pos:].lstrip()[:1]
            raise SQLParseError(f"Unexpected character {bad!r} - only expressions are allowed "
                                "(no ';', quotes around identifiers, comments or sub-queries)")
        pos = m.end()
        if m.group("num"):
            out.append(("num", m.group("num")))
        elif m.group("str"):
            out.append(("str", m.group("str")[1:-1].replace("''", "'")))
        elif m.group("id"):
            w = m.group("id")
            out.append(("kw", w.upper()) if w.upper() in KEYWORDS else ("id", w))
        else:
            out.append(("op", m.group("op")))
    return out


# ───────────────────────── parser (Pratt) ─────────────────────────
class _Parser:
    def __init__(self, tokens):
        self.t = tokens
        self.i = 0

    def peek(self, k=0):
        j = self.i + k
        return self.t[j] if j < len(self.t) else ("eof", None)

    def next(self):
        tok = self.peek()
        self.i += 1
        return tok

    def accept(self, kind, val=None):
        tok = self.peek()
        if tok[0] == kind and (val is None or tok[1] == val):
            self.i += 1
            return True
        return False

    def expect(self, kind, val=None):
        if not self.accept(kind, val):
            raise SQLParseError(f"Expected {val or kind} but found {self.peek()[1] or 'end of expression'}")

    def parse(self):
        node = self.expr(0)
        if self.peek()[0] != "eof":
            raise SQLParseError(f"Unexpected token {self.peek()[1]!r}")
        return node

    # --- expressions ---
    def expr(self, minp):
        left = self.prefix()
        while True:
            kind, val = self.peek()
            if kind == "kw" and val in ("AND", "OR"):
                p = PREC[val]
                if p < minp:
                    break
                self.next()
                right = self.expr(p + 1)
                left = (val.lower(), (left, right))
            elif kind == "op" and val in CMP_OPS:
                if PREC["cmp"] < minp:
                    break
                self.next()
                right = self.expr(PREC["cmp"] + 1)
                left = ("bin", "<>" if val == "!=" else val, left, right)
            elif kind == "kw" and val in ("IN", "NOT", "IS", "BETWEEN", "LIKE"):
                if PREC["cmp"] < minp:
                    break
                left = self.postfix_predicate(left)
            elif kind == "op" and val in ("+", "-"):
                if PREC[val] < minp:
                    break
                self.next()
                left = ("bin", val, left, self.expr(PREC[val] + 1))
            elif kind == "op" and val in ("*", "/", "%"):
                if PREC[val] < minp:
                    break
                self.next()
                left = ("bin", val, left, self.expr(PREC[val] + 1))
            else:
                break
        return left

    def postfix_predicate(self, left):
        neg = False
        if self.accept("kw", "NOT"):
            neg = True
            if self.peek() not in (("kw", "IN"), ("kw", "LIKE"), ("kw", "BETWEEN")):
                raise SQLParseError("NOT must be followed by IN, LIKE or BETWEEN here")
        if self.accept("kw", "IN"):
            self.expect("op", "(")
            vals = [self.expr(PREC["cmp"] + 1)]
            while self.accept("op", ","):
                vals.append(self.expr(PREC["cmp"] + 1))
            self.expect("op", ")")
            return ("in", left, tuple(vals), neg)
        if self.accept("kw", "IS"):
            n2 = self.accept("kw", "NOT")
            self.expect("kw", "NULL")
            return ("isnull", left, n2)
        if self.accept("kw", "LIKE"):
            return ("like", left, self.expr(PREC["cmp"] + 1), neg)
        if self.accept("kw", "BETWEEN"):
            lo = self.expr(PREC["+"])
            self.expect("kw", "AND")
            hi = self.expr(PREC["+"])
            return ("between", left, lo, hi, neg)
        raise SQLParseError("Malformed predicate")

    def prefix(self):
        kind, val = self.next()
        if kind == "num":
            return ("num", val)
        if kind == "str":
            return ("str", val)
        if kind == "kw" and val == "NULL":
            return ("null",)
        if kind == "kw" and val == "NOT":
            return ("not", self.expr(PREC["NOT"]))
        if kind == "kw" and val == "CASE":
            return self.case()
        if kind == "op" and val == "-":
            return ("un", "-", self.expr(7))
        if kind == "op" and val == "(":
            inner = self.expr(0)
            self.expect("op", ")")
            return inner
        if kind == "id":
            if self.peek() == ("op", "("):
                return self.func(val)
            name = val
            if self.accept("op", "."):          # table.column -> column
                k2, v2 = self.next()
                if k2 != "id":
                    raise SQLParseError("Expected column name after '.'")
                name = v2
            return ("col", name.lower())
        if kind == "eof":
            raise SQLParseError("Expression ended unexpectedly")
        raise SQLParseError(f"Unexpected token {val!r}")

    def func(self, name):
        up = name.upper()
        if up not in AGGREGATES and up not in SCALARS:
            raise SQLParseError(f"Function {name}() is not allowed. Allowed: "
                                + ", ".join(sorted(AGGREGATES | SCALARS)))
        self.expect("op", "(")
        distinct = self.accept("kw", "DISTINCT")
        args = []
        if self.accept("op", "*"):
            if up != "COUNT":
                raise SQLParseError("'*' is only valid inside COUNT(*)")
            args.append(("star",))
        elif self.peek() != ("op", ")"):
            args.append(self.expr(0))
            while self.accept("op", ","):
                args.append(self.expr(0))
        self.expect("op", ")")
        if distinct and up not in AGGREGATES:
            raise SQLParseError("DISTINCT is only valid inside aggregate functions")
        if not args:
            raise SQLParseError(f"{up}() needs an argument")
        return ("func", up, bool(distinct), tuple(args))

    def case(self):
        whens = []
        while self.accept("kw", "WHEN"):
            c = self.expr(0)
            self.expect("kw", "THEN")
            whens.append((c, self.expr(0)))
        if not whens:
            raise SQLParseError("CASE needs at least one WHEN")
        other = self.expr(0) if self.accept("kw", "ELSE") else None
        self.expect("kw", "END")
        return ("case", tuple(whens), other)


def parse(text):
    return _Parser(tokenize(text)).parse()


# ───────────────────────── tree helpers ─────────────────────────
def walk(node):
    """Yield every node in the tree."""
    yield node
    k = node[0]
    if k == "bin":
        yield from walk(node[2]); yield from walk(node[3])
    elif k in ("and", "or", "sum", "prod"):
        items = node[1]
        for it in items:
            yield from walk(it[1] if k == "sum" else it)
    elif k in ("not", "un"):
        yield from walk(node[-1])
    elif k == "func":
        for a in node[3]:
            yield from walk(a)
    elif k == "in":
        yield from walk(node[1])
        for v in node[2]:
            yield from walk(v)
    elif k == "isnull":
        yield from walk(node[1])
    elif k == "like":
        yield from walk(node[1]); yield from walk(node[2])
    elif k == "between":
        yield from walk(node[1]); yield from walk(node[2]); yield from walk(node[3])
    elif k == "case":
        for c, v in node[1]:
            yield from walk(c); yield from walk(v)
        if node[2] is not None:
            yield from walk(node[2])


def columns_of(node):
    return sorted({n[1] for n in walk(node) if n[0] == "col"})


def has_aggregate(node):
    return any(n[0] == "func" and n[1] in AGGREGATES for n in walk(node))


def validate_expression(text, allowed_columns):
    """Parse + validate a metric expression (must aggregate). Returns AST."""
    ast = parse(text)
    _check_columns(ast, allowed_columns)
    if not has_aggregate(ast):
        raise SQLParseError("A metric expression must contain an aggregate such as SUM(), COUNT() or AVG()")
    for n in walk(ast):                       # no nested aggregates
        if n[0] == "func" and n[1] in AGGREGATES:
            for a in n[3]:
                if has_aggregate(a):
                    raise SQLParseError("Nested aggregate functions are not allowed")
    return ast


def validate_filter(text, allowed_columns):
    if text is None or not str(text).strip():
        return None
    ast = parse(text)
    _check_columns(ast, allowed_columns)
    if has_aggregate(ast):
        raise SQLParseError("Aggregate functions are not allowed in a filter (WHERE) condition")
    return ast


def _check_columns(ast, allowed):
    unknown = [c for c in columns_of(ast) if c not in allowed]
    if unknown:
        raise SQLParseError(f"Unknown column(s): {', '.join(unknown)}. Available: {', '.join(sorted(allowed))}")


# ───────────────────────── rendering ─────────────────────────
def _lit(node):
    if node[0] == "num":
        return node[1]
    if node[0] == "str":
        return "'" + node[1].replace("'", "''") + "'"
    return "NULL"


def render(node, parent=0):
    k = node[0]
    if k in ("num", "str", "null"):
        return _lit(node)
    if k == "star":
        return "*"
    if k == "col":
        return node[1]
    if k == "func":
        inner = ", ".join(render(a) for a in node[3])
        return f"{node[1]}({'DISTINCT ' if node[2] else ''}{inner})"
    if k == "un":
        return "-" + render(node[2], 7)
    if k == "bin":
        op = node[1]
        p = PREC["cmp"] if op in CMP_OPS else PREC[op]
        s = f"{render(node[2], p)} {op} {render(node[3], p + 1)}"
        return f"({s})" if p < parent else s
    if k in ("and", "or"):
        items = node[1]
        p = PREC[k.upper()]
        s = f" {k.upper()} ".join(render(i, p + 1) for i in items)
        return f"({s})" if p < parent else s
    if k == "not":
        return "NOT " + render(node[1], PREC["NOT"] + 1)
    if k == "sum":     # normalised additive chain: positives first, then negatives
        out = ""
        for idx, (sign, t) in enumerate(node[1]):
            r = render(t, 6)
            if idx == 0:
                out = r if sign > 0 else "-" + r
            else:
                out += f" {'+' if sign > 0 else '-'} {r}"
        return f"({out})" if parent > 5 else out
    if k == "prod":
        s = " * ".join(render(i, 7) for i in node[1])
        return f"({s})" if parent > 6 else s
    if k == "in":
        vals = ", ".join(render(v) for v in node[2])
        return f"{render(node[1], 5)} {'NOT ' if node[3] else ''}IN ({vals})"
    if k == "isnull":
        return f"{render(node[1], 5)} IS {'NOT ' if node[2] else ''}NULL"
    if k == "like":
        return f"{render(node[1], 5)} {'NOT ' if node[3] else ''}LIKE {render(node[2], 5)}"
    if k == "between":
        return f"{render(node[1], 5)} {'NOT ' if node[4] else ''}BETWEEN {render(node[2], 5)} AND {render(node[3], 5)}"
    if k == "case":
        s = "CASE " + " ".join(f"WHEN {render(c)} THEN {render(v)}" for c, v in node[1])
        if node[2] is not None:
            s += f" ELSE {render(node[2])}"
        return s + " END"
    raise SQLParseError(f"Cannot render {k}")


# ───────────────────────── normalisation ─────────────────────────
def _is_zero(n):
    try:
        return n[0] == "num" and float(n[1]) == 0.0
    except ValueError:
        return False


def _collect_terms(node, sign, out):
    if node[0] == "bin" and node[1] in ("+", "-"):
        _collect_terms(node[2], sign, out)
        _collect_terms(node[3], sign if node[1] == "+" else -sign, out)
    elif node[0] == "un":
        _collect_terms(node[2], -sign, out)
    else:
        out.append((sign, norm(node)))


def _flatten(node, kind, out):
    if node[0] == "bin" and node[1] == "*" and kind == "prod":
        _flatten(node[2], kind, out); _flatten(node[3], kind, out)
    elif node[0] == kind:
        for i in node[1]:
            _flatten(i, kind, out)
    else:
        out.append(node)


def norm(node):
    """Return a canonical form of the tree (see module docstring)."""
    k = node[0]
    if k in ("num", "str", "null", "star", "col"):
        return node
    if k == "func":
        name, distinct, args = node[1], node[2], node[3]
        if name == "COALESCE" and len(args) == 2 and _is_zero(args[1]):
            return norm(args[0])                      # COALESCE(x,0) is null-handling noise
        if name == "ROUND":
            return norm(args[0])                      # rounding is reported separately
        return ("func", name, distinct, tuple(norm(a) for a in args))
    if k == "un":
        return _norm_sum(node)                       # unary minus -> signed term
    if k == "bin":
        op = node[1]
        if op in ("+", "-"):
            return _norm_sum(node)
        if op == "*":
            items = []
            _flatten(node, "prod", items)
            items = sorted((norm(i) for i in items), key=render)
            return items[0] if len(items) == 1 else ("prod", tuple(items))
        if op == "/" or op == "%":
            return ("bin", op, norm(node[2]), norm(node[3]))
        # comparison
        l, r = norm(node[2]), norm(node[3])
        if l[0] in ("num", "str") and r[0] not in ("num", "str"):
            l, r, op = r, l, FLIP[op]                 # literal always on the right
        if op in ("=", "<>") and render(l) > render(r) and r[0] not in ("num", "str"):
            l, r = r, l
        return ("bin", op, l, r)
    if k in ("and", "or"):
        items = []
        _flatten(node, k, items)
        flat = sorted({render(norm(i)): norm(i) for i in items}.items())
        nodes = tuple(n for _, n in flat)
        return nodes[0] if len(nodes) == 1 else (k, nodes)
    if k == "not":
        inner = norm(node[1])
        if inner[0] == "bin" and inner[1] in ("=", "<>"):
            return ("bin", "<>" if inner[1] == "=" else "=", inner[2], inner[3])
        if inner[0] == "in":
            return ("in", inner[1], inner[2], not inner[3])
        return ("not", inner)
    if k == "in":
        vals = sorted({render(norm(v)): norm(v) for v in node[2]}.items())
        return ("in", norm(node[1]), tuple(v for _, v in vals), node[3])
    if k == "isnull":
        return ("isnull", norm(node[1]), node[2])
    if k == "like":
        return ("like", norm(node[1]), norm(node[2]), node[3])
    if k == "between":
        return ("between", norm(node[1]), norm(node[2]), norm(node[3]), node[4])
    if k == "case":
        return ("case", tuple((norm(c), norm(v)) for c, v in node[1]),
                None if node[2] is None else norm(node[2]))
    return node


def _norm_sum(node):
    terms = []
    _collect_terms(node, 1, terms)
    terms.sort(key=lambda t: (-t[0], render(t[1])))
    if len(terms) == 1:
        s, t = terms[0]
        return t if s > 0 else ("un", "-", t)
    return ("sum", tuple(terms))


# ───────────────────────── feature extraction ─────────────────────────
def aggregates(norm_node):
    """List of (FUNC, distinct, argument-string) for every aggregate call."""
    out = []
    for n in walk(norm_node):
        if n[0] == "func" and n[1] in AGGREGATES:
            out.append((n[1], n[2], ", ".join(render(a) for a in n[3])))
    return out


def additive_terms(norm_node):
    if norm_node[0] == "sum":
        return [(s, render(t)) for s, t in norm_node[1]]
    if norm_node[0] == "un":
        return [(-1, render(norm_node[2]))]
    return [(1, render(norm_node))]


def conjuncts(norm_filter):
    if norm_filter is None:
        return []
    items = norm_filter[1] if norm_filter[0] == "and" else (norm_filter,)
    return [(render(i), columns_of(i)) for i in items]


def uses_round(ast):
    return any(n[0] == "func" and n[1] == "ROUND" for n in walk(ast))


def agg_counter(aggs):
    return Counter(aggs)
