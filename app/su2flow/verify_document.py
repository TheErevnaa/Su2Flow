"""Windows GUI verification against the actual imported tutorial configuration."""
import asyncio
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Lock
from PySide6.QtWidgets import QLineEdit
from su2flow_ui.view.main_window.navigator_view import MenuItem
from su2_adapter import current,Preview

CHECK_LOCK=Lock()

async def verify(window,case):
    source=case/'unsteady_naca0012.cfg'
    original=source.read_bytes()
    doc=window.su2_document
    from su2_adapter import draft
    for model in ('inviscid','laminar','SpalartAllmaras','kOmegaSST'):
        state=doc.attach(draft(False,False,model))
        assert state==(False,False,model)
        assert current().case.get('SOLVER','master').raw.startswith('INC_')
    await verify_design(window,case.parents[1])
    await verify_library(window)
    state=doc.open(source)
    assert state==(True,True,'SpalartAllmaras'),state
    session=current()
    assert session.case.to_bytes('master')==original
    with TemporaryDirectory() as folder:
        path=Path(folder)/'copy.cfg'
        session.save(path)
        assert path.read_bytes()==original
        from su2flow_ui.view.shell.sheet_host import SheetHost
        sheet=window.findChild(SheetHost)
        for ident,key in [('NUMERICAL_CONDITIONS','CFL_NUMBER'),('RUN_CONDITIONS','TIME_ITER')]:
            menu=MenuItem['MENU_SOLUTION_'+ident]
            # A window of 800 pixels starts with the page sheet minimised to its chip.
            if sheet.mode()=='min':
                sheet.toggleMinimised()
            assert window.navigateToMenu(menu.name)
            for _ in range(60):
                await asyncio.sleep(.1)
                page=window._menuPages[menu.value].widget
                if page is not None and window._contentView.currentPage()==page:
                    break
            assert page is not None and window._contentView.currentPage()==page
            group=page.su2_parameters
            group.setCollapsed(False)
            await asyncio.sleep(.1)
            for _ in range(100):        # the values are filled in after the page is shown
                field=page.findChild(QLineEdit,'su2_'+key)
                if field is not None:
                    break
                await asyncio.sleep(.1)
            assert field is not None and field.isEnabled(),key
            from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
            parent=field.parentWidget()
            while parent is not None and not isinstance(parent,CollapsibleGroup):
                parent=parent.parentWidget()
            if parent is not None:
                parent.setCollapsed(False)
            await asyncio.sleep(.2)
            scroll=window._ui.formView.currentWidget()
            scroll.ensureWidgetVisible(field)
            await asyncio.sleep(.2)
            assert field.isVisibleTo(window)
            if key=='CFL_NUMBER':
                assert window.grab().save(str(Path(__file__).resolve().parents[2]/'native-numerics.png'))
                from .verify_components import verify_numeric
                verify_numeric(page,doc)
                field=page.findChild(QLineEdit,'su2_'+key)
            before=current().preview()
            field.setText('123')
            field.textEdited.emit('123')
            field.returnPressed.emit()
            assert current().case.get(key,'master').raw=='123'
            assert before!=current().preview()
            print('Native widget edit',key)
        preview=Preview(window,current())
        out=Path(folder)/'edited.cfg'
        current().save(out)
        assert out.read_text(encoding='utf8')==preview._onDiskEditor.toPlainText()
        assert original==source.read_bytes()
        print('SU2 document round trip and two page edits passed')
        doc.open(source)

def check_token(bridge):
    """A session of the document API for a check inside this process. The key is made here, lives in
    memory only and is trusted by this one server until it stops."""
    from base64 import b64encode
    from http.client import HTTPConnection
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from su2flow_ui.local_api.client_trust import ClientTrust, signed_message
    with CHECK_LOCK:
        trust,token=getattr(bridge,'check_session',(None,None))
        if trust is not None and trust is bridge.trust and trust.session_valid(token):
            return token
        key=Ed25519PrivateKey.generate()
        public=b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
        trust=bridge.trust=ClientTrust(dict(check=public))
        def ask(method,data=None):
            conn=HTTPConnection('127.0.0.1',bridge.port,timeout=25)
            try:
                conn.request(method,'/v1/handshake',json.dumps(data) if data else None,
                             {'Authorization':'Bearer '+bridge.token})
                response=conn.getresponse()
                payload=json.loads(response.read())
                assert response.status==200,payload
                return payload['result']
            finally:
                conn.close()
        challenge=ask('GET')['challenge']
        token=ask('POST',dict(challenge=challenge,key_id='check',
                  signature=b64encode(key.sign(signed_message(challenge))).decode()))['session_token']
        bridge.check_session=trust,token
        return token


