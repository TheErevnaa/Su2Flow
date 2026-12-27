"""Staged replacement of an active SU2 mesh in the original desktop."""
import asyncio
from copy import deepcopy
from hashlib import sha256
from core.source_store import digest_of
from pathlib import Path
from PySide6.QtWidgets import QDialogButtonBox
from su2flow_ui.base.region.regions_cache import regionCache,_RegionsCache
from su2flow_ui.base.region.region_data import BoundaryModel
from su2flow_ui.base.boundary.boundary_data import BoundaryData
from su2flow_ui.coredb.coredb import CoreDB
from su2flow_ui.coredb.project import Project
from su2flow_ui.services.region.region_service import RegionService
import su2_mesh
import su2_results
from .boundary_names import label,shown
from .desktop_handoff import RevisionReview
from .desktop_transform import current
from .mesh_replace import filename,parse,review,Upload
from .model import Session
from . import replacement_surfaces as surfaces


def stage_regions(boundaries):
    """Build detached region state, retaining IDs and existing region settings."""
    if set(boundaries)!=set(regionCache.regions):
        raise ValueError('The loaded regions differ from the replacement. Reopen the original project.')
    updated=deepcopy(regionCache)
    next_id=max([int(x) for x in updated.boundaries]+[0])+1
    updated.boundaries.clear()
    for region_name,patches in boundaries.items():
        region=updated.regions[region_name]
        existing={item.name:item for item in region.boundaries}
        region.boundaries=[]
        for name,spec in patches.items():
            item=existing.get(name)
            if item is None:
                item=BoundaryModel(boundary=BoundaryData(name=name,bctype=spec['bctype']),rname=region_name)
                from su2flow_ui.base.model.DPM_model import DPMModelManager
                item.boundary.patchInteraction.type=DPMModelManager.getDefaultPatchInteractionType(item.bctype)
                item.setID(str(next_id))
                next_id+=1
            elif item.boundary.coupledBoundary!='0':
                # Versions up to this one paired walls X and X_slave by name. SU2 has no such pairing.
                item.boundary.coupledBoundary='0'
                item.boundary.bctype=spec['bctype']
            item.startFace=spec['startFace']
            region.addBoundary(item)
            updated.boundaries[item.bcid]=item
        region.sortBoundaries()
    return updated,updated.toElement()


async def update_model(window,blocks,boundaries,requests=None,mappings=None):
    loader=su2_mesh.PolyMeshLoader()
    original=_RegionsCache()
    original.adopt(regionCache)
    saved=deepcopy(CoreDB().getElement('/regions'))
    replacement=stage_regions(boundaries)
    updates=surfaces.stage(replacement[0], requests or [], mappings)
    old_blocks,old_snapshot=window.su2_blocks,window.su2_snapshot
    snapshot=su2_results.Snapshot(blocks)
    try:
        with CoreDB():
            RegionService.commit(replacement)
            surfaces.persist(updates)
        # Graphics rebuild inside the loader, before su2_mesh.publish.
        window.su2_blocks,window.su2_snapshot=blocks,snapshot
        await loader._updateMeshModel(blocks)
        surfaces.refresh_editors(window,updates)
    except (Exception,asyncio.CancelledError):
        with CoreDB():
            RegionService.commit((original,saved))
            surfaces.persist(updates,rollback=True)
        window.su2_blocks,window.su2_snapshot=old_blocks,old_snapshot
        await loader._updateMeshModel(window.su2_blocks)
        raise


def signature(w):
    doc=w.su2_document
    if doc.pending:
        raise ValueError('Apply or revert pending field edits before replacing the mesh.')
    return digests(w,current(w))


def digests(w,raw):
    case=w.su2_document.session.case
    digest=sha256()
    for scope in case.scopes():
        digest.update(case.to_bytes(scope)+b'\0')
    return digest_of(raw),digest.hexdigest()


def changes(case,name):
    fields={'MESH_FILENAME':name,'MESH_FORMAT':'SU2'}
    if case.get('RESTART_SOL').value:
        fields['RESTART_SOL']='NO'
    if case.zone_scopes() and any('MESH_FILENAME' in case.keys(s) for s in case.zone_scopes()):
        raise ValueError('Separate zone mesh files need an explicit replacement per zone.')
    draft=deepcopy(case,{id(case.table):case.table})
    for key,value in fields.items():
        Session.write_field(draft,key,value,raw=True)
    return fields


