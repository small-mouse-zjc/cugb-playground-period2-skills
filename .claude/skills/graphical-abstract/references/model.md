# Graphical abstract model and source records

Index only source files actually used, and build a single-page native SVG and matching PDF/PNG after making a reviewed model.

~~~sh
python scripts/source_index.py --root /input --file materials/paper.pdf --out /app/work/index.json
python scripts/abstract.py build /app/work/abstract-model.json /app/work/index.json /app/output --dpi 300
~~~

The model takes lang "en" or "zh", optional layout "stacked" for a vertical page and optional export_width_mm. Choose title and aspect appropriate for the case. question, finding and conclusion are separate claims, and methods is an ordered array. An unsupported section can be omitted, and produces a visible missing-evidence indication. Keep meaningful case limitations in the conclusion claim, with source. If a method contains parallel tasks, use text or visual encoding consistent with the actual workflow. A bullet list alone does not declare causality or chronology.

Each claim carries an id, short text and one or more sources. Use source record IDs with exact quote or image observations; source text may be longer than the rendered claim. Quotes anchor claims but still require interpretation. A conceptual visual borrowed from an original figure needs its own evidence and location. Keep markers for different groups in result comparisons directly labeled.

## Synthetic input and example

For this example, one notes.txt file contains four lines:

~~~text
Can thicker card reduce transmission?
Measure material thickness with a gauge.
The Reference card measured 1.2 mm and the Thick card measured 2.3 mm.
Thickness applies to these two measured cards.
~~~

Index notes.txt and replace SRC1–SRC4 with the four actual IDs. This is a technique demonstration, not a scientific answer.

~~~json
{
  "title":"Card thickness comparison",
  "lang":"en",
  "question":{"id":"q-card","text":"Can thicker card reduce transmission?","sources":[{"ref":"SRC1","quote":"Can thicker card reduce transmission?"}]},
  "methods":[{"id":"m-gauge","text":"Measure card thickness with a gauge","sources":[{"ref":"SRC2","quote":"Measure material thickness with a gauge."}]}],
  "finding":{"id":"f-card","text":"The thick card measured 2.3 mm","sources":[{"ref":"SRC3","quote":"The Reference card measured 1.2 mm and the Thick card measured 2.3 mm."}]},
  "conclusion":{"id":"c-card","text":"Thickness applies to these two measured cards","sources":[{"ref":"SRC4","quote":"Thickness applies to these two measured cards."}]},
  "metrics":[{"id":"card-width","label":"Thickness","unit":"mm","basis":"ratio",
    "points":[
      {"id":"ref-mark","group":"Reference","value":"1.2","source_text":"1.2 mm","sources":[{"ref":"SRC3","quote":"Reference card measured 1.2 mm"}]},
      {"id":"thick-mark","group":"Thick","value":"2.3","source_text":"2.3 mm","sources":[{"ref":"SRC3","quote":"Thick card measured 2.3 mm"}]}
    ]}]
}
~~~

Result preview has labeled research question/methods/principal finding and a lower conclusion stripe. A ratio basis uses bars only for nonnegative comparable values with a meaningful zero and a positive maximum. Each metric has its own scale, with exact value and original unit printed beside each group. Omitting basis uses direct values. Keep signed changes, arbitrary-zero scales, unsupported percentages or unmatched measures in direct forms with clear context. Numeric glyphs and marks remain editable.

For a local change, find the actual leaf object ID from the existing SVG, and supply the exact old content. Example: {"edits":[{"id":"c-card-line-1","expect_text":"Thickness applies to these two measured cards","text":"Measured for these two cards"}]}. Apply:

~~~sh
python scripts/abstract.py edit /input/materials/current.svg /app/work/edit.json /app/output --dpi 300
~~~

Export-check.json describes included sections, encoding choices and actual render results. The visual audit is still required at the expected size. For technical journal color and font requirements, verify from the actual export. Report unverified scientific inferences and missing inputs in the case result.
