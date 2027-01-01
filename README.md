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
| Nozzle | [nozzle](schema/nozzle.schema.json) | a nozzle, or a consumable with more built in, in the sizes it is sold in, with its flow by size and filament |
| Plate | [plate](schema/plate.schema.json) | a build plate, the surface of each side, its maker's advice per material, and each size it is sold in |
| Material system | [material-system](schema/material-system.schema.json) | a unit that holds several spools and feeds them to a printer |
| Add-on | [add-on](schema/add-on.schema.json) | equipment outside the filament's path, such as a chamber heater or an enclosure |

**Printers.** A printer's `form` is `product`, `design` or `kit`. A design, such as an open-source
printer built in several sizes, lists each size under `variants` and ships with nothing: its builder
chooses the hotend and plate. A kit names the design and size it `implements`, and has stock parts of
its own. What one person built is theirs to describe in Prism3D, not an entry here.

**Tool positions.** A printer states how many toolheads it holds. What ships at each position is
listed apart, so one may have a 0.4 mm nozzle and another 0.8 mm, on different filament diameters, and
a position may have its own printable outline. A printer that swaps by itself says what in
`tools.changer`: a `toolhead`, or a `nozzle` on a head that stays.

**Connecting to a printer.** `local_api` lists what its stock firmware speaks to software on the
same network: `moonraker`, `prusalink` or `bambu-lan`. It is left out where none of these is known,
as for a design whose builder chooses the firmware.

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

**Colours.** A printer, a plate or a material system may list the `colorways` it is sold in, so that
a reader can draw it. Each is keyed by a short id and names the colour of its parts as sRGB hex: `body`
(frame and panels) and `accent` (trim and covers), or for a plate `side_a` and `side_b`. How a part is
drawn, and what an owner has repainted, is the reader's own. Makers rarely state a hex value: one a
contributor judges by eye is `user-reported`, while a colourway's name can cite the maker.

```toml
[colorways.black]
name = "Black"
body = { value = "#2b2b2e" }
accent = { value = "#ff6a13" }
```

### Numbers and units

A number is stated once, with its unit, in the unit its source uses:

```toml
[limits]
max_nozzle = { value = 350, unit = "degC" }
max_acceleration = { value = 20, unit = "m/s2" }

[spool]
width = { min = 50, max = 68, unit = "mm" }
```

The units are `mm`, `um`, `degC`, `mm/s`, `mm/s2`, `m/s2`, `mm3/s`, `g`, `kg`, `N`, `W`, `V` and `s`; each
field takes those of its quantity. A term is stated the same way without a unit, such as
`{ value = "ABS/PC" }`, and a count, such as `positions = 2`, is a bare number. `conditions` says
briefly what a value holds under. A release holds each quantity in one unit, whatever an entry states.

### What each value rests on

An entry's `sources` name the fields they support. Nothing of the document's wording is copied:

```toml
[[sources]]
grade = "official"
kind = "sheet"
publisher = "bambu-lab"
url = "https://store.bblcdn.com/..."
read = "2026-12-30"
fields = ["limits.max_nozzle", "spool"]
```

Each source has a grade, by who says so:

| Grade | The source |
|---|---|
| `official` | the maker's own document states it, whether a script or a person read it |
| `third-party` | another publisher's document states it, a shop that is not the maker included |
| `user-reported` | an owner or builder measured or built it; there is no document another person can check |

`official` and `third-party` name a document that another person can open and find the value in. A
value that cannot be checked that way is `user-reported`. A value from a third party is a place to
start: it is replaced once the maker or a contributor confirms it, and the maker's document wins a
disagreement. A maker whose documents are published by another, such as a parent company, says so in
`published_by` in the [brands vocabulary](data/vocabulary/brands.toml).

A value has the best grade of the sources that support it, so a reader can take only the grades it
trusts. `hardware-validate` refuses a value no source supports, a source for a value the entry lacks,
and a name that is not an entry or a vocabulary term. It does not look in the documents: where a
script cannot read one, a maintainer checks its values against it before the change is merged.
Collection will hold back a value its sources disagree on and publish the conflict, not merge it.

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
nothing; the table is in the run's summary. It does not yet look for the values in them.

