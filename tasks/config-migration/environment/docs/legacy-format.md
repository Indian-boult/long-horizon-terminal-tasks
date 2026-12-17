# Legacy service configuration format (svcconf INI dialect)

This is the format of every file under `/app/legacy`. It describes how a service file is read and how it
resolves to a final set of typed values for a deployment context. The key names, their types and the
deprecated names are listed in `key-catalog.md`.

A deployment context is either the base context (no environment) or one of the three environments
`development`, `staging` and `production`.

## 1. Files and lines

1. Files are UTF-8. A file may start with a UTF-8 byte order mark (U+FEFF); it is ignored.
2. Lines end with LF or CRLF. A CR that is part of a CRLF line ending is not part of the line.
3. Continuation: if a line, after removing trailing spaces and tabs, ends with a backslash, the backslash is
   removed and the next line, with its leading spaces and tabs removed, is appended directly (no separator
   is inserted). This repeats while the joined line still ends with a backslash. Joining happens before any
   other processing in this section. Text before the backslash keeps its spaces, so `a, \` followed by
   `    b` becomes `a, b`.
4. After joining, leading and trailing spaces and tabs of each line are ignored.
5. Empty lines are ignored. A line whose first character is `#` or `;` is a comment and is ignored.

## 2. Line kinds

Every other line is one of the following.

### 2.1 Section header

```
[name]
[name@env]
[upstream "upstream-name"]
[upstream "upstream-name"@env]
```

- `name` and `env` are case-insensitive (`[HTTP@Production]` is the same as `[http@production]`).
  Spaces and tabs directly after `[` and directly before `]` are allowed and ignored. The word `upstream`
  (also case-insensitive) and the quoted name are separated by one or more spaces.
- `env` must be `development`, `staging` or `production`. A header with `@env` opens an override section
  for that environment. A header without `@env` opens a base section.
- `upstream-name` is case-sensitive and consists of letters, digits, `-` and `_`.
- An inline comment (section 2.6) may follow the closing `]`.

### 2.2 Include directives

```
%include relative/path.ini
%include? relative/path.ini
```

- The path is relative to the directory of the file that contains the directive (not to the current
  working directory, and not to the top-level service file). It may contain `..`. An inline comment may
  follow the path.
- `%include?` is an optional include. If no file exists at the path, the directive is ignored. If the
  file exists, `%include?` behaves exactly like `%include`. A missing file named by a plain `%include` is
  an error.
- The included file is processed in place, at the position of the directive, as if its lines were written
  there, with one exception: the included file starts with no current section, and after it ends the
  current section of the including file is the same as it was before the directive.
- Every include directive is expanded, also when the same file was already included earlier, directly
  or through another file. There are no include guards. Including a file a second time therefore applies
  its entries a second time, at the position of the second directive. An include cycle is an error.
- Includes nest to any depth. The resulting order of all entries (assignments and `%unset` directives),
  with every include directive replaced by the entries of the file it names, is called the expansion
  order.

### 2.3 Assignment

```
key = value
key += value
```

- `key` consists of letters, digits and `_` and is case-insensitive (`Port` and `port` are the same key).
- Spaces and tabs around `=` and `+=` are optional and ignored.
- An assignment must appear inside a section. It belongs to the current section.
- `=` sets the key. `+=` appends to a key of type `list` (see section 4); it is an error for other types.
  If a list key has no value yet in the context, `+=` behaves like `=`.

### 2.4 Unset directive

```
%unset key
```

- `%unset` must appear inside a section. `key` names a key of the current section and follows the same
  rules as the key of an assignment: it is case-insensitive, and a deprecated name stands for its
  replacement (`key-catalog.md`), so `%unset keepalive` in an `[http]` section unsets `keep_alive`. An
  inline comment may follow the key.
- Like an assignment, the directive is an entry of the current section (base or override) and takes its
  place in the order of section 6. When it is reached, the key loses its value in that context. The key
  then has no value until a later assignment sets it again, so a later `+=` on a list key starts a new
  list.
- Unsetting a key that has no value has no effect.

### 2.5 Environment inheritance

```
%environment staging inherits production
```

