# Scientific and API basis for rider-zone conversion

> **Research document.** Evidence and external APIs can change. Re-verify current service contracts before implementing against these findings.

Implementation status: the strict recognition and conversion mechanism described
here is implemented in the reviewed `intervalssync` fork merged as
`81f49ad5356aa41609214bae34bc682497c14ead`. Runtime conversion is local and
deterministic; it does not call RunRacePlanner or any external calculator.

## Executive conclusion

There is no scientifically valid universal arithmetic for converting an arbitrary
seven-zone scheme into an arbitrary five-zone scheme. Exercise intensity is a
continuum, and the few well-supported physiological boundaries are thresholds
such as LT1/VT1 and LT2/VT2 rather than every numbered zone divider. Reviews of
exercise-intensity prescription warn that fixed percentages and similarly named
zone systems are not automatically interchangeable.[^1][^2]

The supported source configuration is a narrower and solvable case:

- Intervals.icu identifies the Ride heart-rate zones as **Recovery, Aerobic,
  Tempo, SubThreshold, SuperThreshold, Aerobic Capacity, Anaerobic**. Their
  boundaries match the LTHR-based Joe Friel seven-zone family.
- In that family, the last three bands are conventionally zones 5a, 5b, and 5c.
  They are subdivisions of the fifth high-intensity zone, not three peers of
  zones 1 through 4.[^3][^4]
- iGPSPORT provides five editable heart-rate slots and separate tables for
  max-HR, heart-rate-reserve, and LTHR modes. The reverse-engineered mobile
  contract represents LTHR mode as `heartRateComputeMode=2`.
- Therefore the model-preserving conversion is
  `[Z1], [Z2], [Z3], [Z4], [Z5a + Z5b + Z5c]`. It copies the first four source
  boundaries exactly and uses the source maximum HR as the final upper bound.
  It does not interpolate, average, or calculate new training zones.
- The supported Ride power scheme is the standard seven-level Coggan family
  and iGPSPORT exposes seven power slots. The correct operation is an exact
  seven-to-seven representation conversion: Intervals percentage boundaries
  become integer watts using the Intervals FTP, while the open-ended final band
  remains open through iGPSPORT's existing terminal cap.[^5]

This is a thin-relay transformation. Intervals.icu continues to own the rider's
thresholds and zones, and Restortrain continues to own analysis and scoring.

## Research question and constraints

The implementation must answer four different questions that are often blurred
together:

1. What physiological or coaching model produced the source zones?
2. Are the destination zones the same model with fewer display buckets?
3. Which source boundaries can be copied without inventing information?
4. How do the two APIs encode the same boundary: percentage, beats per minute,
   watts, open-ended sentinel, or fixed terminal cap?

The relay is not authorized to estimate LT1, LT2, FTP, LTHR, maximum HR, VO2max,
or any other physiological characteristic. It may only recognize a known source
shape, perform a deterministic representation conversion, and verify what the
destination stored.

## What exercise science can and cannot establish

### Physiological domains are not the same as numbered device zones

The strongest physiological framework commonly divides exercise into three
domains. LT1/VT1 separates moderate from heavy exercise; LT2/VT2, MLSS, or a
related threshold separates heavy from severe exercise.[^1] Five- and seven-zone
systems add coaching resolution around and above those anchors. Seiler explicitly
notes that a practical five-zone scale is useful but its individual bands are not
all based on clearly defined physiological markers; additional high-intensity
zones are commonly added for sprint and anaerobic work.[^2]

Consequently, zone number alone is insufficient. “Zone 5” in one system can mean
the entire severe domain, while another system divides that domain into VO2max,
anaerobic-capacity, and neuromuscular bands. A general index-based resampler or
equal-width interpolation would create boundaries that the source athlete never
selected and that no test established.

### LTHR basis should remain LTHR basis

TrainingPeaks lists Joe Friel cycling HR as a seven-zone method based on lactate
threshold heart rate, separately from maximum-HR and heart-rate-reserve methods.
It also lists an Andy Coggan five-zone HR scheme, illustrating that “five zones”
does not uniquely identify a methodology.[^4] Joe Friel recommends sport-specific
measured or field-tested threshold/maximal data and cautions against age-predicted
maximum HR.[^6]

