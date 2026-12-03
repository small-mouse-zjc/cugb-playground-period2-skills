# Source-reviewed schematic model

From the skill folder, index the files the current task actually references. The supplied paths are relative to the source root.

~~~sh
python scripts/source_index.py --root /input --file materials/notes.txt --out /app/work/index.json
python scripts/schematic.py build /app/work/model.json /app/work/index.json /app/output --dpi 300
~~~

The index lists source IDs, file hashes, locators and text. A citation is {"ref":"<index ID>","quote":"<verbatim text>"} or {"ref":"<image/page ID>","visual":{"region":"Fig. 2b, left branch","observation":"What is present on the source image"}}. For a relationship, cite the full relevant sentence or specific region and check its meaning. Use a separate source reference for each independent claim. Source index matching checks locations and text, so read the source to verify direction and certainty. Ranges and relationships between values require that same semantic check.

## Runnable synthetic model

Suppose notes.txt contains one line reading "Lamp transfers light to Meter." Index that file and substitute its actual record ID for SRC below. The diagram contains two labeled boxes and a directed transfer with one legend item.

~~~json
{
  "title":"Optical measurement",
  "lang":"en",
  "export_width_mm":183,
  "nodes":[
    {"id":"lamp","label":"Lamp","source_label":"Lamp","sources":[{"ref":"SRC","quote":"Lamp"}]},
    {"id":"meter","label":"Meter","source_label":"Meter","sources":[{"ref":"SRC","quote":"Meter"}]}
  ],
  "edges":[{"id":"transfer","from":"lamp","to":"meter","kind":"flow","sources":[{"ref":"SRC","quote":"Lamp transfers light to Meter."}]}]
}
~~~

Specify groups with stable id, label, sources, and node group membership. A decorative panel can use layout_only true. Semantic groups become outlined boundaries. Stable IDs begin with a Latin letter. Use activate/inhibit for positive effects/T-bars, flow for transfer, sequence for ordered steps, and association/connection/binding/comparison for relations without a direction. Name both endpoints by ID. The underlying relationship record can also carry a context, explicit reversible or undirected flags, and an uncertainty note. Label only the relations where a caption adds evidence or context. A required label uses must_label true. Optional unplaced labels are listed in layout-check.json. Check the actual image for dense networks or long labels; use source-driven manual placements where needed.

For a numeric statement, include a parameters array with value, unit and verbatim source_text. Give the node an optional value_label if needed. Preserve source distinctions and quote any key quantities in the report. Manual box [x,y,width,height] is in SVG design units and must fit the existing canvas. When a visible line needs a narrower stroke or the grouping is too dense, adjust the layout and inspect the regenerated file.

For a scoped edit, identify SVG IDs in the supplied file. A tspan or text leaf needs an exact old value. A color, path or position edit needs its prior attribute value, or null when previously absent. Example:

~~~json
{"edits":[{"id":"lamp-label-1","expect_text":"Lamp","text":"Optical lamp"}]}
~~~

~~~sh
python scripts/schematic.py edit /input/materials/original.svg /app/work/edit.json /app/output --dpi 300
~~~

Source and output are separate files. The edit check records edited IDs, changed ancestor IDs, conserved identifiable subtrees and source/output hashes. Compare any unlabelled or externally referenced components manually. The original data or physical geometry remains authoritative; update the evidence ledger if a scientific claim or mapping changes.

SVG carries actual editable text and object groups. Schematic PNG/PDF are rendered from that same SVG. Keep original filenames and relative paths as required by each case and confirm embedded fonts, color mode or special formats independently if specified.
