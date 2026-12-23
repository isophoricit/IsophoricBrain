# IsophoricBrain

<p align="center">
  <img src="assets/isophoric-brain-logo.png" alt="Isophoric Brain logo" width="320">
</p>

IsophoricBrain takes measurements on the midline sagittal view of a brain MRI
(skull-base cisterns, pituitary height, brainstem angles, tonsil position and
similar), compares them with published reference values, and points out the
ones that fall outside a published cut-off as worth a specialist's look. Every
reference value carries its source.

## Status

Version 0.1 is the deterministic core only: geometry, edge-finding along a
line, the reference table, the Bern score and the report. The user supplies
the landmark points or the measured values. Automatic landmark detection is
planned and is not present.

## What it is not

- It is not a medical device and it is not for diagnosis. It does arithmetic
  on the points and values it is given.
- Results depend on where the landmarks are put. Landmark placement follows
  the user's reading of the cited paper; the program only does the arithmetic.
  The exact anatomical landmark definitions used by the source papers have not
  all been checked against the papers' supplements.
- A low-resolution or screen-captured image raises the measurement error.
- Some reference rows were taken from the abstract of the source only. The
  `evidence` column says which (`full text` or `abstract`).
- A value outside a published cut-off is a reason to ask a specialist to look
  at the images, and nothing more.

## Install

Python 3.10 or later. The core uses the standard library only.

```
pip install -e .
```

To measure gaps on an image file, install with Pillow:

```
pip install -e .[image]
```

The command is `isophoricbrain`; `python -m isophoricbrain` does the same.

## Quick examples

The outputs below were produced by running the commands.

### List reference rows

```
$ isophoricbrain references --measurement mamillopontine_distance_mm
mamillopontine_distance_mm  [dobrocky2019_mamillopontine_distance]
  population: 60 controls; 56 patients with a proven spinal CSF leak
  mean 7.5, SD 1.1 mm
  cut-off: <= 6.5 mm
  source wording for values past the cut-off: Bern score item (1 point)
  note: mean and sd are for the controls
  source: Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587
          https://pubmed.ncbi.nlm.nih.gov/30776059/
  evidence: full text

mamillopontine_distance_mm  [shah2013_mamillopontine_distance]
  mean 7.0, SD 1.3 mm
  cut-off: <= 5.5 mm
  source wording for values past the cut-off: reported as abnormal in intracranial hypotension
  note: mean and sd are the normal values given in the abstract
  source: Shah LM, et al. AJR Am J Roentgenol 2013
          https://pubmed.ncbi.nlm.nih.gov/23345364/
  evidence: abstract

2 reference row(s).
```

Without `--measurement` the whole table (20 rows) is listed.

### Compare one value

```
$ isophoricbrain compare suprasellar_cistern_mm 3.5
suprasellar_cistern_mm = 3.50 mm
  - outside the published cut-off (<= 4.0 mm; Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587)
      source wording: Bern score item (2 points)
      z-score -1.58 against mean 6.5, SD 1.9 mm (60 controls; 56 patients with a proven spinal CSF leak)
      note: mean and sd are for the controls
      evidence: full text; https://pubmed.ncbi.nlm.nih.gov/30776059/

This is not a medical device and does not diagnose. It does arithmetic on points and values supplied by the user and compares the results with published values.
```

### Bern score

The Bern score for spontaneous intracranial hypotension (Dobrocky 2019) has
six items. Items that are not given are left unassessed, and the total is then
reported as a range.

```
$ isophoricbrain bern --suprasellar 3.2 --prepontine 4.6 --mamillopontine 7.2
Bern score (Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587; https://pubmed.ncbi.nlm.nih.gov/30776059/)
  Pachymeningeal enhancement: not assessed (would add 2)
  Venous sinus engorgement: not assessed (would add 2)
  Suprasellar cistern <= 4.0 mm: criterion met (3.20 mm), 2 of 2
  Subdural fluid collection: not assessed (would add 1)
  Prepontine cistern <= 5.0 mm: criterion met (4.60 mm), 1 of 1
  Mamillopontine distance <= 6.5 mm: criterion not met (7.20 mm), 0 of 1
  Points from assessed items: 3
  Total: between 3 and 8
  Class if all unassessed items are absent: intermediate probability of a spinal CSF leak (total 3 to 4)
  Class if all unassessed items are present: high probability of a spinal CSF leak (total 5 or more)
  Caveats:
  - 3 of 6 items were not assessed (Pachymeningeal enhancement, Venous sinus engorgement, Subdural fluid collection). The total lies between 3 and 8; the points shown count the assessed items only.
  - The class cannot be fixed until the unassessed items are assessed: it is intermediate if all of them are absent and high if all of them are present.
  - The distance items depend on where the measurement points were placed and on the image resolution.
  - The classes are the probability classes for a spinal CSF leak published in Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587 (https://pubmed.ncbi.nlm.nih.gov/30776059/). The score does not diagnose.
  - Reported, not independently checked from full text: in one study of 90 people without suspected intracranial hypotension, 22% scored in the intermediate class (https://www.ajnr.org/content/46/9/1925).

This is not a medical device and does not diagnose. It does arithmetic on points and values supplied by the user and compares the results with published values.
```