def client(bridge):
    from http.client import HTTPConnection
    def send(method,path,data=None,auth=True):
        conn=HTTPConnection('127.0.0.1',bridge.port,timeout=25)
        try:
            headers={'Authorization':'Bearer '+check_token(bridge)} if auth else {}
            conn.request(method,'/v1/'+path,json.dumps(data) if data is not None else None,headers)
            response=conn.getresponse()
            return response.status,json.loads(response.read())
        finally:
            conn.close()
    async def call(method,path,data=None):
        code,payload=await asyncio.to_thread(send,method,path,data)
        assert code==200,(code,str(payload)[:150])
        return payload['result']
    return send,call


def pairing_only(bridge):
    """What a program gets that has only the token of the dialog."""
    from http.client import HTTPConnection
    conn=HTTPConnection('127.0.0.1',bridge.port,timeout=25)
    try:
        conn.request('GET','/v1/catalogue',None,{'Authorization':'Bearer '+bridge.token})
        response=conn.getresponse()
        return response.status,json.loads(response.read())
    finally:
        conn.close()


async def verify_api(window):
    from .desktop_api import start,stop
    bridge=start(window)
    send,call=client(bridge)
    try:
        assert (await asyncio.to_thread(send,'GET','catalogue',None,False))[0]==401
        code,refusal=await asyncio.to_thread(pairing_only,bridge)
        assert code==403 and refusal['error']['code']=='client_not_trusted',refusal
        catalogue=await call('GET','catalogue')
        assert len(catalogue['fields'])==770
        assert set(catalogue['operations'])==set(bridge.commands.ops)
        assert 'config.save' not in catalogue['operations']
        assert 'package.export' not in catalogue['operations']
        key='CUSTOM_OUTPUTS'
        original=await call('POST','ops/fields.components',dict(key=key))
        rows=[['squared','Macro','pow(PRESSURE, 2)'],['derived','Function','DRAG + LIFT']]
        submitted=dict(key=key,rows=rows)
        prepared=await call('POST','ops/fields.components',submitted)
        assert 'pow(PRESSURE, 2)' in prepared['preview']
        assert 'PRESSURE' in prepared['profiles'][0]['primitives']
        invalid=dict(key=key,rows=[rows[0],['direct','Function','$squared']])
        for action,payload in [('fields.components',invalid),('fields.apply',dict(fields=[invalid]))]:
            code,error=await asyncio.to_thread(send,'POST','ops/'+action,payload)
            assert code==400 and 'history values' in str(error),(code,error)
        assert await call('POST','ops/fields.components',dict(key=key))==original
        print('Authenticated solver variable and macro checks passed')
        await call('POST','ops/fields.apply',dict(fields=[submitted]))
        assert (await call('POST','ops/fields.components',dict(key=key)))['rows']==rows
        await call('POST','ops/history.undo',{})
        assert (await call('POST','ops/fields.components',dict(key=key)))==original
        print('Authenticated custom output preview, write, read and undo passed')
        review=await call('POST','ops/package.preflight',dict(mode='optimization',optimizer='POWELL'))
        assert any('POWELL does not use gradients' in e for e in review['errors'])
        previous_folder=window.su2_job.folder
        with TemporaryDirectory() as history:
            try:
                window.su2_job.folder=Path(history)
                import sys
                if '--verify-physics' in sys.argv:
                    from .desktop_tables import Tables
                    source=Path(__file__).resolve().parents[2]/'verification/zone-direct/unsteady_cht.log'
                    (Path(history)/'console.log').write_bytes(source.read_bytes())
                    names=await call('POST','ops/run.tables',{})
                    name='Multizone summary · zone 1'
                    assert name in names,names
                    page=await call('POST','ops/run.table',dict(name=name,offset=2,limit=2))
                    assert page['rows']==4 and page['columns']['Time_Iter']==[1,1]
                    expected=[float(line.split('|')[-2]) for line in source.read_text(encoding='utf8').splitlines()
                              if line.startswith('|') and len(line.split('|'))==16 and line.split('|')[1].strip()=='1']
                    assert page['columns']['HF[1]']==expected and 'CD[0]' not in page['columns']
                    view=Tables(window)
                    view.files.setCurrentText(name)
                    assert view.table.model().rowCount()==4 and view.x.currentText()=='Screen_Row'
                    assert view.y.currentText()=='bgs[T][1]' and 'CD[0]' not in view.data
                    view.y.setCurrentText('HF[1]')
                    assert view.plot() is not None
                    view.files.setCurrentText('Multizone summary · zone 0')
                    assert 'HF[1]' not in view.data and 'CD[0]' in view.data
                    assert len([k for k in view.data if '· column' in k])==3
                    view.deleteLater()
                    print('Multizone console table, authenticated paging, zone isolation and native heat flux plot passed')

                (Path(history)/'history_project.csv').write_text('EVALUATION,DRAG,LIFT\n1,.02,0\n2,.01,.3\n')
                result=await call('POST','ops/run.comparison',{'baseline':1,'target':2})
                assert result['rows'][0]['percent']==-50 and result['rows'][1]['percent'] is None
                assert (await asyncio.to_thread(send,'POST','ops/run.comparison',{'target':3}))[0]==400
                print('Authenticated evaluation comparison and invalid ID rejection verified')
                (Path(history)/'test.su2').write_text('NDIME= 2\nNELEM= 1\n5 0 1 2 0\nNPOIN= 3\n0 0 0\n1 0 1\n0 1 2\nNMARK= 1\nMARKER_TAG= wall\nMARKER_ELEMS= 3\n3 0 1\n3 1 2\n3 2 0\n')
                (Path(history)/'surface.csv').write_text('PointID,x,y,Surface_Sensitivity\n0,1,0,9\n1,0,1,-2\n2,0,0,1\n')
                result=await call('POST','ops/run.sensitivity',{'name':'surface.csv','percentile':50})
                assert result['markers']==['wall'] and result['limit']==2 and result['saturated']==1
                assert (await call('POST','ops/run.sensitivity',{}))['restored']
                assert (await asyncio.to_thread(send,'POST','ops/run.sensitivity',{'name':'../surface.csv'}))[0]==400
                print('Authenticated signed surface, percentile, clear and invalid path rejection verified')
                (Path(history)/'of_eval.csv').write_text('STATION1_CHORD,STATION2_CHORD\n1,.5\n')
                profile=await call('POST','ops/run.stations',{'name':'of_eval.csv'})
                assert profile['columns']=={'STATION':[1,2],'CHORD':[1.,.5]}
                assert (await asyncio.to_thread(send,'POST','ops/run.sensitivity',{'name':'surface.csv','marker':'tip'}))[0]==400
                print('Authenticated station profile and marker validation verified')
                (Path(history)/'config_DOT_AD.cfg').write_text(
                    'MESH_FILENAME= test.su2\nDV_KIND= FFD_CONTROL_POINT, FFD_CONTROL_POINT\n'
                    'DV_PARAM= ( box, 1,0,0,0,0,1 ); ( box, 0,0,0,0,1,0 )\n')
                with (Path(history)/'test.su2').open('a') as mesh:
                    mesh.write('FFD_TAG= box\nFFD_CONTROL_POINTS= 2\n0 0 0 1 2 3\n1 0 0 4 5 6\n')
                (Path(history)/'grad.csv').write_text('VARIABLE,GRADIENT\n1,-5\n0,2\n')
                ffd=await call('POST','ops/run.ffd',{'name':'grad.csv'})
                assert ffd['rows'][0]['xyz']==[1,2,3] and ffd['rows'][0]['gradient']==-5
                print('Authenticated FFD gradient lookup verified')
            finally:
                window.su2_job.folder=previous_folder
        for key in catalogue['fields']:
            item=bridge.commands.execute('fields.get',key=key)
            json.dumps(item,allow_nan=False)
        print('All desktop field API reads serialized',len(catalogue['fields']))
        assert (await asyncio.to_thread(send,'POST','ops/config.save',{'path':'invalid.cfg'}))[0]==404
        guidance=await call('POST','ops/design.variables.schema',dict(side='solver',kind='FFD_CONTROL_POINT',params=['box',0,0,0,0,0,0]))
        assert guidance['value_count']==3 and len(guidance['parameters'])==7
        pair=await call('POST','ops/fields.components',dict(key='JST_SENSOR_COEFF',rows=[[0.5,0.02]]))
        assert len(pair['components'])==2 and '0.02' in pair['preview']
        assert not await call('POST','ops/zones.list',{})
        assert await call('POST','ops/zones.add',dict(filename='fluid.cfg'))=={'zone:0':'fluid.cfg'}
        assert (await asyncio.to_thread(send,'POST','ops/zones.remove',dict(scope='zone:0')))[0]==400
        assert (await asyncio.to_thread(send,'POST','ops/plan.apply',dict(steps=[
            dict(do='zone',file='solid.cfg'),dict(do='zone',file='FLUID.cfg')])))[0]==400
        assert await call('POST','ops/zones.list',{})=={'zone:0':'fluid.cfg'}
        assert not await call('POST','ops/zones.remove',dict(scope='zone:0',confirm=True))
        await call('POST','ops/history.undo',{})
        assert await call('POST','ops/zones.list',{})=={'zone:0':'fluid.cfg'}
        await call('POST','ops/history.undo',{})
        assert not await call('POST','ops/zones.list',{})
        print('Authenticated zone add, duplicate rollback, unlink refusal, confirmation and undo passed')
        endpoint='fields/MARKER_HEATFLUX'
        original=await call('GET',endpoint)
        assert original['value'][0]['marker']=='airfoil' and not original['options']
        changed=[dict(original['value'][0],values=[35.5])]
        written=await call('PUT',endpoint,dict(value=changed))
        assert written['value']==changed and '35.5' in written['raw']
        bad=await asyncio.to_thread(send,'PUT',endpoint,dict(value=[dict(changed[0],partner='farfield')]))
        assert bad[0]==400,bad
        assert (await call('GET',endpoint))['value']==changed
        await call('POST','ops/history.undo',{})
        assert (await call('GET',endpoint))['raw']==original['raw']
        print('Structured boundary HTTP edit, refusal and undo passed')
        before=await call('GET','fields/CFL_NUMBER')
        bad=await asyncio.to_thread(send,'PUT','fields/CFL_NUMBER',{'value':'not-a-number','raw':True})
        assert bad[0]==400,bad
        assert (await call('GET','fields/CFL_NUMBER'))['raw']==before['raw']
        await call('PUT','fields/CFL_NUMBER',{'value':'2.5','raw':True})
        assert current().case.get('CFL_NUMBER','master').raw=='2.5'
        assert '2.5' in await call('POST','ops/config.preview',{})
        await call('POST','ops/history.undo',{})
        assert (await call('GET','fields/CFL_NUMBER'))['raw']==before['raw']
        assert len(await call('POST','ops/mesh.check',{}))==1
        info=await call('POST','ops/mesh.info',{})
        assert info['cells']==14336 and info['dimension']==2
        quality=await call('POST','ops/mesh.quality',{'non_orth':5})
        assert quality['nonorthogonal']>0 and quality['flagged_cells']
        winding=await call('POST','ops/mesh.orientation',{})
        assert winding==quality['orientation']
        print('HTTP boundary orientation',winding['expected_flips'],'expected flips')
        assert 'Pressure' in await call('POST','ops/results.fields',{})
        area=await call('POST','ops/results.histogram',dict(field='Pressure',bins=20))
        assert abs(sum(area['columns']['area fraction(Pressure)'])-1)<1e-8
        cells=await call('POST','ops/results.scatter',dict(x='Mach',y='Pressure'))
        assert len(cells['index'])==14336
        line=await call('POST','ops/results.path',dict(points=[[0,.2,0],[1,.2,0]],fields=['Pressure','Momentum_x'],samples=21))
        assert len(line['columns']['Pressure'])==21
        wall=await call('POST','ops/results.wall',dict(patch='airfoil',fields=['Pressure']))
        assert len(wall['index'])>30 and wall['index'][-1]>2
        print('Spatial API verified area histogram, scatter, line and wall')
        state=await call('POST','ops/viewport.state',{})
        assert state['canvas']
        distance=await call('POST','ops/mesh.measure',dict(points=[0,1]))
        assert distance['length']>0
        assert 'viewport.snapshot' in catalogue['operations']
        print('Viewport state and point distance verified over HTTP')
        sampled=await call('POST','ops/results.probe',dict(point=1,field='Pressure'))
        match=await call('POST','ops/mesh.nearest_point',dict(coordinates=sampled['coordinates']))
        assert match['point']==1 and match['distance']==0
        code,error=await asyncio.to_thread(send,'POST','ops/results.pressure_spectrum',dict(point=1,pa_per_unit=1))
        assert code==400 and 'four' in str(error)
        assert sampled['seconds']==[0,1,2] and len(sampled['values'])==3
        def pressure(item):
            return next(r['components'][0] for r in item['fields'] if r['name']=='Pressure')
        point=await call('POST','ops/viewport.inspect',dict(kind='point',index=1,highlight=True))
        assert pressure(point)==sampled['values'][2]
        cell=await call('POST','ops/viewport.inspect',dict(kind='cell',index=0,highlight=True))
        assert pressure(cell)>0
        assert next(r['components'][0] for r in cell['fields'] if r['name']=='cellVolume')>0
        assert await call('POST','ops/results.show_cell_field',dict(key='aspectRatio'))=='aspectRatio'
        print('Cell quality read and colouring passed over HTTP')
        await call('POST','ops/viewport.selection.clear',{})
        assert (await call('POST','ops/results.times',{}))['selected']=='2'
        assert (await call('POST','ops/results.select_time',{'time':1}))['selected']=='1'
        point=await call('POST','ops/viewport.inspect',dict(kind='point',index=1))
        assert pressure(point)==sampled['values'][1]
        print('Point and cell inspection, highlights and time change verified over HTTP')
        assert await call('POST','ops/results.show_field',{'key':'Pressure'})=='Pressure'
        await call('POST','ops/results.show_field',{})
        print('Authenticated API passed',len(catalogue['fields']),'keys',len(catalogue['operations']),'operations')
    finally:
        stop(window)

