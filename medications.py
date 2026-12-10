"""Medication text extraction and matching for the discharge figures.

The figure script calls three functions:
    make_medication_slots(e): one row per populated eCQM medication slot.
    build_mra_profiles(m, slots): relevant same-encounter MRA text and actions.
    match_slots(slots, profiles): candidate evidence and one result per slot.

Matching compares all attributes on a single MRA profile. Product strength
is separate from administered dose. Missing release is allowed for the primary
product match; an explicit release conflict is rejected. The strict match also
requires explicit matching release and explicit strength evidence. Neither
match establishes unchanged home dosing, actual use, or appropriateness.

"""
import re
import unicodedata
import numpy as np
import pandas as pd

ID = "DeID_ENCOUNTER_NUMBER"

# Text normalization and the existing medication-group dictionary.
import json
from decimal import Decimal
from datetime import datetime


def normalize_med_text(value):
    """Standardize text for comparison without dropping clinical information.

    Convert missing text to an empty string, lowercase Unicode text, unify
    microgram/dash symbols, and collapse whitespace. Keep numbers and dates."""
    if pd.isna(value):
        return ""
    text = unicodedata.normalize("NFKC", str(value)).lower()
    text = text.replace("μg", "mcg").replace("µg", "mcg").replace("–", "-").replace("−", "-")
    return re.sub(r"\s+", " ", text).strip()


# Combination products must precede single ingredients. These aliases support
# discharge medication classification and same-encounter MRA matching.
opioid_patterns = {
    "oxycodone + acetaminophen": r"acetaminophen[- ]+oxycodone|oxycodone[- ]+acetaminophen|\b(?:percocet|endocet)\b",
    "hydrocodone + acetaminophen": r"acetaminophen[- ]+hydrocodone|hydrocodone[- ]+acetaminophen|\b(?:norco|vicodin|lortab)\b",
    "hydrocodone + ibuprofen": r"hydrocodone[- ]+ibuprofen",
    "hydrocodone + homatropine": r"\b(?:hycodan|hydromet)\b",
    "codeine + acetaminophen": r"acetaminophen[- ]+codeine|tylenol with codeine",
    "codeine + guaifenesin": r"codeine[- ]+guaifenesin|\brobitussin[- ]ac\b",
    "opium + belladonna": r"belladonna[- ]+opium",
    "oxycodone": r"\b(?:oxycodone|oxycontin|oxyir|roxicodone|oxaydo|xtampza|roxybond)\b",
    "hydrocodone": r"\b(?:hydrocodone|hysingla)\b",
    "hydromorphone": r"\b(?:hydromorphone|dilaudid|exalgo)\b",
    "morphine": r"\b(?:morphine|ms\s*contin|kadian|avinza)\b",
    "tramadol": r"\b(?:tramadol|ultram)\b",
    "tapentadol": r"\b(?:tapentadol|nucynta)\b",
    "buprenorphine": r"\b(?:buprenorphine|belbuca|butrans|subutex)\b",
    "methadone": r"\b(?:methadone|dolophine)\b",
    "codeine": r"\bcodeine\b",
    "fentanyl": r"\b(?:fentanyl|duragesic)\b",
    "oxymorphone": r"\b(?:oxymorphone|opana)\b",
    "meperidine": r"\b(?:meperidine|demerol)\b",
    "butorphanol": r"\bbutorphanol\b",
    "levorphanol": r"\blevorphanol\b",
}

benzo_patterns = {
    "chlordiazepoxide + clidinium": r"chlordiazepoxide[- ]+clidinium|\blibrax\b",
    "alprazolam": r"\b(?:alprazolam|xanax)\b",
    "lorazepam": r"\b(?:lorazepam|ativan)\b",
    "diazepam": r"\b(?:diazepam|valium)\b",
    "clonazepam": r"\b(?:clonazepam|klonopin)\b",
    "clobazam": r"\b(?:clobazam|onfi)\b",
    "midazolam": r"\b(?:midazolam|versed|nayzilam)\b",
    "temazepam": r"\b(?:temazepam|restoril)\b",
    "triazolam": r"\b(?:triazolam|halcion)\b",
    "chlordiazepoxide": r"\b(?:chlordiazepoxide|librium)\b",
    "clorazepate": r"\bclorazepate\b",
    "oxazepam": r"\boxazepam\b",
    "estazolam": r"\bestazolam\b",
    "flurazepam": r"\bflurazepam\b"
}

