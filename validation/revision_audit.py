"""Descriptive, row-level audit of the RADIUM 0.2.1 extractor."""
from __future__ import annotations
import ast
import hashlib
import importlib.metadata
import json
import platform
import re
import sys
from pathlib import Path
from zipfile import ZipFile
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from validation.run_validation import (expected_features, values_match, read_source,
    run_once, source_name, canonical_hash)


def match_object(expected, actual):
    """One-to-one multiset matching: a duplicate actual row cannot be reused."""
    remaining = set(actual.index)
    ledger = []
    for ordinal, item in enumerate(expected):
        candidates = actual[(actual.feature_concept_name == item.concept_name) &
                            (actual.rt_source_value == item.source_value) &
                            (actual.rt_source_path == item.source_path)]
        match = next((i for i, row in candidates.iterrows()
                      if i in remaining and values_match(item, row)), None)
        ledger.append(dict(expected_ordinal=ordinal, concept=item.concept_name,
            source_keyword=item.source_value, source_path=item.source_path,
            empty_value=item.value_as_string in (None, ''), status='matched' if match is not None else 'missing_or_incorrect',
            actual_feature_id=str(actual.loc[match, 'rt_feature_id']) if match is not None else ''))
        if match is not None:
            remaining.remove(match)
    for i in sorted(remaining):
        ledger.append(dict(expected_ordinal='', concept=actual.loc[i, 'feature_concept_name'],
            source_keyword=actual.loc[i, 'rt_source_value'], source_path=actual.loc[i, 'rt_source_path'],
            empty_value='', status='unexpected',
            actual_feature_id=str(actual.loc[i, 'rt_feature_id'])))
    matched = sum(r['status'] == 'matched' for r in ledger)
    empty = sum(r['status'] == 'matched' and r['empty_value'] for r in ledger)
    return dict(expected=len(expected), matched=matched, actual=len(actual),
                matched_non_empty=matched - empty, matched_empty=empty,
                unexpected=len(remaining), missing_or_incorrect=len(expected)-matched,
                completeness=matched/len(expected) if expected else None), ledger


def nested_counts(ds):
    def seq(d, key): return getattr(d, key, []) or []
    groups, beams = seq(ds,'FractionGroupSequence'), seq(ds,'BeamSequence')
    contours, dvhs = seq(ds,'ROIContourSequence'), seq(ds,'DVHSequence')
    return dict(fraction_groups=len(groups), beams=len(beams),
        control_points=sum(len(seq(b,'ControlPointSequence')) for b in beams),
        referenced_beams=sum(len(seq(g,'ReferencedBeamSequence')) for g in groups),
        structures=len(seq(ds,'StructureSetROISequence')),
        roi_observations=len(seq(ds,'RTROIObservationsSequence')),
        roi_contour_items=len(contours),
        contours=sum(len(seq(c,'ContourSequence')) for c in contours),
        contour_points=sum(int(getattr(c,'NumberOfContourPoints',0) or 0) for r in contours for c in seq(r,'ContourSequence')),
        dose_grid_offset_vectors=int(hasattr(ds,'GridFrameOffsetVector')),
        dose_grid_offset_entries=len(seq(ds,'GridFrameOffsetVector')),
        dvh_items=len(dvhs),
        dvh_referenced_roi_items=sum(len(seq(d,'DVHReferencedROISequence')) for d in dvhs))