For a relay, this means an LTHR-derived source should be written to iGPSPORT's
LTHR table and LTHR mode. Copying the same BPM numbers into a max-HR table might
look numerically similar, but it misstates the source model and makes later app
recalculation or editing more surprising.

### The supported HR scheme is recognizable, not generic

An anonymized Intervals Ride response was inspected read-only and only the zone
shape was retained. Its seven names match the Friel family. Stages Cycling's device
manual publishes the same progression and percentages: Recovery, Endurance,
Tempo, Subthreshold, Suprathreshold, Superthreshold, and Anaerobic Capacity, with
the last three above or around FTHR.[^3] TrainingPeaks calls the corresponding
method “Joe Friel for Cycling (7).”[^4]

The last three zones correspond to the conventional 5a/5b/5c subdivision. A
five-slot device cannot preserve the three internal high-intensity dividers, but
it can preserve every boundary between zones 1 through 4 and the combined fifth
zone. This is semantic coarsening: every destination zone is a union of complete
source zones.

### RunRacePlanner is corroborating evidence, not a source of truth

RunRacePlanner converts three-, five-, and six-zone models. Its client code maps
six zones to five by preserving the first four dividers and merging the two
highest zones. This supports high-end merging as a common display conversion.[^7]
However, it has no seven-zone input and expands coarse models using fixed
interpolation ratios whose scientific derivation is not cited on the calculator
page. Those ratios must not be imported into the relay.

### A reviewed five-zone workbook is vocabulary evidence only

An independently supplied workbook was inspected as another representation.
Its dynamic and static charts use five cycling categories—Recovery, Endurance,
Tempo, Threshold, and VO2—and express heart-rate and power bands relative to
threshold values. This supports the practical five-category destination shape.

The workbook does not define how a Friel seven-zone hierarchy should be reduced,
does not justify discarding or interpolating any divider, and does not expose a
versioned API contract. It therefore cannot supply conversion arithmetic. Its
role is limited to corroborating the destination vocabulary; the union map still
comes from recognizing 5a/5b/5c as subdivisions of the fifth Friel zone.

## Power-zone findings

Coggan's seven-level cycling power system is based on FTP and uses the familiar
boundaries below 55%, 56–75%, 76–90%, 91–105%, 106–120%, above 121%, and a final
neuromuscular band. Coggan also states that the number of zones is a practical
compromise because physiological responses blend continuously.[^5] TrainingPeaks
notes that the neuromuscular level is not meaningfully defined as a percentage of
FTP and may require an athlete-specific sprint boundary.[^4]

The supported Intervals source is recognizable as this family by both normalized
names and its percentage sequence. The Intervals API documents `power_zones` as
zone boundaries and `power_zone_names` as their labels; community clarification
confirms that the numeric array is expressed as percentage upper limits.[^8][^9]

iGPSPORT currently returns seven power rows. No cardinality conversion is needed.
For the finite boundaries, calculate watts with decimal half-up rounding:

```text
watts = round_half_up(Intervals FTP * percentage / 100)
```

The Intervals `999` terminal value means open-ended, not 999% FTP. Do not convert
it to watts. Preserve the terminal cap returned by the current iGPSPORT payload;
observed destination shapes used the same fixed-cap behavior described by public
device documentation.[^10] Hard-coding a new cap would be an unnecessary
destination-policy change.

If a future iGPSPORT response exposes only five power slots and the source is the
recognized Coggan seven-level model, the only model-preserving coarsening is
`[Z1], [Z2], [Z3], [Z4], [Z5 + Z6 + Z7]`. This should be implemented as a tested
adapter but is not exercised by the currently supported shape. Arbitrary power
schemes must fail validation rather than being interpolated.

## Proposed conversion contract

### Evidence-to-decision matrix

