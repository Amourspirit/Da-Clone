# rclone Exclusion/Filtering — Facts

Primary source: official docs ([rclone.org/filtering](https://rclone.org/filtering/), last updated 2026-07-02). Secondary: rclone forum.

## 1. Exclusion vs filter flags

**Exclusion-style** (`--exclude`, `--exclude-from`, `--include`, `--include-from`, `--exclude-if-present`):
- `--exclude` adds a single exclusion rule; repeatable. `--include` adds an inclusion rule.
- **Do not mix** `--include...`/`--exclude...`/`--filter...` families — use one family; the docs warn results may be unexpected.
- `--exclude-from` reads exclude rules from a file. `--include`/`--include-from` **imply a trailing `--exclude **`** (anything not matched is excluded), which is a key difference from `--filter`.

**Filter-style** (`--filter`, `--filter-from`):
- Unified rule list where each rule is a `+` (include) or `-` (exclude) line. `!` clears existing rules. This is the only way to interleave includes and excludes in an arbitrary order.

**Glob syntax** (same for both families):
- `*` — any run of non-`/` characters
- `**` — any run of characters **including** `/` separators
- `?` — one non-`/` char; `[...]` char class; `{a,b,...}` alternatives; `{{regex}}` embedded regular expression.

**The slash rule** (the important one):
- Pattern **starting with `/`** → matches **only at the top level of the remote root** (not the drive root; the root is the path you pass to the command).
- Pattern **NOT starting with `/`** → matched **against the end of the path/file name**, anchored to a `/` boundary (i.e. any path element), but must match a complete path element in full.

So `*.log` (no slash) matches at **any depth** — `file1.log`, `a/b/file1.log` — and does NOT match `logfile.log`. `/*.log` (leading slash) matches `file1.log` only at the remote root, not `a/file1.log`.

To exclude everything under a subdir at any depth: `dir/**` (no slash) matches `/dir/anyfile` and `/subdir/dir/subsubdir/anything`, but not `file.png`.

## 2. `--exclude-from`

- **Yes**, reads a list of patterns from a file; the flag can be repeated.
- Format: one pattern per line, `#` or `;` lines are **comments**, inline comments NOT supported.
- **It is NOT `--filter-from` syntax.** A bare `--exclude-from` file contains plain patterns (each acts as an exclude). `+`/`-` prefixes and `!` **only work in `--filter-from`/`--filter`**. So you cannot put mixed include/exclude rules in an `--exclude-from` file.
- `--exclude-from -` reads from **stdin** — convenient for piping dynamically-generated patterns.
- So you absolutely can feed it an arbitrary file of patterns (all treated as exclusions). If you need includes too, use `--filter-from` instead.

## 3. gitignore support

- **No built-in gitignore matching.** There is no flag to honor `.gitignore`. This is a recurring forum question; the only suggested workarounds are to generate filter patterns yourself or to use `--exclude-if-present`.
- Converting gitignore → rclone filter is **not mechanical** and must be done by your tool (Python), because semantics differ:
  - gitignore `*.log` → rclone `*.log` (matches any depth) — compatible by luck.
  - gitignore `foo/` (directory) → rclone `foo/**`.
  - gitignore `!whitelist.txt` (re-include) → rclone `+ whitelist.txt` (requires `--filter-from`, and rule order matters).
  - gitignore `a/b/c` (path relative to repo root) → rclone `a/b/c` (relative to your rclone root — same if you root rclone at the project root).
  - gitignore patterns are **relative to the `.gitignore` file's directory**, not the repo root — a per-subfolder `.gitignore` changes the base path. So a blanket conversion is lossy; root-level `.gitignore` files map cleanly, nested ones need rewriting relative to each file's location.
  - The cleanest mapping for the common case (project-root `.gitignore`, rclone rooted at that same dir) is a straightforward line-by-line translate: strip comments/blank lines, `!x` → `+ x`, other lines → `- x` (or leave as `-`), directory-style `x/` → `x/**`. Order must be preserved (last matching rule wins → gitignore's "later overrides earlier" matches rclone's first-match-wins only if you keep the gitignore order and emit them top-to-bottom).

## 4. `--exclude-if-present`

- Flag that **excludes an entire directory if a named file is present in it**. The flag is repeated to check for multiple file names; **presence of any one** excludes that directory.
- Exact example from docs: with
  ```
  dir1/file1
  dir1/dir2/file2
  dir1/dir2/dir3/file3
  dir1/dir2/dir3/.ignore
  ```
  `rclone ls --exclude-if-present .ignore dir1` does **not** list `dir3`, `file3`, or `.ignore`. So it drops only the marked leaf directory (`dir3`), not its ancestors.
- Crucially, it **creates a *directory* exclude rule and takes precedence over other rclone directory filter rules**. It is evaluated per-directory during the source walk — rclone only "knows" about a directory once it lists it, which is how the marker-file check works.
- It excludes the **directory itself and its entire subtree**. It does not skip just specific files inside; it's all-or-nothing per marked directory.
- Limitation: it is a **static rule** — you must know the marker filename(s) up front (`--exclude-if-present .rclone_exclude`), and it can only react to the marker's *presence*, not to its *contents*. You cannot, e.g., drop just the files listed in a gitignore-style file with it.

## 5. Per-subfolder exclusion files (feasibility)

**Goal:** `~/data/foo` is backed up; a subfolder like `~/data/foo/cache` can drop in a marker (`.rclone_exclude` or `.gitignore`) that causes rclone to skip that subfolder (and/or specific files under it).

- **Native "skip everything under any path marked by a file"?** No single flag does this with a *content-aware* marker. But two native pieces cover most of it:
  - `--exclude-if-present .rclone_exclude` → skip the marked directory + subtree. **This is the primary native mechanism** and it is exactly the "marker file in a subfolder" case. It works at any depth, needs no up-front path knowledge (rclone discovers markers as it walks), and is stable across versions (simple, long-supported flag; the docs example is authoritative).
  - For *selective* skipping (only certain files, not the whole dir), there is no marker-file-based native rule. You must supply explicit filter patterns.

- **Options:**
  - **(b) `--exclude-if-present`** is the robust, minimal solution for whole-subfolder skipping. Pros: zero wrapper, no path enumeration, native directory-exclude optimization (rclone won't even list the excluded dir), stable flag. Cons: whole-directory granularity only; marker file is a *name*, not a rule.
  - **(a) Wrapper that walks, finds marker files, generates `--filter-from` patterns** is the solution if you need gitignore-style or file-level granularity. Your Python tool walks `~/data/foo`, and for each subfolder containing a marker, emits e.g. `- /cache/**` (or per-file `- /cache/foo.bin`) into a `--filter-from` file (relative to your command root). This is what you'd do for the full gitignore feature (see §3). It's fully under your control and not version-fragile, but you bear the walking cost (though you're already the driver) and must get path rewriting right.
  - **(c) Per-directory config in rclone docs:** there is none. The docs' `global.var` / `override.var` (see [adding global config to a remote](https://rclone.org/docs/#globalconfig)) are about remote/backend settings, not filters, and are global-per-remote — not per-subdirectory. Filters are only ever specified as command-line flags / `*-from` files, never stored per directory. So (c) does not exist as a feature.

- **([JUDGMENT]) Cleanest approach:** Use **`--exclude-if-present .rclone_exclude`** as the baseline mechanism for "skip this whole subfolder" — it is the least rclone-version-fragile (it's a stable, well-defined flag with documented priority semantics) and does not require you to enumerate or rewrite any paths. **Layer your Python wrapper on top** only for the *selective* / gitignore-style case: when you must honor a `.gitignore`-style file's *contents* (skip specific files under a subfolder), walk the tree once to generate a `--filter-from` file. The two are complementary and both stable: `--exclude-if-present` for whole-dir markers, `--filter-from` (generated by your wrapper) for content-aware rules. Avoid trying to do everything via the wrapper — `--exclude-if-present` is strictly simpler and safer for the common case, and the docs explicitly note it takes precedence over rclone's own directory filter rules.

## 6. Filtering determinism

Confirmed from the "How filter rules are applied to files" section:
- rclone builds a **single combined, ordered list** of all rules; **order matters** and **the first matching rule wins** — no further rules are processed for that path after a match.
- Default fallthrough: if nothing matches, the path **is included**. An `--include`/`--include-from` adds an implied `- **` **at the bottom** of the list (so default becomes exclude-everything-unlisted); a `--filter +` rule does **not** add that implied rule.
- Within the same flag type, rules are processed in a fixed order (`--include`, `--include-from`, `--exclude`, `--exclude-from`, `--filter`, `--filter-from`), **regardless of command-line flag order**; multiple instances of the *same* flag run left-to-right. So to interleave includes/excludes you must use `--filter`/`--filter-from`.
- Inside `--exclude-from`/`--filter-from` files, rules apply **top-to-bottom**.
- Use `-vv --dump filters` to see the combined list as regexps and `--dump filters` to inspect.

---
### URLs relied on
- https://rclone.org/filtering/ (pattern syntax, slash rule, `--exclude-from` vs `--filter-from`, `--exclude-if-present`, directory-exclude priority, determinism/ordering, `--dump filters`)
- https://rclone.org/docs/ (filtering section; `global.var`/`override.var` are backend config, not filter config — confirms no per-directory config)
- https://forum.rclone.org/t/does-rclone-support-gitignore-files/54089/2 (community confirmation: no built-in `.gitignore`; suggested workarounds are `--exclude-if-present` or self-generated filters)