patterns = opioid_patterns | benzo_patterns


def identify_group(value):
    """Return the first generic/combination group recognized in a drug name.

    Use the ordered generic/brand dictionary, with combinations checked before
    single ingredients. Keep buprenorphine-naloxone separate. Return None for
    unrecognized names; this is dictionary matching, not unrestricted NLP."""
    text = normalize_med_text(value)
    for group, pattern in patterns.items():
        if re.search(pattern, text):
            # A combination containing naloxone must not become a single-drug
            # buprenorphine match merely because the old dictionary is broad.
            if group == "buprenorphine" and re.search(r"\b(?:naloxone|suboxone|zubsolv)\b", text):
                return "buprenorphine + naloxone"
            return group
    return None


# These orders state component strengths in a conventional brand-specific order.
# Unitless shorthand is retained as an explicit inference, never an exact match.
brand_component_order = {
    "oxycodone + acetaminophen": ["oxycodone", "acetaminophen"],
    "hydrocodone + acetaminophen": ["hydrocodone", "acetaminophen"],
    "hydrocodone + ibuprofen": ["hydrocodone", "ibuprofen"],
    "hydrocodone + homatropine": ["hydrocodone", "homatropine"],
    "codeine + acetaminophen": ["acetaminophen", "codeine"],
    "codeine + guaifenesin": ["codeine", "guaifenesin"],
    "chlordiazepoxide + clidinium": ["chlordiazepoxide", "clidinium"],
    "opium + belladonna": ["belladonna", "opium"],
}


def number_key(value):
    """Format a number consistently for strength comparison (5.0 becomes 5).

    Decimal arithmetic prevents irrelevant trailing zeros from creating a mismatch."""
    return format(Decimal(str(value)).normalize(), "f")


mass_factors = {"mg": Decimal("1"), "mcg": Decimal("0.001"), "g": Decimal("1000")}


def mass_mg(value, unit):
    """Convert a numeric mass in mg, mcg, or g to Decimal milligrams."""
    return Decimal(str(value)) * mass_factors[unit.lower()]

# Product attributes: strength, release, dose form, and route.
def extract_form(value):
    """Find one supported dose form, such as tablet, capsule, or solution.

    Return None if no form or multiple different forms are found. Treat an
    injectable solution as injection rather than as two conflicting forms."""
    text = normalize_med_text(value)
    rules = [
        ("patch", r"\b(?:patch|transdermal)\b"),
        ("film", r"\bfilm\b"),
        ("spray", r"\b(?:spray|nasal spray)\b"),
        ("suppository", r"\b(?:suppository|supp)\b"),
        ("injection", r"\b(?:injectable|injection|inj|inj pf)\b"),
        ("tablet", r"\b(?:tablet|tablets|tab|tabs)\b"),
        ("capsule", r"\b(?:capsule|capsules|cap|caps)\b"),
        ("suspension", r"\b(?:suspension|susp)\b"),
        ("syrup", r"\b(?:syrup|syr)\b"),
        ("solution", r"\b(?:solution|soln)\b"),
        ("liquid", r"\bliquid\b"),
    ]
    found = {form for form, pattern in rules if re.search(pattern, text)}
    # An injectable solution has the injection form for this comparison.
    if "injection" in found:
        found.discard("solution")
    return next(iter(found)) if len(found) == 1 else None


def extract_route(value):
    """Find one supported route, recognizing abbreviations such as PO and IV.

    Return None for absent or multiple routes rather than choosing arbitrarily."""
    text = normalize_med_text(value)
    rules = [
        ("sublingual", r"\b(?:sublingual|sl)\b"),
        ("buccal", r"\bbuccal\b"),
        ("intranasal", r"\b(?:nasal|intranasal|intranasally)\b"),
        ("rectal", r"\brectal\b"),
        ("transdermal", r"\btransdermal\b"),
        ("intravenous", r"\b(?:intravenous|iv|iv push|ivpb)\b"),
        ("intramuscular", r"\b(?:intramuscular|im)\b"),
        ("subcutaneous", r"\b(?:subcutaneous|subcut|sc|sq)\b"),
        ("oral", r"\b(?:oral|po|by mouth)\b"),
    ]
    found = {route for route, pattern in rules if re.search(pattern, text)}
    return next(iter(found)) if len(found) == 1 else None


