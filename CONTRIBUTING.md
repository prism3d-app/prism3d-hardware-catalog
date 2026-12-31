# Contributing

The catalog is starting. Add an entry as a TOML file that follows its kind's [schema](schema), as the
[README](README.md#what-it-holds) describes, and run `uv run hardware-validate`. Or open an issue that
names a printer or part and links the maker's own documentation for it.

- `main` is protected. Land changes by pull request from a branch off `origin/main`. The `check` and
  attribution checks must pass, and review threads be resolved.
- Do not credit an agent in a commit message or pull request description.
- State a number once, with its unit, as its source does: `{ value = 52, unit = "g" }`.
- Give a source for every value: the fields it supports, and its grade: the maker's own document
  (`official`), another publisher's (`third-party`), or what you measured or built yourself
  (`user-reported`). A maker's document outranks a slicer profile. Do not copy a source's wording,
  presets, textures, bed models or images.
- Leave out what you cannot source. A missing value is unknown, not a guess from a similar model.
- Check that each document a source names states the values it is given for.
- [site-terms.toml](site-terms.toml) records what each site's terms say. A `refused` site is never read
  by a script or tool, nor is a path a site's robots.txt disallows. You may type facts from a
  `refused` site in by hand: the value and the address, with no wording or images. Our position is
  that bare facts, measurements and dimensions are not protected; it is not the maker's permission.
- A [review](README.md#reviewing-contributions) looks for each value you add in its document.
  Run `uv run python -m scripts.review` to see it first.
- Say in the pull request how you gathered each value. The
  [template](.github/PULL_REQUEST_TEMPLATE.md) asks.
- A change to the published schema, artifact identity or provenance contract follows the
  [shared architecture review](https://github.com/prism3d-app/prism3d-architecture/blob/main/CONTRIBUTING.md#architecture-review).

By contributing, you agree to license your contribution under the [MIT License](LICENSE).
