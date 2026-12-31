-- The tables and indexes of catalog.sqlite, as application/vnd.prism3d.hardware-catalog.v1, in
-- `sqlite3 catalog.sqlite .schema` form. hardware-publish writes exactly these. A reader takes
-- exactly one schema, so a change here goes with a change to its readers and a new artifact type in
-- publish.yml. Every table is named hardware or hardware_…, so a reader may open this file beside the
-- Filament catalog's catalog.sqlite; hardware_guidance.type_id is an id of that catalog's types.
--
-- hardware_values holds everything an entry states, a row an item of a value. field is the value's
-- path, such as limits.max_nozzle; variant is the printer's or plate's size it is of, or '' for the
-- entry's own. A number is in number, with a range's upper end in number_max, and unit says what it
-- is: mm, degC, mm/s, mm/s2, mm3/s, g, N, W or V, one unit for each quantity. A term is in text. A
-- polygon is two fields ending .x and .y, a row a point. A row with no number and no text is a list
-- stated to be empty. hardware_value_sources names the sources of each row, each with who says so:
-- official (the maker), third-party (another publisher) or user-reported. Values that are not facts
-- about the hardware, such as links and aliases, have none. hardware_fit and hardware_guidance
-- repeat those values as rows to join on; their temperatures are in degC.
CREATE TABLE hardware( id text primary key, kind text not null, brand_id text not null, name text not null, discontinued integer not null);
CREATE TABLE hardware_values( hardware_id text not null, variant text not null, field text not null, item integer not null, number real, number_max real, unit text, text text, conditions text, primary key(hardware_id, variant, field, item));
CREATE TABLE hardware_sources( source_id integer primary key, url text, publisher text, kind text, read text not null, sha256 text, note text);
CREATE TABLE hardware_value_sources( hardware_id text not null, variant text not null, field text not null, item integer not null, source_id integer not null, grade text not null, primary key(hardware_id, variant, field, item, source_id));
CREATE TABLE hardware_aliases( alias text primary key, hardware_id text not null);
CREATE TABLE hardware_fit( hardware_id text not null, variant text not null, printer_id text not null, level text not null, condition text, primary key(hardware_id, variant, printer_id));
CREATE TABLE hardware_guidance( hardware_id text not null, side text not null, type_id text not null, suitability text, adhesive text, bed_min real, bed_max real, primary key(hardware_id, side, type_id));
CREATE TABLE hardware_terms( vocabulary text not null, id text not null, name text, term text not null, primary key(vocabulary, id));
CREATE INDEX hardware_brand on hardware(brand_id);
CREATE INDEX hardware_kind on hardware(kind);
CREATE INDEX hardware_values_field on hardware_values(field, number);
CREATE INDEX hardware_aliases_hardware on hardware_aliases(hardware_id);
CREATE INDEX hardware_fit_printer on hardware_fit(printer_id);
CREATE INDEX hardware_guidance_type on hardware_guidance(type_id);
