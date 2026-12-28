"""Opt-in loopback command API. Every command executes on the Qt event thread.

Locked like Settings > Local API: the token of the dialog buys only the signed handshake
(/v1/handshake, su2flow_ui.local_api.client_trust). Commands need the session token that a
client this build trusts receives for it.
"""
import asyncio
import json
import re
import secrets
import select
import socket
import sys
import threading
import time
from collections import deque
from concurrent.futures import CancelledError, Future, TimeoutError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4
from queue import Queue, Empty
from .job_steps import ACTIVE, FILE_READS, NotFound, Step, explain, report, snapshot, text
from .argument_types import STRICT, clearer, refuse_types
from .plot_cancel import CURRENT, PLOT, PlotRequest
from .run_control import STOPS
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

WHILE_LOADING = STOPS | {'run.status','run.console','run.cancel','window.project.status','mesh.cgns.cancel','mesh.import.cancel'}
FILES = {
    'mesh.open':('.su2',), 'config.open':('.cfg',), 'config.save':('.cfg',),
    'console.open':('.txt','.log','.out'), 'results.table':('.csv','.dat','.plt'),
    'optimization.history':('.csv','.dat','.plt'),'optimization.gradients':('.dat','.csv','.txt'),
    'results.open':('.vtk','.vtu','.vtp','.csv','.dat'),
    'results.series.export':('.mp4',),'results.series.open':('.vtk','.vtu','.vtp','.csv','.dat'), 'results.scene.save':('.json',),
    'results.scene.open':('.json',), 'results.image':('.png',),'package.export':('.zip',),
}
MAX_BODY = 2**20
MAX_JOBS = 128
MAX_RESULTS = 64*2**20          # bytes of finished results kept for polling
MAX_CONNECTIONS = 64
MAX_WAITERS = 16                # clients waiting for events at one time
REQUEST_SECONDS = 30            # headers and body together
WAIT = 15                       # then the client gets the job id and polls
EVENT_WAIT = 25
DRAIN_SECONDS = 0.05            # of queued commands per timer tick, so the window keeps painting
ENDED = ('completed', 'failed', 'cancelled')


def encoded(obj,block=2**18):
    """The bytes of the answer in blocks. One join of a long answer would hold the window.

    A real rest after every few milliseconds lets the window draw. time.sleep(0) does the opposite: each
    early release of the Python lock restarts the wait of the window thread, which then never gets it."""
    if not large(obj):
        yield json_text(obj).encode('utf8')
        return
    from su2flow_ui.base.gui_thread_gc import postponed
    parts,size,rested = [],0,time.perf_counter()
    with postponed():
        for text in pieces(obj):
            if time.perf_counter()-rested > .006:
                time.sleep(.002)
                rested = time.perf_counter()
            parts.append(text.encode('utf8'))
            size += len(parts[-1])
            if size >= block:
                yield b''.join(parts)
                parts,size = [],0
    yield b''.join(parts)


def dumps(obj):
    return b''.join(encoded(obj))


def size_of(obj):
    return sum(map(len,encoded(obj)))


def json_text(obj):
    return json.dumps(obj,allow_nan=False,ensure_ascii=False)


PIECE = 20000                   # a longer list is written in steps
STEP = 2000                     # values written in one step


def large(obj,limit=PIECE):
    """A result with a long list, such as a column of every mesh point. It looks a few levels deep."""
    rows=[obj]
    for _ in range(4):
        rows=[r for r in rows if isinstance(r,(dict,list,tuple))]
        if sum(map(len,rows))>limit:
            return True
        rows=[v for r in rows for v in (r.values() if isinstance(r,dict) else r)]
    return False


def pieces(obj):
    """The same text as json.dumps. One call holds the Python lock for its whole length, so a long list
    is written in parts and the window can answer in between."""
    if not large(obj):
        yield json_text(obj)
    elif isinstance(obj,dict):
        yield '{'
        for index,(key,value) in enumerate(obj.items()):
            yield (', ' if index else '')+json_text({key:0})[1:-2]
            yield from pieces(value)
        yield '}'
    else:
        yield '['
        nested=any(isinstance(v,(dict,list,tuple)) for v in obj[:PIECE])
        step=STEP//20 if nested else STEP
        for start in range(0,len(obj),step):
            part=list(obj[start:start+step])
            if nested and any(large(v) for v in part):
                for index,value in enumerate(part):
                    yield ', ' if start or index else ''
                    yield from pieces(value)
            else:
                yield (', ' if start else '')+json_text(part)[1:-1]
        yield ']'