async def verify_library(window):
    from su2_adapter import draft
    from PySide6.QtWidgets import QPushButton,QComboBox,QDialog
    doc=window.su2_document
    doc.attach(draft(False,False,'laminar'))
    menu=MenuItem.MENU_SETUP_MATERIALS
    assert window.navigateToMenu(menu.name)
    for _ in range(60):
        await asyncio.sleep(.1)
        page=window._menuPages[menu.value].widget
        if page is not None and window._contentView.currentPage()==page:
            break
    assert page and window._contentView.currentPage()==page
    group=page.su2_parameters
    group.setCollapsed(False)
    assert group.findChild(QPushButton,'su2_import_cp') is None
    for key,value in [('INC_DENSITY_MODEL','VARIABLE'),('FLUID_MODEL','INC_IDEAL_GAS_POLY')]:
        combo=group.findChild(QComboBox,'su2_'+key)
        assert combo and combo.isEnabled() and combo.findText(value)>=0,key
        combo.setCurrentText(value)
        combo.textActivated.emit(value)
        assert doc.session.case.get(key,'master').raw==value
    button=group.findChild(QPushButton,'su2_import_cp')
    assert button
    before=doc.session.preview()
    button.click()
    dialog=group.library
    assert dialog.species.currentData()=='N2'
    dialog.low.setValue(10)
    assert not dialog.apply.isEnabled() and doc.session.preview()==before
    dialog.low.setValue(250)
    assert not dialog.apply.isEnabled() and 'enthalpy' in dialog.note.text(),dialog.note.text()
    assert doc.session.preview()==before
    dialog.reject()
    doc.session.set_field('INC_NONDIM','DIMENSIONAL')
    before=doc.session.preview()
    group.findChild(QPushButton,'su2_import_cp').click()
    dialog=group.library
    assert dialog.apply.isEnabled(),dialog.note.text()
    await asyncio.sleep(.1)
    assert dialog.grab().save(str(Path(__file__).resolve().parents[2]/'native-material.png'))
    dialog.apply.click()
    assert dialog.result is not None and dialog.isHidden(),dialog.note.text()
    for key in ('CP_POLYCOEFFS','MOLECULAR_WEIGHT'):
        assert doc.session.case.is_set(key,'master')
    doc.session.history()
    assert doc.session.preview()==before
    print('N2 applicability, extrapolation refusal, transfer and undo passed')
    from .model import Session
    solid=Session()
    solid.apply_fields([dict(key='SOLVER',value='HEAT_EQUATION',raw=True)])
    doc.attach(solid)
    group.reload()
    button=group.findChild(QPushButton,'su2_import_solid')
    assert button,group.message.text()
    saved=solid.preview()
    button.click()
    dialog=group.library
    dialog.solid.setCurrentIndex(dialog.solid.findText('a/b-Alumina'))
    dialog.temperature.setValue(300)
    assert not dialog.apply.isEnabled()
    dialog.temperature.setValue(773.15)
    assert dialog.apply.isEnabled(),dialog.note.text()
    await asyncio.sleep(.1)
    assert dialog.grab().save(str(Path(__file__).resolve().parents[2]/'native-solid.png'))
    dialog.apply.click()
    assert dialog.isHidden() and '1016.5' in solid.case.get('SPECIFIC_HEAT_CP').raw
    solid.history()
    assert saved==solid.preview()
    print('Solid heat library applicability, range checks, interpolation and undo passed')
    from .desktop_api import start,stop
    send,call=client(start(window))
    try:
        rows=await call('POST','ops/materials.solids.list',dict(query='asphalt'))
        assert any(row['id']=='asphalt' for row in rows)
        args=dict(material='a_b_alumina',temperature=973.15)
        result=await call('POST','ops/materials.solids.preview',args)
        assert result['fields']['SPECIFIC_HEAT_CP']==1062
        assert (await asyncio.to_thread(send,'POST','ops/materials.solids.apply',args))[0]==400
        assert solid.preview()==saved
        assert await call('POST','ops/materials.solids.apply',dict(args,confirm=True))==result
        assert '4.375' in solid.case.get('THERMAL_CONDUCTIVITY_CONSTANT').raw
        await call('POST','ops/history.undo',{})
        assert saved==solid.preview()
        print('Authenticated solid catalogue, preview, refusal, application and undo passed')
    finally:
        stop(window)

    for inc,constant in ((False,False),(True,False),(True,True)):
        flow=draft(not inc,False,'laminar')
        fields={'VISCOSITY_MODEL':'SUTHERLAND'}
        if inc:
            fields.update(INC_ENERGY_EQUATION='YES',VISCOSITY_MODEL='POLYNOMIAL_VISCOSITY',
                          CONDUCTIVITY_MODEL='POLYNOMIAL_CONDUCTIVITY')
        if constant:
            fields.update(VISCOSITY_MODEL='CONSTANT_VISCOSITY',CONDUCTIVITY_MODEL='CONSTANT_CONDUCTIVITY')
        flow.apply_fields([dict(key=k,value=v,raw=True) for k,v in fields.items()])
        doc.attach(flow)
        group.reload()
        keys=('MU_POLYCOEFFS','KT_POLYCOEFFS') if inc else ('MU_REF',)
        for key in (('MU_CONSTANT','THERMAL_CONDUCTIVITY_CONSTANT') if constant else keys):
            before=flow.preview()
            button=group.findChild(QPushButton,'su2_import_'+key)
            assert button,(key,group.message.text())
            button.click()
            dialog=group.library
            if constant:
                dialog.low.setValue(285)
                dialog.high.setValue(291)
            assert dialog.apply.isEnabled(),dialog.note.text()
            dialog.low.setValue(1)
            assert not dialog.apply.isEnabled()
            dialog.low.setValue(285 if constant else 250)
            if not inc:
                dialog.stored.setChecked(True)
                assert not dialog.apply.isEnabled()
                dialog.stored.setChecked(False)
            await asyncio.sleep(.1)
            assert dialog.grab().save(str(Path(__file__).resolve().parents[2]/('transport-'+key+'.png')))
            dialog.apply.click()
            assert dialog.isHidden() and flow.case.is_set(key,'master'),dialog.note.text()
            flow.history()
            doc.refresh()
            assert flow.preview()==before
        send,call=client(start(window))
        try:
            model=fields['VISCOSITY_MODEL']
            args=dict(material='Air',phase='gas',pressure=101325,model=model,minimum=250,maximum=500)
            if constant:
                args.update(minimum=285,maximum=291)
            rows=await call('POST','ops/materials.transport.list',dict(query='Air',model=model))
            assert any(row['material']=='Air' for row in rows)
            result=await call('POST','ops/materials.transport.preview',args)
            args.update(tolerance=.01)
            assert (await asyncio.to_thread(send,'POST','ops/materials.transport.apply',args))[0]==400
            assert await call('POST','ops/materials.transport.apply',dict(args,confirm=True))==result
            await call('POST','ops/history.undo',{})
            assert flow.preview()==before
            print('Desktop and authenticated transport import and undo passed',model)
        finally:
            stop(window)

