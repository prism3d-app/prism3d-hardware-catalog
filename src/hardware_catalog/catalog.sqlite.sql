-- The tables and indexes of catalog.sqlite, as application/vnd.prism3d.hardware-catalog.v1, in
-- `sqlite3 catalog.sqlite .schema` form. hardware-publish writes exactly these. A reader takes
-- exactly one schema, so a change here goes with a change to its readers and a new artifact type in
-- publish.yml. Every table is named hardware or hardware_…, so a reader may open this file beside the
-- Filament catalog's catalog.sqlite; hardware_guidance.type_id is an id of that catalog's types.
CREATE TABLE hardware( id text primary key, kind text not null, brand_id text not null, name text not null, discontinued integer not null, entry text not null, grades text not null);
CREATE TABLE hardware_aliases( alias text primary key, hardware_id text not null);
CREATE TABLE hardware_fit( hardware_id text not null, variant text not null, printer_id text not null, level text not null, condition text, primary key(hardware_id, variant, printer_id));
CREATE TABLE hardware_guidance( hardware_id text not null, side text not null, type_id text not null, suitability text, adhesive text, bed_min real, bed_max real, primary key(hardware_id, side, type_id));
CREATE TABLE hardware_terms( vocabulary text not null, id text not null, name text, term text not null, primary key(vocabulary, id));
CREATE INDEX hardware_brand on hardware(brand_id);
CREATE INDEX hardware_kind on hardware(kind);
CREATE INDEX hardware_aliases_hardware on hardware_aliases(hardware_id);
CREATE INDEX hardware_fit_printer on hardware_fit(printer_id);
CREATE INDEX hardware_guidance_type on hardware_guidance(type_id);
