"""Point the title bar CPU and RAM meters at the place that runs SU2."""
import subprocess
import sys

from . import local_runtime


def _job_active():
    from su2flow_ui.app import app
    job=getattr(app.window,'su2_job',None)
    return bool(getattr(job,'active',False))


def _open(argv,**kwargs):
    with local_runtime.su2_wsl():
        return subprocess.Popen(argv,**kwargs)


def install():
    """Call before the main window is built: a meter reads these names when it is made."""
    from su2flow_core import resource_meter as meter

    def prepare(self):
        self.su2_distribution=local_runtime.distribution() if sys.platform=='win32' else None
        self._environment=lambda:environment(self.su2_distribution)

    def environment(name=None):
        if sys.platform=='win32':
            return meter.Environment('wsl',name or local_runtime.distribution(),'')
        return meter.Environment('native')

    meter.solver_environment=environment
    meter.ResourceMeter.prepare=prepare
    # The base counts any wsl.exe child. Only an SU2 run may open the inside reader.
    meter.wsl_jobs_running=lambda exclude=():_job_active()

    # The window also passes a case state of its own. Only SU2 jobs count.
    read=meter.ResourceMeter.read
    if not getattr(read,'_su2flow',False):
        def su2_read(self,running=False):
            return read(self,_job_active())
        su2_read._su2flow=True
        meter.ResourceMeter.read=su2_read

    if not getattr(meter.InsideReader,'_su2flow',False):
        class InsideReader(meter.InsideReader):
            _su2flow=True

            def __init__(self,distribution,user,popen=None):
                super().__init__(distribution,user,popen or _open)

        meter.InsideReader=InsideReader
