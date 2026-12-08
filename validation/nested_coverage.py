"""Nested radiotherapy element coverage for RADIUM 0.2.1.

Run after revision_audit.py. Counts the sequence items present in each source
object and the validated values RADIUM takes from them, by source and class.
"""
from __future__ import annotations
import sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validation.run_validation import (COMMON_FIELDS, DOSE_FIELDS, IMAGE_FIELDS, PLAN_FIELDS,
    STRUCT_FIELDS, read_source)
from validation.revision_audit import without_indices

EVIDENCE = ROOT / 'validation' / 'revision_evidence'

# element, DICOM path, level of extraction, what is taken, (concept, source path without item numbers)
ELEMENTS = [
    ('fraction_groups', 'FractionGroupSequence', 'per item',
     'group number; planned fractions; number of beams; number of brachy application setups',
     [('FRACTION_GROUP_NUMBER', 'FractionGroupSequence.FractionGroupNumber'), ('NUMBER_OF_FRACTIONS_PLANNED', 'FractionGroupSequence.NumberOfFractionsPlanned'), ('NUMBER_OF_BEAMS', 'FractionGroupSequence.NumberOfBeams'), ('NUMBER_OF_BRACHY_APPLICATION_SETUPS', 'FractionGroupSequence.NumberOfBrachyApplicationSetups')]),
    ('referenced_beams', 'FractionGroupSequence.ReferencedBeamSequence', 'partial',
     'referenced beam number and meterset, per fraction group',
     [('REFERENCED_BEAM_NUMBER', 'FractionGroupSequence.ReferencedBeamSequence.ReferencedBeamNumber'), ('BEAM_MU', 'FractionGroupSequence.ReferencedBeamSequence.BeamMeterset')]),
    ('beams', 'BeamSequence', 'per item',
     'number; name; description; radiation type; beam type; machine; dosimeter unit; control-point count',
     [('BEAM_NUMBER', 'BeamSequence.BeamNumber'), ('BEAM_NAME', 'BeamSequence.BeamName'), ('BEAM_DESCRIPTION', 'BeamSequence.BeamDescription'), ('RADIATION_TYPE', 'BeamSequence.RadiationType'), ('BEAM_TYPE', 'BeamSequence.BeamType'), ('TREATMENT_MACHINE', 'BeamSequence.TreatmentMachineName'), ('PRIMARY_DOSIMETER_UNIT', 'BeamSequence.PrimaryDosimeterUnit'), ('NUMBER_OF_CONTROL_POINTS', 'BeamSequence.NumberOfControlPoints')]),
    ('control_points', 'BeamSequence.ControlPointSequence', 'partial',
     'gantry, collimator and patient-support angles where encoded in the item',
     [('CONTROL_POINT_GANTRY_ANGLE', 'BeamSequence.ControlPointSequence.GantryAngle'), ('CONTROL_POINT_COLLIMATOR_ANGLE', 'BeamSequence.ControlPointSequence.BeamLimitingDeviceAngle'), ('CONTROL_POINT_COUCH_ANGLE', 'BeamSequence.ControlPointSequence.PatientSupportAngle')]),
    ('control_point_device_positions', 'ControlPointSequence.BeamLimitingDevicePositionSequence', 'not extracted',
     'jaw and multileaf-collimator positions are not extracted',
     []),
    ('cumulative_meterset_weights', 'ControlPointSequence.CumulativeMetersetWeight', 'not extracted',
     'not extracted',
     []),
    ('structures', 'StructureSetROISequence', 'per item',
     'ROI number; name; description; generation algorithm',
     [('ROI_NUMBER', 'StructureSetROISequence.ROINumber'), ('ROI_NAME', 'StructureSetROISequence.ROIName'), ('ROI_DESCRIPTION', 'StructureSetROISequence.ROIDescription'), ('ROI_GENERATION_ALGORITHM', 'StructureSetROISequence.ROIGenerationAlgorithm')]),
    ('roi_observations', 'RTROIObservationsSequence', 'per item',
     'referenced ROI number; observation label; interpreted type',
     [('REFERENCED_ROI_NUMBER', 'RTROIObservationsSequence.ReferencedROINumber'), ('ROI_OBSERVATION_LABEL', 'RTROIObservationsSequence.ROIObservationLabel'), ('ROI_INTERPRETED_TYPE', 'RTROIObservationsSequence.RTROIInterpretedType')]),
    ('roi_contour_items', 'ROIContourSequence', 'per item',
     'referenced ROI number; display colour',
     [('REFERENCED_ROI_NUMBER', 'ROIContourSequence.ReferencedROINumber'), ('ROI_DISPLAY_COLOR', 'ROIContourSequence.ROIDisplayColor')]),
    ('contours', 'ROIContourSequence.ContourSequence', 'summarized',
     'number of contours per ROI contour item',
     [('ROI_CONTOUR_COUNT', 'ROIContourSequence.ContourSequence')]),
    ('contour_points', 'ContourSequence.NumberOfContourPoints', 'summarized',
     'total points per ROI contour item; coordinates (ContourData) are not extracted',
     [('ROI_CONTOUR_POINT_COUNT', 'ROIContourSequence.ContourSequence.NumberOfContourPoints')]),
    ('dose_grid_offset_entries', 'GridFrameOffsetVector', 'summarized',
     'vector length only; offsets and dose pixels are not extracted',
     [('GRID_FRAME_OFFSET_VECTOR_LENGTH', 'GridFrameOffsetVector')]),
    ('dvh_items', 'DVHSequence', 'per item',
     'type; dose units; volume units; minimum, maximum, mean dose',
     [('DVH_TYPE', 'DVHSequence.DVHType'), ('DVH_DOSE_UNITS', 'DVHSequence.DoseUnits'), ('DVH_VOLUME_UNITS', 'DVHSequence.DVHVolumeUnits'), ('DVH_MINIMUM_DOSE', 'DVHSequence.DVHMinimumDose'), ('DVH_MAXIMUM_DOSE', 'DVHSequence.DVHMaximumDose'), ('DVH_MEAN_DOSE', 'DVHSequence.DVHMeanDose')]),
    ('dvh_referenced_roi_items', 'DVHSequence.DVHReferencedROISequence', 'partial',
     'referenced ROI number of the first item only',
     [('REFERENCED_ROI_NUMBER', 'DVHSequence.DVHReferencedROISequence.ReferencedROINumber')]),
    ('dvh_curves', 'DVHSequence.DVHData', 'not extracted',
     'not extracted',
     []),
]


