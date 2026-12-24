#!/usr/bin/env python
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4, UUID

from su2flow_core.late_imports import pd

from su2flow_core.natural_name_uuid import uuidToNnstr

from su2flow_ui.coredb.boundary_db import BoundaryDB
from su2flow_ui.coredb.coredb import _CoreDB
from su2flow_ui.coredb.project import Project


class FileDataManager:
    _dataFrames: dict[str, pd.DataFrame] = {}

    @classmethod
    def putDataFrame(cls, data: pd.DataFrame):
        id_ = uuid4()
        name = uuidToNnstr(id_)
        Project.instance().fileDB().putDataFrame(name, data)
        cls._dataFrames[name] = data

        return id_


@dataclass
class TableDataForFileDB:
    data: list[list[float]] = None
    name: UUID              = None

    def applyToDB(self, db: _CoreDB, bcid: str):
        if self.data is not None:
            self.name = FileDataManager.putDataFrame(pd.DataFrame(self.data))
            db.setValue(BoundaryDB.getXPath(bcid) + '/fanCurveName', str(self.name))