class Replacement:
    def __init__(self,window):
        self.w=window
        self.upload=Upload()
        self.generation=0
        self.pending=None

    def append(self,name,offset,data):
        result=self.upload.append(name,offset,data)
        self.generation+=1
        self.pending=None
        return result

    def cancel(self):
        self.generation+=1
        self.pending=None
        return self.upload.cancel()

    async def preview(self,target):
        name,raw=self.upload.finish(target)
        return await self.prepare(name,raw)

    async def deformation(self):
        from .mesh_replace import deformation_output
        self.cancel()
        generation=self.generation
        before=signature(self.w)
        old=self.w.su2_geometry
        project=Path(Project.instance().path)
        path,raw,checked,config=await asyncio.to_thread(deformation_output,project,before[0])
        if (self.generation!=generation or old is not self.w.su2_geometry or
                signature(self.w)!=before or Path(Project.instance().path)!=project):
            raise ValueError('The project changed. Review the deformation again.')
        case=self.w.su2_document.session.case
        matches=sha256(case.to_bytes('master')).hexdigest()==config if config else None
        metadata=dict(run=path.parent.relative_to(project.resolve()/'SU2Runs').as_posix(),checksum_verified=checked,configuration_matches=matches)
        return await self.prepare(path.name,raw,deformed=metadata)

    async def prepare(self,name,raw,deformed=False):
        w=self.w
        self.generation+=1
        version=self.generation
        self.pending=None
        name=filename(name)
        before=signature(w)
        old=w.su2_geometry
        case=w.su2_document.session.case
        target=digest_of(raw)
        if before[0]==target:
            raise ValueError('This mesh is already loaded.')
        reading=[]
        mesh,reports=await asyncio.to_thread(parse,raw,name,reading)
        if deformed:
            from .mesh_replace import deformation_metrics
            metrics=await asyncio.to_thread(deformation_metrics,old[1],mesh)
        if version!=self.generation or before!=signature(w) or w.su2_geometry is not old:
            raise ValueError('The project changed during import. Review again.')
        report=review(old[1],mesh,case)
        report['surface_markers']=surfaces.review(mesh)
        report.update(source=before[0],configuration=before[1],target=target,name=name,
                      fields=changes(case,name),checks=reports,previous=old[2].name,
                      detaches_handoff=bool(getattr(w,'su2_handoff',None)))
        if reading:
            report['reading']=reading
        if deformed:
            report['deformation']={**metrics,**deformed}
            from .output_names import mesh_output
            output=mesh_output(case)
            if name.casefold()==output.casefold():
                report['fields']['MESH_OUT_FILENAME']='mesh_next.su2' if name.casefold()!='mesh_next.su2' else 'mesh_out.su2'
        self.upload.cancel()
        self.pending=(old,raw,mesh,report)
        return deepcopy(report)

    async def apply(self,source,target,configuration,surface_markers=None):
        if not self.pending:
            raise ValueError('Preview the replacement first.')
        w=self.w
        old,raw,mesh,report=self.pending
        if (w.su2_geometry is not old or target!=report['target'] or source!=report['source']
                or configuration!=report['configuration'] or signature(w)!=(source,configuration)):
            raise ValueError('The mesh or case changed. Preview the replacement again.')
        w.su2_transform_busy=True
        try:
            from .desktop_quality import highlight
            from .desktop_viewport import tools
            built=await su2_mesh.build_apart(w,mesh)
            if (w.su2_geometry is not old or w.su2_job.active or w.su2_document.pending
                    or digests(w,w.su2_raw_mesh)!=(source,configuration)):
                raise ValueError('The mesh or case changed. Preview the replacement again.')
            blocks,boundaries=su2_mesh.finish(built)
            doc=w.su2_document
            await update_model(w,blocks,boundaries,report['surface_markers'],surface_markers)
            report['surface_assignments']=deepcopy(surface_markers or [])
            doc.session.apply_fields([dict(key=k,value=v,raw=True) for k,v in report['fields'].items()])
            doc.loaded=True
            highlight(w,None,[])
            su2_results.show_field(w)
            from .input_folder import pin
            pin(w)          # the new mesh has a name and no folder
            su2_mesh.publish(w,Path(report['name']),mesh,blocks,raw)
            w.su2_handoff=None
            w.su2_replacement=dict(name=report['name'],source=source,target=target,zones=report['zones'])
            w.su2_job.last=w.su2_job.last_mesh_hash=None
            Project.fileDB()._modifiedAfterSaved=True
            self.cancel()
            doc.refresh()
            w.renderingView().fitCamera()
            w._navigatorView.updateEnabled()
            w._shell.refreshOutline()
            try:
                controller=tools(w)
                controller.clearSelection()
                controller.clearMeasurements()
            except ValueError:
                pass
            w.appendConsole(shown('Replaced mesh · '+report['name']+'\n'+'\n'.join(notes(report))+'\n'))
            return report
        finally:
            w.su2_transform_busy=False


