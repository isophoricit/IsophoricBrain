# IsophoricBrain

<p align="center">
  <img src="assets/isophoric-brain-logo.png" alt="Isophoric Brain logo" width="320">
</p>

IsophoricBrain takes measurements on the midline sagittal view of a brain MRI
(skull-base cisterns, pituitary height, brainstem angles, tonsil position and
similar), compares them with published reference values, and points out the
ones that fall outside a published cut-off as worth a specialist's look. For
each of those it names the condition the published study linked the value
with, as a lead for the clinician to look into. Every reference value carries
its source.

## Status

Version 0.8 is an early version. It has a measuring screen on which you place
points and lines on a picture, a video frame or a slice of a DICOM or NIfTI
scan; a landmark finder that proposes most of the points by itself; the
measurements with their comparison against published values; the Bern score;
and leads for the clinician.

**The landmark finder is not accurate enough to be relied on.** On open
scans it had not seen, between one in four and three in four of its
values were close enough, depending on the measurement (see "How exact it
is"). Check every point it places and move the ones that are off. The
arithmetic on points you have placed or checked yourself does not depend on
the finder.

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
- The leads for the clinician are not diagnoses and not probabilities. A lead
  says that a published study linked a value on that side of its cut-off with
  the condition named. A value past a cut-off can have other causes, and a
  value within a cut-off does not rule the condition out.

## Install

Python 3.10 or later. The core uses the standard library only. The part of
the measuring screen that opens scan files comes already built, so nothing
else has to be installed for it.

```
pip install -e .
```

To measure gaps on an image file, install with Pillow:

```
pip install -e .[image]
```

The command is `isophoricbrain`; `python -m isophoricbrain` does the same.

## Measuring screen

```
isophoricbrain screen
```

This opens a page in the web browser. Open a picture, a video (and pick a
frame of it) or scan files (and pick a slice), then choose an item in the
list and click it onto the picture. The measurements, their comparison with
the reference table and the leads for the clinician update as the points
move.

<p align="center">
  <img src="assets/measuring-screen.jpg" alt="The measuring screen with the practice picture" width="900">
</p>

- **The picture stays on the computer.** The page is served by the program
  itself on 127.0.0.1 and loads nothing from the internet. The picture is held
  in the program's memory for the gap measurements and is not written to disk.
- **Same numbers as the command line.** The page does no arithmetic of its
  own. It sends the points to the program, which runs the code behind
  `isophoricbrain measure`.
- **Scan files.** "Open scan files" takes DICOM files (one file, or all the
  files of one series, which are put in order by their position) or one NIfTI
  file (`.nii` or `.nii.gz`). Step through the slices, choose the one to
  measure on and press "Use this slice". The pixel size is taken from the
  file. A NIfTI file can be viewed from the side, the front or the top; it is
  shown with the top of the head up, and side views have the face at the
  left. Slices whose pixels are not square are redrawn with square pixels.
  The files are read in the web browser on this computer. Patient details in
  a DICOM file are not shown, kept or sent. Compressed DICOM files are
  decoded in the page. A DICOM file that holds many frames opens with each
  frame as a slice.
- **Brightness and contrast.** Two sliders under the picture change how it
  is shown, for a scan slice, a video frame or a picture file. For a scan
  slice they move and narrow the range of scan values that runs from black
  to white, starting from the file's own setting when it has one. "Reset"
  goes back to the picture as it was opened. The file is not changed. Gap
  lines are measured on the picture as it is shown, so set these before
  placing gap lines.
- **Find the points.** The program proposes most of the points and the two
  cistern gap lines itself; see "Landmark finder" below. A point it placed
  has a dashed ring round it and is marked in the list until the user moves
  it, a gap line it drew is marked in the list the same way, and the report
  names what was placed by the program and not moved since.
- **Margins.** Beside each value stands how far it can be off, and under each
  cut-off whether the value is past it by more than that; see "How exact it
  is" below.
- **Points** are placed with a click and moved by dragging. The arrow keys
  move the chosen point by one pixel, or by a tenth of a pixel with Shift.
  Delete removes it, Ctrl+Z undoes the last change and the mouse wheel zooms.
- **Gap lines** (suprasellar and prepontine cistern) are two clicks across the
  fluid space. The two edges that were found are marked on the line.
- **Straight lines** serve the lengths in the reference table that have no
  landmark definition (for example `midbrain_diameter_mm`). A midbrain line
  and a pons line together give `midbrain_pons_ratio`.
- **Pixel size.** Type the millimetres per pixel, or draw the calibration
  line over something of known length on the picture and type that length.
  Without a pixel size the screen reports angles and ratios only, taking the
  pixels as square.
- **Findings judged by eye.** The three Bern score items that are not
  measured with a line are set to present, absent or not assessed.
- **Person scanned.** Age and sex are optional. Some rows of the reference
  table are for one age range or one sex; with these filled in, only the
  rows that fit are used. Without them such rows are counted on the screen
  but are not used: they make no lead and rule nothing out.
- **Leads for the clinician.** See the section of that name below.
- **Saving.** The points file is a landmarks file for
  `isophoricbrain measure`. The report is saved as text, and the picture can
  be saved with the marks drawn on it (a PNG file), whether it came from a
  picture file, a video frame or a scan slice.
- **The files that are opened are never changed.** The program only reads
  them. Each save is a new file, handed to the web browser as a download and
  named after the picture, what was saved and the time, for example
  `head-slice-12-marked-20310105-090703.png`. A save never takes the name of
  a file that was opened or saved earlier in the session. The command line
  writes no files at all.
- **Practice picture.** A drawing of bands, a bar and crosses of known size,
  for trying the screen. It is not anatomy and was not made from a scan.

`--port N` sets the port (default 8733, or a free port when that one is
taken) and `--no-browser` starts the program without opening a browser. Stop
it with Ctrl+C. Which video files open depends on the web browser.

## Landmark finder

"Find the points" on the measuring screen, or

```
isophoricbrain find PICTURE [--region X0,Y0,X1,Y1] [--genu X,Y --splenium X,Y]
                            [--spacing MM] [--document | --json]
isophoricbrain find SCAN.nii.gz [--slice N] [--document | --json]
```

Given a picture, the program works on that picture. Given a scan file, it
finds the midline slice itself: a head is nearly a mirror image of itself,
and the slice whose two sides are most alike is the midline. Give it the scan
file where there is one; on a single picture it cannot always tell the midline
slice from its neighbour.

**What it does.** It lays the midline picture of an average adult brain over
yours (moving, turning, resizing and mirroring it), looks round each landmark
for the place that agrees best, and then for the border of the structure
there. It carries one average for scans made without a contrast agent and one
for scans made with it. The points at the skull base and on C2 are found by
following the brainstem down the picture and by their likeness to the same
places on 49 marked open scans; the program holds averages only, it holds no
scan. It is plain arithmetic, gives the same answer each time, and downloads
nothing.

**What it places:** the ends of the corpus callosum, the top and bottom of the
pituitary gland, the mamillary body, the upper border of the pons, the front
of the midbrain and pons, the upper clivus, the basion, the opisthion, the tip
of the dens, the lowest point of the cerebellum, two points on the back of C2,
and the two cistern gap lines where it can measure the gap. The ruler lines
are left to you.

**What the picture has to be:** T1-weighted (fluid dark), the slice through
the middle of the head, with the head filling most of the picture. The head
may lie any way round. For a picture that shows other things too, draw a box
round the head ("Find inside a box", or `--region`). Other pictures are
refused with a message.

**When the picture is refused:** place the two ends of the corpus callosum
yourself and run the finder again (on the command line, `--genu` and
`--splenium`). It then works from those two points. In this mode the picture
is not checked, so it will also place points on a picture that is not a
midline view.

A picture usually takes a few seconds; one that has to be turned, or that is
refused, can take up to a minute. `--document` prints a landmarks document for
`isophoricbrain measure`. The program writes no file; redirect the output to
keep it.

**Look here first.** Where the picture does not look like the average near a
point, the report, the JSON result (`unlike_average`) and the measuring screen
list that place above the measurements. Either the point is wrong or the
anatomy there is unusual; look at these places first. An empty list does not
say that the anatomy is as usual: on 29 people with a pituitary tumour it named
the gland in 19.

Every point is a proposal. Move the ones that are off before using the
numbers.

### How exact it is

This is version 0.8 on open scans that were kept back while it was built. The
marks it is compared with were made by software, not by a person. No radiologist or
other clinician made or checked these marks, so the table shows how often
the program agrees with them and is not a validation. A value the program could
not give counts as a miss.

| Measurement | Close enough means within | Scans | Close enough |
| --- | --- | --- | --- |
| Corpus callosum length | 1.25 mm | 20 | 75% |
| Mamillopontine distance | 0.75 mm | 18 | 67% |
| Pituitary height | 0.75 mm | 20 | 45% |
| Prepontine cistern | 0.75 mm | 20 | 45% |
| Suprasellar cistern | 0.75 mm | 20 | 40% |
| Tonsil position | 1 mm | 34 | 38% |
| Tip of the dens against the McRae line | 1 mm | 33 | 36% |
| Pontomesencephalic angle | 2.5 degrees | 20 | 30% |
| Clivo-axial angle | 2.5 degrees | 17 | 24% |

- **Unusual anatomy is where it fails most.** It starts from an average
  healthy head, so on a large mass, brain sagging or a malformation it
  tends to report the average, not the person. On 25 people with a pituitary
  tumour whose outline had been drawn by people, its pituitary height was
  within 0.75 mm in one; in ten it gave no value.
- **Clinical scans with thick slices** do worse than thin research scans at the
  skull base: about one in four of the tonsil and dens values were within 1 mm.
- **The tonsil is measured on the midline slice.** The tonsils hang to either
  side of the midline and often reach about 5 mm lower there. A tonsil
  position within the cut-off on the midline slice does not rule out a low
  tonsil.
- Children have not been tested.

**The margin.** Beside each value stands how far it can be off, and for each
cut-off whether the value is past it by more than that. For a point you placed
or moved it is half a pixel diagonal; your own error in choosing the place comes on
top. For a point the program placed it is how far nine in ten of its points
lay from the marks on thin-slice research scans of healthy adults. On clinical
scans with thick slices only about six in ten of the points at the foramen
magnum lay within it, so there a value can be further off than its margin
says. Where a point has never been checked the margin is "not known".

**Where the averages come from.** The average picture is from the MNI ICBM 152
non-linear asymmetric 2009c atlas (Fonov et al., NeuroImage
2011;54(1):313-327), copyright 1993-2004 Louis Collins, McConnell Brain Imaging
Centre, Montreal Neurological Institute, McGill University; the notice is in
`src/isophoricbrain/data/midline_template.LICENSE.txt`. The average for scans
with a contrast agent is from OpenNeuro ds004471 (CC0). The learnt places at
the skull base are from Spine Generic (Cohen-Adad et al., Scientific Data 8,
219 (2021), CC BY 4.0) and AOMIC-ID1000 (Snoek et al., Scientific Data 8, 85
(2021), CC0). See `NOTICE`.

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
  lead for the clinician: Intracranial hypotension (low spinal fluid pressure, for example from a spinal fluid leak)
  note: mean and sd are for the controls
  source: Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587
          https://pubmed.ncbi.nlm.nih.gov/30776059/
  evidence: full text

mamillopontine_distance_mm  [shah2013_mamillopontine_distance]
  mean 7.0, SD 1.3 mm
  cut-off: <= 5.5 mm
  source wording for values past the cut-off: reported as abnormal in intracranial hypotension
  lead for the clinician: Intracranial hypotension (low spinal fluid pressure, for example from a spinal fluid leak)
  note: mean and sd are the normal values given in the abstract
  source: Shah LM, et al. AJR Am J Roentgenol 2013
          https://pubmed.ncbi.nlm.nih.gov/23345364/
  evidence: abstract

mamillopontine_distance_mm  [tian2016_mamillopontine_distance]
  population: 26 patients with intracranial hypotension confirmed by lumbar puncture; 26 matched healthy volunteers
  mean 6.9, SD 1.1 mm
  cut-off: < 6.4 mm
  source wording for values past the cut-off: diagnostic threshold for intracranial hypotension (sensitivity 73.1%, specificity 73.1%, area under the curve 0.774)
  lead for the clinician: Intracranial hypotension (low spinal fluid pressure, for example from a spinal fluid leak)
  note: mean and sd are for the controls (the healthy volunteers); the abstract gives the cut-off without a sign; the values were lower in the patients, so a value below it is taken as the side the study linked with the condition
  source: Tian W, et al. Clin Neurol Neurosurg 2016;141:71-6
          https://pubmed.ncbi.nlm.nih.gov/26745515/
  evidence: abstract

mamillopontine_distance_mm  [yildiz2026_mamillopontine_distance]
  population: 57 patients with idiopathic intracranial hypertension (50 female, mean age 37); 57 matched controls
  cut-off: < 6.35 mm
  source wording for values past the cut-off: cut-off for idiopathic intracranial hypertension (sensitivity 66.7%, specificity 70.2%, area under the curve 0.710)
  lead for the clinician: Idiopathic intracranial hypertension (raised spinal fluid pressure with no cause found)
  note: the abstract gives the cut-off without a sign; the values were lower in the patients, so a value below it is taken as the side the study linked with the condition. Other sources link the same low side with intracranial hypotension, the opposite condition
  source: Yildiz B, et al. Acta Neurol Belg 2026;126(3):967-976
          https://pubmed.ncbi.nlm.nih.gov/41489852/
  evidence: abstract

4 reference row(s).
```

Without `--measurement` the whole table (67 rows) is listed.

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
isophoricbrain 0.8.0
This is not a medical device and does not diagnose. It does arithmetic on points and values supplied by the user and compares the results with published values.

Pixel spacing: 0.5 x 0.5 mm

Measurements
  mamillopontine_distance_mm             6.02 mm  +/- 0.5 mm  (from landmarks: Mamillary body, lower border; Pons, upper border)
      margin: the pixel alone; a person's own error in placing the points comes on top
      check: the points were placed or moved by a person; no check failed
  pituitary_height_mm                    5.50 mm  +/- 0.5 mm  (from landmarks: Pituitary gland, top; Pituitary gland, bottom)
  [...]
  tonsil_below_foramen_magnum_mm         2.76 mm  +/- 0.44 mm  (from landmarks: Basion (front edge of the foramen magnum); Opisthion (rear edge of the foramen magnum); Cerebellar tonsil, tip)
  [...]
  clivo_axial_angle_deg               162.08 deg  +/- 1.6 deg  (from landmarks: Basion (front edge of the foramen magnum); Clivus, top; C2 body rear surface, top; C2 body rear surface, bottom)
  [...]
  corpus_callosum_genu_thickness_mm     11.00 mm  margin not known  (supplied value)
      margin: the value was supplied, so how it was measured is not known
      check: not applicable to a supplied value

System errors: checks of the placement and the slice
  not made: whether the slice is the midline is not recorded; a single picture cannot tell it

[... how to read a value past a cut-off ...]

Not measured
  suprasellar_cistern_mm: no image supplied; a gap is measured on the image
  prepontine_cistern_mm: no image supplied; a gap is measured on the image

Comparison with published values
  mamillopontine_distance_mm = 6.02 mm +/- 0.5 mm
    - outside the published cut-off (<= 6.5 mm; Dobrocky T, et al. JAMA Neurol 2019;76(5):580-587)
        within the margin of the cut-off: a small shift of the points could account for it; check the points
        source wording: Bern score item (1 point)
        z-score -1.34 against mean 7.5, SD 1.1 mm (60 controls; 56 patients with a proven spinal CSF leak)
        note: mean and sd are for the controls
        evidence: full text; https://pubmed.ncbi.nlm.nih.gov/30776059/
    - within the published range (cut-off <= 5.5 mm; Shah LM, et al. AJR Am J Roentgenol 2013)
        inside the cut-off by more than this measurement's margin (the pixel alone, without the person's own error)
        z-score -0.75 against mean 7.0, SD 1.3 mm
        note: mean and sd are the normal values given in the abstract
        evidence: abstract; https://pubmed.ncbi.nlm.nih.gov/23345364/
  [...]
  tonsil_below_foramen_magnum_mm = 2.76 mm +/- 0.44 mm
    - within the published range (cut-off > 3.0 mm; Barkovich AJ, et al. AJNR 1986)
        within the margin of the cut-off: a small shift of the points could account for it; check the points
        note: positive = below the basion-opisthion line; normal mean 1 mm above (range 8 above to 5 below)
        evidence: abstract; https://pubmed.ncbi.nlm.nih.gov/3096099/
  [...]
    - not used, rows for a set age or sex that was not given: mikulis1992_tonsil_position_age_0_9, mikulis1992_tonsil_position_age_10_29, mikulis1992_tonsil_position_age_30_79, mikulis1992_tonsil_position_age_80_89
  [...]

Outside a published cut-off (worth a specialist's look)
  mamillopontine_distance_mm
      within the margin of the cut-off: a small shift of the points could account for it; check the points

[... the Bern score follows ...]

Leads for the clinician
  These are leads for a clinician to look into, not diagnoses. Each one says that a published study linked a value on that side of its cut-off with the condition named. A value past a cut-off can have other causes, and a value within a cut-off does not rule the condition out.
  The order follows how much published evidence is behind the findings (full text of a peer-reviewed paper before abstract only). It is not a probability.

  1. Idiopathic intracranial hypertension (raised spinal fluid pressure with no cause found)
       The table has 1 measurement for this; the 1 taken is past a published cut-off.
       Past a published cut-off:
         - mamillopontine_distance_mm = 6.02 mm +/- 0.5 mm (cut-off < 6.35 mm)
           within the margin of the cut-off: a small shift of the points could account for it; check the points
           [...]

  Findings below the threshold of a published score, not counted as a lead:
    The source of the Bern score adds its six items up and reads a total of 2 or less as a low likelihood. Values past a single cut-off do not reach that on their own, so they are listed here and are not counted as a lead until the points counted reach 3.
    Intracranial hypotension (low spinal fluid pressure, for example from a spinal fluid leak)
      The table has 5 measurements for this; 1 of the 3 taken is past a published cut-off. The Bern score counts 1 point from what was assessed, which its source reads as a low likelihood, so this is not counted as a lead.
      Past a published cut-off:
        - mamillopontine_distance_mm = 6.02 mm +/- 0.5 mm (cut-off <= 6.5 mm)
          within the margin of the cut-off: a small shift of the points could account for it; check the points
          source wording: Bern score item (1 point)
          source wording for the group studied: 60 controls; 56 patients with a proven spinal CSF leak
          [...]
      Within the published cut-off:
        - mamillopontine_distance_mm = 6.02 mm +/- 0.5 mm (cut-off <= 5.5 mm; Shah LM, et al. AJR Am J Roentgenol 2013)
        [...]
      Not measured, so not ruled in or out: suprasellar_cistern_mm, prepontine_cistern_mm
      Bern score: between 1 and 9; see the Bern score section

  Checked, with nothing past a published cut-off:
    - Low-lying cerebellar tonsils (Chiari I malformation) (taken: tonsil_below_foramen_magnum_mm)
    [...]

  Not checked, because none of their measurements was taken:
    - Progressive supranuclear palsy (needs: midbrain_diameter_mm, midbrain_pons_ratio)
    - Mega cisterna magna (an enlarged fluid space behind the cerebellum) (needs: retrocerebellar_csf_ap_mm)

[... the caveats follow ...]
```

Options:

- `--spacing MM` gives the pixel size in millimetres, as one number or as
  `SX,SY` for pixels that are not square. It overrides `spacing_mm` in the
  file. One of the two must be present.
- `--image FILE` gives the grayscale image on which the `gaps` are measured
  (needs Pillow). For a points file made by `find SCAN --document` give the
  same scan file (`.nii` or `.nii.gz`): the slice the points lie on is cut
  from it again.
- `--age YEARS` and `--sex female|male` describe the person scanned. They
  override `age_years` and `sex` in the file. Rows of the reference table
  that are for another age or the other sex are then left out of the
  comparison. When they are not given, the rows for a set age or sex are
  named but not used: they put no measurement outside a cut-off and make no
  lead.
- `--json` prints the whole result as JSON, including the leads.

## Leads for the clinician

Each reference row with a cut-off names the condition its source linked the
values past that cut-off with. The report groups the comparisons by
condition:

- **A lead**: at least one measurement taken is past a published cut-off for
  the condition, or a Bern score finding judged by eye is marked present.
  The lead lists every such value with the source's own wording, the group
  the source studied, the citation and its link, then the values that are
  within their cut-offs, and the measurements for the same condition that
  were not taken.
- **Findings below the threshold of a published score, not counted as a
  lead.** This applies to intracranial hypotension, the one condition in the
  table whose source gives a rule for adding findings up. The Bern score
  reads a total of 2 or less as a low likelihood, so a lead is made only
  when the points counted from what was assessed reach 3. Below that the
  values past a cut-off are still listed in full, each with its source,
  under this heading. One value past one cut-off is common in people
  without the condition: on scans of 143 healthy volunteers measured by the
  program, 61 had at least one Bern item present and 2 reached 3 points.
- **Checked, with nothing past a published cut-off.**
- **Not checked**, with the reason: the measurements that would be needed
  were not taken, or the rows are for a set age or sex that was not given,
  or the rows are for another age or sex than the person scanned.

Rows for a set age or sex (for example the lengths of the corpus callosum by
age in children) are used only when the age and sex of the person scanned
are given. Without them such a row is listed, with whether the value is past
its cut-off, but it makes no lead and rules nothing out.

Two sources can link the same side of one measurement with different
conditions. A short mamillopontine distance is reported both in intracranial
hypotension and in idiopathic intracranial hypertension; both leads are then
shown, each with its own source.

The leads are ordered by how much published evidence is behind the findings.
Each measurement past a cut-off counts once, at the weight of its best
source: 1.0 for a row taken from the full text of a peer-reviewed paper and
0.7 for a row taken from the abstract only. A Bern score finding marked
present adds 1.0. The order is not a probability.

Conditions in the table now:

- Intracranial hypotension (low spinal fluid pressure, for example from a
  spinal fluid leak)
- Low-lying cerebellar tonsils (Chiari I malformation)
- Brainstem compression or deformity where the skull meets the spine
- Basilar invagination (the top of the spine sitting high in the skull base)
- Tall pituitary gland (the source names no cause)
- Progressive supranuclear palsy
- Mega cisterna magna (an enlarged fluid space behind the cerebellum)
- Idiopathic intracranial hypertension (raised spinal fluid pressure with no
  cause found)
- Short stature in children
- Short corpus callosum for the child's age (the source names no cause)
- Cerebral palsy (children aged 1 to 6)

A lead is a pointer to the published study, for a clinician to weigh with the
images and the history. The program does not diagnose.

## Reference table

The table is `src/isophoricbrain/data/references.csv`. Summary:

| Measurement key | Reference values | Cut-off | Row is for | Lead for the clinician | Evidence | Source |
| --- | --- | --- | --- | --- | --- | --- |
| `suprasellar_cistern_mm` | controls: mean 6.5, SD 1.9 mm | <= 4.0 mm | anyone | Intracranial hypotension | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `prepontine_cistern_mm` | controls: mean 6.1, SD 1.5 mm | <= 5.0 mm | anyone | Intracranial hypotension | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `mamillopontine_distance_mm` | controls: mean 7.5, SD 1.1 mm | <= 6.5 mm | anyone | Intracranial hypotension | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `pituitary_height_mm` | controls: mean 4.9, SD 1.5 mm | none | anyone | none | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `pituitary_height_mm` | none | >= 6.5 mm | anyone | Intracranial hypotension | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `pontomesencephalic_angle_deg` | controls: mean 60.4, SD 7.3 deg | none | anyone | none | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `pontomesencephalic_angle_deg` | none | <= 52 deg | anyone | Intracranial hypotension | full text | [Dobrocky 2019](https://pubmed.ncbi.nlm.nih.gov/30776059/) |
| `mamillopontine_distance_mm` | mean 7.0, SD 1.3 mm | <= 5.5 mm | anyone | Intracranial hypotension | abstract | [Shah 2013](https://pubmed.ncbi.nlm.nih.gov/23345364/) |
| `pontomesencephalic_angle_deg` | mean 65, SD 9.9 deg | <= 50 deg | anyone | Intracranial hypotension | abstract | [Shah 2013](https://pubmed.ncbi.nlm.nih.gov/23345364/) |
| `pontomesencephalic_angle_deg` | none | < 45 deg | anyone | Intracranial hypotension | abstract | [Houk 2022](https://pubmed.ncbi.nlm.nih.gov/34715671/) |
| `tonsil_below_foramen_magnum_mm` | none | > 3.0 mm | anyone | Low-lying cerebellar tonsils | abstract | [Barkovich 1986](https://pubmed.ncbi.nlm.nih.gov/3096099/) |
| `tonsil_below_foramen_magnum_mm` | subjects without abnormality: mean -2.9, SD 3.4 mm | > 5.0 mm | anyone | Low-lying cerebellar tonsils | abstract | [Aboulezz 1985](https://pubmed.ncbi.nlm.nih.gov/4056132/) |
| `tonsil_below_foramen_magnum_mm` | none | >= 6 mm | ages 0 up to 10 | Low-lying cerebellar tonsils | abstract | [Mikulis 1992](https://pubmed.ncbi.nlm.nih.gov/1584927/) |
| `tonsil_below_foramen_magnum_mm` | none | >= 5 mm | ages 10 up to 30 | Low-lying cerebellar tonsils | abstract | [Mikulis 1992](https://pubmed.ncbi.nlm.nih.gov/1584927/) |
| `tonsil_below_foramen_magnum_mm` | none | >= 4 mm | ages 30 up to 80 | Low-lying cerebellar tonsils | abstract | [Mikulis 1992](https://pubmed.ncbi.nlm.nih.gov/1584927/) |
| `tonsil_below_foramen_magnum_mm` | none | >= 3 mm | ages 80 up to 90 | Low-lying cerebellar tonsils | abstract | [Mikulis 1992](https://pubmed.ncbi.nlm.nih.gov/1584927/) |
| `clivo_axial_angle_deg` | mean 158.2, SD 9.8 deg | < 135 deg | anyone | Brainstem compression or deformity where the skull meets the spine | full text | [PMC5748419](https://pmc.ncbi.nlm.nih.gov/articles/PMC5748419/) |
| `clivo_axial_angle_deg` | none | < 125 deg | ages under 18 | Brainstem compression or deformity where the skull meets the spine | abstract | [Bollo 2012](https://pubmed.ncbi.nlm.nih.gov/22725652/) |
| `clivo_axial_angle_deg` | none | < 138.5 deg | anyone | Basilar invagination | full text | [Ma 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6554245/) |
| `pb_c2_distance_mm` | none | >= 9.0 mm | anyone | Brainstem compression or deformity where the skull meets the spine | abstract | [Grabb 1999](https://pubmed.ncbi.nlm.nih.gov/10069589/) |
| `pb_c2_distance_mm` | none | > 7.78 mm | anyone | Basilar invagination | full text | [PMC13320324](https://pmc.ncbi.nlm.nih.gov/articles/PMC13320324/) |
| `pb_c2_distance_mm` | adults on CT: mean 6.5, SD 2.1 mm | none | anyone | none | abstract | [PMID 24313675](https://pubmed.ncbi.nlm.nih.gov/24313675/) |
| `dens_above_mcrae_mm` | mean -5.0, SD 1.8 mm | > 0 mm | anyone | Basilar invagination | abstract | [PMID 19070699](https://pubmed.ncbi.nlm.nih.gov/19070699/) |
| `pituitary_height_mm` | adult women: mean 5.35, SD 1.2 mm | none | females | none | abstract | [Tsunoda 1997](https://pubmed.ncbi.nlm.nih.gov/9090422/) |
| `pituitary_height_mm` | adult men: mean 4.93, SD 1.0 mm | none | males | none | abstract | [Tsunoda 1997](https://pubmed.ncbi.nlm.nih.gov/9090422/) |
| `pituitary_height_mm` | none | >= 9.0 mm | females | Tall pituitary gland | abstract | [Suzuki 1990](https://pubmed.ncbi.nlm.nih.gov/2298994/) |
| `pituitary_height_mm` | none | >= 8.0 mm | males | Tall pituitary gland | abstract | [Suzuki 1990](https://pubmed.ncbi.nlm.nih.gov/2298994/) |
| `corpus_callosum_length_mm` | 436 adults: mean 68, SD 5 mm | none | anyone | none | full text | [PMC6737445](https://pmc.ncbi.nlm.nih.gov/articles/PMC6737445/) |
| `corpus_callosum_genu_thickness_mm` | 436 adults: mean 10.7, SD 1.8 mm | none | anyone | none | full text | [PMC6737445](https://pmc.ncbi.nlm.nih.gov/articles/PMC6737445/) |
| `corpus_callosum_height_mm` | 436 adults: mean 24.7, SD 3 mm | none | anyone | none | full text | [PMC6737445](https://pmc.ncbi.nlm.nih.gov/articles/PMC6737445/) |
| `midbrain_diameter_mm` | none | < 9.35 mm | anyone | Progressive supranuclear palsy | abstract | [Massey 2013](https://pubmed.ncbi.nlm.nih.gov/23616165/) |
| `midbrain_diameter_mm` | none | <= 10.2 mm | anyone | Progressive supranuclear palsy | full text | [PMC12279571](https://pmc.ncbi.nlm.nih.gov/articles/PMC12279571/) |
| `midbrain_pons_ratio` | none | < 0.52 | anyone | Progressive supranuclear palsy | abstract | [Massey 2013](https://pubmed.ncbi.nlm.nih.gov/23616165/) |
| `midbrain_pons_ratio` | none | <= 0.54 | anyone | Progressive supranuclear palsy | full text | [PMC7990839](https://pmc.ncbi.nlm.nih.gov/articles/PMC7990839/) |
| `retrocerebellar_csf_ap_mm` | none | > 10 mm | anyone | Mega cisterna magna | full text | [PMC12665488](https://pmc.ncbi.nlm.nih.gov/articles/PMC12665488/) |
| `retrocerebellar_csf_ap_mm` | none | > 10 mm | anyone | Mega cisterna magna | full text | [PMC12136946](https://pmc.ncbi.nlm.nih.gov/articles/PMC12136946/) |
| `mamillopontine_distance_mm` | controls: mean 6.9, SD 1.1 mm | < 6.4 mm | anyone | Intracranial hypotension | abstract | [Tian 2016](https://pubmed.ncbi.nlm.nih.gov/26745515/) |
| `pontomesencephalic_angle_deg` | controls: mean 61.0, SD 6.1 deg | < 51.7 deg | anyone | Intracranial hypotension | abstract | [Tian 2016](https://pubmed.ncbi.nlm.nih.gov/26745515/) |
| `mamillopontine_distance_mm` | none | < 6.35 mm | anyone | Idiopathic intracranial hypertension | abstract | [Yildiz 2026](https://pubmed.ncbi.nlm.nih.gov/41489852/) |
| `pituitary_height_mm` | none | <= 4.58 mm | ages under 18 | Short stature in children | full text | [PMC13267032](https://pmc.ncbi.nlm.nih.gov/articles/PMC13267032/) |
| `pituitary_height_mm` | none | > 6 mm | ages under 12 | Tall pituitary gland | abstract | [Elster 1990](https://pubmed.ncbi.nlm.nih.gov/2305049/) |
| `pituitary_height_mm` | none | > 7 mm | males, ages 13 up to 20 | Tall pituitary gland | abstract | [Elster 1990](https://pubmed.ncbi.nlm.nih.gov/2305049/) |
| `corpus_callosum_length_mm` | none | < 36.8 mm | ages 0 up to 0.5 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 43.7 mm | ages 0.5 up to 1 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 47.9 mm | ages 1 up to 1.5 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 50.6 mm | ages 1.5 up to 2 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 52.4 mm | ages 2 up to 2.5 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 53.6 mm | ages 2.5 up to 3 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 54.4 mm | ages 3 up to 4 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 55.5 mm | ages 4 up to 5 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 56.2 mm | ages 5 up to 6 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 56.8 mm | ages 6 up to 7 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 57.4 mm | ages 7 up to 8 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 57.9 mm | ages 8 up to 9 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 58.5 mm | ages 9 up to 10 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 59.1 mm | ages 10 up to 11 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 59.7 mm | ages 11 up to 12 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 60.4 mm | ages 12 up to 13 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 61 mm | ages 13 up to 14 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 61.7 mm | ages 14 up to 15 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | none | < 62.5 mm | ages 15 up to 16 | Short corpus callosum for the child's age | full text | [PMC7964359](https://pmc.ncbi.nlm.nih.gov/articles/PMC7964359/) |
| `corpus_callosum_length_mm` | 12 children with typical development aged 1 to 2: mean 57.04, SD 6.94 mm | none | ages 1 up to 2 | none | full text | [PMC13794760](https://pmc.ncbi.nlm.nih.gov/articles/PMC13794760/) |
| `corpus_callosum_length_mm` | 12 children with typical development aged 2 to 3: mean 61.75, SD 4.16 mm | none | ages 2 up to 3 | none | full text | [PMC13794760](https://pmc.ncbi.nlm.nih.gov/articles/PMC13794760/) |
| `corpus_callosum_length_mm` | 11 children with typical development aged 3 to 4: mean 62.86, SD 4.39 mm | none | ages 3 up to 4 | none | full text | [PMC13794760](https://pmc.ncbi.nlm.nih.gov/articles/PMC13794760/) |
| `corpus_callosum_length_mm` | 10 children with typical development aged 4 to 5: mean 63.45, SD 3.80 mm | none | ages 4 up to 5 | none | full text | [PMC13794760](https://pmc.ncbi.nlm.nih.gov/articles/PMC13794760/) |
| `corpus_callosum_length_mm` | 13 children with typical development aged 5 to 6: mean 64.69, SD 4.30 mm | none | ages 5 up to 6 | none | full text | [PMC13794760](https://pmc.ncbi.nlm.nih.gov/articles/PMC13794760/) |
| `corpus_callosum_length_mm` | none | < 56.5 mm | ages 1 up to 6 | Cerebral palsy | full text | [PMC13794760](https://pmc.ncbi.nlm.nih.gov/articles/PMC13794760/) |

A row with a cut-off is reported as "outside the published cut-off" or
"within the published range". A row with a mean and SD also gives a z-score.
A row without a cut-off gives the z-score only and is never reported as
outside. `isophoricbrain references` prints the full rows, including the
source's own wording for values past each cut-off.

The columns `condition`, `age_min`, `age_max` and `sex` of the table are
optional. `condition` is the lead for the clinician and is only allowed on a
row with a cut-off. `age_min` is included in the range and `age_max` is not.
In the tonsil rows a positive value is below the foramen magnum.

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
  "rulers": [
    {"measurement": "midbrain_diameter_mm", "from": [262, 210], "to": [280, 204]}
  ],
  "values": {"corpus_callosum_genu_thickness_mm": 11.0},
  "findings": {"pachymeningeal_enhancement": null},
  "age_years": 45,
  "sex": "female"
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
- `rulers` (optional). Each entry is a straight line from one point to
  another (a landmark name or `[x, y]`), reported as a length under the
  `measurement` key it names. When `midbrain_diameter_mm` and
  `pons_diameter_mm` are both measured, `midbrain_pons_ratio` is worked out
  from them unless it is given in `values`.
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
- `age_years` and `sex` (optional): the age in years and `female` or `male`
  for the person scanned. Rows of the reference table that are for another
  age or the other sex are then left out.
- `placed_by_program` (optional): the names of the landmarks that the
  landmark finder placed and nobody has moved since. The report names them
  in a caveat, and their margin is the finder's (see "How exact it
  is").
- `placement` (optional): how the finder placed those points. `average` is
  the kind of average picture that was matched (`plain` or `contrast`), and
  `match`, `edge_agreement`, `weak`, `on_edges_alone`, `from_two_points`,
  `pixels_per_mm` (picture pixels to a millimetre of the average head) and
  `uncertain` (a list of landmark names) say how its checks went.
  `no_border` and `reaches_lower` (lists of landmark names) are what raises
  the finding "Look here first" (see "Places that do not look like the
  average"). `find
  --document` and the measuring screen write it.
- `slice` (optional): `off_midline_mm`, how far the slice lies from the
  midline of its scan, and `off_midline_from_mm`, the distance from which that
  counts as off the midline. `find SCAN --document` adds `number`,
  `along_plane`, `width` and `height`, which say which picture of the scan the
  points lie on, so that `measure --image SCAN` can cut it again.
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

## Scan reader

The part of the measuring screen that opens DICOM and NIfTI files is written
in JavaScript. Its source is in `viewer/` and the built files are kept in
`src/isophoricbrain/screen/viewer/`, so the program installs and runs with
Python alone. The program serves these files itself; the page loads nothing
from the internet.

It is built on [cornerstone3D](https://github.com/cornerstonejs/cornerstone3D)
(DICOM decoding), [dicom-parser](https://github.com/cornerstonejs/dicomParser),
[nifti-reader-js](https://github.com/rii-mango/NIFTI-Reader-JS) and
[fflate](https://github.com/101arrowz/fflate) (unpacking). The
licences of these and of every package they bring in are in
`src/isophoricbrain/screen/viewer/THIRD-PARTY-NOTICES.txt`, which the build
writes.

To build it again after changing `viewer/` (needs Node.js):

```
cd viewer
npm ci --ignore-scripts
npm run build
npm test
```

## Contributing

Issues and pull requests are welcome. A new or changed reference value needs
its source: a citation, a PubMed or PMC link, and whether it was taken from
the full text or the abstract. Do not add scans or other image files to the
repository; the tests build their own synthetic images.

Run the tests with:

```
python -m unittest discover -s tests -v
```

(after `pip install -e .`, or with `PYTHONPATH=src`). The scan reader has
its own tests: `npm test` in `viewer/`.

## Licence

Apache-2.0. See `LICENSE`. The landmark finder's average picture carries its
own notice; see `NOTICE`.