async def verify_design(window,root):
    import json,zipfile,hashlib
    from .desktop_design import RecordDialog,step_history
    from .checks.optimization_common import LISTS,opened,records as record_list,run_page
    from .verify_ffd import verify as verify_ffd
    verify_ffd(Path(__file__).resolve().parents[2])
    doc=window.su2_document
    folder=root/'design/Inviscid_2D_Unconstrained_NACA0012'
    source=folder/'inv_NACA0012_basic.cfg'
    original=source.read_bytes()
    doc.open(source)
    from .component_api import DESIGN_RECORDS
    from .optimization_pages import place
    for key,kind in DESIGN_RECORDS.items():
        assert place(doc.session.nav,key)[0]=='MENU_OPTIMIZATION_'+LISTS[kind],key
        assert (await opened(window,LISTS[kind])).records.kind==kind,key
    print(len(DESIGN_RECORDS),'design keys lead to the page with their list')
    objectives=await record_list(window,'Objective')
    index=next(i for i,o in enumerate(objectives.records) if o['fields']['side']=='optimizer')
    editor=RecordDialog(objectives,'Objective',index)
    editor.controls['scale'].setText('2.5')
    editor.commit()
    assert objectives.records[index]['fields']['scale']==2.5,editor.error.text()
    step_history(doc,False)
    assert doc.session.case.to_bytes('master')==original
    step_history(doc,True)
    assert objectives.records[index]['fields']['scale']==2.5
    records=await record_list(window,'DesignVariable')
    assert records.table.rowCount()>1
    assert records.window().grab().save(str(Path(__file__).resolve().parents[2]/'native-design.png'))
    base=doc.session.preview()
    add=RecordDialog(records,'DesignVariable')
    add.controls['side'].setCurrentIndex(add.controls['side'].findData('solver'))
    add.controls['kind'].setCurrentText('FFD_CONTROL_POINT')
    for box,v in zip(add.parts,['box','1','0','0','0','0','0']):
        box.setText(v)
    assert len(add.parts)==7 and add.count==3
    for box in add.amounts:
        box.setText('0')
    add.parts[-1].setText('1')
    assert add.count==1
    add.commit()
    assert add.error.text() and doc.session.preview()==base
    add.reject()
    index=next(i for i,r in enumerate(records.records) if r['fields']['side']=='optimizer')
    edit=RecordDialog(records,'DesignVariable',index)
    assert edit.parts and 'params' not in edit.controls
    if edit.controls['kind'].currentText()=='HICKS_HENNE':
        assert len(edit.parts)==2
        edit.parts[0].setText('2')
        edit.commit()
        assert 'lower surface' in edit.error.text() and doc.session.preview()==base
        edit.parts[0].setText('1')
        edit.parts[1].setText('0,15')
        edit.commit()
        assert edit.error.text() and doc.session.preview()==base
        edit.error.clear()
        edit.parts[1].setText('0.15')
    markers=edit.controls['markers']
    first=markers.rows[0].text()
    markers.add_marker()
    markers.rows[1].setText('lower,upper')
    edit.commit()
    assert 'Boundary 2' in edit.error.text() and doc.session.preview()==base
    assert markers.rows[1].text()=='lower,upper'
    markers.rows[1].setText('lower')
    markers.add_marker()
    markers.drop(markers.rows[2])
    edit.error.clear()
    edit.controls['scale'].setText('3.25')
    assert edit.grab().save(str(Path(__file__).resolve().parents[2]/'design-variable.png'))
    assert edit.form.labelForField(edit.pair).text()=='Parameters'
    a,b=edit.parts
    assert a.y()==b.y() and a.x()+a.width()<b.x() and abs(a.width()-b.width())<=1
    edit.commit()
    assert records.records[index]['fields']['scale']==3.25,edit.error.text()
    assert records.records[index]['fields']['params']==[1,0.15]
    restored=RecordDialog(records,'DesignVariable',index)
    assert restored.controls['markers'].values()==[first,'lower']
    restored.reject()
    print('Separate marker entries, invalid paste, removal and reopen passed')
    step_history(doc,False)
    assert doc.session.preview()==base
    from .desktop_design import Records
    from .design_variables import schema
    from .model import Session
    from PySide6.QtTest import QTest
    sandbox=Session()
    sandbox.set_field('SOLVER','EULER')
    sandbox.set_field('CONV_NUM_METHOD_FLOW','ROE')
    sandbox.set_field('MARKER_EULER',['wall'])
    start=sandbox.preview()
    table=Records(sandbox,'DesignVariable')
    tested=0
    # Zero is a valid entry for every other parameter. SU2 divides by these.
    valid={'HICKS_HENNE':('0','0.05'),'HICKS_HENNE_CAMBER':('0.05',),'SURFACE_BUMP':('0','1','0.5'),
           'PARABOLIC':('0.5','0.1'),'CST':('0','1','8'),'FFD_TWIST':('box','0','0','0','0','0','1','0')}
    axis=('0','0','0','0','0','1')
    for side in ('optimizer','solver'):
        for name in schema(side)['kinds']:
            add=RecordDialog(table,'DesignVariable')
            add.controls['side'].setCurrentIndex(add.controls['side'].findData(side))
            add.controls['kind'].setCurrentText(name)
            add.controls['markers'].rows[0].setText('wall')
            values=valid.get(name)
            if values is None and len(add.parts)>=6 and name!='FFD_NACELLE' and 'CONTROL_POINT' not in name:
                values=('0',)*(len(add.parts)-6)+axis
            for i,box in enumerate(add.parts):
                value=values[i] if values else '0'
                if box.objectName()=='design.surface':
                    box.setText(value)
                else:
                    QTest.keyClicks(box,'box' if box.property('parameterType')=='text' else value)
            if side=='solver':
                count=schema(side,name,add.entries())['value_count']
                for box in add.amounts[:count]:
                    box.setText('0')
            else:
                add.controls['scale'].setText('1.0')
            add.commit()
            assert add.result() and table.records[0]['fields']['kind']==name,(name,add.error.text())
            assert not [d for d in sandbox.validate_case() if d['severity']=='error'],name
            sandbox.history()
            table.reload()
            assert sandbox.preview()==start
            add.deleteLater()
            tested+=1
    table.deleteLater()
    print('Design variable components, direction change, refusal and undo passed',tested)
    package=(await run_page(window)).package
    package.choose('deformation')
    assert package.workflow()=='deformation'
    package.extras.rows[0].setText('additional file.txt')
    package.extras.add()
    package.extras.rows[1].setText('second.txt')
    assert package.params()['extras']==['additional file.txt','second.txt']
    for path in package.extras.rows:
        path.clear()
    package.choose('optimization')
    assert package.review(),package.report.toPlainText()
    package.optimizer.setCurrentText('CG')
    assert 'unconstrained' in package.guidance.text()
    assert not package.review() and 'Lower Bound' in package.report.toPlainText()
    package.optimizer.setCurrentText('SLSQP')
    assert package.review(),package.report.toPlainText()
    # The supplied tutorial omits its external restart. Exercise a cold start only on the test copy.
    doc.session.set_field('RESTART_SOL','NO',raw=True)
    with TemporaryDirectory() as out:
        archive=Path(out)/'shape.zip'
        doc.session.export_package(archive,folder,**package.params())
        with zipfile.ZipFile(archive) as z:
            manifest=json.loads(z.read('manifest.json'))
            assert manifest['mode']=='optimization' and manifest['target']=='Linux'
            assert z.read('case.cfg')==doc.session.case.to_bytes('master')
            for name,digest in manifest['sha256'].items():
                assert hashlib.sha256(z.read(name)).hexdigest()==digest
            print('Design record edit, undo, redo and offline local archive passed',z.namelist())
    assert source.read_bytes()==original

