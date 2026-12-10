# eCQM506 analysis code and results

This repository contains the Python code and figures for eCQM506 quality improvement project on opioid and benzodiazepine prescribing at hospital discharge. We use the figures to check what was captured in the discharge extract, look for prescribing patterns over time, and identify cases for clinical review. An encounter is one hospital stay, and a medication entry is one filled medication slot in the extract.

## Figure guide

These previews use aggregate project results. Numeric axis scales, count and percentage annotations, and cohort totals are hidden. Clinical categories, years and quarters, relative magnitudes, and group order are visible. Both prescriber charts use the same display aliases. The example PNGs are in [Example Previews](Example%20Previews/).

**Contents**

- [Cohort and prescribing trends](#cohort-and-prescribing-trends)
- [Prescription timing](#prescription-timing)
- [Multi-strength opioid review](#multi-strength-opioid-review)
- [Discharge units](#discharge-units)
- [Admission medication reconciliation](#admission-medication-reconciliation)
- [Run locally](#run-locally)


### Cohort and prescribing trends

| Figure preview | How to read it |
| --- | --- |
| [<img src="Example%20Previews/original_prescribing_patterns_by_discharge_year.png" alt="Observed prescribing patterns by discharge year" width="2000">](Example%20Previews/original_prescribing_patterns_by_discharge_year.png) | **Observed prescribing patterns by discharge year**<br>Counts all encounters in the supplied extract by discharge year and observed prescribing pattern. We flag encounters with two or more opioid entries, at least one opioid entry and at least one benzodiazepine entry, or both. The `Not flagged` category shows the encounters that met neither criterion.<br>[View Python code](plot_figures.py#L243 "plot_original_prescribing_patterns") |
| [<img src="Example%20Previews/original_listed_medications_by_discharge_year.png" alt="Listed medications per encounter" width="2000">](Example%20Previews/original_listed_medications_by_discharge_year.png) | **Listed medications per encounter**<br>Counts encounters by the number of discharge medications listed and by discharge year. We use this plot to see how many entries the extract provides per encounter. Zero listed medications means the extract has no populated medication slots for that encounter.<br>[View Python code](plot_figures.py#L229 "plot_original_listed_medications") |
| [<img src="Example%20Previews/yearly_prescribing_patterns.png" alt="Retained prescribing patterns by discharge year" width="2000">](Example%20Previews/yearly_prescribing_patterns.png) | **[Optional] Observed prescribing patterns by discharge year in the retained cohort**<br>Counts retained encounters by observed pattern and discharge year. The retained cohort includes encounters with at least two listed medications that meet the failure criteria above. This chart shows the pattern breakdown after cohort selection. The script generates it when the extract includes an unflagged encounter.<br>[View Python code](plot_figures.py#L257 "plot_retained_prescribing_patterns") |
| [<img src="Example%20Previews/retained_listed_medications_by_discharge_year.png" alt="Listed medications in the retained cohort" width="2000">](Example%20Previews/retained_listed_medications_by_discharge_year.png) | **[Optional] Listed medications per encounter in the retained cohort**<br>Shows how many retained encounters have two or three listed discharge medications in each year. Compare this with the original medication-count chart to see how cohort selection changes which encounters are included. The script generates this chart when the extract includes an unflagged encounter.<br>[View Python code](plot_figures.py#L272 "plot_retained_listed_medications") |
| [<img src="Example%20Previews/quarterly_prescribing_counts.png" alt="Prescribing pattern counts by quarter" width="2000">](Example%20Previews/quarterly_prescribing_counts.png) | **Prescribing pattern counts by quarter**<br>Shows the number of encounters with each observed pattern by discharge quarter. Each line follows one pattern over time. We use this chart to see when the number of cases in each group rises or falls.<br>[View Python code](plot_figures.py#L296 "plot_quarterly_counts") |
| [<img src="Example%20Previews/quarterly_prescribing_composition.png" alt="Prescribing pattern composition by quarter" width="2000">](Example%20Previews/quarterly_prescribing_composition.png) | **Prescribing pattern composition by quarter**<br>Shows the same quarterly data as shares of all encounters in each quarter.<br>[View Python code](plot_figures.py#L325 "plot_quarterly_composition") |

### Prescription timing

| Figure preview | How to read it |
| --- | --- |
| [<img src="Example%20Previews/within_encounter_prescription_spans.png" alt="Within-encounter prescription spans" width="1850">](Example%20Previews/within_encounter_prescription_spans.png) | **Within-encounter prescription spans**<br>Groups encounters by the time between the first and last prescription creation timestamps. An encounter needs a timestamp for every listed medication to appear in a time bin. We look at longer gaps to identify cases where the entries may have come from separate rounds of discharge reconciliation.<br>[View Python code](plot_figures.py#L359 "plot_prescription_spans") |

### Multi-strength opioid review

| Figure preview | How to read it |
| --- | --- |
| [<img src="Example%20Previews/multi_strength_screening_flow.png" alt="Multi-strength opioid screening flow" width="2700">](Example%20Previews/multi_strength_screening_flow.png) | **Multi-strength opioid screening flow**<br>We look for different-strength opioid pairs to see where the clinical team might check whether both strengths were needed. Starting with encounters with at least two opioid entries, we look for pairs with the same ingredient group, dosage form, and route, but different documented strengths, and no explicit conflict in release type. Each stage counts distinct encounters, and the boxes on the right show why cases leave the screen.<br>[View Python code](plot_figures.py#L439 "plot_strength_screen") |
| [<img src="Example%20Previews/multi_strength_review_by_ingredient.png" alt="Medication groups in the strength review pool" width="1000">](Example%20Previews/multi_strength_review_by_ingredient.png) | **Medication groups in the strength review pool**<br>Shows which medication groups make up the final review pool. For each group and release category, the chart counts distinct encounters with a qualifying pair. The colors show what the extract says about release type, such as one extended-release (ER) product paired with a product whose release type is unstated.<br>[View Python code](plot_figures.py#L510 "plot_strength_review_by_ingredient") |
| [<img src="Example%20Previews/oxycodone_review_strength_combinations.png" alt="Oxycodone strength combinations" width="1000">](Example%20Previews/oxycodone_review_strength_combinations.png) | **Oxycodone strength combinations**<br>Oxycodone was the most common medication group in our review pool, so we looked at which product strengths appeared together. Each bar counts distinct encounters with that strength pair. The 5 mg and 10 mg pair appeared most often in our extract, which is why the next three figures focus on it.<br>[View Python code](plot_figures.py#L577 "plot_oxycodone_strengths") |
| [<img src="Example%20Previews/oxycodone_5_10_by_attending_specialty.png" alt="Oxycodone 5 mg and 10 mg candidates by attending specialty" width="1000">](Example%20Previews/oxycodone_5_10_by_attending_specialty.png) | **Oxycodone 5 mg and 10 mg candidates by attending specialty**<br>Counts encounters with the oxycodone 5 mg and 10 mg pair by the attending clinician's specialty. The colors show how the release type of the two products was documented. We use this view to see which specialties may have the most cases to review.<br>[View Python code](plot_figures.py#L633 "plot_oxycodone_by_specialty") |
| [<img src="Example%20Previews/oxycodone_5_10_by_prescriber.png" alt="Combined oxycodone entries by prescriber" width="1000">](Example%20Previews/oxycodone_5_10_by_prescriber.png) | **Combined oxycodone entries by prescriber**<br>Counts the 5 mg and 10 mg medication entries together for each prescriber. Each entry goes to the prescriber recorded for that slot, so a single encounter can contribute two entries to one prescriber or one entry to each of two prescribers. This shows where the entries in the review pool are concentrated.<br>[View Python code](plot_figures.py#L699 "plot_oxycodone_by_prescriber") |
| [<img src="Example%20Previews/oxycodone_5_10_by_prescriber_and_strength.png" alt="Oxycodone entries by prescriber and strength" width="1000">](Example%20Previews/oxycodone_5_10_by_prescriber_and_strength.png) | **Oxycodone entries by prescriber and strength**<br>Splits the combined medication entry counts into 5 mg on the left and 10 mg on the right. The chart keeps the same prescriber order and aliases, so we can see whether a prescriber's total comes mostly from one strength or from both.<br>[View Python code](plot_figures.py#L723 "plot_oxycodone_by_prescriber_and_strength") |

### Discharge units

| Figure preview | How to read it |
| --- | --- |
| [<img src="Example%20Previews/prescribing_patterns_by_discharge_unit.png" alt="Prescribing patterns by discharge unit" width="1150">](Example%20Previews/prescribing_patterns_by_discharge_unit.png) | **Prescribing patterns by discharge unit**<br>Counts the encounters by the hospital unit they were discharged from. Each bar shows the total for the unit, and the colored segments show the prescribing patterns that make up that total.<br>[View Python code](plot_figures.py#L756 "plot_discharge_units") |

### Admission medication reconciliation

| Figure preview | How to read it |
| --- | --- |
| [<img src="Example%20Previews/mra_slot_correspondence.png" alt="Discharge medications and the admission list" width="1700">](Example%20Previews/mra_slot_correspondence.png) | **Discharge medications and the admission list**<br>We compare each listed discharge medication with the admission medication reconciliation (MRA) list for the same hospital stay and using the best supported record to link them together. The examples are simplified from patterns we observed in the study data.<ul><li><strong>Strict product match</strong>. Ingredient, documented strength, dosage form, route, and release type agree. <br><em>Example:</em> Both lists show an oxycodone 20 mg extended-release oral tablet.</li><li><strong>Same strength, form, and route</strong>. The ingredient and these product details agree. A strict match needs more evidence. <br><em>Example:</em> Both lists show an oxycodone 5 mg oral tablet, with release type unstated.</li><li><strong>Dose number matches, product strength unclear</strong>. The dose on the admission list has the same number of milligrams as the discharge product strength. The strength of the admission product is unclear. <br><em>Example:</em> Discharge lists an oxycodone 5 mg tablet. Admission lists a 5 mg oxycodone dose without a tablet strength.</li><li><strong>Same ingredient, not enough detail</strong>. Both lists name the ingredient, with too little detail to confirm the product. <br><em>Example:</em> Both lists name clonazepam and leave the strength unstated.</li><li><strong>Same ingredient, conflicting details</strong>. The ingredient is listed on both sides, and the available admission entries have conflicting product details. <br><em>Example:</em> Discharge lists an oxycodone 10 mg tablet and the admission list shows an oxycodone 5 mg tablet.</li><li><strong>Ingredient missing from admission list</strong>. An admission list is available, and the discharge ingredient has no matching entry on it. <br><em>Example:</em> Discharge lists diazepam and the admission list contains other medications with no diazepam entry.</li><li><strong>No admission medication list</strong>. The MRA export has no records for this encounter. <br><em>Example:</em> Discharge lists oxycodone for a hospital stay with no admission medication record in the extract.</li></ul>Confirming home use or continuation at discharge requires additional evidence.<br>[View Python code](plot_figures.py#L844 "plot_mra_slot_correspondence") |

## Run locally

### Step 1. Check both Excel workbooks

Both files must be Excel workbooks in `.xlsx` format. Put the headers in row 1 of the first worksheet and use the column names below. Extra columns are okay.

| Workbook | Required column names | Expected values |
| --- | --- | --- |
| `ECQM.xlsx` | `DeID_ENCOUNTER_NUMBER` | One row per encounter. Use the same coded encounter key in both files. Store keys as text when leading zeros matter. |
|  | `ADMIT_DATE`, `DISCHARGE_DATE` | Excel dates or parseable date text. Every encounter needs a discharge date. |
|  | `Att_Phys_Specialty`, `DISCHARGE_UNIT` | Attending specialty and discharge unit. |
|  | `MEDICATION1`, `MEDICATION2`, `MEDICATION3` | One medication name per slot, including strength, formulation when documented and prescription timing in the format such as `MM/DD/YYYY HH:MM` or `MM/DD/YYYY HH:MM:SS`. Could be missing. |
|  | `PRESCRIBER1`, `PRESCRIBER2`, `PRESCRIBER3` | Coded prescriber for the matching medication slot. Could be missing. |
| `MRA.xlsx` | `DeID_ENCOUNTER_NUMBER` | Coded encounter key from the same key set as the discharge export. Multiple MRA rows per encounter are expected. |
|  | `ORDER_MNEMONIC`, `CLINICAL_DISPLAY_LINE`, `RECON_ORDER_ACTION_MEAN` | Medication or order name, narrative order details, and reconciliation action. |

### Step 2. Put the files in the data folder

In your local copy of this project, store the two workbooks into `data/` folder and name them exactly as shown.
```text
data/
├── ECQM.xlsx
└── MRA.xlsx
```

### Step 3. Install dependencies and run

From the project folder, install the dependencies.

```bash
python -m pip install -r requirements.txt
```

**Option 1. Generate previews with numerical labels hidden**

```bash
python plot_figures.py
```

The script saves the PNGs to `outputs/preview/` by default. These previews hide numeric tick labels, counts, percentages, and cohort totals. They use aliases for prescribers and keep the chart categories and relative sizes visible.

**Option 2. Generate figures with the actual values for internal use**

```bash
python plot_figures.py --show-values
```

The `--show-values` option will make the figures display the counts, percentages, and numeric scales where applicable, along with the original coded prescriber labels. This command saves the PNGs to `outputs/figures/` by default.

Use `--output-dir` with either command to choose a different save folder. The script creates the folder if needed. The input determines the number of figures for either option. The script generates 15 when the extract includes an unflagged encounter and 13 when every encounter is flagged.

<hr>

[Input loading](plot_figures.py#L84) derives medication groups, creation timestamps, and drug class flags from the discharge workbook. [Cohort selection](plot_figures.py#L134) keeps encounters with at least two listed slots and an observed pattern of multiple opioid slots or an opioid plus a benzodiazepine. [Medication extraction and matching](medications.py) keeps medication slots distinct during MRA linkage. 