def extra_counts(ds):
    """Elements that revision_audit.nested_counts does not cover."""
    points = [p for b in (getattr(ds, 'BeamSequence', []) or [])
              for p in (getattr(b, 'ControlPointSequence', []) or [])]
    return dict(
        control_point_device_positions=sum(
            len(getattr(p, 'BeamLimitingDevicePositionSequence', []) or []) for p in points),
        cumulative_meterset_weights=sum(hasattr(p, 'CumulativeMetersetWeight') for p in points),
        dvh_curves=sum(hasattr(d, 'DVHData') for d in (getattr(ds, 'DVHSequence', []) or [])))


def main():
    nested = pd.read_csv(EVIDENCE / 'nested_object_coverage.csv')
    ledger = pd.read_csv(EVIDENCE / 'matching_results.csv')
    matched = ledger[ledger.status == 'matched']
    keys = pd.Series(list(zip(matched.concept, matched.source_path.map(without_indices))), index=matched.index)
    roots = {g: ROOT / 'validation' / 'fixtures' / d for g, d in
             [('RADIUM synthetic', 'generated'), ('public', 'downloaded')]}
    extra = [extra_counts(read_source(roots.get(r.source, roots['public']), r.source_file))
             for r in nested.itertuples()]
    nested = pd.concat([nested, pd.DataFrame(extra)], axis=1)

    rows = []
    rt = nested[nested.object_class.isin(['RTPLAN', 'RTSTRUCT', 'RTDOSE', 'RTIMAGE'])]
    for element, path, level, taken, wanted in ELEMENTS:
        for (source, cls), group in rt.groupby(['source', 'object_class']):
            present = int(group[element].sum())
            values = matched[(matched.source == source) & (matched.object_class == cls)
                             & keys.isin(wanted)]
            if not present and values.empty:
                continue
            rows.append(dict(element=element, dicom_path=path, source=source, object_class=cls,
                             objects_with_element=int((group[element] > 0).sum()), items_present=present,
                             extraction=level, attributes_taken=taken, feature_concepts=';'.join(concept for concept, _ in wanted),
                             validated_values=len(values),
                             non_empty_values=int((values.empty_value.astype(str) == 'False').sum())))
    pd.DataFrame(rows).to_csv(EVIDENCE / 'nested_coverage_table.csv', index=False)

    # Where every validated value comes from: common metadata, object-level or nested.
    common = {c for _, c, _ in COMMON_FIELDS}
    top = {c for fields in (PLAN_FIELDS, DOSE_FIELDS, STRUCT_FIELDS, IMAGE_FIELDS) for _, c, _ in fields}
    inside = {pair for element in ELEMENTS for pair in element[4]}
    level = pd.Series(['nested_or_dose_grid' if key in inside
                       else 'common_metadata' if key[0] in common
                       else 'class_object_level' if key[0] in top else 'unclassified' for key in keys],
                      index=matched.index, name='concept')
    levels = pd.crosstab(matched.object_class, level)
    if 'unclassified' in levels or int(levels.values.sum()) != len(matched):
        raise ValueError('Value level classification is incomplete')
    levels.to_csv(EVIDENCE / 'value_level_by_class.csv')
    print(pd.DataFrame(rows).groupby('element', sort=False)[['items_present', 'validated_values']].sum())
    print(levels)


if __name__ == '__main__':
    main()