- Declares that the first environment inherits from the second. Both names are environments
  (`development`, `staging`, `production`, case-insensitive) and they differ. An inline comment may
  follow.
- A declaration applies to the whole service, wherever it appears: in the service file or in any file it
  includes, before or after the sections it affects, inside or outside a section. It does not change the
  current section.
- An environment inherits from at most one other environment. Repeating the same declaration is allowed.
  Declaring two different parents for one environment, or a cycle, is an error.
- Inheritance is transitive. The chain of an environment is its ancestors, starting with the most distant
  one, followed by the environment itself. With `development inherits staging` and
  `staging inherits production`, the chain of `development` is `production`, `staging`, `development`;
  the chain of `staging` is `production`, `staging`; the chain of `production` is `production` alone.
  An environment that inherits from nothing has a chain of one.
- Inheritance only decides which override sections an environment uses (section 6). The base context is
  not affected.

### 2.6 Inline comments

In a section header, a directive (`%include`, `%include?`, `%unset`, `%environment`) or an unquoted value,
a `#` or `;` that is directly preceded by a space or a tab in the line starts a comment that runs to the
end of the line. The comment and the whitespace before it are removed. A `#` or `;` that is not preceded
by whitespace is ordinary text: in
`url = https://h.example/a#top` the `#top` is part of the value, and `tags = a;b` is the single item `a;b`.
The blank after the operator counts, so `key = # note` assigns the empty value while `key =#x` assigns
`#x`. Inside quotes (section 3) `#` and `;` never start a comment.

## 3. Values

The value is the text after `=` or `+=`, with leading and trailing spaces and tabs removed.

1. **Unquoted.** If the value does not start with `"` or `'`, it ends at the first inline comment (if any)
   and trailing whitespace is removed. Quote characters later in an unquoted value are ordinary text.
2. **Double-quoted.** If the value starts with `"`, it runs to the next `"` that is not escaped by a
   backslash. Inside, `\"` is `"`, `\\` is `\`, `\n` is a line feed and `\t` is a tab; a backslash before
   any other character is kept together with that character. After the closing quote only whitespace and an
   optional comment (starting with `#` or `;`) may follow. Interpolation (section 5) applies to the
   unescaped text.
3. **Single-quoted.** If the value starts with `'`, it runs to the next `'`. The text between the quotes is
   used literally: no escapes and no interpolation. After the closing quote only whitespace and an optional
   comment may follow.
4. An empty value (`key =`) is the empty string. For a list key it is the empty list.

## 4. Typed values

Each key has a type listed in `key-catalog.md`. After interpolation (section 5) the text is converted:

| Type | Accepted text | Result |
|---|---|---|
| `string` | anything | the text |
| `int` | optional sign, decimal digits, optional single `_` between digits (`10_000`) | integer |
| `bool` | `true`, `false`, `yes`, `no`, `on`, `off`, `1`, `0` in any letter case | boolean |
| `enum` | one of the listed values in any letter case | the value in lower case |
| `duration` | see below | integer number of milliseconds |
| `size` | see below | integer number of bytes |
| `list` | comma-separated items | list of strings |

- **duration**: either a bare unsigned integer, which means seconds (`45` is 45000 ms), or a sequence of one
  or more `<number><unit>` parts with no spaces, where `<number>` is digits with an optional decimal
  fraction and `<unit>` is `ms`, `s`, `m` (minutes), `h` or `d` (days, 24 h). The parts are added:
  `1h30m` is 5400000 ms, `1.5s` is 1500 ms, `250ms` is 250 ms. Units are lower case.
- **size**: an unsigned number with an optional decimal fraction, optional spaces, and an optional unit.
  `B` or no unit means bytes. `KB`, `MB`, `GB` are powers of 1000 (1 KB = 1000 bytes). `KiB`, `MiB`, `GiB`
  are powers of 1024 (1 KiB = 1024 bytes). Units are case-sensitive. `1.5GiB` is 1610612736 bytes and
  `0.5MB` is 500000 bytes.
