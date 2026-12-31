# Contributing

The catalog is starting. Add an entry as a TOML file that follows its kind's [schema](schema), as the
[README](README.md#what-it-holds) describes, and run `uv run hardware-validate`. Or open an issue that
names a printer or part and links the maker's own documentation for it.

- `main` is protected. Land changes by pull request from a branch off `origin/main`. The `check` and
  attribution checks must pass, and review threads be resolved.
- Do not credit an agent in a commit message or pull request description.
- Give a source for every value, and its grade: a maker's page (`linked`), the maker's own words
  (`quoted`), or what you measured or built yourself (`community`). A maker's document outranks a
  slicer profile. Do not copy presets, textures, bed models, images or a maker's prose.
- Leave out what you cannot source. A missing value is unknown, not a guess from a similar model.
- A quote is the source's own words, unbroken, and states the value it is given for.
- [site-terms.toml](site-terms.toml) records what each site's terms say. A `refused` site is never read
  by a script or tool. You may type facts from it in by hand as `linked` sources: the value and the
  address, with no quotes, prose or images. Our position is that bare facts, measurements and
  dimensions are not protected; it is not the maker's permission.
- Say in the pull request how you gathered each value. The
  [template](.github/PULL_REQUEST_TEMPLATE.md) asks.
- A change to the published schema, artifact identity or provenance contract follows the
  [shared architecture review](https://github.com/prism3d-app/prism3d-architecture/blob/main/CONTRIBUTING.md#architecture-review).

By contributing, you agree to license your contribution under the [MIT License](LICENSE).