def not_json(name):
    raise ValueError(f'{name} is not a JSON number.')


class Bridge(QObject):
    LISTEN = True               # Core waits for listen()

    def __init__(self,commands,root):
        super().__init__(commands.w)
        self.commands = commands
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError('Select a directory')
        self.token = self.port = self.server = self.thread = self.trust = None
        self.sink = None            # a second listener of the events, see api_runner
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        self.waiters = threading.BoundedSemaphore(MAX_WAITERS)
        self.jobs = {}
        self.events = deque(maxlen=500)
        self.sequence = 0
        self.running = True
        self.pending = Queue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.drain)
        self.timer.start(15)
        if self.LISTEN:
            self.listen()

    @property
    def listening(self):
        return self.server is not None

    def listen(self):
        """Open the HTTP address of the document API with a new pairing token and no client session."""
        if self.server is not None:
            return
        from su2flow_ui.local_api.launch import window_trust
        self.trust = window_trust()
        self.token = secrets.token_urlsafe(32)
        self.server = Server(('127.0.0.1',0),Handler)
        self.server.bridge = self
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={'poll_interval':0.1},daemon=True)
        self.thread.start()

    def unlisten(self):
        """Close the HTTP address. The commands and their jobs stay."""
        server, thread, trust = self.server, self.thread, self.trust
        self.token = self.port = self.server = self.thread = self.trust = None
        if trust is not None:
            trust.drop_all()
        if server is not None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=1)

    def stop(self):
        with self.lock:
            if not self.running:
                return
            self.running = False
            for jid, job in self.jobs.items():
                future = job['future']
                if not future.done():
                    if future.cancel():
                        self.record_event(jid,'cancelled')
                    else:
                        self.owner(job).cancel()
            self.changed.notify_all()
        self.timer.stop()
        self.unlisten()
        self.deleteLater()

    def interrupt(self):
        """Cancel plot reads of a document that is being replaced."""
        with self.lock:
            for job in self.jobs.values():
                if 'plot_request' in job and not job['future'].done():
                    job['plot_request'].cancel()

    def rebind(self,commands,root):
        """Continue this session on another project of the same window."""
        self.interrupt()
        self.root = Path(root).resolve(strict=True)     # before commands, see enqueue
        renewed = getattr(self.commands,'renewed',None)
        self.commands = renewed(commands) if renewed else commands

    @staticmethod
    def owner(job):
        """What can cancel a started job: its plot request or its step."""
        return job.get('plot_request') or job['step']

    def record_event(self,jid,status):
        """The caller holds the lock."""
        job = self.jobs[jid]
        now = time.time()
        if status == 'running':
            job['started'] = now
        elif status in ENDED:
            job['finished'] = now
        self.add_event(jid,status,job['operation'],now)

    def add_event(self,jid,status,operation,now):
        self.sequence += 1
        self.events.append(dict(sequence=self.sequence,job=jid,status=status,
                                operation=operation,timestamp=now))
        self.changed.notify_all()
        if self.sink is not None:
            data = dict(status=status) if jid is None else dict(job_id=jid,operation=operation,status=status)
            self.sink(dict(topic=operation if jid is None else 'jobs',data=data))

    def publish(self,operation,status='changed'):
        """An event that belongs to no request, for example a changed run file."""
        with self.lock:
            self.add_event(None,status,operation,time.time())

    def read_events(self,after=0,limit=500,wait=0,gone=lambda:False):
        """Events newer than one sequence number. An HTTP thread can wait for the next one."""
        end = time.monotonic()+wait
        while True:
            with self.lock:
                first = self.events[0]['sequence'] if self.events else self.sequence+1
                rows = [e for e in self.events if e['sequence'] > after]
                left = end-time.monotonic()
                if not rows and left > 0 and self.running:
                    self.changed.wait(min(left,1))
                    rows = [e for e in self.events if e['sequence'] > after]
                if rows or left <= 0 or not self.running:
                    return dict(events=rows[:limit],last=self.sequence,missed=max(0,first-after-1),
                                more=len(rows) > limit)
            if gone():
                return None

    def _status(self,job):
        """The caller holds the lock."""
        future = job['future']
        if job.get('cancelled') or future.cancelled():
            return 'cancelled'
        if future.done():
            return 'failed' if future.exception() else 'completed'
        if self.owner(job).cancelled:
            return 'cancelling'
        return 'running' if future.running() else 'queued'

    def _row(self,jid,job):
        status = self._status(job)
        row = dict(id=jid,operation=job['operation'],status=status,created=job['created'],
                   started=job.get('started'),finished=job.get('finished'),
                   cancellable=status=='queued' or status=='running' and
                   (job['step'].cancellable if 'plot_request' not in job else not job['plot_request'].closed))
        if status == 'failed':
            row['error'] = text(job['future'].exception())
        return row

    def list_jobs(self,status=None,limit=None):
        """Requests of this session, oldest first. Results stay with /v1/jobs/<id>."""
        with self.lock:
            rows = [self._row(jid,job) for jid,job in self.jobs.items()]
        if status is not None:
            rows = [row for row in rows if row['status'] == status]
        return rows if limit is None else rows[max(0,len(rows)-limit):]

    def _trim(self,jid):
        """Drop the oldest finished results over the size limit. The caller holds the lock."""
        total = sum(job.get('size',0) for job in self.jobs.values())
        for old in list(self.jobs):
            if total <= MAX_RESULTS:
                break
            if old != jid and self.jobs[old]['future'].done():
                total -= self.jobs.pop(old).get('size',0)

    def enqueue(self,op,params,show_seconds=None):
        commands = self.commands        # read before the root: a stale pair is refused in dispatch
        from .original_aliases import OLD_IDS
        op = OLD_IDS.get(op,op)
        from .desktop_project_commands import refuse_window_only
        refuse_window_only(op)
        if op not in commands.ops:
            raise NotFound(f'There is no operation {op}. Read /v1/catalogue for the available ones.')
        if op in FILES:
            name = params.get('path')
            if not isinstance(name,str) or not name or ':' in name or name.startswith(('/','\\')):
                raise ValueError('Use a path relative to the API case folder')
            path = (self.root/name).resolve()
            if path == self.root or not path.is_relative_to(self.root):
                raise PermissionError('Outside the API case folder')
            if FILES[op] and path.suffix.lower() not in FILES[op]:
                raise ValueError('Unsupported file extension')
            params['path'] = str(path)
            if op=='package.export':
                base=(self.root/params.get('root','.')).resolve(strict=True)
                if not base.is_relative_to(self.root) or not base.is_dir():
                    raise PermissionError('Select an input directory inside the API case folder')
                params['root']=str(base)
        jid = uuid4().hex
        future = Future()
        with self.lock:
            if not self.running:
                raise ValueError('The document API has stopped.')
            if len(self.jobs) >= MAX_JOBS:
                old = next((k for k,j in self.jobs.items() if j['future'].done()),None)
                if not old:
                    raise ValueError(f'{MAX_JOBS} commands are unfinished. Wait for one to end, then send this again.')
                del self.jobs[old]
            self.jobs[jid] = dict(operation=op,future=future,commands=commands,step=Step(op),show_seconds=show_seconds,
                                  created=time.time())
            if op=='workspace.plot_editor.control.run' and params.get('control')==PLOT:
                self.jobs[jid]['plot_request']=PlotRequest()
            self.record_event(jid,'queued')
        self.pending.put((jid,op,params,future))
        return jid,future

    def drain(self):
        end = time.monotonic()+DRAIN_SECONDS
        for index in range(10):
            if index and time.monotonic() > end:
                break
            try:
                request = self.pending.get_nowait()
            except Empty:
                break
            self.dispatch(request)

    def dispatch(self,request):
        jid,op,params,future = request
        if not self.running or not future.set_running_or_notify_cancel():
            return
        with self.lock:
            job=self.jobs[jid]
            self.record_event(jid,'running')
            plot=job.get('plot_request')
            step=None if plot else job['step']
            owner=self.owner(job)
            commands=job.pop('commands',self.commands)
        before=None
        active=ACTIVE.set(step)
        # The task that a command starts copies this, so each call keeps its own time.
        from su2flow_ui.view.main_window.show_steps.controller import CALL_SECONDS
        own_time=CALL_SECONDS.set(job.get('show_seconds'))
        try:
            if op != 'window.project.status' and commands is not self.commands:
                raise ValueError('The project changed after this command was sent. Send it again.')
            if op not in ('window.project.status','mesh.import.cancel') and QApplication.activeModalWidget() is not None:
                raise ValueError(self._loading() or 'Close the active dialog first')
            before=snapshot(self.commands,op)
            if step:
                step.begin()
            result = self._start(op,params)
            if asyncio.iscoroutine(result):
                async def complete():
                    token=CURRENT.set(plot)
                    try:
                        if step:
                            step.entered=True
                        value=await result
                        size=await asyncio.to_thread(size_of,value) if large(value) else size_of(value)
                        if owner.close():
                            raise asyncio.CancelledError
                    except (Exception,asyncio.CancelledError) as exc:
                        if owner.close():
                            self.finish_cancel(jid,future,before)
                            return
                        # A running command can be interrupted by Qt shutdown. Do not
                        # propagate an asyncio BaseException into a synchronous HTTP thread.
                        if isinstance(exc, asyncio.CancelledError):
                            exc = ValueError('The running command was interrupted.')
                        self.finish_failure(jid,future,exc,params,before)
                    else:
                        self.finish_success(jid,future,value,size)
                    finally:
                        CURRENT.reset(token)
                task=asyncio.ensure_future(complete())
                with self.lock:
                    job['task']=task
                if step:
                    step.attach(task)
                return
            size=size_of(result)
        except (Exception,asyncio.CancelledError) as exc:
            if owner.close():
                self.finish_cancel(jid,future,before)
                return
            self.finish_failure(jid,future,exc,params,before)
        else:
            owner.close()
            self.finish_success(jid,future,result,size)
        finally:
            ACTIVE.reset(active)
            CALL_SECONDS.reset(own_time)

    def _loading(self):
        """The dialog on screen is the one of a project that is being read. Say that instead."""
        from .show_steps_su2 import loading_reason
        return loading_reason(self.commands)

    def _start(self,op,params):
        if op in STRICT:
            refuse_types(self.commands,op,params)
        if op in FILE_READS:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                pass                    # no event loop: read here
            else:
                # Tables of a finished or running job. No widget is touched, so a long read
                # leaves the window free. The wrapper of Show steps reads widgets: go past it.
                direct=getattr(self.commands,'unshown',self.commands)
                return asyncio.to_thread(direct.execute,op,**params)
        run=getattr(getattr(self.commands,'w',None),'su2_job',None)
        first=getattr(run,'auto',None)
        if op not in WHILE_LOADING and first is not None and not first.done():
            return self._after(run,op,params)
        return self.commands.execute(op,**params)

    async def _after(self,run,op,params):
        """The result of the run that has just ended is being loaded. The command waits for it."""
        await run.auto_loaded()
        value=self.commands.execute(op,**params)
        return await value if asyncio.iscoroutine(value) else value

    def finish_success(self,jid,future,value,size):
        with self.lock:
            self.jobs[jid]['size']=size
            self.record_event(jid,'completed')
            future.set_result(value)
            self._trim(jid)

    def finish_failure(self,jid,future,exc,params,before):
        exc=clearer(self.commands,self.jobs[jid]['operation'],params,exc)
        exc._su2_state=report(before,self.commands)
        with self.lock:
            self.jobs[jid]['diagnostics'] = explain(exc, params)
            self.record_event(jid,'failed')
            future.set_exception(exc)

    def finish_cancel(self,jid,future,before):
        # A running concurrent Future cannot transition back to queued.
        # Wake blocking HTTP callers with the same 409 as a queued cancel.
        with self.lock:
            job=self.jobs[jid]
            exc=CancelledError('Plot canceled.' if 'plot_request' in job else 'Command cancelled.')
            exc._su2_state=report(before,self.commands)
            self.record_event(jid,'cancelled')
            job['cancelled']=True
            future.set_exception(exc)

    def job(self,jid,cancel=False):
        with self.lock:
            job = self.jobs.get(jid)
            if job is None:
                raise NotFound(f'There is no job {jid}. The {MAX_JOBS} latest are kept, and fewer when '
                               'their results are large.')
            f = job['future']
            if cancel and not f.done() and not self.owner(job).cancelled:
                if f.cancel():
                    self.record_event(jid,'cancelled')
                elif self.owner(job).cancel():
                    self.record_event(jid,'cancelling')
                else:
                    raise ValueError('Already running. This command cannot be interrupted safely. Read the '
                                     'job to see how it ends.')
            result = self._row(jid,job)
            del result['id']
            if f.done() and not f.cancelled():
                exc = f.exception()
                if result['status'] == 'failed':
                    result['diagnostics'] = job['diagnostics']
                if exc is None:
                    result['result'] = f.result()
                elif getattr(exc,'_su2_state',None):
                    result['state'] = exc._su2_state
            return result