def field_inventory():
    """Inventory every mapping path: literal field tuples plus derived values."""
    tree=ast.parse((ROOT/'DICOM.py').read_text())
    rows=[]
    for fn in tree.body:
        if not isinstance(fn,ast.FunctionDef) or not fn.name.startswith('extract_'): continue
        for node in ast.walk(fn):
            # Field tuples are (keyword, concept, unit); the unit may be a variable.
            if not (isinstance(node,ast.Tuple) and len(node.elts)==3): continue
            first,second,third=node.elts
            if not all(isinstance(x,ast.Constant) and isinstance(x.value,str) for x in (first,second)): continue
            if second.value.upper()!=second.value: continue
            if isinstance(third,ast.Constant): unit=third.value
            elif isinstance(third,ast.Name) and third.id=='dose_unit': unit="GY when the DVH item's DoseUnits is GY, else none"
            else: continue
            sequence=sequence_of(fn.name,first.value,second.value)
            rows.append(dict(extractor=fn.name,keyword=first.value,concept=second.value,unit=unit,
                sequence=sequence or 'top level',
                path=f'{sequence}.{first.value}' if sequence else first.value,
                transformation='string; first numeric component if convertible'))
    for fn,sequence,keyword,concept,unit,transform in [
      ('extract_rt_plan','FractionGroupSequence.ReferencedBeamSequence','BeamMeterset','BEAM_MU','MU','One row per referenced-beam item of each fraction group'),
      ('extract_rt_dose','','GridFrameOffsetVector','GRID_FRAME_OFFSET_VECTOR_LENGTH',None,'Vector length only'),
      ('extract_rt_struct','ROIContourSequence','ContourSequence','ROI_CONTOUR_COUNT',None,'Count per ROI contour item'),
      ('extract_rt_struct','ROIContourSequence.ContourSequence','NumberOfContourPoints','ROI_CONTOUR_POINT_COUNT',None,'Sum per ROI contour item')]:
        rows.append(dict(extractor=fn,keyword=keyword,concept=concept,unit=unit,sequence=sequence or 'top level',
            path=f'{sequence}.{keyword}' if sequence else keyword,transformation=transform))
    for sequence,keyword,concept,unit,extractor in [
      ('RTROIObservationsSequence','ReferencedROINumber','REFERENCED_ROI_NUMBER',None,'extract_rt_struct'),
      ('ROIContourSequence','ReferencedROINumber','REFERENCED_ROI_NUMBER',None,'extract_rt_struct'),
      ('ExposureSequence','KVP','KVP','KVP','extract_image_or_setup')]:
        rows.append(dict(extractor=extractor,keyword=keyword,concept=concept,unit=unit,sequence=sequence,
            path=f'{sequence}.{keyword}',transformation='string; first numeric component if convertible'))
    rows=[r for r in rows if not (r['concept']=='REFERENCED_ROI_NUMBER' and r['path']=='ReferencedROINumber')]
    return pd.DataFrame(rows).drop_duplicates(['concept','path']).sort_values(['extractor','path','concept'])


def sequence_of(extractor, keyword, concept):
    """Sequence (without item numbers) that holds the attribute; '' for top level."""
    if concept=='REFERENCED_BEAM_NUMBER': return 'FractionGroupSequence.ReferencedBeamSequence'
    if concept=='REFERENCED_ROI_NUMBER':
        return 'DVHSequence.DVHReferencedROISequence' if extractor=='extract_rt_dose' else ''
    if concept in ('FRACTION_GROUP_NUMBER','NUMBER_OF_FRACTIONS_PLANNED','NUMBER_OF_BEAMS',
                   'NUMBER_OF_BRACHY_APPLICATION_SETUPS'): return 'FractionGroupSequence'
    if concept.startswith('CONTROL_POINT_'): return 'BeamSequence.ControlPointSequence'
    if concept.startswith('BEAM_') or concept in ('RADIATION_TYPE','TREATMENT_MACHINE',
            'PRIMARY_DOSIMETER_UNIT','NUMBER_OF_CONTROL_POINTS'): return 'BeamSequence'
    if concept in ('ROI_NUMBER','ROI_NAME','ROI_DESCRIPTION','ROI_GENERATION_ALGORITHM'): return 'StructureSetROISequence'
    if concept in ('ROI_OBSERVATION_LABEL','ROI_INTERPRETED_TYPE'): return 'RTROIObservationsSequence'
    if concept=='ROI_DISPLAY_COLOR': return 'ROIContourSequence'
    if concept.startswith('DVH_'): return 'DVHSequence'
    return ''


def without_indices(path):
    return re.sub(r'\[\d+\]','',path)