The other three items take `yes`, `no` or `unknown`:
`--enhancement`, `--engorgement`, `--subdural`.

### Measure from a landmarks file

`examples/landmarks.example.json` holds made-up coordinates. No image is given
here, so the two gap measurements are listed as not measured. The output is
shortened where marked `[...]`.

```
$ isophoricbrain measure --landmarks examples/landmarks.example.json
isophoricbrain 0.1.0
This is not a medical device and does not diagnose. It does arithmetic on points and values supplied by the user and compares the results with published values.

Pixel spacing: 0.5 x 0.5 mm

Measurements
  mamillopontine_distance_mm             6.02 mm  (from landmarks: mamillary_body_inferior, pons_superior)
  pituitary_height_mm                    5.50 mm  (from landmarks: pituitary_top, pituitary_bottom)
  corpus_callosum_length_mm             68.18 mm  (from landmarks: cc_genu_anterior, cc_splenium_posterior)
  tonsil_below_foramen_magnum_mm         2.76 mm  (from landmarks: basion, opisthion, tonsil_tip)
  dens_above_mcrae_mm                   -5.73 mm  (from landmarks: basion, opisthion, dens_tip)
  clivo_axial_angle_deg               162.08 deg  (from landmarks: basion, clivus_top, c2_posterior_top, c2_posterior_bottom)
  pontomesencephalic_angle_deg         64.84 deg  (from landmarks: midbrain_anterior_near_junction, midbrain_anterior_far, pons_anterior_near_junction, pons_anterior_far)
  corpus_callosum_genu_thickness_mm     11.00 mm  (supplied value)

Not measured
  suprasellar_cistern_mm: no image supplied; a gap is measured on the image
  prepontine_cistern_mm: no image supplied; a gap is measured on the image

Comparison with published values
  mamillopontine_distance_mm = 6.02 mm
    - outside the published cut-off (<= 6.5 mm; Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587)
        source wording: Bern score item (1 point)
        z-score -1.34 against mean 7.5, SD 1.1 mm (60 controls; 56 patients with a proven spinal CSF leak)
        note: mean and sd are for the controls
        evidence: full text; https://pubmed.ncbi.nlm.nih.gov/30776059/
    - within the published range (cut-off <= 5.5 mm; Shah LM, et al. AJR Am J Roentgenol 2013)
        z-score -0.75 against mean 7.0, SD 1.3 mm
        note: mean and sd are the normal values given in the abstract
        evidence: abstract; https://pubmed.ncbi.nlm.nih.gov/23345364/
  [...]
  tonsil_below_foramen_magnum_mm = 2.76 mm
    - within the published range (cut-off > 5.0 mm; Barkovich AJ, et al. AJNR 1986)
        note: positive = below the basion-opisthion line; normal mean 1 mm above (range 8 above to 5 below)
        evidence: abstract; https://pubmed.ncbi.nlm.nih.gov/3096099/
  [...]

Outside a published cut-off (worth a specialist's look)
  mamillopontine_distance_mm

[... the Bern score and the caveats follow ...]
```

Options:

- `--spacing MM` gives the pixel size in millimetres, as one number or as
  `SX,SY` for pixels that are not square. It overrides `spacing_mm` in the
  file. One of the two must be present.
- `--image FILE` gives the grayscale image on which the `gaps` are measured
  (needs Pillow).
- `--json` prints the whole result as JSON.

## Reference table

The table is `src/isophoricbrain/data/references.csv`. Summary:

| Measurement key | Reference values | Cut-off | Evidence | Source |
| --- | --- | --- | --- | --- |
| `suprasellar_cistern_mm` | controls: mean 6.5, SD 1.9 mm | <= 4.0 mm (Bern score item, 2 points) | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `prepontine_cistern_mm` | controls: mean 6.1, SD 1.5 mm | <= 5.0 mm (Bern score item, 1 point) | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `mamillopontine_distance_mm` | controls: mean 7.5, SD 1.1 mm | <= 6.5 mm (Bern score item, 1 point) | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `mamillopontine_distance_mm` | mean 7.0, SD 1.3 mm | <= 5.5 mm | abstract | [Shah 2013](https://pubmed.ncbi.nlm.nih.gov/23345364/) |
| `pituitary_height_mm` | controls: mean 4.9, SD 1.5 mm | none | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `pituitary_height_mm` | adult women: mean 5.35, SD 1.2 mm | none | abstract | [Tsunoda 1997](https://pubmed.ncbi.nlm.nih.gov/9090422/) |
| `pituitary_height_mm` | adult men: mean 4.93, SD 1.0 mm | none | abstract | [Tsunoda 1997](https://pubmed.ncbi.nlm.nih.gov/9090422/) |
| `pontomesencephalic_angle_deg` | controls: mean 60.4, SD 7.3 deg | none | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `pontomesencephalic_angle_deg` | mean 65, SD 9.9 deg | <= 50 deg | abstract | [Shah 2013](https://pubmed.ncbi.nlm.nih.gov/23345364/) |
| `tonsil_below_foramen_magnum_mm` | none in this sign convention | > 5.0 mm below the basion-opisthion line (3-5 mm borderline) | abstract | [Barkovich 1986](https://pubmed.ncbi.nlm.nih.gov/3096099/) |
| `clivo_axial_angle_deg` | mean 158.2, SD 9.8 deg | < 135 deg | full text | [PMC5748419](https://pmc.ncbi.nlm.nih.gov/articles/PMC5748419/) |
| `pb_c2_distance_mm` | none | >= 9.0 mm (derived in children and young adults) | abstract | [Grabb 1999](https://pubmed.ncbi.nlm.nih.gov/10069589/) |
| `pb_c2_distance_mm` | adults on CT: mean 6.5, SD 2.1 mm | none | abstract | [PMID 24313675](https://pubmed.ncbi.nlm.nih.gov/24313675/) |
| `dens_above_mcrae_mm` | mean -5.0, SD 1.8 mm (the dens tip is 5 mm below the line) | > 0 mm (dens tip above the McRae line) | abstract | [PMID 19070699](https://pubmed.ncbi.nlm.nih.gov/19070699/) |
| `corpus_callosum_length_mm` | 436 adults: mean 68, SD 5 mm | none | full text | [PMC6737445](https://pmc.ncbi.nlm.nih.gov/articles/PMC6737445/) |
| `corpus_callosum_genu_thickness_mm` | 436 adults: mean 10.7, SD 1.8 mm | none | full text | [PMC6737445](https://pmc.ncbi.nlm.nih.gov/articles/PMC6737445/) |
| `corpus_callosum_height_mm` | 436 adults: mean 24.7, SD 3 mm | none | full text | [PMC6737445](https://pmc.ncbi.nlm.nih.gov/articles/PMC6737445/) |
| `midbrain_diameter_mm` | none | < 9.35 mm (reported together with the ratio below) | abstract | [Massey 2013](https://pubmed.ncbi.nlm.nih.gov/23616165/) |
| `midbrain_pons_ratio` | none | < 0.52 | abstract | [Massey 2013](https://pubmed.ncbi.nlm.nih.gov/23616165/) |
| `retrocerebellar_csf_ap_mm` | none | > 10 mm (with normal vermis and no mass effect) | full text | [PMC12665488](https://pmc.ncbi.nlm.nih.gov/articles/PMC12665488/) |

A row with a cut-off is reported as "outside the published cut-off" or
"within the published range". A row with a mean and SD also gives a z-score.
A row without a cut-off gives the z-score only and is never reported as
outside. `isophoricbrain references` prints the full rows, including the
source's own wording for values past each cut-off.

## Landmarks file

```json
{
  "spacing_mm": 0.5,
  "landmarks": {
    "pituitary_top": [200, 228],
    "pituitary_bottom": [200, 239],
    "basion": [240, 330],
    "opisthion": [310, 340],
    "tonsil_tip": [285, 342]
  },
  "gaps": [
    {"measurement": "suprasellar_cistern_mm", "from": [215, 205], "to": [215, 225], "polarity": "dark"}
  ],
  "values": {"corpus_callosum_genu_thickness_mm": 11.0},
  "findings": {"pachymeningeal_enhancement": null}
}
```

Coordinates are `[x, y]` in pixels, x to the right and y downwards.

- `landmarks` (name -> point). A measurement is computed when all of its
  landmarks are present and skipped otherwise.
- `gaps` (optional). Each entry is a line across a fluid space, from one
  point to another (a landmark name or `[x, y]`). The width is measured on
  the image between the two half-height edges of the intensity profile.
  `polarity` is `dark` (the default; fluid on a T1-weighted image) or
  `bright`. `half_width` (default 1) is the number of pixels averaged on
  either side of the line; a larger value averages image noise down. Draw the
  line at a right angle to the gap, starting and ending well inside the
  tissue on either side.
- `spacing_mm` (optional if `--spacing` is given): one number, or `[sx, sy]`.
- `values` (optional): measurement key -> value, for anything measured some
  other way. These are compared with the table as they are.
- `findings` (optional): Bern score items as `true`, `false` or `null`
  (`pachymeningeal_enhancement`, `venous_sinus_engorgement`,
  `subdural_fluid_collection`, and the three distance items if they were
  judged by eye).
- `inferior_direction` (optional): where the feet are on the image: `down`
  (the default), `up`, `left`, `right` or `[dx, dy]`. It sets the sign of the
  two measurements taken from the basion-opisthion line. With the default, a
  standard sagittal view works whether the face is to the left or the right.
- `comment` (optional): free text, ignored.

Landmarks and the measurements they produce:

| Measurement key | Landmarks | Computed as |
| --- | --- | --- |
| `mamillopontine_distance_mm` | `mamillary_body_inferior`, `pons_superior` | distance between the two points |
| `pituitary_height_mm` | `pituitary_top`, `pituitary_bottom` | distance between the two points |
| `corpus_callosum_length_mm` | `cc_genu_anterior`, `cc_splenium_posterior` | distance between the two points |
| `tonsil_below_foramen_magnum_mm` | `basion`, `opisthion`, `tonsil_tip` | perpendicular distance from `tonsil_tip` to the basion-opisthion line; positive below the line |
| `dens_above_mcrae_mm` | `basion`, `opisthion`, `dens_tip` | perpendicular distance from `dens_tip` to the basion-opisthion (McRae) line; positive above the line |
| `clivo_axial_angle_deg` | `clivus_top`, `clivus_bottom` (or `basion`), `c2_posterior_top`, `c2_posterior_bottom` | angle between the clivus line and the line along the posterior surface of the C2 body; 180 degrees when they are in one straight line |
| `pontomesencephalic_angle_deg` | `midbrain_anterior_near_junction`, `midbrain_anterior_far`, `pons_anterior_near_junction`, `pons_anterior_far` | angle between the anterior surface of the midbrain and the anterior surface of the pons, each taken as a direction leading away from the pontomesencephalic junction |
| `suprasellar_cistern_mm`, `prepontine_cistern_mm` | a `gaps` line | width between half-height edges on the image |

Where exactly each point belongs is the user's reading of the cited paper.
The program does not check it.

## Use from Python

```python
from isophoricbrain import bern, measure, references, report

result = measure.measure(
    landmarks={"pituitary_top": [200, 228], "pituitary_bottom": [200, 239]},
    spacing_mm=0.5,
)
print(result.values)                       # {'pituitary_height_mm': 5.5}
for row in references.compare("pituitary_height_mm", 5.5):
    print(row.reference.citation, row.z_score, row.flagged)
print(bern.bern_score(suprasellar_cistern=3.2).max_total)
print(report.render_text(report.build_report(result, spacing_mm=(0.5, 0.5))))
```

## Planned work

- DICOM and NIfTI input, with pixel spacing read from the file
- Selection of the midline slice
- Automatic landmark detection
- More reference tables, with age and sex bands
- A viewer overlay that shows the landmarks and lines on the image

## Contributing

Issues and pull requests are welcome. A new or changed reference value needs
its source: a citation, a PubMed or PMC link, and whether it was taken from
the full text or the abstract. Do not add scans or other image files to the
repository; the tests build their own synthetic images.

Run the tests with:

```
python -m unittest discover -s tests -v
```

(after `pip install -e .`, or with `PYTHONPATH=src`).

## Licence

Apache-2.0. See `LICENSE`.