class Core(Bridge):
    """The same commands and jobs without an HTTP address of its own."""
    LISTEN = False


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option would let another program bind the same port.
    allow_reuse_address = sys.platform != 'win32'

    def __init__(self,*args):
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*args)

    def process_request(self,request,client_address):
        if not self.slots.acquire(blocking=False):
            self.busy(request)
            return
        try:
            super().process_request(request,client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,client_address):
        try:
            super().process_request_thread(request,client_address)
        finally:
            self.slots.release()

    def busy(self,request):
        data = dumps(dict(error=f'{MAX_CONNECTIONS} connections are open. Close one, then try again.'))
        try:
            request.settimeout(0.2)
            request.recv(65536)
            request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Type: application/json; charset=utf-8'
                            b'\r\nConnection: close\r\nContent-Length: %d\r\n\r\n' % len(data)+data)
        except OSError:
            pass
        self.shutdown_request(request)

    def handle_error(self,request,client_address):
        """A client that went away is no error of the application."""
        if not isinstance(sys.exc_info()[1],OSError):
            super().handle_error(request,client_address)


class HeaderLines:
    """Remember the last line: http.client accepts headers that a lost connection cut short."""
    def __init__(self,stream):
        self.stream = stream
        self.last = b''

    def readline(self,*args):
        self.last = self.stream.readline(*args)
        return self.last

    def __getattr__(self,name):
        return getattr(self.stream,name)


