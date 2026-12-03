# Chart input, validation and style edits

Use Python 3.10+ and Matplotlib 3.8+. XLSX requires openpyxl 3.1+. Use the preinstalled runtime where available.

~~~sh
python scripts/chart_pipeline.py /input/materials/observations.csv /app/work/chart-spec.json /app/output
~~~

Use exact column names and identify the table from the task and materials. Select sheet explicitly in a multi-sheet workbook. Optional header_row specifies the header row. CSV defaults to comma and TSV to tab; override with delimiter and encoding if the actual source requires it. Material file hash and observations are retained. Formula outputs come from saved XLSX values, not openpyxl calculation.

## Reproducible synthetic example

~~~csv
Setting,Sample,Distance,SD
A,Ref,1.25,0.08
B,Ref,1.61,0.09
A,Test,1.52,0.12
B,Test,1.93,0.11
~~~

~~~json
{
  "kind":"bar",
  "x":"Setting",
  "group":"Sample",
  "series":[{"y":"Distance","error":"SD","unit":"mm"}],
  "error_label":"standard deviation",
  "title":"Distance by setting",
  "xlabel":"Setting",
  "ylabel":"Distance (mm)",
  "bar_labels":true,
  "size_in":[7.3,4.6],
  "dpi":300
}
~~~

The example produces four editable grouped bars and SD error lines. point-map.json links each mark and its whiskers to the appropriate cells and recorded values. The true error definition must come from the source, with sample sizes and statistical context in the result where relevant.

- kind choices are bar, line, scatter, box, heatmap. Line and scatter default to numerical x and allow x_categorical true. For connected lines use sorted numeric/categorical x or explicit preserve_order when needed. Missing y values interrupt the path. Heatmap requires heatmap_row and a single value column; empty cells remain blank. A boxplot retains each source observation and reports median, quartiles and 1.5 IQR whisker rule.
- Use series entries {"y":"exact name","name":"display name","unit":"original unit"} for several wide columns, group for a long table, or top-level y for one series. Different units belong in clearly identified separate panels, or a task-specified dual axis with separate checks. Optional series_order, x_category_order and series_colors control display without changing raw data.
- Symmetric error uses error; asymmetric uses error_low and error_high as positive distances from the central value. If raw data are interval endpoints, preserve original columns and calculate differences explicitly with a row mapping and disclose the conversion. Negative magnitudes are rejected and missing errors are retained as omissions. Configure labels/axis limits according to actual values and ensure error endpoints remain visible.
- Use font, font_size, tick_rotation, size_in, dpi, transparent, yscale and ylim for requested display. Bar y is linear and includes zero. Heatmap color uses cmap and value_label. When data show ambiguity, retain the source precision and mark uncertainties without guessing an aggregate or silently switching the requested chart type.

For a strictly local visual edit, inspect the actual target SVG object's ID and prior attributes. An example plan for a path currently filled with #185b83 is {"edits":[{"id":"bar-fill","expect_attributes":{"fill":"#185b83"},"attributes":{"fill":"#1b675a"}}]}. For inherited attributes, target the right group first. Replot altered values from the actual updated data and compare the new evidence mapping.

~~~sh
python scripts/chart_pipeline.py /input/materials/original.svg /app/work/edit-plan.json /app/output --edit-svg --dpi 300
~~~

To edit via replot when appropriate, keep source hashes and unaffected data mappings fixed, regenerate with the reviewed spec, and compare point-map and the actual figure. Deliver the input selection, mapping, reproducible spec, vector chart, real PNG/PDF and editing/export checks required by the original case contract.
