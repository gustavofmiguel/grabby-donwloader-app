"""Bound image decoding to a disposable process. This is not an OS sandbox."""
import json
import multiprocessing
import time
import psutil

MAX_MEMORY = 768 * 1024 * 1024
TIMEOUT = 120
MAX_MESSAGE = 2 * 1024 * 1024



def _windows_memory_limit():
    """Hard per-process committed-memory limit, before importing image decoders."""
    import os
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes
    class Basic(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_longlong), ('job_time', ctypes.c_longlong),
                    ('flags', wintypes.DWORD), ('min_working_set', ctypes.c_size_t),
                    ('max_working_set', ctypes.c_size_t), ('active_processes', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD),
                    ('scheduling', wintypes.DWORD)]
    class IO(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in
                    ('read_ops', 'write_ops', 'other_ops', 'read_bytes', 'write_bytes', 'other_bytes')]
    class Extended(ctypes.Structure):
        _fields_ = [('basic', Basic), ('io', IO), ('process_memory', ctypes.c_size_t),
                    ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t),
                    ('peak_job', ctypes.c_size_t)]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = Extended()
    info.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    info.process_memory = MAX_MEMORY
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    return kernel, job


def _worker(connection, operation, args):
    memory_job = None
    def send(kind, value):
        # Do not unpickle results from a process handling untrusted image bytes.
        connection.send_bytes(json.dumps([kind, value]).encode('utf-8'))
    try:
        memory_job = _windows_memory_limit()
        from . import images
        if operation == 'inspect':
            from pathlib import Path
            result = images._inspect_image(Path(args[0]))
        elif operation == 'process':
            result = images._process(*args, lambda n: send('progress', n), lambda: None)
        else:
            raise ValueError('Operação de imagem inválida.')
        send('result', result)
    except Exception as exc:
        send('error', str(exc)[:2000])
    finally:
        connection.close()
        if memory_job:
            memory_job[0].CloseHandle(memory_job[1])


def execute(operation, args, progress=lambda n: None, cancelled=lambda: None):
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe(duplex=False)
    worker = context.Process(target=_worker, args=(child, operation, args), daemon=True)
    worker.start()
    child.close()
    started = time.monotonic()
    try:
        process = psutil.Process(worker.pid)
        while True:
            cancelled()
            if time.monotonic() - started > TIMEOUT:
                raise ValueError('A imagem excedeu o tempo de processamento permitido (120 segundos).')
            try:
                if process.memory_info().rss > MAX_MEMORY:
                    raise ValueError('A imagem excedeu o limite de memória (768 MB).')
            except psutil.NoSuchProcess:
                pass
            if parent.poll(.05):
                try:
                    kind, value = json.loads(parent.recv_bytes(MAX_MESSAGE))
                except EOFError:
                    raise ValueError('O processamento da imagem foi interrompido.') from None
                if kind == 'result':
                    cancelled()
                    return value
                if kind == 'error':
                    raise ValueError(value)
                if kind == 'progress':
                    progress(max(0, min(99, float(value))))
            elif not worker.is_alive():
                raise ValueError('O processo de imagem terminou sem retornar um resultado.')
    finally:
        if worker.is_alive():
            worker.terminate()
        worker.join(5)
        if worker.is_alive():
            worker.kill()
            worker.join()
        parent.close()
        worker.close()
