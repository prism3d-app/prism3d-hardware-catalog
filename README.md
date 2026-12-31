# Prism3D hardware catalog

Reviewed reference data for the hardware a slicer has to know about: **printers**, **build plates**
and **nozzles**. [Prism3D](https://github.com/prism3d-app/prism3d) will bundle a published release so
that a person can choose a setup offline. Others are free to use it too.

**Status: starting.** There is no data, schema or release yet. The design is proposed in
[ARCH-0004](https://github.com/prism3d-app/prism3d-architecture/pull/24), under review in
[prism3d-architecture#22](https://github.com/prism3d-app/prism3d-architecture/issues/22).

## What it will hold

- A **printer**: its printable outline, origin, build height and fixed keep-outs, the plates and
  nozzles that fit it, and which ones it ships with.
- A **plate**: a product with a maker, the printers it fits and one surface per side.
- A **nozzle**: a product with a diameter, a material and a flow class, and the printers it fits.

Every value names the source it came from. Where sources disagree, the value is held back and the
conflict is published, not merged.

## What it will not hold

- **Slicer presets.** Those stay with each engine. The catalog only carries the names that locate them.
- **Materials.** The [Prism3D filament catalog](https://github.com/prism3d-app/prism3d-filament-catalog)
  owns material types; this catalog refers to its type IDs.
- **Readings from a real printer**, stock, prices, textures, bed models or images.

## Sources and license

No open catalog of printer hardware exists to build on, so entries are reviewed against makers' own
documentation. Slicer profile bundles are read only to propose candidates and expose disagreements.

Code and data are [MIT](LICENSE) licensed. Only facts are published: dimensions, compatibility and
identifiers, each crediting its source.

[Contribute](CONTRIBUTING.md)
