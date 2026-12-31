# Prism3D hardware catalog

Reviewed reference data for the hardware a slicer has to know about: **printers**, **build plates**
and **nozzles**. [Prism3D](https://github.com/prism3d-app/prism3d) will bundle a published release so
that a person can choose a setup offline. Others are free to use it too.

**Status: starting.** The schemas and their checks are here; there are no entries and no release
yet. The design is proposed in [ARCH-0004](https://github.com/prism3d-app/prism3d-architecture/pull/24),
under review in [prism3d-architecture#22](https://github.com/prism3d-app/prism3d-architecture/issues/22).

## What it holds

Five kinds of entry, each a TOML file under `data/<kind>/<brand>/<id>.toml` with its own schema:

| Kind | Schema | What it states |
|---|---|---|
| Printer | [printer](schema/printer.schema.json) | printable outline, origin, height and fixed keep-outs; limits; plate format; tool positions and the toolheads and material systems it takes; what it ships with |
| Toolhead | [toolhead](schema/toolhead.schema.json) | the filament diameters it takes, its nozzle interface and its limits |
| Nozzle | [nozzle](schema/nozzle.schema.json) | its interface, and the diameters, materials and flow classes it is sold in |
| Plate | [plate](schema/plate.schema.json) | its format and the surface of each side |
| Material system | [material-system](schema/material-system.schema.json) | its slots, the spools it takes and the printers it fits |

A printer and a part meet through a **plate format** or a **nozzle interface**, not a list of pairs:
a new plate needs no change to each printer it fits. A printer's tool positions are separate, so a
setup may have a different toolhead, nozzle and filament diameter in each.

Fans, a chamber heater, an enclosure and the like are `capabilities`: `stock`, `optional` or `none`.
Whatever no maker states is left out, and means unknown. Any other data point a maker gives goes in
`specs`, under a name and unit from the [properties vocabulary](data/vocabulary/properties.toml). The
[vocabularies](data/vocabulary) hold every term a field may use; [shared definitions](schema/common.schema.json)
hold what the schemas have in common.

### Every value has the maker's words

An entry's `evidence` lists the documents read: the address, the day it was read, its SHA-256 when it
does not change, and under `quotes` the document's own words for each field. `hardware-validate`
refuses a value no quote covers, a quote of a value the entry lacks, and a name that is not an entry
or a vocabulary term. Collection, which is not written yet, will hold back a value its sources
disagree on and publish the conflict, not merge it.

```sh
uv sync
uv run hardware-validate   # every entry and vocabulary
uv run pytest
```

The tests use a [made-up printer](tests/fixtures/catalog/data/printers/example/example-two.toml) with
two tool positions, which shows a whole entry.

## What it does not hold

- **Slicer presets.** Those stay with each engine. An entry's `aliases` only carry the names that locate them.
- **Materials.** The [Prism3D filament catalog](https://github.com/prism3d-app/prism3d-filament-catalog)
  owns material types; this catalog refers to its type IDs.
- **Readings from a real printer**, stock, prices, textures, bed models or images.

## Sources and license

No open catalog of printer hardware exists to build on, so entries are reviewed against makers' own
documentation. Slicer profile bundles are read only to propose candidates and expose disagreements.

Code and data are [MIT](LICENSE) licensed. Only facts are published: dimensions, compatibility and
identifiers, each crediting its source.

[Contribute](CONTRIBUTING.md)