| Observation | Evidence strength | Engineering consequence |
|---|---|---|
| Numbered zone systems are not standardized and fixed percentages do not reliably identify physiological domains | Peer-reviewed reviews | Never convert by zone index alone |
| The observed HR names and relative boundaries match the Friel LTHR family | Anonymized selected API fields plus vendor methodology tables | Recognize this source as `friel_7`, not generic `seven_zone` |
| Friel's final three bands are the conventional subdivisions 5a/5b/5c | Vendor manuals and coaching-system documentation | Combine those three complete ranges into destination Z5 |
| iGPSPORT exposes five HR slots and separate LTHR/max-HR/HRR tables | Anonymized read-only API shape; partly reverse-engineered | Write the LTHR table and activate LTHR mode |
| The observed power names and percentages match Coggan and iGPSPORT has seven power slots | Anonymized selected API fields plus Coggan/TrainingPeaks documentation | Convert percentage representation to watts without cardinality loss |
| The last Intervals power boundary is an open sentinel and iGPSPORT has a destination cap | Existing implementation, community API explanation, anonymized destination shape | Preserve the destination cap; never calculate `999% × FTP` |
| RunRacePlanner merges high zones when reducing six to five | Public client implementation, unsupported methodology claim | Corroboration only; do not reuse its interpolation ratios |
| The supplied workbook uses a five-category Recovery-to-VO2 layout | User-provided artifact; no conversion derivation | Vocabulary corroboration only; do not derive boundaries from it |

### Alternatives considered

**Evenly re-bin seven zones into five.** This has no physiological basis and can
move LTHR or another meaningful boundary. It is rejected.

**Interpolate five boundaries between resting and maximum HR.** TrainingPeaks
lists linear HR-reserve/max-HR methods as separate calculation methodologies.[^4]
Applying one would replace rather than transfer the selected Friel scheme. It is
rejected.

**Translate the Friel source into a different published five-zone method.** A
Coggan, Norwegian, or generic max-HR five-zone table may be useful in its own
context, but it would produce new numbers. The requirement is that Intervals is
the source of truth, so method substitution is rejected.

**Write the compressed BPM numbers into iGPSPORT's current max-HR table.** This
would preserve visible boundaries but misrepresent their LTHR basis. Because the
destination exposes an LTHR table and the source LTHR is present, the correct
adapter writes that table and selects LTHR mode.

**Copy only five of the seven source zones and discard the rest.** Dropping the
top source boundary can cause the highest destination zone not to end at maximum
HR. Dropping a middle boundary changes the meanings of zones 1 through 4. The
union of 5a/5b/5c is the only coarsening that respects the recognized hierarchy.

**Use RunRacePlanner as a service or library.** Its URL interface is intended for
client-side calculator pre-filling, not as a versioned response API. Its ratios
are not needed for the recognized source schemes, and adding a network dependency
would reduce reliability. It is rejected.

### Canonical source representation

Normalize an Intervals zone response into:

```text
ZoneScheme
  metric: hr | power
  basis: lthr | max_hr | hrr | ftp | custom
  model: friel_7 | coggan_7 | direct_5 | unknown
  names: ordered normalized labels
  upper_bounds: ordered finite bounds plus optional open marker
  threshold: LTHR, max HR, or FTP used by this scheme
```

Model detection must require both semantic names and a compatible numeric shape.
Names are case-folded and punctuation/spacing-insensitive. Numeric checks tolerate
integer rounding but do not silently repair reordered, duplicate, or implausible
boundaries.

### HR: Friel seven to iGPSPORT five

Preconditions:

- seven ordered HR boundaries and seven recognized Friel-family labels;
- positive LTHR and max HR;
- first six boundaries strictly increasing and below max HR;
- final boundary equals max HR or represents the open band ending at max HR.

Transformation:

```text
source ends:      h1, h2, h3, h4, h5a, h5b, h5c/open
destination ends: h1, h2, h3, h4, max_hr
destination mode: LTHR (2)
destination table: heartRateLactateThreshold
destination starts: 0, h1, h2, h3, h4
```

The `lthr`, `mhr`, and LTHR table are written as one interval-settings payload.
Selecting `hr_zones` therefore expands dependencies to both `lthr` and `max_hr`.
The max-HR and HRR tables are preserved unchanged because they are inactive
alternative representations.

### HR: direct five to five

