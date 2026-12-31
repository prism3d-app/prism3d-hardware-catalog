# Prism3D hardware catalog

Reference data for the hardware a slicer has to know about: **printers** and the **toolheads**,
**hotends**, **nozzles**, **build plates** and **material systems** that fit them.
[Prism3D](https://github.com/prism3d-app/prism3d) will bundle a published release so that a person can
choose a setup offline. Others are free to use it too.

**Status: starting.** The schemas, their checks and the release step are here, with the first few
entries. The design is proposed in [ARCH-0004](https://github.com/prism3d-app/prism3d-architecture/blob/main/docs/adr/0004-hardware-catalog.md),
under review in [prism3d-architecture#22](https://github.com/prism3d-app/prism3d-architecture/issues/22).

## What it holds

Eight kinds of entry, each a TOML file under `data/<kind>/<brand>/<id>.toml` with its own schema:

| Kind | Schema | What it is |
|---|---|---|
| Printer | [printer](schema/printer.schema.json) | a maker's product, an open design, or a vendor's kit of a design, with its sizes as variants |
| Toolhead | [toolhead](schema/toolhead.schema.json) | the assembly at one tool position, and what is built into it |
| Extruder | [extruder](schema/extruder.schema.json) | what grips and pushes the filament |
| Hotend | [hotend](schema/hotend.schema.json) | what melts it; it takes a nozzle of an interface, or has its nozzle built in |
| Nozzle | [nozzle](schema/nozzle.schema.json) | a nozzle, or a consumable with more built in, in the sizes it is sold in |
| Plate | [plate](schema/plate.schema.json) | a build plate, the surface of each side, its maker's advice per material, and each size it is sold in |
| Material system | [material-system](schema/material-system.schema.json) | a unit that holds several spools and feeds them to a printer |
| Add-on | [add-on](schema/add-on.schema.json) | equipment outside the filament's path, such as a chamber heater or an enclosure |

**Printers.** A printer's `form` is `product`, `design` or `kit`. A design, such as an open-source
printer built in several sizes, lists each size under `variants` and ships with nothing: its builder
chooses the hotend and plate. A kit names the design and size it `implements`, and has stock parts of
its own. What one person built is theirs to describe in Prism3D, not an entry here.

**Tool positions.** A printer states how many toolheads it holds. What ships at each position is
listed apart, so one may have a 0.4 mm nozzle and another 0.8 mm, on different filament diameters, and
a position may have its own printable outline.

**How parts meet printers.** A printer and a plate share a **plate format**; a hotend or toolhead and
a nozzle share a **nozzle interface**; a printer and a hotend share a **hotend mount**. These are
[vocabularies](data/vocabulary) whose terms carry what is true of everything that uses them, such as
an interface's thread. Beyond that, a part's `fit` says what its own maker states of a printer:
`drop-in`, `adapter`, `printed-part` or `not-compatible`, with the maker's caveat.

**Everything else a maker states.** Fans, a chamber heater, an enclosure and the like are
`capabilities`: `stock`, `optional` or `none`; what nobody states is left out, and means unknown. Any
other data point goes in `specs`, under a name and unit from the
[properties vocabulary](data/vocabulary/properties.toml). `links` say where a part is sold, never its
price. [Shared definitions](schema/common.schema.json) hold what the schemas have in common.

### What each value rests on

An entry's `sources` say what its values rest on, and each has a grade:

| Grade | The source | Who adds it |
|---|---|---|
| `quoted` | a maker's document, with its own words for each field; a check finds the words in the document | collection, or a careful contributor |
| `linked` | a maker's page that states the fields, without the words | a contributor |
| `community` | what an owner or builder reports, with no maker's document | a contributor, as for a self-sourced build |

A value has the best grade of the sources that support it, so a reader can take only the grades it
trusts. `hardware-validate` refuses a value no source supports, a source for a value the entry lacks,
and a name that is not an entry or a vocabulary term. Collection, which is not written yet, will hold
back a value its sources disagree on and publish the conflict, not merge it.

```sh
uv sync
uv run hardware-validate   # every entry and vocabulary
uv run pytest
```

The tests use a [made-up catalog](tests/fixtures/catalog/data) with an entry of every kind: a
[two-toolhead printer](tests/fixtures/catalog/data/printers/example/example-two.toml), an
[open design in two sizes](tests/fixtures/catalog/data/printers/opendesign/open-cube.toml) and a
[vendor's kit of it](tests/fixtures/catalog/data/printers/other/other-cube-kit.toml).

### Rechecking sources

Each week, [recheck.yml](.github/workflows/recheck.yml) fetches every document the entries cite and
says whether each is still what was read, comparing digests where a source records one. It changes
nothing; the table is in the run's summary. It does not yet look for the quoted words.

### Collection

The collector is started. Each day [collect.yml](.github/workflows/collect.yml) reads
the Bambu Lab specification sheets the catalog cites with a
[written reader](src/hardware_catalog/bambu_sheet.py), and says in the run's summary where it and the
entries differ. It then looks at the product pages
[targets](targets) lists, and reports each sheet they link that no entry cites, with what the reader
gets from it. `uv run python -m scripts.draft` writes an entry for each
new printer or material system from that reading, holding only what was read; the run's
summary shows them.

Makers that state specifications on their product pages are read by
[`draft_pages`](scripts/draft_pages.py) from the pages [targets/pages](targets/pages) lists. It takes
a value only when it is all of what a labelled row says. A target that is a PDF manual is read
from the pages that hold its parameter table. A wiki's
table of one part's parameters is cited as a `wiki`.

A scheduled run, or a manual one with `dry-run` off, opens a pull request with the drafts, as the
release GitHub App, and it merges itself once the required checks pass. No new one is opened while
one is open. The App's client id is the `RELEASE_APP_CLIENT_ID` variable and its key the
`RELEASE_APP_PRIVATE_KEY` secret.

## Releases

A tag `catalog-<version>` on `main` publishes that revision to GHCR as
`ghcr.io/prism3d-app/hardware-catalog:<version>`, an OCI artifact of type
`application/vnd.prism3d.hardware-catalog.v1`. A release is refused while anything in the catalog
is wrong. It has the shape of the
[Filament catalog](https://github.com/prism3d-app/prism3d-filament-catalog)'s releases, so a reader
fetches and checks both the same way:

- `catalog.sqlite.gz`: a plain SQLite file with exactly the schema in
  [catalog.sqlite.sql](src/hardware_catalog/catalog.sqlite.sql). A reader takes that schema exactly, so
  a change to it goes with a change to its readers and a new artifact type.
- `manifest.json`: the version, the revision, the license, each maker's credit, how many entries of
  each kind, and each file's SHA-256.

| Table | Holds |
| --- | --- |
| `hardware` | every entry: its id, kind, brand and name, the whole entry as JSON in `entry`, following its kind's schema, and the grade of each value in `grades` |
| `hardware_aliases` | each id an entry had before, and the entry it now finds |
| `hardware_fit` | each printer a part's maker says it fits, for the part or for one size of it |
| `hardware_guidance` | a maker's advice per material, for a plate's side or a material system; `type_id` is a type of the Filament catalog |
| `hardware_terms` | the vocabularies' terms |

Every table's name starts with `hardware`, so one connection can open this file beside the Filament
catalog's. An id names one entry in the whole catalog, whatever its kind.

Each day, [release.yml](.github/workflows/release.yml) tags `main` with the next
`catalog-<year>.<month>.<release>` when its entries, vocabularies or schemas differ from the last
release's. It stops when the published format changed (those tables, the artifact type or a schema's version), which is released by hand with its readers.
It pushes the tag as a GitHub App, since a tag pushed with a workflow's own token starts no
workflow: set the variable `RELEASE_APP_CLIENT_ID` and the secret `RELEASE_APP_PRIVATE_KEY` for an
App installed on this repository with write access to its contents.

Pin a version and its digest; do not follow `latest`. To see a release without publishing one:

```sh
uv run hardware-publish /tmp/hardware-catalog 2026.12.1 "$(git rev-parse HEAD)"
```

## Reviewing contributions

A pull request that changes entries gets a comment from the
[review workflow](.github/workflows/review.yml). It reports:

- **Problems**, which fail its check: a quote cut or joined with an ellipsis, a quote that is not in
  its document, and a description that does not say how the values were gathered.
- **Things for a person to look at**: a number that is not in its quote, one quote used for unrelated
  fields, words found only in pieces (as a table's label and value are), a document that could not be
  read, and every source on a `refused` site, which it never fetches.

It fetches only from sites whose entry in [site-terms.toml](site-terms.toml) does not refuse it, and
their robots.txt. It reads the pull request's entries as data, with the base branch's code. It
approves, merges and pushes nothing, and it cannot tell whether a value is true.
`uv run python -m scripts.review` runs the same checks on your branch; `--offline` fetches nothing.

`scripts/review_model.py` asks Prism3D's own language model whether each quote states its value. It
needs a private model router, so it runs from the organization's operations repository, not here.

## What it does not hold

- **Slicer presets.** Those stay with each engine. An entry's `aliases` only carry the names that locate them.
- **Materials.** The [Prism3D filament catalog](https://github.com/prism3d-app/prism3d-filament-catalog)
  owns material types; this catalog refers to its type IDs.
- **Readings from a real printer**, stock, prices, textures, bed models or images.

## Sources and license

No open catalog of printer hardware exists to build on. Entries come from makers' own documentation,
read automatically where a maker's site and terms allow it, and from contributors. Slicer profile
bundles are read only to compare and to find what is missing.

### Reading a maker's site

Nothing is read automatically from a site against its word. Collection, when it is written, will
obey each site's robots.txt, and [site-terms.toml](site-terms.toml) records what each site's terms
of use were found to say. No code reads the terms: each `[[site]]` entry is a person's reading, with
the address of the terms, the day, a note and a verdict.

A site's files are often served from a host of another name, such as a CDN or a storage bucket.
Each such host has an entry too, with the site's terms and verdict. On a host many stores share, the
entry's `path` names the store's.

| `verdict` | Means | Collection |
|---|---|---|
| `allowed` | nothing in the terms forbids automated reading | reads |
| `permission` | the maker gave permission; `recorded` says where that is kept | reads |
| `unconsidered` | wording against it that the maker did not write for the purpose: a store platform's stock clause, a limit to personal use, or a host with no terms of its own; `clause` quotes it | reads slowly, facts only, and stops when the maker asks: the entry then becomes `refused` |
| `refused` | the maker wrote its own words against automated reading; `clause` quotes where | never reads; ask the maker, and take its entries from contributors meanwhile |

What tells `unconsidered` from `refused` is whose words they are. When in doubt, it is `refused`.
An entry covers its host and every host under it. `uv run hardware-terms` checks the file and lists
it. The record's rules are the [filament catalog's](https://github.com/prism3d-app/prism3d-filament-catalog#readme),
copied until the two share one.

Code and data are [MIT](LICENSE) licensed. Only facts are published: dimensions, compatibility and
identifiers, each with its source.

[Contribute](CONTRIBUTING.md)
