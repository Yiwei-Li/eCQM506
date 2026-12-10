"""Generate the eCQM discharge prescribing figures from two local Excel workbooks."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.legend_handler import HandlerTuple
from matplotlib.patches import FancyBboxPatch, Patch
from matplotlib.ticker import MaxNLocator, NullLocator, PercentFormatter, StrMethodFormatter

from medications import (
    ID, benzo_patterns, build_mra_profiles, identify_group, make_medication_slots,
    match_slots, opioid_patterns,
)


ROOT = Path(__file__).resolve().parent
MEDICATION_COLUMNS = ["med1", "med2", "med3"]
PRESCRIBER_COLUMNS = {f"PRESCRIBER{i}": slot for i, slot in enumerate(MEDICATION_COLUMNS, start=1)}
SOURCE_MEDICATION_COLUMNS = ["MEDICATION1", "MEDICATION2", "MEDICATION3"]
ENCOUNTER_LABELS = ["Att_Phys_Specialty", "DISCHARGE_UNIT", *PRESCRIBER_COLUMNS]
ENCOUNTER_DATES = ["ADMIT_DATE", "DISCHARGE_DATE"]
DISCHARGE_FIELDS = [ID, *ENCOUNTER_DATES, *ENCOUNTER_LABELS, *SOURCE_MEDICATION_COLUMNS]
MRA_FIELDS = [ID, "ORDER_MNEMONIC", "CLINICAL_DISPLAY_LINE", "RECON_ORDER_ACTION_MEAN"]
PLOT_FONT = "Aptos" if "Aptos" in font_manager.get_font_names() else "DejaVu Sans"
PLOT_STYLE = {
    "figure.facecolor": "#FBF8F2", "axes.facecolor": "#FBF8F2",
    "text.color": "#000000", "axes.labelcolor": "#000000",
    "xtick.color": "#000000", "ytick.color": "#000000",
    "font.family": PLOT_FONT, "font.size": 12, "figure.dpi": 150,
}
LISTED_MEDICATION_LABELS = {
    0: "0 listed medications",
    1: "1 listed medication",
    2: "2 listed medications",
    3: "3 listed medications",
}
PATTERN_LABELS = {
    "opioid + benzo only": "Opioid + benzo only",
    "2+ opioids only": "2+ opioids only",
    "both": "Both criteria met",
}
PATTERN_COLUMNS = list(PATTERN_LABELS)
PATTERN_COLORS = {
    "opioid + benzo only": "#3B78B8",
    "2+ opioids only": "#5D2E46",
    "both": "#9BAFC0",
}
RELEASE_COLORS = {
    "Both releases unstated": "#3B78B8",
    "One ER; other release unstated": "#5D2E46",
    "Other release evidence": "#9BAFC0",
}


def read_workbook(path, fields):
    """Read the required columns from the first worksheet, preserving text keys."""
    if path.suffix.lower() != ".xlsx":
        raise ValueError(f"{path.name} must be an Excel .xlsx workbook.")
    if not path.is_file():
        raise FileNotFoundError(f"Workbook not found: {path}. See 'Run locally' in README.md.")
    table = pd.read_excel(
        path, sheet_name=0, usecols=lambda column: str(column).strip() in fields,
        dtype="string", engine="openpyxl",
    )
    table.columns = table.columns.str.strip()
    missing = [column for column in fields if column not in table]
    if missing:
        raise ValueError(f"{path.name} is missing columns on its first worksheet: {', '.join(missing)}")
    table[ID] = table[ID].str.strip().str.replace(r"\.0$", "", regex=True).replace("", pd.NA)
    if table[ID].isna().any():
        raise ValueError(f"{path.name} requires a {ID} value on every row.")
    return table


def load_inputs(discharge_path, mra_path):
    """Read the two Excel exports and derive medication slots in memory."""
    encounters = read_workbook(discharge_path, DISCHARGE_FIELDS)
    admissions = read_workbook(mra_path, MRA_FIELDS)
    if not encounters[ID].is_unique:
        raise ValueError(f"{discharge_path.name} must contain one row per encounter.")

    for column in ENCOUNTER_LABELS:
        encounters[column] = encounters[column].str.strip().replace("", pd.NA)
    for column in ENCOUNTER_DATES:
        encounters[column] = pd.to_datetime(encounters[column], format="mixed", errors="raise")
    if encounters.empty or encounters["DISCHARGE_DATE"].isna().any():
        raise ValueError(f"{discharge_path.name} must contain encounters with discharge dates.")

    # A medication cell can end in a creation timestamp with optional seconds.
    timestamp_pattern = r"(?:^|\s+)(\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}(?::\d{2})?)$"
    for source_column, slot in zip(SOURCE_MEDICATION_COLUMNS, MEDICATION_COLUMNS):
        text = encounters.pop(source_column).str.strip().replace("", pd.NA)
        timestamp = text.str.extract(timestamp_pattern, expand=False).str.replace(r"\s+", " ", regex=True)
        timestamp = timestamp.str.replace(r"(\s\d{1,2}:\d{2})$", r"\1:00", regex=True)
        name = (text.str.replace(timestamp_pattern, "", regex=True)
                .str.replace(r"\s+", " ", regex=True).str.strip().str.lower().replace("", pd.NA))
        encounters[slot] = name
        encounters[f"{slot}_datetime"] = pd.to_datetime(
            timestamp.where(name.notna()), format="%m/%d/%Y %H:%M:%S", errors="raise",
        )
        group = name.map(identify_group).astype("string")
        encounters[f"{slot}_ingredient"] = group.fillna("review").where(name.notna())
        encounters[f"{slot}_opioid"] = group.isin([*opioid_patterns, "buprenorphine + naloxone"]).astype(int)
        encounters[f"{slot}_benzo"] = group.isin(benzo_patterns).astype(int)

    encounters["year"] = encounters["DISCHARGE_DATE"].dt.year
    encounters["has_mra"] = encounters[ID].isin(admissions[ID])
    return encounters, admissions


def classify_encounters(encounters):
    """Assign the observed prescribing pattern and count populated medication slots."""
    n_opioids = encounters[[f"{slot}_opioid" for slot in MEDICATION_COLUMNS]].sum(axis=1)
    n_benzos = encounters[[f"{slot}_benzo" for slot in MEDICATION_COLUMNS]].sum(axis=1)
    multiple_opioids = n_opioids.ge(2)
    opioid_with_benzo = n_opioids.ge(1) & n_benzos.ge(1)
    encounters["candidate_numerator"] = multiple_opioids | opioid_with_benzo
    encounters["candidate_type"] = np.select(
        [multiple_opioids & opioid_with_benzo, multiple_opioids, opioid_with_benzo],
        ["both", "2+ opioids only", "opioid + benzo only"], default="not flagged",
    )
    encounters["n_listed_medications"] = encounters[MEDICATION_COLUMNS].notna().sum(axis=1)


def retain_cohort(encounters):
    """Select flagged encounters with at least two listed slots and link slot prescribers."""
    retained = encounters.loc[
        encounters["n_listed_medications"].ge(2) & encounters["candidate_numerator"]
    ].copy()
    medications = make_medication_slots(retained).sort_values([ID, "slot"])
    prescribers = (
        retained[[ID, *PRESCRIBER_COLUMNS]].rename(columns=PRESCRIBER_COLUMNS)
        .melt(id_vars=ID, var_name="slot", value_name="prescriber")
    )
    medications = medications.merge(prescribers, on=[ID, "slot"], how="left", validate="one_to_one")
    assert len(medications) == retained["n_listed_medications"].sum()
    return retained, medications


def save_figure(fig, output_dir, filename, *, show_values, value_axis=None):
    """Write the PNG and hide the quantitative scale when making a preview."""
    if not show_values and value_axis:
        for ax in fig.axes:
            axis = ax.xaxis if value_axis == "x" else ax.yaxis
            axis.set_major_locator(NullLocator())
            axis.set_minor_locator(NullLocator())
            axis.grid(False, which="both")
    fig.savefig(output_dir / filename, dpi=220)
    plt.close(fig)


def plot_cohort_counts_by_year(counts, *, title, cohort, show_values, accent_rows=()):
    totals = counts.sum(axis=1)
    cohort_size = totals.sum()
    largest = max(1, totals.max())
    if len(counts.columns) == 2:
        year_colors = dict(zip(counts.columns, [
            ("#A9C7E3", "#C5A4B3"), ("#3B78B8", "#5D2E46"),
        ]))
    else:
        shades = np.linspace(0.35, 0.80, len(counts.columns))
        blues = matplotlib.colormaps["Blues"](shades)
        plums = matplotlib.colormaps["PuRd"](shades)
        year_colors = dict(zip(counts.columns, zip(blues, plums)))
    positions = np.arange(len(counts))
    accented = counts.index.isin(accent_rows)
    shorter_segment = counts.min(axis=1) / largest
    inline_labels = shorter_segment.ge(0.04)

    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8.8, 1.45 + 0.68 * len(counts)), layout="constrained")
        left = np.zeros(len(counts))
        swatches = []
        bar_height = 0.52

        for year, (blue, plum) in year_colors.items():
            values = counts[year].to_numpy()
            ax.barh(positions, values, left=left, height=bar_height,
                    color=[plum if marked else blue for marked in accented], zorder=3)
            seams = np.minimum(left, values) >= largest * 0.01
            ax.vlines(left[seams], positions[seams] - bar_height / 2, positions[seams] + bar_height / 2,
                      color=PLOT_STYLE["axes.facecolor"], linewidth=1.3, zorder=4)
            if show_values:
                for y in positions[inline_labels]:
                    ax.text(left[y] + values[y] / 2, y, f"{values[y]:,}",
                            ha="center", va="center", fontsize=8 if shorter_segment.iloc[y] < 0.055 else 10,
                            color="black" if year == counts.columns[0] else "white")
            swatches.append(
                (Patch(facecolor=blue), Patch(facecolor=plum)) if accented.any() else Patch(facecolor=blue)
            )
            left += values

        if show_values:
            for y, total in enumerate(totals):
                share = total / cohort_size if cohort_size else 0
                label = f"{total:,} ({share:.1%})"
                if total and not inline_labels.iloc[y]:
                    label += "\n" + "  ·  ".join(
                        f"{count:,} in {year}" for year, count in counts.iloc[y].items()
                    )
                ax.text(total + largest * 0.018, y, label, va="center", fontsize=10)
        ax.set_yticks(positions, counts.index)
        ax.invert_yaxis()
        ax.set_xlim(0, largest * (1.27 if show_values else 1.05))
        ax.set_ylim(len(counts) - 0.52, -0.52)
        ax.set_xlabel(f"{cohort} encounters" + (f" (N={cohort_size:,})" if show_values else ""), labelpad=9)
        ax.set_title(title, loc="left", fontsize=15, pad=13)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
        ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.grid(axis="x", color="#293642", alpha=0.08)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=7, labelsize=10)
        ax.spines[:].set_visible(False)
        fig.legend(swatches, [str(year) for year in year_colors], loc="outside lower center",
                   handler_map={tuple: HandlerTuple(ndivide=None, pad=0.18)},
                   ncols=min(4, len(year_colors)), frameon=False, fontsize=10, handlelength=2.6)
    return fig


def plot_original_listed_medications(encounters, discharge_years, output_dir, show_values):
    original_slots_by_year = pd.crosstab(encounters["n_listed_medications"], encounters["year"]).reindex(
        index=range(4), columns=discharge_years, fill_value=0,
    ).rename(index=LISTED_MEDICATION_LABELS)
    assert original_slots_by_year.to_numpy().sum() == len(encounters)

    # PNG: original_listed_medications_by_discharge_year.png — listed slots in the supplied extract.
    fig = plot_cohort_counts_by_year(
        original_slots_by_year, show_values=show_values, title="Listed medications per encounter", cohort="Original",
        accent_rows=(LISTED_MEDICATION_LABELS[0], LISTED_MEDICATION_LABELS[1]),
    )
    save_figure(fig, output_dir, "original_listed_medications_by_discharge_year.png", show_values=show_values, value_axis='x')


def plot_original_prescribing_patterns(encounters, discharge_years, output_dir, show_values):
    original_patterns_by_year = pd.crosstab(encounters["candidate_type"], encounters["year"]).reindex(
        index=[*PATTERN_COLUMNS, "not flagged"], columns=discharge_years, fill_value=0,
    ).rename(index={**PATTERN_LABELS, "not flagged": "Not flagged"})
    assert original_patterns_by_year.to_numpy().sum() == len(encounters)

    # PNG: original_prescribing_patterns_by_discharge_year.png — categories in the supplied extract.
    fig = plot_cohort_counts_by_year(
        original_patterns_by_year, show_values=show_values, title="Observed prescribing patterns by discharge year", cohort="Original",
        accent_rows=("Not flagged",),
    )
    save_figure(fig, output_dir, "original_prescribing_patterns_by_discharge_year.png", show_values=show_values, value_axis='x')


def plot_retained_prescribing_patterns(retained, discharge_years, output_dir, show_values):
    year_pattern_summary = pd.crosstab(retained["year"], retained["candidate_type"]).reindex(
        index=discharge_years, columns=PATTERN_COLUMNS, fill_value=0,
    )
    assert year_pattern_summary.to_numpy().sum() == len(retained)
    retained_patterns_by_year = year_pattern_summary.rename(columns=PATTERN_LABELS).T


    # PNG: yearly_prescribing_patterns.png — retained prescribing patterns by discharge year.
    fig = plot_cohort_counts_by_year(
        retained_patterns_by_year, show_values=show_values, title="Observed prescribing patterns by discharge year", cohort="Retained",
    )
    save_figure(fig, output_dir, "yearly_prescribing_patterns.png", show_values=show_values, value_axis='x')


def plot_retained_listed_medications(retained, discharge_years, output_dir, show_values):
    retained_slots_by_year = pd.crosstab(retained["n_listed_medications"], retained["year"]).reindex(
        index=[2, 3], columns=discharge_years, fill_value=0,
    ).rename(index=LISTED_MEDICATION_LABELS)
    assert retained_slots_by_year.to_numpy().sum() == len(retained)

    # PNG: retained_listed_medications_by_discharge_year.png — listed slots in the retained cohort.
    fig = plot_cohort_counts_by_year(
        retained_slots_by_year, show_values=show_values, title="Listed medications per encounter by discharge year", cohort="Retained",
    )
    save_figure(fig, output_dir, "retained_listed_medications_by_discharge_year.png", show_values=show_values, value_axis='x')


def summarize_quarters(retained, date_range):
    discharge_quarter = retained["DISCHARGE_DATE"].dt.to_period("Q")
    all_quarters = pd.period_range(date_range[0], date_range[1], freq="Q")
    quarter_summary = pd.crosstab(discharge_quarter, retained["candidate_type"]).reindex(
        index=all_quarters, columns=PATTERN_COLUMNS, fill_value=0,
    )
    assert quarter_summary.to_numpy().sum() == len(retained)

    return quarter_summary


def plot_quarterly_counts(quarter_summary, output_dir, show_values):
    # PNG: quarterly_prescribing_counts.png — quarterly counts of retained encounters.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.set_facecolor("#FBF8F2")
        ax.tick_params(axis="both", labelsize=10, length=0, pad=8)
        x = np.arange(len(quarter_summary))
        markers = {"opioid + benzo only": "o", "2+ opioids only": "s", "both": "D"}
        for pattern in PATTERN_COLUMNS:
            ax.plot(x, quarter_summary[pattern], color=PATTERN_COLORS[pattern], marker=markers[pattern],
                    linewidth=2.2, markersize=6, label=PATTERN_LABELS[pattern], clip_on=False)
        for position in range(1, len(quarter_summary)):
            if quarter_summary.index[position].year != quarter_summary.index[position - 1].year:
                ax.axvline(position - 0.5, color="#C8C4BE", linestyle="--", linewidth=1)
        ax.set_xticks(x, quarter_summary.index.astype(str))
        ax.set_xlim((-0.15, len(x) - 0.85))
        ax.set_ylim(bottom=0, top=max(1, quarter_summary.to_numpy().max()) * 1.18)
        ax.set_ylabel("Retained encounters", fontsize=12)
        ax.set_xlabel("Discharge quarter", fontsize=12)
        ax.set_title('Prescribing pattern counts by quarter', loc="left", fontsize=15, pad=15)
        ax.grid(axis="y", color="#24364B", alpha=0.07)
        ax.tick_params(length=0, pad=8, labelsize=10)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), frameon=False, fontsize=10, ncols=3)

        fig.subplots_adjust(left=0.10, right=0.97, top=0.84, bottom=0.19)
    save_figure(fig, output_dir, "quarterly_prescribing_counts.png", show_values=show_values, value_axis='y')


def plot_quarterly_composition(quarter_summary, output_dir, show_values):
    quarter_totals = quarter_summary.sum(axis=1)
    quarter_percent = quarter_summary.div(quarter_totals.where(quarter_totals.gt(0)), axis=0) * 100
    assert np.allclose(quarter_percent.loc[quarter_totals.gt(0)].sum(axis=1), 100)

    # PNG: quarterly_prescribing_composition.png — within-quarter percentages and encounter totals.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(9.5, 4.9), layout="constrained")
        positions = np.arange(len(quarter_summary))
        bottom = np.zeros(len(quarter_summary))
        for pattern in PATTERN_COLUMNS:
            shares = quarter_percent[pattern].fillna(0).to_numpy()
            bars = ax.bar(positions, shares, bottom=bottom, width=0.72, color=PATTERN_COLORS[pattern],
                          label=PATTERN_LABELS[pattern], edgecolor="#FBF8F2", linewidth=1, zorder=3)
            if show_values:
                ax.bar_label(
                    bars, labels=[f"{share:.1f}%" if share >= 6 else "" for share in shares],
                    label_type="center", color="#000000" if pattern == "both" else "white", fontsize=10,
                )
            bottom += shares
        if show_values:
            for position, total in zip(positions, quarter_totals):
                ax.text(position, 103, f"n={total:,}", ha="center", va="bottom", fontsize=10)
        ax.set_xticks(positions, [f"{q.year} Q{q.quarter}" for q in quarter_summary.index])
        ax.set(ylim=(0, 112 if show_values else 103), yticks=[0, 25, 50, 75, 100], ylabel="% of retained encounters")
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=100, decimals=0))
        ax.set_title("Prescribing pattern percent by quarter", loc="left", fontsize=15, pad=13)
        ax.grid(axis="y", alpha=0.08, color="#24364B")
        ax.tick_params(length=0, pad=7, labelsize=10)
        ax.spines[:].set_visible(False)
        fig.legend(loc="outside lower center", ncols=3, frameon=False, fontsize=10)
    save_figure(fig, output_dir, "quarterly_prescribing_composition.png", show_values=show_values, value_axis='y')


def plot_prescription_spans(medications, output_dir, show_values):
    medication_dates = medications.groupby(ID).agg(
        earliest_date=("med_datetime", "min"),
        latest_date=("med_datetime", "max"),
        n_listed=("slot", "size"),
        n_dated=("med_datetime", "count"),
    ).reset_index()
    medication_dates["prescription_span"] = (
        medication_dates["latest_date"] - medication_dates["earliest_date"]
    ).where(medication_dates["n_dated"].eq(medication_dates["n_listed"]))

    long_span_cutoff = pd.Timedelta(days=5)
    medication_dates["within_lag_group"] = pd.cut(
        medication_dates["prescription_span"] / pd.Timedelta(hours=1),
        bins=[0, 24, 48, 72, 96, long_span_cutoff / pd.Timedelta(hours=1), np.inf],
        labels=["<1 Day", "1 Day", "2 Days", "3 Days", "4 Days", "5+ Days"],
        right=False,
    )

    # PNG: within_encounter_prescription_spans.png — elapsed time across the listed prescriptions.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.set_facecolor("#FBF8F2")
        plot = medication_dates["within_lag_group"].value_counts().sort_index()
        y = np.arange(len(plot))

        colors = ["#5D2E46" if label == "5+ Days" else "#3B78B8" for label in plot.index]
        ax.hlines(y, 0, plot.values, color=colors, linewidth=3, alpha=0.35)
        observed = plot.to_numpy() > 0
        ax.scatter(plot.to_numpy()[observed], y[observed], s=115,
                   color=np.asarray(colors)[observed], zorder=3)
        if show_values:
            for position, count in zip(y, plot.values):
                share = count / len(medication_dates) if len(medication_dates) else 0
                ax.annotate(f"{count:,}  ({share:.1%})",
                            (count, position), xytext=(8, 0), textcoords="offset points",
                            va="center", fontsize=10)
        ax.set_yticks(y, plot.index)
        ax.invert_yaxis()

        ax.tick_params(axis="x", labelsize=10, length=0, pad=8)
        ax.tick_params(axis="y", labelsize=10, length=0, pad=8)

        ax.set_xscale("symlog", linthresh=10, linscale=0.2)
        ax.set_xticks([0, 10, 25, 100, 1000, 2500])
        ax.xaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.set_xlim(0, max(1, plot.max()) * (2.5 if show_values else 1.12))
        ax.minorticks_off()
        ax.set_xlabel("Encounters" + (f" (N={len(medication_dates):,})" if show_values else ""), fontsize=12)

        ax.set_ylim(len(plot) - 0.55, -0.55)
        ax.set_title("How far apart were prescriptions created?", loc="left", fontsize=15, pad=15)
        ax.grid(axis="x", color="#24364B", alpha=0.07)
        ax.tick_params(length=0, pad=8)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        fig.subplots_adjust(left=0.18, right=0.9, top=0.86, bottom=0.18)

    save_figure(fig, output_dir, "within_encounter_prescription_spans.png", show_values=show_values, value_axis='x')


def screen_opioid_pairs(medications):
    opioids = medications.loc[medications["opioid"].eq(1)]
    opioid_pairs = opioids.merge(opioids, on=ID, suffixes=("_a", "_b"), validate="many_to_many")
    opioid_pairs = opioid_pairs.loc[opioid_pairs["slot_a"] < opioid_pairs["slot_b"]].copy()
    # A comparison is only counted as different when both values are documented.
    for attribute in ["ingredient", "strength_key", "form", "route", "release"]:
        left, right = opioid_pairs[attribute + "_a"], opioid_pairs[attribute + "_b"]
        known = left.notna() & right.notna()
        opioid_pairs[attribute + "_same"] = known & left.eq(right)
        opioid_pairs[attribute + "_different"] = known & left.ne(right)

    opioid_pairs["strength_review"] = (
        opioid_pairs["ingredient_same"] & opioid_pairs["strength_key_different"]
        & opioid_pairs["form_same"] & opioid_pairs["route_same"]
        & ~opioid_pairs["release_different"]
    )
    strength_cases = opioid_pairs.loc[opioid_pairs["strength_review"]]
    return opioid_pairs, strength_cases


def plot_strength_screen(opioid_pairs, strength_cases, output_dir, show_values):
    same_group_pairs = opioid_pairs.loc[opioid_pairs["ingredient_same"]]
    different_strength_pairs = same_group_pairs.loc[same_group_pairs["strength_key_different"]]
    outside_strength_review = different_strength_pairs.loc[~different_strength_pairs[ID].isin(strength_cases[ID])]
    no_different_strength = same_group_pairs.loc[~same_group_pairs[ID].isin(different_strength_pairs[ID])]

    screen_counts = [opioid_pairs[ID].nunique(), same_group_pairs[ID].nunique(),
                     different_strength_pairs[ID].nunique(), strength_cases[ID].nunique()]
    same_strength_count = no_different_strength.loc[no_different_strength["strength_key_same"], ID].nunique()
    unknown_strength_count = no_different_strength[ID].nunique() - same_strength_count
    # Reasons are computed; they can overlap if several attributes differ in a future input.
    outside_reasons = []
    for flag, label in [(~outside_strength_review["form_same"], "Dose form not matched"),
                        (~outside_strength_review["route_same"], "Route not matched"),
                        (outside_strength_review["release_different"], "Explicit release conflict")]:
        reason_count = outside_strength_review.loc[flag, ID].nunique()
        if reason_count:
            outside_reasons.append(f"{label}: {reason_count:,}" if show_values else label)

    # PNG: multi_strength_screening_flow.png — nested encounter screens and exclusions.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8.5, 6.0))
        ax.set(xlim=(0, 1), ylim=(0, 1))
        ax.axis("off")
        centers = [0.88, 0.65, 0.42, 0.19]
        stage_labels = ["Two or more opioid entries", "Same medication group",
                        "Different product strengths", "Potential strength-workflow review"]
        side_labels = [f"{screen_counts[0] - screen_counts[1]:,} encounters\nDifferent medication groups",
                       f"{same_strength_count:,} same documented strength\n{unknown_strength_count:,} strength not fully stated",
                       f"{outside_strength_review[ID].nunique():,} outside this screen\n" + "\n".join(outside_reasons)]
        if not show_values:
            side_labels = [
                "Different medication groups",
                "Same documented strength\nStrength not fully stated",
                "Outside this screen" + ("\n" + "\n".join(outside_reasons) if outside_reasons else ""),
            ]
        for index, (center, count, label) in enumerate(zip(centers, screen_counts, stage_labels)):
            ax.add_patch(FancyBboxPatch((0.02, center - 0.075), 0.48, 0.15,
                         boxstyle="round,pad=0.012,rounding_size=0.012", facecolor="#3B78B8", linewidth=0))
            if show_values:
                ax.text(0.26, center + 0.025, f"{count:,}", ha="center", va="center", color="white", fontsize=21)
            ax.text(0.26, center - 0.035 if show_values else center, label,
                    ha="center", va="center", color="white", fontsize=10)
            if index < 3:
                midpoint = (center + centers[index + 1]) / 2
                ax.annotate("", xy=(0.26, centers[index + 1] + 0.09), xytext=(0.26, center - 0.09),
                            arrowprops={"arrowstyle": "->", "color": "#24364B", "lw": 1.3})
                ax.annotate("", xy=(0.59, midpoint), xytext=(0.26, midpoint),
                            arrowprops={"arrowstyle": "->", "color": "#A8A19A", "lw": 1.2})
                ax.add_patch(FancyBboxPatch((0.61, midpoint - 0.067), 0.36, 0.134,
                             boxstyle="round,pad=0.012,rounding_size=0.012", facecolor="#E9E4DC", linewidth=0))
                ax.text(0.79, midpoint, side_labels[index], ha="center", va="center", fontsize=10)
        fig.subplots_adjust(left=0.05, right=0.98, top=0.88, bottom=0.05)

    save_figure(fig, output_dir, "multi_strength_screening_flow.png", show_values=show_values)


def classify_release_evidence(strength_cases):
    review_pairs = strength_cases.copy()
    release_unstated_a = review_pairs["release_a"].isna()
    release_unstated_b = review_pairs["release_b"].isna()
    review_pairs["release_evidence"] = np.select(
        [release_unstated_a & release_unstated_b,
         (review_pairs["release_a"].eq("ER") & release_unstated_b)
         | (review_pairs["release_b"].eq("ER") & release_unstated_a)],
        ["Both releases unstated", "One ER; other release unstated"],
        default="Other release evidence"
    )
    return review_pairs


def plot_strength_review_by_ingredient(review_pairs, output_dir, show_values):
    review_release_counts = (
        review_pairs.groupby(["ingredient_a", "release_evidence"])[ID].nunique().unstack(fill_value=0)
    )
    ingredient_order = review_release_counts.sum(axis=1).sort_values(ascending=False).index
    review_release_counts = review_release_counts.reindex(ingredient_order)
    release_order = [label for label in RELEASE_COLORS if label in review_release_counts]
    review_denominator = review_pairs[ID].nunique()
    # PNG: multi_strength_review_by_ingredient.png — candidate medication groups and release evidence.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8.5, 4.8))
        left_counts = np.zeros(len(review_release_counts))
        positions = np.arange(len(review_release_counts))
        bar_height = 0.55
        largest = max(1, review_release_counts.sum(axis=1).max())
        for label in release_order:
            values = review_release_counts[label].to_numpy()
            ax.barh(positions, values, left=left_counts, height=bar_height,
                    color=RELEASE_COLORS[label], label=label, zorder=3)
            seams = np.minimum(left_counts, values) >= largest * 0.01
            ax.vlines(left_counts[seams], positions[seams] - bar_height / 2, positions[seams] + bar_height / 2,
                      color=PLOT_STYLE["axes.facecolor"], linewidth=1.3, zorder=4)
            if show_values:
                for y, start, value in zip(positions, left_counts, values):
                    if value >= largest * 0.035:
                        ax.text(start + value / 2, y, f"{value:,}", color="white", ha="center", va="center", fontsize=10)
            left_counts += values
        if show_values:
            for y, count in zip(positions, left_counts):
                ax.text(count + largest * 0.025, y,
                        f"{int(count):,}  ({count / review_denominator:.1%})", va="center", fontsize=10)
        ax.set_yticks(positions, [label.capitalize() for label in review_release_counts.index])
        ax.invert_yaxis()
        ax.set_xlim(0, largest * (1.35 if show_values else 1.05))
        ax.set_xlabel("Potential review encounters" + (f" (N={review_denominator:,})" if show_values else ""), fontsize=12, labelpad=10)
        ax.set_title("Which drugs make up the review pool?", loc="left", fontsize=15, pad=15)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
        ax.tick_params(length=0, pad=8, labelsize=10)
        ax.grid(axis="x", alpha=0.07, color="#24364B", zorder=0)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        if release_order:
            ax.legend(frameon=False, loc="upper left", bbox_to_anchor=(0, -0.26), fontsize=10, ncol=2)
        fig.subplots_adjust(left=0.36, right=0.97, top=0.85, bottom=0.30)
    save_figure(fig, output_dir, "multi_strength_review_by_ingredient.png", show_values=show_values, value_axis='x')


# Read normalized product strength, not an administered dose or just the number in the name.
def oxycodone_strength_label(key):
    component = json.loads(key)[0]
    return f"{component[1]} {component[2]}" + ("/mL" if component[3] == "mL" else "")


def find_oxycodone_pairs(review_pairs):
    oxycodone_pairs = review_pairs.loc[review_pairs["ingredient_a"].eq("oxycodone")].copy()

    if oxycodone_pairs.empty:
        return oxycodone_pairs.assign(strength_combination=pd.Series(dtype="string"))
    oxycodone_pairs["strength_combination"] = oxycodone_pairs.apply(
        lambda row: "Strength not fully stated" if pd.isna(row["strength_key_a"]) or pd.isna(row["strength_key_b"])
        else " + ".join(sorted([
            oxycodone_strength_label(row["strength_key_a"]),
            oxycodone_strength_label(row["strength_key_b"])
        ], key=lambda label: ("/mL" in label, float(label.split()[0])))), axis=1
    )
    return oxycodone_pairs


def plot_oxycodone_strengths(oxycodone_pairs, output_dir, show_values):
    oxycodone_combinations = oxycodone_pairs.groupby("strength_combination")[ID].nunique().sort_values(ascending=False)
    known_combinations = oxycodone_combinations.drop("Strength not fully stated", errors="ignore")
    oxycodone_plot_counts = known_combinations.head(7).copy()
    if len(known_combinations) > 7:
        other_pairs = oxycodone_pairs["strength_combination"].isin(known_combinations.index[7:])
        oxycodone_plot_counts.loc["Other documented strength pairs"] = oxycodone_pairs.loc[other_pairs, ID].nunique()
    if "Strength not fully stated" in oxycodone_combinations:
        oxycodone_plot_counts.loc["Strength not fully stated"] = oxycodone_combinations.loc["Strength not fully stated"]
    oxycodone_denominator = oxycodone_pairs[ID].nunique()
    # PNG: oxycodone_review_strength_combinations.png — oxycodone subset of the final strength-review pool.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8.5, 5.2))
        colors = ["#D5D0C8" if label == "Strength not fully stated" else "#3B78B8"
                  for label in oxycodone_plot_counts.index]
        bars = ax.barh(oxycodone_plot_counts.index, oxycodone_plot_counts, height=0.55, color=colors, zorder=3)
        if show_values:
            for bar, count in zip(bars, oxycodone_plot_counts):
                ax.text(count + oxycodone_plot_counts.max() * 0.025,
                        bar.get_y() + bar.get_height() / 2,
                        f"{count:,}  ({count / oxycodone_denominator:.1%})", va="center", fontsize=10)
        ax.invert_yaxis()
        ax.set_xlim(0, max(1, oxycodone_plot_counts.max()) * (1.25 if show_values else 1.05))
        ax.set_xlabel("Oxycodone review encounters" + (f" (N={oxycodone_denominator:,})" if show_values else ""), fontsize=12, labelpad=10)
        ax.set_title("Which oxycodone strengths enter review?", loc="left", fontsize=15, pad=15)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
        ax.tick_params(length=0, pad=8, labelsize=10)
        ax.grid(axis="x", alpha=0.07, color="#24364B", zorder=0)
        ax.spines[["top", "right", "left", "bottom"]].set_visible(False)
        fig.subplots_adjust(left=0.35, right=0.97, top=0.87, bottom=0.20)
    save_figure(fig, output_dir, "oxycodone_review_strength_combinations.png", show_values=show_values, value_axis='x')


def assign_oxycodone_prescribers(oxycodone_pairs, retained, medications):
    prescribers_by_slot = medications.set_index([ID, "slot"])["prescriber"]
    # Orient each screened pair by strength and retain the source medication slots.
    oxycodone_5_10_pairs = oxycodone_pairs.loc[
        oxycodone_pairs["strength_combination"].eq("5 mg + 10 mg"),
        [ID, "release_evidence", "slot_a", "slot_b", "strength_text_a"],
    ].copy()
    five_mg_first = oxycodone_5_10_pairs["strength_text_a"].eq("5 mg")
    oxycodone_5_10_pairs["slot_5mg"] = oxycodone_5_10_pairs["slot_a"].where(five_mg_first, oxycodone_5_10_pairs["slot_b"])
    oxycodone_5_10_pairs["slot_10mg"] = oxycodone_5_10_pairs["slot_b"].where(five_mg_first, oxycodone_5_10_pairs["slot_a"])
    oxycodone_5_10_pairs = oxycodone_5_10_pairs[[ID, "release_evidence", "slot_5mg", "slot_10mg"]]

    if not oxycodone_5_10_pairs[ID].is_unique:
        raise ValueError("More than one 5 mg + 10 mg pair in an encounter requires manual attribution.")
    attribution_fields = [ID, "Att_Phys_Specialty"]
    oxycodone_5_10_cases = oxycodone_5_10_pairs.merge(retained[attribution_fields], on=ID, validate="one_to_one")
    for strength in ("5mg", "10mg"):
        keys = pd.MultiIndex.from_frame(oxycodone_5_10_cases[[ID, f"slot_{strength}"]])
        oxycodone_5_10_cases[f"prescriber_{strength}"] = prescribers_by_slot.reindex(keys).array

    return oxycodone_5_10_cases


def plot_oxycodone_by_specialty(oxycodone_5_10_cases, output_dir, show_values):
    oxycodone_5_10_total = len(oxycodone_5_10_cases)
    # PNG: oxycodone_5_10_by_attending_specialty.png — all observed attending specialties.
    specialty_cases = oxycodone_5_10_cases[["Att_Phys_Specialty", "release_evidence"]].copy()
    specialty_cases["Att_Phys_Specialty"] = (specialty_cases["Att_Phys_Specialty"].astype("string").str.strip()
                                          .replace("", pd.NA).fillna("Missing specialty"))
    specialty_release = pd.crosstab(specialty_cases["Att_Phys_Specialty"], specialty_cases["release_evidence"])
    release_columns = [label for label in RELEASE_COLORS if label in specialty_release]
    specialty_totals = specialty_release.sum(axis=1).sort_values(ascending=False, kind="stable")
    specialty_release = specialty_release.reindex(index=specialty_totals.index, columns=release_columns)
    assert specialty_totals.sum() == oxycodone_5_10_total

    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(9.5, max(5.0, 0.39 * len(specialty_totals) + 1.7)), layout="constrained")
        positions = np.arange(len(specialty_totals))
        left = np.zeros(len(specialty_totals))
        bar_height = 0.65
        largest = max(1, specialty_totals.max())
        for label in release_columns:
            values = specialty_release[label].to_numpy()
            ax.barh(positions, values, left=left, height=bar_height, color=RELEASE_COLORS[label],
                    label=label, zorder=3)
            for y, start, count in zip(positions, left, values):
                if count >= largest * 0.035:
                    # Mark the boundary only when this row has an earlier nonempty segment.
                    if start > 0:
                        ax.vlines(start, y - bar_height / 2, y + bar_height / 2,
                                  color="white", linewidth=0.7, zorder=4)
                    if show_values:
                        ax.text(start + count / 2, y, f"{count:,}", ha="center", va="center",
                                color="#24364B" if label == "Other release evidence" else "white",
                                fontsize=10, zorder=5)
            left += values
        if show_values:
            for y, count in zip(positions, specialty_totals):
                ax.text(count + largest * 0.018, y, f"{count:,} ({count / oxycodone_5_10_total:.1%})",
                        va="center", fontsize=12)
        ax.set_yticks(positions, specialty_totals.index)
        ax.invert_yaxis()
        ax.set_xlim(0, largest * (1.22 if show_values else 1.05))
        ax.set_xlabel("Candidate encounters" + (f" (N={oxycodone_5_10_total:,})" if show_values else ""), labelpad=10)
        ax.set_ylabel("Attending specialty")
        ax.set_title("Oxycodone 5 mg + 10 mg review candidates by attending specialty", loc="left", fontsize=15, pad=15)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
        ax.grid(axis="x", alpha=0.07, color="#24364B", zorder=0)
        ax.tick_params(length=0, pad=8, labelsize=12)
        ax.spines[["top", "right", "bottom", "left"]].set_visible(False)
        if release_columns:
            fig.legend(frameon=False, loc="outside lower center", ncols=len(release_columns), fontsize=12)
    save_figure(fig, output_dir, "oxycodone_5_10_by_attending_specialty.png", show_values=show_values, value_axis='x')


def summarize_prescriber_slots(oxycodone_5_10_cases):
    # Count one entry for the prescriber recorded on each medication slot.
    prescriber_entries = oxycodone_5_10_cases[["prescriber_5mg", "prescriber_10mg"]]
    oxycodone_by_prescriber = pd.concat({
        "5 mg": prescriber_entries["prescriber_5mg"].fillna("Missing prescriber").value_counts(),
        "10 mg": prescriber_entries["prescriber_10mg"].fillna("Missing prescriber").value_counts(),
    }, axis=1).fillna(0).astype(int).rename_axis("Prescriber")
    oxycodone_by_prescriber["Total entries"] = oxycodone_by_prescriber[["5 mg", "10 mg"]].sum(axis=1)
    oxycodone_by_prescriber = oxycodone_by_prescriber.sort_values(["Total entries", "Prescriber"], ascending=[False, True])
    assert oxycodone_by_prescriber[["5 mg", "10 mg"]].sum().eq(len(prescriber_entries)).all()

    return oxycodone_by_prescriber


def plot_oxycodone_by_prescriber(oxycodone_by_prescriber, prescriber_labels, staff_panels, output_dir, show_values):
    # PNG: oxycodone_5_10_by_prescriber.png — combined counts by slot prescriber.
    staff_rows = max(1, len(staff_panels[0]))
    staff_figure_size = (18, 10.125)
    with plt.rc_context(PLOT_STYLE):
        fig, axes = plt.subplots(1, 4, sharex=True, figsize=staff_figure_size, layout="constrained")
        fig.get_layout_engine().set(w_pad=0.12, h_pad=0.10)
        largest_total = max(1, oxycodone_by_prescriber["Total entries"].max())
        for ax, indices in zip(axes, staff_panels):
            staff_counts = oxycodone_by_prescriber.iloc[indices]["Total entries"]
            positions = np.arange(len(staff_counts))
            bars = ax.barh(positions, staff_counts, height=0.63, color="#3B78B8")
            if show_values:
                ax.bar_label(bars, fmt="%d", padding=4, fontsize=11)
            labels = prescriber_labels[indices]
            ax.set_yticks(positions, labels)
            ax.set(xlim=(0, largest_total * (1.16 if show_values else 1.05)), ylim=(staff_rows - 0.5, -0.5))
            ax.xaxis.set_visible(False)
            ax.tick_params(axis="y", length=0, pad=5, labelsize=12)
            ax.spines[:].set_visible(False)
        fig.suptitle("Combined oxycodone 5 mg and 10 mg entries by prescriber", fontsize=22)
    save_figure(fig, output_dir, "oxycodone_5_10_by_prescriber.png", show_values=show_values)


def plot_oxycodone_by_prescriber_and_strength(oxycodone_by_prescriber, prescriber_labels, staff_panels, output_dir, show_values):
    # PNG: oxycodone_5_10_by_prescriber_and_strength.png — separate counts for 5 mg and 10 mg slots.
    staff_rows = max(1, len(staff_panels[0]))
    staff_figure_size = (18, 10.125)
    with plt.rc_context(PLOT_STYLE):
        fig, axes = plt.subplots(1, 4, sharex=True, figsize=staff_figure_size, layout="constrained")
        fig.get_layout_engine().set(w_pad=0.12, h_pad=0.10)
        largest_strength_count = max(1, oxycodone_by_prescriber[["5 mg", "10 mg"]].max().max())
        center_gap = largest_strength_count * 0.02
        limit = largest_strength_count * (1.25 if show_values else 1.08)
        for ax, indices in zip(axes, staff_panels):
            staff_counts = oxycodone_by_prescriber.iloc[indices]
            positions = np.arange(len(staff_counts))
            # A shared center keeps both strength counts on one row per staff member.
            for strength, direction, color in [("5 mg", -1, "#3B78B8"), ("10 mg", 1, "#5D2E46")]:
                values = staff_counts[strength]
                bars = ax.barh(positions, direction * values, left=direction * center_gap,
                               height=0.60, color=color, label=strength)
                if show_values:
                    ax.bar_label(bars, labels=[str(value) if value else "" for value in values],
                                 padding=3, fontsize=11)
            labels = prescriber_labels[indices]
            ax.set_yticks(positions, labels)
            ax.set(xlim=(-limit, limit), ylim=(staff_rows - 0.5, -0.5))
            ax.xaxis.set_visible(False)
            ax.tick_params(axis="y", length=0, pad=5, labelsize=12)
            ax.spines[:].set_visible(False)
        handles, labels = axes[0].get_legend_handles_labels()
        fig.legend(handles, labels, frameon=False, loc="outside lower center", ncols=2, fontsize=14)
        fig.suptitle("Oxycodone entries by prescriber and strength", fontsize=22)
    save_figure(fig, output_dir, "oxycodone_5_10_by_prescriber_and_strength.png", show_values=show_values)


def plot_discharge_units(retained, output_dir, show_values):
    unit_summary = pd.crosstab(
        retained["DISCHARGE_UNIT"].fillna("Missing unit"), retained["candidate_type"],
    ).reindex(columns=PATTERN_COLUMNS, fill_value=0)
    unit_summary["retained_encounters"] = unit_summary.sum(axis=1)
    unit_summary = unit_summary.sort_values("retained_encounters", ascending=False)
    assert unit_summary["retained_encounters"].sum() == len(retained)

    unit_pattern_percent = unit_summary[PATTERN_COLUMNS].div(unit_summary["retained_encounters"], axis=0) * 100

    # PNG: prescribing_patterns_by_discharge_unit.png — counts and within-unit shares for all retained units.
    column_count = 2 if len(unit_summary) > 20 else 1
    unit_panels = np.array_split(np.arange(len(unit_summary)), column_count)
    rows_per_panel = max(1, len(unit_panels[0]))
    largest_unit = max(1, unit_summary["retained_encounters"].max())

    with plt.rc_context(PLOT_STYLE):
        fig, axes = plt.subplots(
            1, column_count, sharex=True, squeeze=False,
            figsize=(8.2 * column_count, max(2.4, 1.25 + 0.39 * rows_per_panel)), layout="constrained",
        )
        fig.get_layout_engine().set(w_pad=0.13, h_pad=0.10, wspace=0.06)
        bar_height = 0.65

        for ax, indices in zip(axes[0], unit_panels):
            units = unit_summary.iloc[indices]
            positions = np.arange(len(units))
            left = np.zeros(len(units))
            for pattern in PATTERN_COLUMNS:
                counts = units[pattern].to_numpy()
                ax.barh(positions, counts, left=left, height=bar_height,
                        color=PATTERN_COLORS[pattern], label=PATTERN_LABELS[pattern])
                left += counts

            ax.set_yticks(positions, units.index)
            ax.set(xlim=(0, (1.40 if show_values else 1.05) * largest_unit), ylim=(rows_per_panel - 0.5, -0.5))
            ax.xaxis.set_visible(False)
            ax.tick_params(axis="y", length=0, pad=7, labelsize=13)
            ax.spines[:].set_visible(False)

        handles, labels = axes[0, 0].get_legend_handles_labels()
        fig.legend(handles, labels, loc="outside lower center", ncols=3, frameon=False, fontsize=14)
        fig.suptitle("Prescribing patterns by discharge unit", fontsize=23)

        # Measure label width on the laid-out axes so small segments get clean outside labels.
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        label_font = font_manager.FontProperties(family=PLOT_FONT, size=12)
        points_per_pixel = 72 / fig.dpi

        for ax, indices in zip(axes[0], unit_panels):
            counts_panel = unit_summary.iloc[indices]
            shares_panel = unit_pattern_percent.iloc[indices]
            unit_width = ax.bbox.width / ax.get_xlim()[1] * points_per_pixel

            for y, (unit, row) in enumerate(counts_panel.iterrows()):
                start = 0
                previous_count = 0
                outside_offset = 7
                end = row["retained_encounters"]

                for pattern in PATTERN_COLUMNS:
                    count = row[pattern]
                    if not count:
                        continue
                    if previous_count:
                        seam_width = min(1.25, min(previous_count, count) * unit_width / 3)
                        ax.vlines(start, y - bar_height / 2, y + bar_height / 2,
                                  color="#F6E8CD", linewidth=seam_width, zorder=3)
                    if show_values:
                        label = f"{count:,} ({shares_panel.at[unit, pattern]:.1f}%)"
                        width = renderer.get_text_width_height_descent(label, label_font, ismath=False)[0]
                        label_width = width * points_per_pixel
                        if count * unit_width >= label_width + 8:
                            ax.text(start + count / 2, y, label, ha="center", va="center",
                                    fontproperties=label_font, color="#000000" if pattern == "both" else "white")
                        else:
                            ax.annotate("●", (end, y), xytext=(outside_offset, 0), textcoords="offset points",
                                        va="center", fontsize=9, color=PATTERN_COLORS[pattern]).set_in_layout(False)
                            ax.annotate(label, (end, y), xytext=(outside_offset + 11, 0),
                                        textcoords="offset points", va="center", fontproperties=label_font).set_in_layout(False)
                            outside_offset += label_width + 18
                    start += count
                    previous_count = count

    save_figure(fig, output_dir, "prescribing_patterns_by_discharge_unit.png", show_values=show_values)


def plot_mra_slot_correspondence(admissions, medications, output_dir, show_values):
    if medications.empty:
        correspondence = pd.Series(dtype="string")
    else:
        relevant = admissions.loc[admissions[ID].isin(medications[ID])]
        profiles, _, _ = build_mra_profiles(relevant, medications)
        _, matches = match_slots(medications, profiles)
        assert len(matches) == len(medications)
        correspondence = matches["correspondence"]

    correspondence_labels = {
        "Product attributes concordant": "Strict product match",
        "Strength/form concordant; other detail unresolved": "Same strength, form, and route",
        "Dose number agrees; product strength unknown": "Dose number matches,\nproduct strength unclear",
        "Same ingredient; detail unresolved": "Same ingredient,\nnot enough detail",
        "Only attribute-conflicting candidates": "Same ingredient,\nconflicting details",
        "No same-group MRA record": "Ingredient missing from\nadmission list",
        "No MRA encounter": "No admission medication list",
    }
    counts = correspondence.value_counts().reindex(list(correspondence_labels), fill_value=0)
    assert counts.sum() == len(correspondence)

    # PNG: mra_slot_correspondence.png — exclusive evidence categories.
    # Blue marks product correspondence; gray marks incomplete detail; plum marks conflict.
    with plt.rc_context(PLOT_STYLE):
        fig, ax = plt.subplots(figsize=(8.8, 5.0))
        colors = ["#3B78B8", "#688DAE", "#9BAFC0", "#BCC2C7", "#5D2E46", "#9B778A", "#D5D0C8"]
        ax.axhspan(-0.48, 1.48, color="#3B78B8", alpha=0.06, zorder=0)
        bars = ax.barh(np.arange(len(counts)), counts, height=0.55, color=colors, zorder=2)
        if show_values:
            for bar, count in zip(bars, counts):
                share = count / len(correspondence) if len(correspondence) else 0
                ax.text(count + counts.max() * 0.025, bar.get_y() + bar.get_height() / 2,
                        f"{count:,}  ({share:.1%})", va="center", fontsize=10)
        ax.set_yticks(np.arange(len(counts)), list(correspondence_labels.values()))
        ax.invert_yaxis()
        ax.set_xlim(0, max(1, counts.max()) * (1.35 if show_values else 1.05))
        ax.set_xlabel(
            "Discharge medication entries" + (f" (N={len(correspondence):,})" if show_values else ""),
            fontsize=12,
        )
        fig.suptitle("Discharge medications and the admission list", x=0.055, y=0.94, ha="left", fontsize=16)
        ax.tick_params(length=0, pad=8, labelsize=11)
        ax.grid(axis="x", alpha=0.07, color="#24364B", zorder=0)
        ax.spines[["top", "right", "bottom", "left"]].set_visible(False)
        fig.subplots_adjust(left=0.37, right=0.97, top=0.84, bottom=0.14)
    save_figure(fig, output_dir, "mra_slot_correspondence.png", show_values=show_values, value_axis='x')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--discharge", type=Path, default=ROOT / "data/ECQM.xlsx",
                        help="Discharge workbook. Defaults to data/ECQM.xlsx.")
    parser.add_argument("--mra", type=Path, default=ROOT / "data/MRA.xlsx",
                        help="Admission reconciliation workbook. Defaults to data/MRA.xlsx.")
    parser.add_argument("--output-dir", type=Path,
                        help="Directory for PNGs. Defaults to outputs/preview, or outputs/figures with --show-values.")
    parser.add_argument("--show-values", action="store_true",
                        help="Show numerical values and coded prescribers for internal use.")
    args = parser.parse_args()

    try:
        encounters, admissions = load_inputs(args.discharge, args.mra)
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    classify_encounters(encounters)
    retained, medications = retain_cohort(encounters)
    discharge_years = sorted(encounters["year"].unique())

    if retained.empty:
        quarter_dates = encounters["DISCHARGE_DATE"]
    else:
        quarter_dates = retained["DISCHARGE_DATE"]
    quarter_summary = summarize_quarters(retained, (quarter_dates.min(), quarter_dates.max()))

    opioid_pairs, strength_cases = screen_opioid_pairs(medications)
    review_pairs = classify_release_evidence(strength_cases)
    oxycodone_pairs = find_oxycodone_pairs(review_pairs)
    oxycodone_5_10_cases = assign_oxycodone_prescribers(oxycodone_pairs, retained, medications)
    prescriber_counts = summarize_prescriber_slots(oxycodone_5_10_cases)
    prescriber_labels = prescriber_counts.index
    if not args.show_values:
        prescriber_labels = pd.Index([
            "Missing prescriber" if label == "Missing prescriber" else f"Prescriber {position:02d}"
            for position, label in enumerate(prescriber_labels, start=1)
        ])
    staff_panels = np.array_split(np.arange(len(prescriber_counts)), 4)

    show_values = args.show_values
    output_dir = args.output_dir or ROOT / "outputs" / ("figures" if show_values else "preview")
    output_dir.mkdir(parents=True, exist_ok=True)
    plot_original_listed_medications(encounters, discharge_years, output_dir, show_values)
    plot_original_prescribing_patterns(encounters, discharge_years, output_dir, show_values)
    if encounters["candidate_type"].eq("not flagged").any():
        plot_retained_prescribing_patterns(retained, discharge_years, output_dir, show_values)
        plot_retained_listed_medications(retained, discharge_years, output_dir, show_values)
    else:
        print("Skipped the two retained-cohort breakdowns because all encounters were flagged.")
    plot_quarterly_counts(quarter_summary, output_dir, show_values)
    plot_quarterly_composition(quarter_summary, output_dir, show_values)
    plot_prescription_spans(medications, output_dir, show_values)
    plot_strength_screen(opioid_pairs, strength_cases, output_dir, show_values)
    plot_strength_review_by_ingredient(review_pairs, output_dir, show_values)
    plot_oxycodone_strengths(oxycodone_pairs, output_dir, show_values)
    plot_oxycodone_by_specialty(oxycodone_5_10_cases, output_dir, show_values)
    plot_oxycodone_by_prescriber(prescriber_counts, prescriber_labels, staff_panels, output_dir, show_values)
    plot_oxycodone_by_prescriber_and_strength(prescriber_counts, prescriber_labels, staff_panels, output_dir, show_values)
    plot_discharge_units(retained, output_dir, show_values)
    plot_mra_slot_correspondence(admissions, medications, output_dir, show_values)
    print(f"Figures written to {output_dir}")


if __name__ == "__main__":
    main()