### Collection

The collector is started. Each Saturday [collect.yml](.github/workflows/collect.yml) reads
the Bambu Lab specification sheets the catalog cites with a
[written reader](src/hardware_catalog/bambu_sheet.py), and says in the run's summary where it and the
entries differ. It then looks at the product pages
[targets](targets) lists, and reports each sheet they link that no entry cites, with what the reader
gets from it. `uv run python -m scripts.draft` writes an entry for each
new printer or material system from that reading, holding only what was read and naming the sheet; the run's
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
  a change to it goes with a change to its readers and a new artifact type. While the catalog is in
  alpha and nothing reads it, the type stays `v1`.
- `manifest.json`: the version, the revision, the license, each maker's credit, how many entries of
  each kind, and each file's SHA-256.

| Table | Holds |
| --- | --- |
| `hardware` | every entry: its id, kind, brand and name, and whether it is discontinued |
| `hardware_values` | what each entry states, a row for each item of a value: the variant, the field, a number or a term, and the unit |
| `hardware_sources` | each document or measurement: its address, publisher, kind, day read and digest |
| `hardware_value_sources` | the sources of each value, and the grade of each |
| `hardware_aliases` | each id an entry had before, and the entry it now finds |
| `hardware_fit` | each printer a part's maker says it fits, for the part or for one size of it |
| `hardware_guidance` | a maker's advice per material, for a plate's side or a material system; `type_id` is a type of the Filament catalog |
| `hardware_terms` | the vocabularies' terms |

A number in `hardware_values` is in one unit for its quantity: `mm`, `degC`, `mm/s`, `mm/s2`,
`mm3/s`, `g`, `N`, `W`, `V` or `s`. So the printers whose nozzle reaches 300 °C are:

```sql
select hardware_id from hardware_values where field = 'limits.max_nozzle' and number >= 300;
```

Every table's name starts with `hardware`, so one connection can open this file beside the Filament
catalog's. An id names one entry in the whole catalog, whatever its kind.

Each Monday, [release.yml](.github/workflows/release.yml) tags `main` with the next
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

The [review workflow](.github/workflows/review.yml) looks, in the document it cites, for each value a
pull request adds or changes. It finds the field by its label, reads the number and unit beside it,
converts, and comments with what it found: a match, a different figure, or nothing. A match is a
number under a fitting label, not proof.

It reports in the commit status `Sources checked`, which stays pending while anything is left unverified: a value that differs or was not found, one of a
kind it does not read (such as a capability or what a part fits), a document that is an image, on a
`refused` site or otherwise not read, a `user-reported` value, and an `official` source on a host new
for its publisher. A maintainer checks those against their sources and adds the label
`sources-verified`, which counts for that commit only and is removed at the next push. A description
that does not say how the values were gathered, or an entry file that cannot be read, sets the status
to failed whatever the label. The workflow's own job fails only when the review cannot run.

It fetches only from sites whose entry in [site-terms.toml](site-terms.toml) does not refuse it, and
their robots.txt. It reads the pull request's entries as data, with the base branch's code. It
approves, merges and pushes nothing. `uv run python -m scripts.review` runs the same checks on your
branch; `--offline` fetches nothing.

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
| `refused` | the maker wrote its own words against automated reading; `clause` quotes where | never reads; ask the maker, and take its facts meanwhile from contributors, typed by hand |

What tells `unconsidered` from `refused` is whose words they are. When in doubt, it is `refused`.
An entry covers its host and every host under it. `uv run hardware-terms` checks the file and lists
it. The record's rules are the [filament catalog's](https://github.com/prism3d-app/prism3d-filament-catalog#readme),
copied until the two share one.

Code and data are [MIT](LICENSE) licensed. Only facts are published: dimensions, compatibility and
identifiers, each with its source and none of its wording.

[Contribute](CONTRIBUTING.md)
