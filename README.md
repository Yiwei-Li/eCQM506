# eCQM506 analysis code and results

Python reference code for reproducing the figures. The prescribing patterns are exploratory indicators. Admission medication reconciliation (MRA) correspondence alone cannot establish home use or continuation at discharge using the data we have.

## Figure guide

These previews use aggregate project results. Numeric axis scales, count and percentage annotations, and cohort totals are hidden. Clinical categories, years and quarters, relative magnitudes, and group order are visible. Both prescriber charts use the same display aliases.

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
| [<img src="figures/original_prescribing_patterns_by_discharge_year.png" alt="Observed prescribing patterns by discharge year" width="1000">](figures/original_prescribing_patterns_by_discharge_year.png) | **Observed prescribing patterns by discharge year**<br>Counts supplied encounters by discharge year and observed failure pattern. Also checks for encounters that do not meet the failure criteria.<br>[View Python code](plot_figures.py#L243 "plot_original_prescribing_patterns") |
| [<img src="figures/original_listed_medications_by_discharge_year.png" alt="Listed medications per encounter" width="1000">](figures/original_listed_medications_by_discharge_year.png) | **Listed medications per encounter**<br>Counts supplied encounters by number of presribed discharge medications and discharge year.<br>[View Python code](plot_figures.py#L229 "plot_original_listed_medications") |
| [<img src="figures/yearly_prescribing_patterns.png" alt="Retained prescribing patterns by discharge year" width="1000">](figures/yearly_prescribing_patterns.png) | **Observed prescribing patterns by discharge year in the retained cohort [Optional]**<br>Counts retained encounters by observed pattern and discharge year. Retained encounters are all the encounters that meet the failure criteria. This plot will not show if all encounters in the supplied data meet the failure criteria.<br>[View Python code](plot_figures.py#L257 "plot_retained_prescribing_patterns") |
| [<img src="figures/retained_listed_medications_by_discharge_year.png" alt="Listed medications in the retained cohort" width="1000">](figures/retained_listed_medications_by_discharge_year.png) | **Listed medications per encounter in the retained cohort [Optional]**<br>Counts retained encounters by number of presribed discharge medications and discharge year. Retained encounters are all the encounters that meet the failure criteria. This plot will not show if all encounters in the supplied data meet the failure criteria.<br>[View Python code](plot_figures.py#L272 "plot_retained_listed_medications") |
| [<img src="figures/quarterly_prescribing_counts.png" alt="Prescribing pattern counts by quarter" width="1000">](figures/quarterly_prescribing_counts.png) | **Prescribing pattern counts by quarter**<br>Shows the counts of each observed pattern by discharge quarter.<br>[View Python code](plot_figures.py#L296 "plot_quarterly_counts") |
| [<img src="figures/quarterly_prescribing_composition.png" alt="Prescribing pattern composition by quarter" width="1000">](figures/quarterly_prescribing_composition.png) | **Prescribing pattern composition by quarter**<br>Shows the percentages of each observed pattern by discharge quarter.<br>[View Python code](plot_figures.py#L325 "plot_quarterly_composition") |

### Prescription timing

| Figure preview | How to read it |
| --- | --- |
| [<img src="figures/within_encounter_prescription_spans.png" alt="Within-encounter prescription spans" width="1500">](figures/within_encounter_prescription_spans.png) | **Within-encounter prescription spans**<br>Bins the time from first to last prescription creation within each retained encounter with complete slot timestamps. In the numeric view, each bin's share uses all retained encounters.<br>[View Python code](plot_figures.py#L359 "plot_prescription_spans") |

### Multi-strength opioid review

| Figure preview | How to read it |
| --- | --- |
| [<img src="figures/multi_strength_screening_flow.png" alt="Multi-strength opioid screening flow" width="2000">](figures/multi_strength_screening_flow.png) | **Multi-strength opioid screening flow**<br>Counts distinct encounters at each stage, from multiple opioid slots to potential workflow review. The final screen requires the same drug group, matching form and route, different documented strengths, and no explicit release conflict.<br>[View Python code](plot_figures.py#L439 "plot_strength_screen") |
| [<img src="figures/multi_strength_review_by_ingredient.png" alt="Medication groups in the strength review pool" width="1000">](figures/multi_strength_review_by_ingredient.png) | **Medication groups in the strength review pool**<br>Counts distinct review encounters per medication group and documented release-evidence category.<br>[View Python code](plot_figures.py#L510 "plot_strength_review_by_ingredient") |
| [<img src="figures/oxycodone_review_strength_combinations.png" alt="Oxycodone strength combinations" width="1000">](figures/oxycodone_review_strength_combinations.png) | **Oxycodone strength combinations**<br>Counts distinct screened encounters per normalized oxycodone strength combination.<br>[View Python code](plot_figures.py#L577 "plot_oxycodone_strengths") |
| [<img src="figures/oxycodone_5_10_by_attending_specialty.png" alt="Oxycodone 5 mg and 10 mg candidates by attending specialty" width="1000">](figures/oxycodone_5_10_by_attending_specialty.png) | **Oxycodone 5 mg and 10 mg candidates by attending specialty**<br>Counts screened encounters with the 5 mg and 10 mg pair by attending specialty and release evidence.<br>[View Python code](plot_figures.py#L633 "plot_oxycodone_by_specialty") |
| [<img src="figures/oxycodone_5_10_by_prescriber.png" alt="Combined oxycodone entries by prescriber" width="1000">](figures/oxycodone_5_10_by_prescriber.png) | **Combined oxycodone entries by prescriber**<br>Counts 5 mg and 10 mg medication slots together by the prescriber recorded on each slot.<br>[View Python code](plot_figures.py#L699 "plot_oxycodone_by_prescriber") |
| [<img src="figures/oxycodone_5_10_by_prescriber_and_strength.png" alt="Oxycodone entries by prescriber and strength" width="1000">](figures/oxycodone_5_10_by_prescriber_and_strength.png) | **Oxycodone entries by prescriber and strength**<br>Shows separate 5 mg and 10 mg slot counts using the same prescriber order as the combined chart.<br>[View Python code](plot_figures.py#L723 "plot_oxycodone_by_prescriber_and_strength") |

### Discharge units

| Figure preview | How to read it |
| --- | --- |
| [<img src="figures/prescribing_patterns_by_discharge_unit.png" alt="Prescribing patterns by discharge unit" width="1040">](figures/prescribing_patterns_by_discharge_unit.png) | **Prescribing patterns by discharge unit**<br>Counts retained encounters by discharge unit and pattern. In the numeric view, shares use the retained encounters in each unit.<br>[View Python code](plot_figures.py#L756 "plot_discharge_units") |

### Admission medication reconciliation

| Figure preview | How to read it |
| --- | --- |
| [<img src="figures/mra_slot_correspondence.png" alt="Admission Med Recon - Discharge Med Match" width="1505">](figures/mra_slot_correspondence.png) | **Admission Med Recon - Discharge Med Match**<br>Assigns one best evidence category to each listed discharge medication slot in the retained cohort. Encounters without admission medication reconciliation are reported separately.<br>[View Python code](plot_figures.py#L844 "plot_mra_slot_correspondence") |

## Run locally

### Step 1. Check both Excel workbooks

Use authorized copies of the discharge extract and admission medication reconciliation (MRA) export. Both files must be Excel workbooks in `.xlsx` format. Put the headers in row 1 of the first worksheet and use the column names below. Extra columns are fine.

| Workbook | Required column names | Expected values |
| --- | --- | --- |
| `ECQM.xlsx` | `DeID_ENCOUNTER_NUMBER` | One row per encounter. Use the same coded encounter key in both files. Store keys as text when leading zeros matter. |
|  | `ADMIT_DATE`, `DISCHARGE_DATE` | Excel dates or parseable date text. Every encounter needs a discharge date. |
|  | `Att_Phys_Specialty`, `DISCHARGE_UNIT` | Attending specialty and discharge unit. Blank values appear in a separate category. |
|  | `MEDICATION1`, `MEDICATION2`, `MEDICATION3` | One medication name per slot, including strength and formulation when documented. For prescription timing, append a creation timestamp such as `MM/DD/YYYY HH:MM` or `MM/DD/YYYY HH:MM:SS` to the medication text. Empty slots may be blank. Timing requires timestamps for all listed slots in an encounter. |
|  | `PRESCRIBER1`, `PRESCRIBER2`, `PRESCRIBER3` | Coded prescriber for the matching medication slot. Missing values may be blank. |
| `MRA.xlsx` | `DeID_ENCOUNTER_NUMBER` | Coded encounter key from the same key set as the discharge export. Multiple MRA rows per encounter are expected. |
|  | `ORDER_MNEMONIC`, `CLINICAL_DISPLAY_LINE`, `RECON_ORDER_ACTION_MEAN` | Medication or order name, narrative order details, and reconciliation action. |

### Step 2. Put the files in the data folder

In your local copy of this project, open or create the `data/` folder beside `plot_figures.py`. Drag the two workbooks into that folder and name them exactly as shown. The project ignores local workbook files in `data/`.

```text
data/
├── ECQM.xlsx
└── MRA.xlsx
```

### Step 3. Install dependencies and run

From the project folder, run these commands with Python 3.12.

```bash
python -m pip install -r requirements.txt
python plot_figures.py
```

The 15 PNGs are written to `outputs/figures/` with numerical values hidden. For internal figures with numerical values and the original coded prescriber labels, run `python plot_figures.py --show-values --output-dir outputs/internal`.

[Input loading](plot_figures.py#L84) derives medication groups, creation timestamps, and drug class flags from the discharge workbook. [Cohort selection](plot_figures.py#L134) keeps encounters with at least two listed slots and an observed pattern of multiple opioid slots or an opioid plus a benzodiazepine. [Medication extraction and matching](medications.py) keeps medication slots distinct during MRA linkage. Tableau can use the same groupings and denominators shown in the figure guide.