def zone_prefix(zones,zone):
    """'Zone 2 · ' where there are several zones, nothing where there is one."""
    return f'Zone {zone+1} · ' if len(zones)>1 else ''


def old_name_line(where,names):
    """A setting ('master/MARKER_EULER') that still names boundaries which the new mesh does not have."""
    scope,_,key=where.rpartition('/')
    zone=f'Zone {int(scope.split(":")[1])+1}: ' if scope.startswith('zone:') else ''
    return f"{zone}{label(key)} still names {', '.join(names)}, which the new mesh does not have."


def notes(report):
    lines=[]
    for item in report.get('surface_assignments',[]):
        lines.append("Results · {region} · {marker} → {replacement}".format(**item))
    for zone in report['zones']:
        lines.append(zone_prefix(report['zones'],zone['zone'])+
                     "{points[0]} → {points[1]} points · {cells[0]} → {cells[1]} cells".format(**zone))
    if 'deformation' in report:
        d=report['deformation']
        lines.append(('Last finished design   ' if '/' in d['run'] else 'A mesh deformation run   ')+d['run'])
        if d['configuration_matches'] is False:
            lines.append('Current configuration differs from this run. Review design settings before applying.')
        elif d['configuration_matches'] is None:
            lines.append('Run configuration checksum unavailable. Review design settings before applying.')
        lines.append('Output checksum verified' if d['checksum_verified'] else
                     'Earlier run without a recorded output checksum. Verify the file before applying.')
        lines.extend([f"Peak displacement   {d['peak']:.9g} mesh units at point {d['peak_point']}",
                      f"Points moved by more than 1e-9 mesh units   {d['moved']}",
                      f"Minimum signed cell measure   {d['min_measure']:.9g}",
                      'Boundary peaks in mesh units'])
        lines.extend(f'    {name}   {peak:.9g}' for name,peak in d['peak_by_marker'].items())
    lines.extend(report.get('reading',()))
    if report['detaches_handoff']:
        lines.append('The new mesh has no FoamMesh metadata. The previous export stays in the project.')
    lines.append('Review probe positions and design inputs. Derived quality fields will need recalculation.')
    if report['unassigned']:
        lines.append('No primary assignment · '+', '.join(report['unassigned']))
    for key,names in report['removed_references'].items():
        lines.append(old_name_line(key,names))
    return lines


async def browse(w,path=None):
    operation=Replacement(w)
    if path is None:
        report=await operation.deformation()
        path=Path(Project.instance().path)/'SU2Runs'/report['deformation']['run']/report['name']
    else:
        path=Path(path)
        report=await operation.prepare(path.name,await asyncio.to_thread(path.read_bytes))
    review=dict(case_id='SU2',before=report['previous'],after=report['name'])
    for field in ('added','retained','removed'):
        review[field]=[zone_prefix(report['zones'],z['zone'])+name for z in report['zones'] for name in z[field]]
    dialog=RevisionReview(w,dict(revision_review=review,notes=notes(report),written=report['fields'],surface_markers=report['surface_markers']))
    dialog.setWindowTitle('SU2Flow · Review mesh replacement')
    dialog.buttons.button(QDialogButtonBox.Apply).setText('Replace mesh')
    if not await dialog.confirm():
        return None
    if await asyncio.to_thread(path.read_bytes)!=operation.pending[1]:
        raise ValueError('Mesh changed on disk. Review the replacement again.')
    result=await operation.apply(report['source'],report['target'],report['configuration'],dialog.surface_assignments)
    return result['checks']