SHOW_HEADER = 'X-Show-Steps-Seconds'


def call_seconds(headers):
    """The show time that this one call asks for, or None: then the person's setting applies."""
    given = headers.get_all(SHOW_HEADER) if hasattr(headers,'get_all') else headers.getlist(SHOW_HEADER)
    if not given:
        return None
    text = given[0].strip()
    if len(given)>1 or not re.fullmatch(r'[0-9]{1,2}(\.[0-9]+)?',text) or float(text)>10:
        raise ValueError(f'{SHOW_HEADER} takes one number from 0 to 10, in seconds. Nothing was done.')
    return float(text)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)
        self.rfile = HeaderLines(self.rfile)
        self.deadline = threading.Timer(REQUEST_SECONDS,self.expire)
        self.deadline.daemon = True
        self.deadline.start()

    # A request that is still arriving has not been read to its end.
    unread = False
    expired = False

    def expire(self):
        self.expired = True
        try:
            self.connection.shutdown(socket.SHUT_RD)
        except OSError:
            pass

    def finish(self):
        self.deadline.cancel()
        try:
            super().finish()
        except OSError:
            pass                        # the client left

    def parse_request(self):
        if not super().parse_request():
            return False
        self.unread = True
        if self.expired or self.rfile.last not in (b'\r\n',b'\n'):
            self.close_connection = True
            return False                # never act on part of a request
        return True

    def send_error(self,code,message=None,explain=None):
        """Protocol refusals as JSON, like every other answer."""
        self.unread = True
        self.reply(int(code),dict(error=message or self.responses.get(code,('Refused',))[0]))
        self.linger()

    def linger(self):
        """Read what the client still sends. Closing at once would reset the connection and lose the answer."""
        if not self.unread:
            return
        self.unread = False
        end, left = time.monotonic()+2, 8*2**20
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(0.5)
            while left > 0 and time.monotonic() < end:
                data = self.connection.recv(65536)
                if not data:
                    break
                left -= len(data)
        except OSError:
            pass

    def gone(self):
        """True when the client closed the connection."""
        try:
            if not select.select([self.connection],[],[],0)[0]:
                return False
            return self.connection.recv(1,socket.MSG_PEEK) == b''
        except (OSError,ValueError):
            return True

    def log_message(self,*args):
        pass

    def reply(self,status,obj,headers=None):
        data = list(encoded(obj))
        try:
            self.send_response(status)
            self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Content-Length',str(sum(map(len,data))))
            self.send_header('Cache-Control','no-store')
            for name,value in (headers or {}).items():
                self.send_header(name,value)
            self.end_headers()
            for part in data:
                self.wfile.write(part)
        except OSError:
            self.close_connection = True        # the client left. The job keeps its result.

    def body(self):
        """The JSON object of the request, or None after a refusal was sent."""
        if self.headers.get('Transfer-Encoding'):
            raise ValueError('Use Content-Length')
        lengths = self.headers.get_all('Content-Length') if hasattr(self.headers,'get_all') else None
        length = (lengths or ['0'])[0].strip()
        if len(set(lengths or ())) > 1 or not (length.isascii() and length.isdigit()):
            raise ValueError('Content-Length must be one whole number of bytes.')
        if len(length) > 12 or int(length) > MAX_BODY:
            self.reply(413,dict(error=f'Send at most {MAX_BODY} bytes in one request.'))
            return None
        length = int(length)
        if length and self.command=='GET':
            raise ValueError('Unexpected request body')     # {} too: the length counts, not the value
        try:
            data = self.rfile.read(length) if length else b''
        except OSError:
            data = b''
        if len(data) != length:
            self.unread = False
            self.reply(408,dict(error=f'The request ended or stalled before its {length} bytes arrived. '
                                      'Nothing was run.'))
            return None
        self.unread = False
        if not data:
            return {}
        try:
            value = json.loads(data.decode('utf-8-sig'),parse_constant=not_json)
        except RecursionError:
            raise ValueError('The JSON body is nested too deeply.') from None
        except UnicodeDecodeError:
            raise ValueError('The body must be JSON in UTF-8.') from None
        except json.JSONDecodeError as exc:
            raise ValueError(f'The body is not valid JSON: {exc}') from None
        if not isinstance(value,dict):
            raise ValueError('Expected a JSON object')
        return value

    def events(self,bridge,query,trust,given):
        names = dict(after=(0,2**53),limit=(1,500),wait=(0,EVENT_WAIT))
        values = {}
        for name,value in parse_qsl(query,keep_blank_values=True):
            if name not in names or name in values:
                raise ValueError('Use after, limit and wait once each.')
            low,high = names[name]
            if not (value.isascii() and value.isdigit() and len(value) < 17 and low <= int(value) <= high):
                raise ValueError(f'{name} must be a whole number from {low} to {high}.')
            values[name] = int(value)
        if not values.get('wait'):
            return self.reply(200,bridge.read_events(**values))
        if not bridge.waiters.acquire(blocking=False):
            return self.reply(429,dict(error=f'{MAX_WAITERS} clients already wait for events. Ask without wait.'))
        try:
            found = bridge.read_events(**values,gone=self.gone)
        finally:
            bridge.waiters.release()
        if found and found['events'] and not trust.session_valid(given,touch=False):   # it ended during the wait
            from su2flow_ui.local_api import client_trust
            return self.reply(*client_trust.refusal(None,None,given))
        if found is not None:
            self.reply(200,found)

    def finished(self,bridge,jid,future):
        """Wait for the command. Returns False when it goes on as a job or the client left."""
        end = time.monotonic()+WAIT
        while True:
            left = end-time.monotonic()
            try:
                self.value = future.result(timeout=max(0,min(left,0.5)))
                return True
            except TimeoutError:
                # Future.result also re-raises a timeout from the command itself.
                if future.done():
                    self.value = future.result()
                    return True
            if left <= 0:
                self.reply(202,dict(job=jid))
                return False
            if self.gone():
                # Nobody waits for the answer, and the client may send the command again.
                # One that has started goes on, and its job keeps the result.
                with bridge.lock:
                    if future.cancel():
                        bridge.record_event(jid,'cancelled')
                self.close_connection = True
                return False

    def route(self):
        bridge = self.server.bridge
        method = self.command
        if self.headers.get('Host') not in (f'127.0.0.1:{bridge.port}',f'localhost:{bridge.port}') or 'Origin' in self.headers:
            return self.reply(403,{'error':'Use the local API directly'})
        if method=='GET' and self.path=='/v1/health':
            if self.body() is None:
                return
            return self.reply(200,dict(version=1,ready=bridge.running,application='SU2Flow'))
        from su2flow_ui.local_api import client_trust
        trust = bridge.trust
        given = client_trust.bearer_token(self.headers.get('Authorization'))
        pairing = self.path=='/v1/handshake' and method in ('GET','POST')
        refused = client_trust.refusal(trust,bridge.token,given,handshake=pairing)
        if refused is not None:
            return self.reply(*refused)
        body = self.body()
        if body is None:
            return
        if self.path=='/v1/handshake':
            return self.handshake(client_trust,trust,given,body)
        if hasattr(self,'deadline'):
            self.deadline.cancel()
            self.connection.settimeout(60)          # for the answer
        address = urlsplit(self.path)
        parts = self.path.strip('/').split('/')
        if len(parts)<2 or parts[0]!='v1':
            raise NotFound(f'There is no address {method} {address.path}.')
        if method=='GET' and self.path=='/v1/catalogue':
            op = 'catalogue.get'
        elif method=='GET' and address.path=='/v1/events':
            return self.events(bridge,address.query,trust,given)
        elif method=='GET' and self.path=='/v1/jobs':
            return self.reply(200,dict(jobs=bridge.list_jobs()))
        elif len(parts)==3 and parts[1]=='fields' and method in ('GET','PUT'):
            op = 'fields.get' if method=='GET' else 'fields.set'
            body['key'] = parts[2]
        elif len(parts)==3 and parts[1]=='ops' and method=='POST':
            op = parts[2]
        elif len(parts)==3 and parts[1]=='jobs' and method in ('GET','DELETE'):
            return self.reply(200,bridge.job(parts[2],method=='DELETE'))
        else:
            raise NotFound(f'There is no address {method} {address.path}.')
        self.params = body
        jid,future = bridge.enqueue(op,body,call_seconds(self.headers))
        self.job_id = jid
        if self.headers.get('Prefer')!='respond-async':
            if self.finished(bridge,jid,future):
                self.reply(200,dict(job=jid,result=self.value))
            return
        self.reply(202,dict(job=jid))

    def handshake(self,client_trust,trust,given,body):
        """The routes of su2flow_ui.local_api.handshake, with the same answers."""
        ok = client_trust.envelope.ok
        if self.command=='GET':
            return self.reply(200,ok('handshake',trust.challenge()))
        if self.command=='POST':
            return self.reply(*client_trust.answer_handshake(trust,body))
        if self.command=='DELETE':
            trust.end_session(given)
            return self.reply(200,ok('handshake',dict(ended=True)))
        raise NotFound(f'There is no address {self.command} {self.path}.')

    def refused(self, status, exc):
        result = dict(error=text(exc),diagnostics=explain(exc,getattr(self,'params',None)))
        if hasattr(self,'job_id'):
            result['job'] = self.job_id
        if getattr(exc,'_su2_state',None):
            result['state'] = exc._su2_state
        self.reply(status,result)

    def request_api(self):
        try:
            self.route()
        except CancelledError as exc:
            result = dict(job=self.job_id, status='cancelled', error=str(exc) or 'Queued command cancelled.')
            if getattr(exc,'_su2_state',None):
                result['state'] = exc._su2_state
            self.reply(409,result)
        except KeyError as exc:
            self.refused(404,exc)
        except PermissionError as exc:
            self.refused(403,exc)
        except (ValueError,TypeError,OSError,IndexError) as exc:
            self.refused(400,exc)
        except Exception as exc:
            self.refused(500,exc)
        finally:
            self.linger()

    do_GET = do_PUT = do_POST = do_DELETE = request_api

