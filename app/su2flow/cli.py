"""Run with python -m su2flow.cli. One JSON command per line in a shared case."""
import json
import sys
from .model import Session


def main():
    session=Session()
    for line in sys.stdin:
        try:
            cmd=json.loads(line)
            result=session.dispatch(cmd['op'],**cmd.get('params',{}))
            print(json.dumps(result,allow_nan=False),flush=True)
        except Exception as exc:
            print(json.dumps(dict(done=False,error=str(exc))),flush=True)


if __name__=='__main__':
    main()