- **Exact values and rounding** (duration and size): the result is computed exactly from the decimal
  numbers as written, without binary floating point. If the exact total is not a whole number, it is
  rounded down to the whole number below it: `2.7KiB` is 2764.8 bytes, which gives 2764, and `0.0015s`
  is 1.5 ms, which gives 1. For a duration with several parts, the parts are added first and the total is
  rounded once.
- **list**: the text of each assignment is split on `,`; every item has leading and trailing whitespace
  removed and empty items are dropped. Items cannot contain commas. With `=` the list is replaced, with
  `+=` the new items are appended. Each assignment's text is interpolated before it is split.

## 5. Interpolation

Interpolation applies to unquoted and double-quoted values (single-quoted values are literal). The text is
read from left to right:

- `$$` produces a single `$` and starts no reference. So `$${` produces a literal `${`, and `$$5` produces
  `$5`.
- `${` starts a reference, which ends at the next `}`. Between them is either `section.key` or
  `section.key:-default`, where `default` is any text that does not contain `}` (it may be empty).
- Any other `$` is ordinary text.

`${section.key}` is replaced by the value of that key in the same deployment context.
`${section.key:-default}` is replaced in the same way, except that `default` is used instead when the key
has no value in the context or when its final text (see below) is empty. The default text is inserted
exactly as written: it is not scanned for references or `$$`. For example, `${service.region:-global}`
gives `eu` when the context has `region = eu`, and gives `global` when `region` was never set, was
taken away with `%unset`, or was set to the empty value (`region =`).

- `section` and `key` are case-insensitive. Only keys of sections without an upstream name can be
  referenced (`service`, `http`, `database`, `cache`, `logging`, `limits`, `features`), and the referenced
  key must not be a list (with or without a default).
- A reference to a deprecated section or key name refers to its replacement (`${db.host}` means
  `${database.host}`, see `key-catalog.md`).
- The replacement text is the referenced key's final text in that context: its effective assignment
  (section 6) after unquoting and after its own references were replaced, before type conversion. For
  example, with `request_timeout = 30s`, `${http.request_timeout}` is replaced by `30s`.
- References are resolved recursively. Text inserted by a reference is not scanned again. A reference
  without a default to a key that has no value in the context is an error, and so is a reference cycle.
- Interpolation happens per deployment context, after the context's effective entries are selected and
  deprecated names are replaced. A value that refers to a key whose value differs between contexts can
  therefore resolve differently in each context, even if the value itself is only assigned in a base
  section.

## 6. Resolving a context

For a deployment context C:

1. Expand all includes of the service file and collect every entry (assignment or `%unset`) in expansion
   order (section 2.2), remembering whether it belongs to a base section or to an override section and
   for which environment. Collect every `%environment` declaration as well (section 2.5).
2. Apply the deprecated-name rules of `key-catalog.md` to every entry. A deprecated assignment is treated
   exactly as if its replacement had been written at the same position, in the same kind of section (base
   or override for the same environment). A deprecated name in `%unset` unsets the replacement.
3. The effective entry list of C is all base-section entries in expansion order, followed (if C is an
   environment) by the entries of the override sections of every environment in the chain of C
   (section 2.5), one environment after the other in chain order, each in expansion order. Override
   sections of environments that are not in the chain are ignored.
   Example: with `staging inherits production`, a file that contains `[http@staging]` `port = 8443` and,
   later, `[http@production]` `port = 443` gives `port` 8443 in staging (the production entries come
   first in the effective list of staging, even though the staging section comes first in the file) and
   443 in production.
4. Walk the effective list in order. For each section and key, `=` sets the value, `+=` appends to it
   (list keys only; on a key without a value it behaves like `=`), and `%unset` takes the value away. A
   later `=` replaces everything before it.
5. Interpolate (section 5), then convert each value to its type (section 4).

The result of a context is the set of keys that have a value in that context. Keys that are never assigned,
or whose last entry in the effective list is `%unset`, are absent; no default values are filled in.

## 7. Errors

Unknown sections, keys or directives, malformed lines, bad values for a type, `+=` on a non-list key,
`%unset` outside a section, references without a default to missing keys, references to list keys,
reference cycles, include cycles, a missing file named by a plain `%include`, and conflicting or cyclic
`%environment` declarations are errors. The files in `/app/legacy` contain none of these.