async def verify_quality(window):
    from .desktop_quality import MeshQualityDialog,MeshInfoDialog,highlight
    info=MeshInfoDialog(window)
    await info._task
    assert info._ui.numCells.text()=='14,336'
    assert 'Area' in info._ui.label_5.text()
    quality=MeshQualityDialog(window)
    from unittest.mock import patch
    from PySide6.QtWidgets import QMessageBox
    from .desktop_api import Commands
    commands=Commands(window)
    before=commands.execute('config.preview')
    with patch.object(QMessageBox,'question',return_value=QMessageBox.No):
        quality._record_quality.click()
    assert commands.execute('config.preview')==before
    with patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
        quality._record_quality.click()
    assert 'MESH_QUALITY' in commands.execute('config.preview')
    assert not commands.execute('mesh.record_quality')['changes']
    commands.execute('history.undo')
    assert commands.execute('config.preview')==before
    print('Record quality preview, refusal, confirmation and undo passed')
    quality._highlight.setChecked(False)
    report=await quality.runNow()
    assert report and report.faces==28912 and not report.failedRows,quality._summary.text()
    quality._nonOrth.setValue(5)
    report=await quality.runNow()
    assert report.warnRows and len(quality.rowTexts())>=10
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'mesh.csv'
        quality.exportCsv(path)
        assert 'Maximum angle' in path.read_text(encoding='utf8')
    surface=highlight(window,next(iter(window.su2_blocks)),[0,1])
    assert surface.GetNumberOfCells()==2
    highlight(window,None,[])
    assert quality.grab().save(str(Path(__file__).resolve().parents[2]/'native-quality.png'))
    print('Native mesh info, threshold change, CSV and two-cell highlight passed')
    quality.deleteLater()
    info.deleteLater()