def audit():
    out=ROOT/'validation'/'revision_evidence';out.mkdir(exist_ok=True)
    roots={g:ROOT/'validation'/'fixtures'/d for g,d in [('public','downloaded'),('synthetic','generated')]}
    # Fail closed against the frozen public input checksums; do not overwrite them.
    manifest=json.loads((ROOT/'validation'/'fixture_manifest.json').read_text())
    for source in manifest['sources']:
        for f in source['files']:
            p=ROOT/'validation'/f['path']
            if hashlib.sha256(p.read_bytes()).hexdigest()!=f['sha256']:
                raise ValueError('Fixture checksum mismatch: '+f['path'])
    occ,features,report,_=run_once(roots['public'],roots['synthetic'])
    objects=[];ledger=[];nested=[];resolved=[]
    for row in report.itertuples():
        sf=row.source_file
        if '!' in sf:
            archive,member=sf.split('!',1)
            with ZipFile(roots[row.source_group]/archive) as z: data=z.read(member)
        else: data=(roots[row.source_group]/sf).read_bytes()
        resolved.append(dict(source_group=row.source_group,source_file=sf,status=row.status,
            bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    for row in occ.itertuples():
        ds=read_source(roots[row.source_group],row.source_file)
        actual=features[(features.source_group==row.source_group)&(features.source_file==row.source_file)]
        metrics, matches=match_object(expected_features(ds),actual)
        identity=dict(source=source_name(row.source_file,row.source_group),object_class=row.rt_source_value,source_file=row.source_file)
        objects.append(dict(**identity,objects=1,**metrics))
        ledger.extend(dict(**identity,**m) for m in matches)
        nested.append(dict(**identity,**nested_counts(ds)))
    obj=pd.DataFrame(objects)
    obj.to_csv(out/'object_results.csv',index=False)
    pd.DataFrame(ledger).to_csv(out/'matching_results.csv',index=False)
    pd.DataFrame(resolved).to_csv(out/'resolved_input_manifest.csv',index=False)
    for groups,name in [(['source','object_class'],'source_class_results'),(['object_class'],'class_results'),(['source'],'source_results')]:
        agg=obj.groupby(groups)[['objects','expected','matched','matched_non_empty','matched_empty','actual','unexpected','missing_or_incorrect']].sum().reset_index()
        agg['completeness']=agg.matched/agg.expected.replace(0,float('nan'))
        agg.to_csv(out/(name+'.csv'),index=False)
    nest=pd.DataFrame(nested)
    nest.to_csv(out/'nested_object_coverage.csv',index=False)
    nest.drop(columns='source_file').groupby(['source','object_class']).sum().reset_index().to_csv(out/'nested_source_class_coverage.csv',index=False)
    inv=field_inventory()
    matched_rows=pd.DataFrame(ledger).query("status == 'matched'")
    observed=matched_rows.groupby([matched_rows.concept,matched_rows.source_path.map(without_indices)]).size()
    inv['matched_values_in_corpus']=[int(observed.get((r.concept,r.path),0)) for r in inv.itertuples()]
    if inv.matched_values_in_corpus.sum()!=len(matched_rows):
        raise ValueError('Field inventory does not account for every matched value')
    inv.to_csv(out/'supported_field_inventory.csv',index=False)
    # Rows that stay indistinguishable without and with the item path.
    keys=['source_file','concept','source_keyword']
    values=features.rename(columns={'feature_concept_name':'concept','rt_source_value':'source_keyword'})
    repeated={}
    for label,extra in [('without_path',[]),('with_path',['rt_source_path'])]:
        size=values.groupby(keys+['value_as_string']+extra,dropna=False).size()
        repeated[label]=dict(repeated_value_groups=int((size>1).sum()),rows_in_those_groups=int(size[size>1].sum()))
    repeated['duplicate_object_concept_path']=int(values.duplicated(['source_file','concept','rt_source_path']).sum())
    (out/'repeated_value_groups.json').write_text(json.dumps(repeated,indent=2)+'\n')
    environment=dict(python=platform.python_version(),platform=platform.platform(),
       packages={p:importlib.metadata.version(p) for p in ['pydicom','pandas','numpy','pytest','psutil']})
    (out/'environment.json').write_text(json.dumps(environment,indent=2)+'\n')
    hashes=dict(rt_occurrences=canonical_hash(occ.drop(columns='source_group')),
                rt_features=canonical_hash(features.drop(columns='source_group')))
    (out/'canonical_output_hashes.json').write_text(json.dumps(hashes,indent=2)+'\n')
    totals=obj[['objects','expected','matched','matched_non_empty','matched_empty','actual','unexpected','missing_or_incorrect']].sum().to_dict()
    (out/'summary.json').write_text(json.dumps({k:int(v) for k,v in totals.items()},indent=2)+'\n')
    print(totals)
    if totals['unexpected'] or totals['missing_or_incorrect']: raise SystemExit(1)

if __name__=='__main__': audit()
