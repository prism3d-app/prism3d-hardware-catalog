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
- A review comments on your pull request's sources ([README](README.md#reviewing-contributions)).
  Run `uv run python -m scripts.review` to see it first.
- A change to the published schema, artifact identity or provenance contract follows the
  [shared architecture review](https://github.com/prism3d-app/prism3d-architecture/blob/main/CONTRIBUTING.md#architecture-review).

By contributing, you agree to license your contribution under the [MIT License](LICENSE).
