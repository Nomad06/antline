"""A small TOML writer for the documents ppl itself writes: config.toml, routing.toml
and harness.toml. Supports strings, ints, floats, booleans, lists of scalars,
lists of lists of scalars, tables (nested dicts) and arrays of tables. A dict
inside a list is written as an inline table. Keys starting with "_" at the
top level are left out (a loaded harness carries its directory as "_dir").
The output is ASCII only. edited changes a file its owner wrote by its own lines."""
import re
import tomllib

from .errors import PplError

_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_SHORT_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n",
                  "\f": "\\f", "\r": "\\r"}


def _string(value):
    out = []
    for char in value:
        code = ord(char)
        if 0xd800 <= code <= 0xdfff:
            # TOML has no such character: its escape would make the file unreadable
            raise PplError("SCHEMA_INVALID",
                           "%s holds bytes that are no text, TOML cannot store it" % ascii(value))
        if char in _SHORT_ESCAPES:
            out.append(_SHORT_ESCAPES[char])
        elif code < 0x20 or code == 0x7f or 0x7f < code <= 0xffff:
            out.append("\\u%04x" % code)
        elif code > 0xffff:
            out.append("\\U%08x" % code)
        else:
            out.append(char)
    return '"%s"' % "".join(out)


def _key(key):
    if not isinstance(key, str):
        raise TypeError("cannot write a %s key as TOML" % type(key).__name__)
    return key if _BARE_KEY_RE.match(key) else _string(key)


def _scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, list):
        return "[" + ", ".join(_scalar(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join("%s = %s" % (_key(k), _scalar(v)) for k, v in value.items()) + "}"
    raise TypeError("cannot write %r as TOML" % (value,))


def _is_table_array(value):
    return isinstance(value, list) and bool(value) and all(isinstance(v, dict) for v in value)


def _table(path, doc, out):
    """Write the table at `path` (a list of keys, empty for the root): its
    plain keys under its header, then its sub-tables, then its arrays of
    tables. The header is written even for an empty table, or the table
    would not survive a round trip."""
    name = ".".join(_key(k) for k in path)
    scalars = [(k, v) for k, v in doc.items() if not isinstance(v, dict) and not _is_table_array(v)]
    if path:
        out.append("[%s]" % name)
    for key, value in scalars:
        out.append("%s = %s" % (_key(key), _scalar(value)))
    if path or scalars:
        out.append("")
    for key, value in doc.items():
        if isinstance(value, dict):
            _table(path + [key], value, out)
    for key, value in doc.items():
        if _is_table_array(value):
            for item in value:
                out.append("[[%s]]" % ".".join(_key(k) for k in path + [key]))
                for k, v in item.items():
                    out.append("%s = %s" % (_key(k), _scalar(v)))
                out.append("")


def dumps(doc):
    out = []
    _table([], {k: v for k, v in doc.items() if not k.startswith("_")}, out)
    return "\n".join(out).rstrip() + "\n"


def _same(a, b):
    """Equal as TOML values, which == is not: it takes true for 1."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[key], b[key]) for key in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    return type(a) is type(b) and a == b


def _statements(lines):
    """[table path, key or None for a header, first line, line after the last] for every
    header and key of a valid TOML file."""
    found, path, first = [], (), 0
    while first < len(lines):
        last = first + 1
        while True:
            try:
                parsed = tomllib.loads("\n".join(lines[first:last]))
                break
            except tomllib.TOMLDecodeError:
                # a value that goes on over the next line
                last += 1
                if last > len(lines):
                    raise
        key = None
        if lines[first].lstrip().startswith("["):
            path = ()
            while parsed:
                name, parsed = next(iter(parsed.items()))
                path += (name,)
                parsed = parsed[0] if isinstance(parsed, list) else parsed
        elif parsed:
            key = next(iter(parsed))
        if key is not None or lines[first].lstrip().startswith("["):
            found.append((path, key, first, last))
        first = last
    return found


def _comment(statement):
    """The comment behind a statement's value, with the blanks before it."""
    for mark in re.finditer(r"[ \t]*#", statement):
        try:
            tomllib.loads(statement[:mark.start()])
            return statement[mark.start():]
        except tomllib.TOMLDecodeError:
            # a # inside the value
            continue
    return ""


def _set_key(lines, path, key, value):
    """Write `key = value` over the key's own lines, or behind its table's last ones when it is
    new. None drops the key. False when the table has no header or the key no line of its own."""
    own = [found for found in _statements(lines) if found[0] == path]
    for _, name, first, last in own:
        if name == key:
            kept = _comment("\n".join(lines[first:last]))
            lines[first:last] = [] if value is None else [
                "%s = %s%s" % (_key(key), _scalar(value), kept)]
            return True
    if not own or value is None:
        return False
    lines.insert(own[-1][3], "%s = %s" % (_key(key), _scalar(value)))
    return True


def _set_table(lines, path, before, table):
    """Write into `lines` what `table`, the table at `path`, holds other than `before`. False
    when a change has no line of its own there."""
    for key in list(before) + [key for key in table if key not in before]:
        old, new, own = before.get(key), table.get(key), path + (key,)
        if key in before and key in table and _same(old, new):
            continue
        if isinstance(old, dict) and isinstance(new, dict) and any(
                found[0][:len(own)] == own for found in _statements(lines)):
            if not _set_table(lines, own, old, new):
                return False
        elif not (path and _set_key(lines, path, key, new)):
            if key in before or not isinstance(new, dict):
                return False
            added = []
            _table(list(own), new, added)
            lines += [""] + added[:-1]
    return True


def edited(text, doc):
    """The TOML file `text` changed to hold `doc` by its own lines: only the keys that differ
    are rewritten, so the comments and the order stay. A change that has no line of its own, a
    top-level key or a table that goes, is written whole by dumps."""
    doc = {key: value for key, value in doc.items() if not key.startswith("_")}
    if not text.strip():
        return dumps(doc)
    lines = text.replace("\r\n", "\n").rstrip("\n").split("\n")
    if _set_table(lines, (), tomllib.loads(text), doc):
        changed = "\n".join(lines) + "\n"
        try:
            if _same(tomllib.loads(changed), doc):
                return changed
        except tomllib.TOMLDecodeError:
            pass
    return dumps(doc)
