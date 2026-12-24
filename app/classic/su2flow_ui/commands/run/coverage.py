# -*- coding: utf-8 -*-
"""Which controls of the window belong to the operations of the ``run`` family.

COVERS = {operation id: [control ids]}; Show Steps reads it to find the control an operation sets.
NOT_COVERED = {control id: why no operation has it}."""

COVERS = {
    'run.fresh.plan': ['w:page:ProcessInformationPage:generateAndRun'],
    'run.batch.start': [
        'w:page:ProcessInformationPage:startBatchCalculation',
        's:su2flow_ui/view/solution/run/batch_case_list.py:ContextMenu:action:Schedule Calculation',
        's:su2flow_ui/view/solution/run/batch_case_list.py:ContextMenu:action:Cancel Schedule',
    ],
    'run.existing_case': ['w:page:ProcessInformationPage:runSolverOnly'],
    'run.continue': ['w:page:ProcessInformationPage:continueFromLatest'],
    'run.continue.plan': ['w:page:ProcessInformationPage:continueFromLatest'],
    'run.stop': [
        'w:page:ProcessInformationPage:cancelCalculation',
        'w:page:ProcessInformationPage:saveAndStopCalculation',
    ],
    'batch.stop': [
        'w:page:ProcessInformationPage:cancelCalculation',
        'w:page:ProcessInformationPage:saveAndStopCalculation',
    ],
    'run.page.status': [
        'w:page:ProcessInformationPage:id',
        'w:page:ProcessInformationPage:createTime',
        'w:page:ProcessInformationPage:status',
        'w:page:ProcessInformationPage:statusTable',
        'w:page:ProcessInformationPage:statusTable_expand',
    ],
    'workflow.generate': ['w:page:ProcessInformationPage:btn_generate_config'],
    'workflow.can_validate': ['w:page:ProcessInformationPage:btn_validate_config'],
    'run.batch_mode.check': ['w:page:ProcessInformationPage:toBatchMode'],
    'run.user_parameters.get': [
        'w:page:ProcessInformationPage:editUserParametrer',
        'w:auto:UserParametersDialog:parameters',
    ],
    'run.user_parameters.set': [
        'w:auto:UserParametersDialog:parameters',
        'w:auto:UserParametersDialog:addItemNameEdit',
        'w:auto:UserParametersDialog:ok',
        'w:auto:UserParametersDialog:add',
        'w:auto:UserParametersDialog:remove',
    ],
    'run.batch.export': [
        'w:page:ProcessInformationPage:exportBatchCase',
        's:su2flow_ui/view/solution/run/process_information_page.py:ProcessInformationPage:file_picker:Export Batch Parameters',
    ],
    'run.doe.variables': ['w:page:ProcessInformationPage:generateSamples'],
    'run.doe.preview': [
        'w:auto:DoEDialog:tblVars',
        'w:auto:DoEDialog:rbLHS',
        'w:auto:DoEDialog:rbSobol',
        'w:auto:DoEDialog:rbFullFact',
        'w:auto:DoEDialog:spnSamples',
        'w:auto:DoEDialog:qt_spinbox_lineedit',
        'w:auto:DoEDialog:txtPreview',
    ],
    'run.doe.import.plan': ['w:auto:DoEDialog:clearOldCases'],
    'run.doe.import': [
        'w:auto:DoEDialog:tblVars',
        'w:auto:DoEDialog:rbLHS',
        'w:auto:DoEDialog:rbSobol',
        'w:auto:DoEDialog:rbFullFact',
        'w:auto:DoEDialog:spnSamples',
        'w:auto:DoEDialog:qt_spinbox_lineedit',
        'w:auto:DoEDialog:clearOldCases',
        "w:auto:DoEDialog:<unnamed QPushButton 'OK'>",
    ],
    'run.batch.file.read': [
        'w:auto:BatchCasesImportDialog:select',
        'w:auto:BatchCasesImportDialog:file',
        's:su2flow_ui/view/solution/run/batch_cases_import_dialog.py:BatchCasesImportDialog:file_picker:Import Batch Parameters',
    ],
    'run.batch.file.import.plan': [
        'w:page:ProcessInformationPage:importBatchCases',
        'w:auto:BatchCasesImportDialog:clearOldCases',
    ],
    'run.batch.file.import': [
        'w:auto:BatchCasesImportDialog:file',
        'w:auto:BatchCasesImportDialog:clearOldCases',
        "w:auto:BatchCasesImportDialog:<unnamed QPushButton 'OK'>",
    ],
    'run.batch.cases.list': [
        'w:page:ProcessInformationPage:batchCaseList',
        'w:page:ProcessInformationPage:batchDesignRecord',
    ],
    'run.batch.case.load': [
        's:su2flow_ui/view/solution/run/batch_case_list.py:ContextMenu:action:Load',
    ],
    'run.batch.case.initialize': [
        's:su2flow_ui/view/solution/run/batch_case_list.py:ContextMenu:action:Initialize Case',
    ],
    'run.batch.cases.delete': [
        's:su2flow_ui/view/solution/run/batch_case_list.py:ContextMenu:action:Delete',
    ],
}

NOT_COVERED = {
    'w:page:ProcessInformationPage:title':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:label_2':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:label_3':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:label_4':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:label_47':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:label_48':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:runSolverOnlyFootnote':
        'static caption text of the Run page; it shows no value and does nothing',
    'w:page:ProcessInformationPage:userParametersGroup':
        'its check box only shows or hides the parameter list on the page; no value',
    'w:auto:UserParametersDialog:cancel':
        'closes the batch parameters dialog; nothing is kept',
    'w:page:ProcessInformationPage:gw6RunAdvanced_toggle':
        'an open/close toggle: shows or hides a group of the page on screen (CollapsibleGroup, checkable group); holds no case value, its inputs are listed on their own',
    'w:page:ProcessInformationPage:gw6RunningModeLabel':
        'static caption text of the Run page: no value',
}