Five source HR zones may be copied directly only when their ordered BPM boundaries
are explicit. Preserve the source basis when it can be established. If the source
basis is unknown, preserve the current iGPSPORT compute mode and update only its
active table; do not relabel the scheme as LTHR or max HR.

### Power: Coggan seven to iGPSPORT seven

Preconditions:

- seven recognized Coggan-family labels;
- positive FTP;
- six strictly increasing finite percentages;
- final boundary is an open marker such as the Intervals `999` sentinel.

Transformation:

```text
destination finite ends[i] = round_half_up(ftp * source_pct[i] / 100)
destination final end      = current iGPSPORT final end
destination starts         = 0 followed by prior destination ends
```

Write FTP and the power table together. Selecting `power_zones` automatically
selects FTP.

### Synthetic worked examples

These examples are invented and contain no production rider values.

For Friel HR, suppose Intervals supplies LTHR `175`, maximum HR `195`, and the
seven upper bounds `[120, 145, 165, 175, 185, 190, 195]`. The relay recognizes
the named Friel structure and writes the five iGPSPORT LTHR rows as:

```text
starts: [0,   120, 145, 165, 175]
ends:   [120, 145, 165, 175, 195]
```

The `185` and `190` dividers disappear because 5a, 5b, and 5c become one fifth
destination zone; they are not averaged into a new boundary.

For Coggan power, suppose FTP is `250 W`, the Intervals upper percentages are
`[55, 75, 90, 105, 120, 150, 999]`, and the fetched iGPSPORT terminal cap is
`2500 W`. The finite ends are `[138, 188, 225, 263, 300, 375]`: both `137.5`
and `187.5` round upward under the specified positive half-up rule. The complete
destination rows are:

```text
starts: [0,   138, 188, 225, 263, 300, 375]
ends:   [138, 188, 225, 263, 300, 375, 2500]
```

The `999` source marker is never treated as `999% of FTP`; the existing `2500 W`
destination cap remains unchanged.

### Unsupported shapes

An unrecognized model, ambiguous basis, non-monotonic boundaries, missing required
threshold, or unsupported cardinality is an `invalid` failure for that field group.
It is not `source_missing` and must not be silently skipped. The independent
personal-profile group may still complete.

This rule is important: a “successful” arbitrary interpolation would be more
dangerous than an explicit failure because it would overwrite athlete settings
with invented thresholds.

### Boundary and rounding semantics

Intervals supplies ordered upper bounds. iGPSPORT rows contain both `start` and
`end`; its next row begins at the prior row's endpoint. The adapter should rebuild
the full ordered table rather than patch individual rows so there are no gaps or
out-of-order remnants.

Heart-rate endpoints are already integral BPM values. The adapter copies them
without percentage recomputation. The first Friel zone is open toward lower heart
rates, represented with a zero start in the outgoing table. The final endpoint is
the Intervals maximum HR, because an HR zone above the athlete's maximum is not a
meaningful destination range.

Power conversion multiplies positive decimal values. Language-default rounding
is unsuitable when it uses ties-to-even: a boundary ending in exactly `.5` can
round down or up depending on the preceding integer. Device applications normally
present the nearest positive whole watt, so the contract uses decimal half-up
rounding and tests all half-watt cases. The terminal iGPSPORT row keeps its fetched
cap and is excluded from this rounding.

### Detection versus calculation

Recognition must not become an indirect zone calculator. It may say “these names
and boundaries are compatible with a known Friel/Coggan representation,” but it
must never replace the boundaries with the textbook percentages. This matters
because Intervals allows custom edits and the account owner's configured BPM
endpoints are authoritative.

Recommended recognition order:

1. Normalize and compare the ordered names against a versioned alias set.
2. Confirm the required threshold exists and the boundary count is expected.
3. Confirm monotonicity and only broad compatibility with the basis; use this as
   validation, not as a source for replacement numbers.
4. Apply the predeclared zone-union map.
5. Emit the recognized model and adapter version in status-only output.

Changing an alias set or union map is a behavior change and requires fixtures,
review, and a new adapter version. Unknown names with an otherwise familiar count
must not silently fall through to a positional conversion.

## Read-back verification

The relay must compare normalized destination state after every write:

- compute mode equals the selected basis;
- FTP/LTHR/max HR equals the selected Intervals value after documented rounding;
- every finite HR or power endpoint equals the expected endpoint;
- the terminal power cap is unchanged;
- inactive HR tables are unchanged;
- unselected member and profile fields are unchanged.

A 2xx response without exact normalized read-back is `verify_failed`. A second run
against the verified state must issue no POST.

## Privacy and operational implications

The anonymized inspection establishes that the required source fields and
destination tables exist, but this report intentionally excludes athlete values,
credentials, identifiers, raw responses, and payloads. A transient dry-run can
show selected rider values directly to the account owner; service logs and SQLite
must retain only field names, statuses, and counters.

The conversion does not alter Intervals.icu. It writes only selected iGPSPORT
profile fields. Automatic execution remains once daily, with a shorter retry only
after a real API or verification failure.

## Recommendation

Implement model-aware zone adapters rather than a generic slot resampler:

1. Recognize the supported Friel LTHR HR scheme and Coggan FTP power scheme.
2. Write Friel HR into the iGPSPORT LTHR table and merge 5a/5b/5c into destination
   zone 5.
3. Transfer Coggan power seven-to-seven, preserving iGPSPORT's open-zone cap.
4. Use decimal half-up rounding for positive watt boundaries.
5. Treat unsupported non-null shapes as visible failures, not missing values.
6. Never call an external calculator at runtime and never derive athlete zones.

This provides the requested proper conversion without moving analysis or training
decisions into the relay.

## Sources

[^1]: Marco Weber et al., “[Heart Rate Variability-Derived Thresholds for Exercise Intensity Prescription in Endurance Sports: A Systematic Review](https://pmc.ncbi.nlm.nih.gov/articles/PMC10354346/),” *Sports Medicine - Open* 9, 2023.
[^2]: Stephen Seiler and Espen Tønnessen, “[Intervals, Thresholds, and Long Slow Distance: the Role of Intensity and Duration in Endurance Training](https://sportscience.sportsci.org/2009/ss.htm),” *Sportscience* 13, 2009.
[^3]: Stages Cycling, “[Heart Rate Zones](https://manuals.stagescycling.com/en/dash-m200-l200/user-manual/settings/user-settings/heart-rate-zones/),” device manual, accessed September 2026.
[^4]: TrainingPeaks, “[Zones Calculator Overview](https://help.trainingpeaks.com/hc/en-us/articles/360017420092-Zones-Calculator-Overview),” updated April 24, 2025.
[^5]: Andrew Coggan, “[Cycling Power Zones Explained: Coggan's 7-Level System](https://www.trainingpeaks.com/blog/power-training-levels/),” TrainingPeaks.
[^6]: Joe Friel, “[A Quick Guide to Setting Zones](https://joefrieltraining.com/a-quick-guide-to-setting-zones/),” revised September 2025.
[^7]: RunRacePlanner, “[Heart Rate Zones Converter](https://runraceplanner.com/en/zones-converter/pulse)” and its published [client conversion bundle](https://runraceplanner.com/_next/static/chunks/8353-3a51bd1bd6960531.js), accessed September 2026.
[^8]: Intervals.icu, “[Open API](https://www.intervals.icu/features/open-api/),” accessed September 2026.
[^9]: Intervals.icu Forum, “[Athlete power zones from API not same as sports profile](https://forum.intervals.icu/t/solved-athlete-power-zones-from-api-not-same-as-sports-profile/128277),” April 2026.
[^10]: iGPSPORT iGS60 community guide, “[Settings Menu](https://igs60.wordpress.com/settings-menu/),” documenting five HR and seven power device slots; corroborated by the current private mobile API shape.
[^11]: Nicholas A. Jamnick et al., “[An Examination and Critique of Current Methods to Determine Exercise Intensity](https://doi.org/10.1007/s40279-020-01322-8),” *Sports Medicine* 50, 2020.
[^12]: Jon Mackey and Katy Horner, “[What is known about the FTP20 test related to cycling? A scoping review](https://pubmed.ncbi.nlm.nih.gov/34304689/),” *Journal of Sports Sciences* 39, 2021.
