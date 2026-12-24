"""Classify a persisted SU2 8.6.0 success without coercing JSON values."""
from sys import float_info
import os
import stat


def ordinary_run_file(path):
    """Return metadata only for a private, regular file at its canonical path."""
    try:
        info=path.lstat()
        if (stat.S_ISREG(info.st_mode) and path.resolve()==path and info.st_nlink==1
                and not getattr(info,'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            return info
    except (OSError, RuntimeError):
        pass
    return None


def saved_console_tail(path):
    """Only consume the dock's checked, ordinary console file after rediscovery."""
    if path is None:
        return []
    try:
        info=ordinary_run_file(path)
        if info is None:
            return []
        limit=512*1024
        start=max(0,info.st_size-limit)
        with path.open('rb') as stream:
            if not os.path.samestat(info,os.fstat(stream.fileno())):
                return []
            stream.seek(max(0,start-1))
            data=stream.read(limit+1)
        if start:
            # Never return a partial line or the middle of a UTF-8 code point.
            data=data.partition(b'\n')[2]
        return data.decode('utf8',errors='replace').splitlines()[-250:]
    except OSError:
        return []


def time_reports(record):
    raw=record.get('time_reports')
    if not isinstance(raw,dict):
        return {}
    output={}
    steps=raw.get('TIME_ITER')
    if type(steps) is int and 0 < steps < 10**20:
        output['TIME_ITER']=steps
    seconds=raw.get('MAX_TIME')
    if type(seconds) in (int,float) and 0<=seconds<=float_info.max:
        output['MAX_TIME']=seconds
    if raw.get('windowed_convergence') is True:
        output['windowed_convergence']=True
    return output


def time_summary(values):
    items=[]
    if 'TIME_ITER' in values:
        items.append(f"TIME_ITER = {values['TIME_ITER']}")
    if 'MAX_TIME' in values:
        items.append(f"MAX_TIME = {values['MAX_TIME']} s")
    if values.get('windowed_convergence'):
        items.append('Windowed convergence reported')
    return ' · '.join(items)


def successful_status(folder, record):
    """A late stop marker cannot override an explicitly completed run."""
    if (not isinstance(record, dict) or type(record.get('exit_code')) is not int
            or record['exit_code'] != 0 or record.get('versions') != ['8.6.0']):
        return False
    if 'cancelled' in record:
        return record['cancelled'] is False
    return not (folder / 'cancel.request').exists()