def extract_release(value):
    """Return release type, the supporting text, and any stated hour interval.

    Recognize explicit IR/ER terms and selected brand aliases. An unstated release
    remains unknown. Conflicting IR/ER text returns an unresolved release with a
    conflict description. Hour intervals are compared separately when documented."""
    text = normalize_med_text(value)
    extended = re.search(r"\b(?:er|xr|cr|sr)\b|extended[ -]release|controlled[ -]release|sustained[ -]release|\b(?:oxycontin|xtampza|ms contin|exalgo)\b", text)
    immediate = re.search(r"\bir\b|immediate[ -]release|\b(?:roxicodone|oxyir|oxaydo|oxyfast)\b", text)
    if extended and immediate:
        return None, "conflicting release text", None
    match = extended or immediate
    interval = re.search(r"/\s*(\d+(?:\s*to\s*\d+)?)\s*(?:hours?|hrs?)\b", text)
    hours = re.sub(r"\s*to\s*", "-", interval.group(1)) if interval else None
    return ("ER" if extended else "IR" if immediate else None,
            match.group(0) if match else None, hours)


def extract_strength(value, group, form):
    """Extract component-aware product strength from a medication name.

    Normalize mass units and liquid concentrations; preserve each combination
    ingredient's own strength. For known brand shorthand such as Percocet 5/325,
    retain the assumed mg units as an inference. Keep strength_text for review,
    strength_key for comparison, and strength_basis for traceability.
    Do not treat a solid product's /24-hour release interval as a concentration."""
    text = normalize_med_text(value)
    components = str(group).split(" + ") if group else []
    result = {"strength_key": None, "strength_text": None,
              "strength_basis": "not stated"}
    if not components:
        return result
    # Percocet 5/325 differs from acetaminophen-oxycodone 325 mg-5 mg.
    shorthand = re.search(r"\b(?:percocet|endocet|norco|vicodin(?: es)?)\s+(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\b", text)
    if shorthand and len(components) == 2:
        ordered = brand_component_order.get(group)
        if ordered is None:
            return result
        items = sorted((comp, number_key(value), "mg", "unit")
                       for comp, value in zip(ordered, shorthand.groups()))
        result.update(strength_key=json.dumps(items), strength_text=shorthand.group(0),
                      strength_basis="brand shorthand; mg inferred")
        return result
    # A solid ER product's '/24 hr' is a release interval, not mg per hour.
    strength_text = text
    if form != "patch":
        strength_text = re.sub(r"/\s*\d+(?:\s*to\s*\d+)?\s*(?:hours?|hrs?)\b", "", strength_text)
    matches = list(re.finditer(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(mcg|mg|g)\b", strength_text))
    if not matches:
        return result
    doses = []
    for match in matches:
        denominator = re.match(r"\s*/\s*(\d+(?:\.\d+)?)?\s*(ml|inh|sprays?|actuations?|hours?|hrs?)\b", strength_text[match.end():])
        denom_value, denom_unit = Decimal("1"), "unit"
        if denominator:
            denom_value = Decimal(denominator.group(1) or "1")
            raw_unit = denominator.group(2)
            denom_unit = ("mL" if raw_unit == "ml" else "hour" if re.fullmatch(r"hours?|hrs?", raw_unit)
                          else "actuation")
        doses.append([mass_mg(match.group(1), match.group(2)), denom_value, denom_unit])
    # In '10 mg-100 mg/5 mL', both components share the final volume.
    if len(components) > 1 and form in {"solution", "suspension", "syrup", "liquid"}:
        volume = next((x for x in reversed(doses) if x[2] == "mL"), None)
        if volume:
            for item in doses:
                if item[2] == "unit":
                    item[1:] = volume[1:]
    if len(components) == 1:
        values = {(number_key(amount / denom), unit) for amount, denom, unit in doses}
        if len(values) != 1:
            return result
        value, unit = next(iter(values))
        items = [(components[0], value, "mg", unit)]
    else:
        if len(doses) != len(components):
            return result
        positions = [(text.find(component), component) for component in components]
        if all(position >= 0 for position, _ in positions):
            ordered = [component for _, component in sorted(positions)]
        else:
            ordered = brand_component_order.get(group)
        if ordered is None:
            return result
        items = sorted((component, number_key(amount / denom), "mg", unit)
                       for component, (amount, denom, unit) in zip(ordered, doses))
    result.update(strength_key=json.dumps(items), strength_text="; ".join(m.group(0) for m in matches),
                  strength_basis="explicit medication-name strength")
    return result


def product_features(value, group):
    """Collect strength, form, route, release, and release interval for a name.

    This wrapper calls extract_form, extract_release, extract_strength, and
    extract_route. It returns one dictionary and does not perform matching."""
    form = extract_form(value)
    release, release_text, hours = extract_release(value)
    result = extract_strength(value, group, form)
    result.update(form=form, route=extract_route(value), release=release,
                  release_text=release_text, release_hours=hours)
    return result

# Clinical display lines: dose, regimen, indication, and labeled dates.
def parse_labeled_datetime(value):
    """Parse a date already identified by an explicit clinical text label.

    Accept supported US month/day formats. Remove EDT/EST text without timezone
    conversion, retaining the source local clock time; return NaT if parsing fails."""
    if not value:
        return pd.NaT
    # Dates are US month/day strings. Keep calendar time local; compare dates only.
    value = re.sub(r"\s+(?:edt|est)$", "", value.strip(), flags=re.I)
    for fmt in ["%m/%d/%Y %H:%M:%S", "%m/%d/%y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%y %H:%M", "%m/%d/%Y", "%m/%d/%y"]:
        try:
            return pd.Timestamp(datetime.strptime(value, fmt))
        except ValueError:
            continue
    return pd.NaT


def sig_features(value):
    """Extract documented dose and regimen details from clinical display text.

    Read a leading administered dose separately from product strength. Extract
    supported frequency, PRN, indication, pain severity, labeled dates, duration,
    and maximum-dose text. A simple negation check suppresses indication labels.
    Infer per-tablet strength only from an explicit relation such as 5 mg = 0.5 tab.
    Flags describe text evidence, not a reconstructed treatment history."""
    text = normalize_med_text(value)
    fragments = re.split(r"[,;]", text)
    head = ", ".join(fragments[:4])
    result = {"sig_form": extract_form(head), "sig_route": extract_route(head),
              "dose_low_mg": None, "dose_high_mg": None,
              "dose_unit_count": None, "dose_unit": None, "dose_text": None,
              "frequency": None, "frequency_text": None, "prn": bool(re.search(r"\bprn\b|as needed", text)),
              "indication": None, "pain_severity": None, "benzo_indication": None,
              "first_dose_datetime": pd.NaT, "stop_datetime": pd.NaT,
              "duration_days": None, "max_daily_dose_text": None,
              "sig_inferred_strength_mg": None, "regimen_complex": False}
    # Only a leading dose expression is interpreted. '#20 tab', a pharmacy
    # address, a date, and 'Maximum Dose:40mg/day' are not product strengths.
    dose = re.match(r"^\s*=?\s*(\d+(?:\.\d+)?)(?:\s*(?:-|to)\s*(\d+(?:\.\d+)?))?\s*(mcg|mg|g|ml|tablets?|tabs?|capsules?|caps?|patch(?:es)?)\b", text)
    if dose:
        lo, hi, unit = dose.group(1), dose.group(2) or dose.group(1), dose.group(3)
        result["dose_text"] = dose.group(0).strip()
        result["dose_unit"] = unit
        if unit in mass_factors:
            result["dose_low_mg"] = float(mass_mg(lo, unit))
            result["dose_high_mg"] = float(mass_mg(hi, unit))
        elif lo == hi:
            result["dose_unit_count"] = float(lo)
    relation = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(mcg|mg|g)\s*=\s*(\d+(?:\.\d+)?)\s*(?:tabs?|tablets?|caps?|capsules?)\b", text)
    if relation and Decimal(relation.group(3)) > 0:
        result["sig_inferred_strength_mg"] = number_key(mass_mg(relation.group(1), relation.group(2)) / Decimal(relation.group(3)))
    interval = re.search(r"\b(?:int-)?q\s*(\d+)\s*h\b", head)
    frequency = re.search(r"\b(?:bid|tid|qid|qday|daily|once daily|qhs|bedtime|weekly)\b", head)
    if interval:
        result.update(frequency=f"q{interval.group(1)}h", frequency_text=interval.group(0))
    elif frequency:
        raw = frequency.group(0)
        result.update(frequency={"qday": "daily", "once daily": "daily", "qhs": "bedtime"}.get(raw, raw), frequency_text=raw)
    indication = re.search(r"\bindication:\s*([^,;]+)", text)
    prn_indication = re.search(r"\bprn\s*[, ]\s*([^,;]+)", text)
    if indication:
        result["indication"] = indication.group(1).strip()
    elif prn_indication:
        result["indication"] = re.sub(r"\s*see order comments.*$", "", prn_indication.group(1)).strip() or None
    indication_text = "; ".join(value for value in [result["indication"], prn_indication.group(1) if prn_indication else None] if value)
    if not re.search(r"\b(?:no|not|without|denies)\b", indication_text):
        pain = [label for label, pattern in [("mild", r"\bmild\b|1\s*-\s*3"), ("moderate", r"\bmoderate\b|4\s*-\s*6"), ("severe", r"\bsevere\b|7\s*-\s*10")] if re.search(pattern, indication_text)]
        result["pain_severity"] = "; ".join(pain) or None
        indications = [label for label, pattern in [("muscle spasm", r"\b(?:muscle\s+)?spasms?\b"), ("anxiety", r"\banxiety\b"), ("sleep/insomnia", r"\b(?:insomnia|sleep)\b"), ("seizure", r"\bseizures?\b")] if re.search(pattern, indication_text)]
        result["benzo_indication"] = "; ".join(indications) or None
    date_pattern = r"(\d{1,2}/\d{1,2}/\d{2,4}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?(?:\s+(?:edt|est))?)"
    for field, label in [("first_dose_datetime", r"first dose is\s+\w+\s*,\s*"), ("stop_datetime", r"stop date\s*:?\s*")]:
        match = re.search(label + date_pattern, text)
        if match:
            result[field] = parse_labeled_datetime(match.group(1))
    duration = re.search(r"(?:\bfor\s+|\bx\s*|,\s*)(\d+)\s*days?\b", text)
    if duration:
        result["duration_days"] = int(duration.group(1))
    maximum = re.search(r"maximum dose\s*:\s*([^,;]+)", text)
    if maximum:
        result["max_daily_dose_text"] = maximum.group(1).strip()
    result["regimen_complex"] = bool(re.search(r"\b(?:taper|wean|then|alternat\w*)\b", text) or (dose and dose.group(2)))
    return result

# Candidate selection and two levels of deduplication.
def build_mra_profiles(source, target_slots):
    """Select and parse MRA evidence relevant to listed same-encounter drugs.

    Return profiles, action_evidence, and selection_audit. First collapse identical
    encounter/group/name/sig/action rows with their multiplicity; then combine
    identical name/sig across actions while retaining the complete action set.
    Fill missing form/route/release from the sig where supported and flag source
    disagreements. Do not interpret an action as the final discharge decision.
    Profile counts describe distinct text evidence, not unique prescriptions."""
    raw = source[[ID, "ORDER_MNEMONIC", "CLINICAL_DISPLAY_LINE", "RECON_ORDER_ACTION_MEAN"]].copy()
    raw["name_norm"] = raw["ORDER_MNEMONIC"].map(normalize_med_text)
    raw["sig_norm"] = raw["CLINICAL_DISPLAY_LINE"].map(normalize_med_text)
    raw["action"] = raw["RECON_ORDER_ACTION_MEAN"].fillna("MISSING").astype(str).str.strip().str.upper()
    name_groups = {name: identify_group(name) for name in raw["name_norm"].unique()}
    raw["ingredient"] = raw["name_norm"].map(name_groups)
    target_keys = pd.MultiIndex.from_frame(target_slots[[ID, "ingredient"]].dropna().drop_duplicates())
    keep = pd.MultiIndex.from_frame(raw[[ID, "ingredient"]]).isin(target_keys)
    nonmedication_name = raw["name_norm"].str.contains(r"patch\s+remov(?:al|e)\b|\bremove\s+.*patch", regex=True, na=False)
    selected = raw.loc[keep & ~nonmedication_name].copy()
    action_keys = [ID, "ingredient", "name_norm", "sig_norm", "action"]
    evidence = (selected.groupby(action_keys, dropna=False, sort=False)
                .agg(ORDER_MNEMONIC=("ORDER_MNEMONIC", "first"),
                     CLINICAL_DISPLAY_LINE=("CLINICAL_DISPLAY_LINE", "first"),
                     raw_row_count=("action", "size")).reset_index())
    # Collapse identical name+sig across actions only for a medication profile.
    # Action sets and raw multiplicities survive; profile counts are not Rx counts.
    profile_keys = [ID, "ingredient", "name_norm", "sig_norm"]
    profiles = (evidence.groupby(profile_keys, dropna=False, sort=False)
                .agg(ORDER_MNEMONIC=("ORDER_MNEMONIC", "first"),
                     CLINICAL_DISPLAY_LINE=("CLINICAL_DISPLAY_LINE", "first"),
                     actions=("action", lambda values: tuple(sorted(set(values)))),
                     raw_row_count=("raw_row_count", "sum"),
                     distinct_action_count=("action", "nunique")).reset_index())
    profiles["mra_profile_id"] = np.arange(1, len(profiles) + 1)
    if profiles.empty:
        schema = {**product_features("", None), **sig_features("")}
        for column in schema:
            profiles[column] = pd.Series(index=profiles.index, dtype="object")
        for column in ["attribute_source_conflict", "has_recon_continue", "has_stop_labeled_action", "mixed_continue_stop_labels"]:
            profiles[column] = pd.Series(index=profiles.index, dtype=bool)
        audit = pd.DataFrame({"Stage": ["All supplied working MRA rows", "Rows naming a listed group in the same encounter", "Distinct name+sig+action evidence rows", "Distinct name+sig medication profiles"],
                              "Rows": [len(raw), 0, 0, 0]})
        return profiles, evidence, audit
    product_cache = {(name, group): product_features(name, group)
                     for name, group in profiles[["name_norm", "ingredient"]].itertuples(index=False, name=None)}
    product = pd.DataFrame([product_cache[(name, group)] for name, group in profiles[["name_norm", "ingredient"]].itertuples(index=False, name=None)], index=profiles.index)
    sig_cache = {sig: sig_features(sig) for sig in profiles["sig_norm"].unique()}
    sig = pd.DataFrame([sig_cache[value] for value in profiles["sig_norm"]], index=profiles.index)
    profiles = pd.concat([profiles, product, sig], axis=1)
    profiles["attribute_source_conflict"] = False
    for attribute, sig_attribute in [("route", "sig_route"), ("form", "sig_form")]:
        conflict = profiles[attribute].notna() & profiles[sig_attribute].notna() & profiles[attribute].ne(profiles[sig_attribute])
        profiles["attribute_source_conflict"] |= conflict
        profiles[attribute] = profiles[attribute].fillna(profiles[sig_attribute])
    # TAB ER/CAP ER in the structured sig header is explicit release evidence.
    sig_release = profiles["sig_norm"].str.split(",").str[:3].str.join(",").map(lambda value: extract_release(value)[0])
    profiles["attribute_source_conflict"] |= profiles["release"].notna() & sig_release.notna() & profiles["release"].ne(sig_release)
    profiles["release"] = profiles["release"].fillna(sig_release)
    # Derive per-tablet strength only from an explicit mass = tablet relation.
    infer = profiles["strength_key"].isna() & profiles["sig_inferred_strength_mg"].notna() & ~profiles["ingredient"].str.contains(" + ", regex=False)
    for idx in profiles.index[infer]:
        row = profiles.loc[idx]
        profiles.at[idx, "strength_key"] = json.dumps([(row["ingredient"], row["sig_inferred_strength_mg"], "mg", "unit")])
        profiles.at[idx, "strength_basis"] = "explicit dose/tablet relation in sig"
    profiles["has_recon_continue"] = profiles["actions"].map(lambda actions: "RECON_CONTINUE" in actions)
    profiles["has_stop_labeled_action"] = profiles["actions"].map(lambda actions: bool(set(actions) & {"RECON_DO_NOT_CONT", "RECON_DO_NOT_RESUME", "RECON_DO_NOT_COPY"}))
    profiles["mixed_continue_stop_labels"] = profiles["has_recon_continue"] & profiles["has_stop_labeled_action"]
    audit = pd.DataFrame({"Stage": ["All supplied working MRA rows", "Rows naming a listed group in the same encounter", "Distinct name+sig+action evidence rows", "Distinct name+sig medication profiles"],
                          "Rows": [len(raw), len(selected), len(evidence), len(profiles)]})
    return profiles, evidence, audit

# Row-wise correspondence, followed by one result per eCQM slot.
def compare_attribute(a, b):
    """Return Unknown if either value is missing; otherwise Agree or Conflict."""
    if pd.isna(a) or pd.isna(b):
        return "Unknown"
    return "Agree" if a == b else "Conflict"


def compare_candidate(row):
    """Grade one eCQM slot against one same-group MRA profile.

    Return attribute comparisons, conflict flags, and an evidence rank (0-5):
    absent; conflict; ingredient only; dose-number agreement; primary product
    match; strict product match. Primary matching requires strength/form/route
    agreement and no explicit conflicts. Strict matching also requires explicit
    strength evidence and release agreement, plus compatible release intervals.
    Dose-number agreement alone is not product-strength agreement."""
    result = {}
    for attribute in ["strength_key", "release", "release_hours", "form", "route"]:
        result[attribute + "_comparison"] = compare_attribute(row.get("e_" + attribute), row.get("m_" + attribute))
    fields = ["strength_key", "release", "form", "route"]
    comparisons = [result[field + "_comparison"] for field in fields]
    conflict = "Conflict" in comparisons or result["release_hours_comparison"] == "Conflict" or (pd.notna(row.get("m_attribute_source_conflict")) and bool(row.get("m_attribute_source_conflict")))
    result["explicit_conflict"] = bool(conflict)
    has_candidate = pd.notna(row.get("m_mra_profile_id"))
    result["has_candidate"] = has_candidate
    result["dose_number_agrees"] = False
    e_strength = row.get("e_strength_key")
    if isinstance(e_strength, str) and len(str(row.get("ingredient", "")).split(" + ")) == 1:
        component = json.loads(e_strength)[0]
        dose = row.get("m_dose_low_mg")
        if component[3] == "unit" and pd.notna(dose) and row.get("m_dose_low_mg") == row.get("m_dose_high_mg"):
            result["dose_number_agrees"] = abs(float(component[1]) - float(dose)) < 1e-9
    exact_strength = str(row.get("e_strength_basis", "")).startswith("explicit") and str(row.get("m_strength_basis", "")).startswith("explicit")
    if not has_candidate:
        status, rank = "No same-group MRA record", 0
    elif conflict:
        status, rank = "Explicit attribute conflict", 1
    elif all(value == "Agree" for value in comparisons) and exact_strength and (
        (pd.isna(row.get("e_release_hours")) and pd.isna(row.get("m_release_hours")))
        or result["release_hours_comparison"] == "Agree"
    ):
        status, rank = "Product attributes concordant", 5
    elif result["strength_key_comparison"] == "Agree" and result["form_comparison"] == "Agree" and result["route_comparison"] == "Agree":
        status, rank = "Strength/form concordant; other detail unresolved", 4
    elif result["strength_key_comparison"] == "Unknown" and result["dose_number_agrees"]:
        status, rank = "Dose number agrees; product strength unknown", 3
    else:
        status, rank = "Same ingredient; detail unresolved", 2
    result.update(candidate_status=status, evidence_rank=rank)
    return result


def match_slots(slots, profiles):
    """Compare all same-encounter/group candidates, then return one result per slot.

    Return detail (every candidate comparison) and summary (one row per slot).
    Select the best evidence rank with a deterministic profile-ID tie break;
    the selected profile is not necessarily the latest clinical order. Retain
    alternative conflict/action flags. Attributes never come from different
    candidate rows. Do not require a one-to-one prescription pairing: multiple
    slots may reference the same MRA profile. This estimates correspondence."""
    product_fields = ["strength_key", "strength_text", "strength_basis", "form", "route", "release", "release_text", "release_hours"]
    left = slots.rename(columns={field: "e_" + field for field in product_fields})
    right = profiles.rename(columns={field: "m_" + field for field in profiles.columns if field not in [ID, "ingredient"]})
    # This expands candidate evidence, never the prevalence denominator.
    detail = left.merge(right, on=[ID, "ingredient"], how="left", validate="many_to_many")
    result = pd.DataFrame([compare_candidate(row) for row in detail.to_dict("records")], index=detail.index)
    detail = pd.concat([detail, result], axis=1)
    detail["continue_candidate"] = detail["m_has_recon_continue"].eq(True)
    # One best documented row supplies all attributes. Do not splice strength
    # from one MRA row to release/form/route from another.
    ordered = detail.sort_values([ID, "slot", "evidence_rank", "m_mra_profile_id"], ascending=[True, True, False, True], na_position="last")
    best = ordered.drop_duplicates([ID, "slot"])[[ID, "slot", "candidate_status", "evidence_rank", "m_mra_profile_id"]].rename(columns={"candidate_status": "best_candidate_status", "m_mra_profile_id": "best_mra_profile_id"})
    flags = detail.groupby([ID, "slot"], sort=False).agg(
        candidate_profiles=("m_mra_profile_id", "nunique"),
        any_attribute_conflict=("explicit_conflict", "max"),
        any_recon_continue=("continue_candidate", "max"),
        any_mixed_action_profile=("m_mixed_continue_stop_labels", lambda x: x.eq(True).any()),
        best_rank_with_continue=("evidence_rank", lambda x: int(x.loc[detail.loc[x.index, "continue_candidate"]].max()) if detail.loc[x.index, "continue_candidate"].any() else 0),
    ).reset_index()
    summary = slots.merge(best, on=[ID, "slot"], validate="one_to_one").merge(flags, on=[ID, "slot"], validate="one_to_one")
    summary["ingredient_found"] = summary["candidate_profiles"].gt(0)
    summary["correspondence"] = summary["best_candidate_status"]
    summary.loc[~summary["has_mra"], "correspondence"] = "No MRA encounter"
    summary.loc[summary["has_mra"] & ~summary["ingredient_found"], "correspondence"] = "No same-group MRA record"
    summary.loc[summary["ingredient_found"] & summary["evidence_rank"].eq(1), "correspondence"] = "Only attribute-conflicting candidates"
    summary["concordant_with_continue_label"] = summary["best_rank_with_continue"].ge(4)
    # Plain-language flags are the notebook's primary interface.
    summary["product_match"] = summary["evidence_rank"].ge(4)
    summary["strict_product_match"] = summary["evidence_rank"].eq(5)
    assert len(summary) == len(slots) and not summary.duplicated([ID, "slot"]).any()
    return detail, summary

def make_medication_slots(source):
    """Expand populated med1/med2/med3 entries into one table without changing E.

    Preserve encounter/slot identity and accepted ingredient/class fields, add
    product features, and retain the prescription creation timestamp.
    Each returned row represents one listed medication slot."""
    parts = []
    for i in (1, 2, 3):
        part = source[[ID, "ADMIT_DATE", "DISCHARGE_DATE", "candidate_type", "has_mra",
                       f"med{i}", f"med{i}_datetime", f"med{i}_ingredient",
                       f"med{i}_opioid", f"med{i}_benzo"]].copy()
        part = part.rename(columns={f"med{i}": "med_name", f"med{i}_datetime": "med_datetime",
                                    f"med{i}_ingredient": "ingredient", f"med{i}_opioid": "opioid", f"med{i}_benzo": "benzo"})
        part = part.loc[part["med_name"].notna()].copy()
        part["slot"] = f"med{i}"
        parts.append(part)
    slots = pd.concat(parts, ignore_index=True)
    slots["med_class"] = np.select([slots["opioid"].eq(1), slots["benzo"].eq(1)],
                                    ["Opioid", "Benzodiazepine"], default="Other / unclassified")
    features = pd.DataFrame(
        [product_features(name, group) for name, group in
         slots[["med_name", "ingredient"]].itertuples(index=False, name=None)],
        columns=list(product_features("", None)), index=slots.index,
    )
    slots = pd.concat([slots, features], axis=1)
    slots["med_datetime"] = pd.to_datetime(slots["med_datetime"], errors="raise")
    assert not slots.duplicated([ID, "slot"]).any()
    return slots

