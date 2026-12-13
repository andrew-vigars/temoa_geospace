"""Cancel a desktop workflow and its child processes without blocking Tk."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading


class WorkflowProcess:
    """Own one desktop worker subprocess and cancellation of its descendants.

    The UI launches work through ``popen`` and checks the thread-safe
    ``cancelled`` event. ``cancel`` schedules tree termination on a background
    thread so the Tk event loop remains responsive. A cancelled instance cannot
    be reused for a new launch; create another instance for the next operation.
    Windows processes are hidden, while POSIX children get their own session.
    """
    def __init__(self):
        """Initialize an unset cancellation event, process lock and empty child slot."""
        self.cancelled = threading.Event()
        self._lock = threading.Lock()
        self.process = None

    def popen(self, command, **kwargs):
        """Launch and retain a subprocess with platform-specific cancellation support.

        ``command`` and keyword arguments otherwise follow ``subprocess.Popen``.
        Return its process handle; callers own pipe consumption and waiting.
        Launch after cancellation raises ``RuntimeError``. No shell is introduced
        by this wrapper, and platform creation/session flags are set here.
        """
        with self._lock:
            if self.cancelled.is_set():
                raise RuntimeError('Operation cancelled before launch.')
            if sys.platform == 'win32':
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            else:
                kwargs['start_new_session'] = True
            self.process = subprocess.Popen(command, **kwargs)
            return self.process

    def cancel(self):
        """Mark cancellation once and schedule process-tree termination without waiting.

        Repeated calls are harmless. The caller must still drain worker messages
        and wait for completion before destroying UI state or starting replacement
        work. This method may also be called before a process has been launched.
        """
        if self.cancelled.is_set():
            return
        self.cancelled.set()
        threading.Thread(target=self.stop_tree, daemon=True).start()

    def stop_tree(self):
        """Terminate the owned process tree from a cancellation or cleanup worker.

        Read the current child under a lock. Windows uses ``taskkill /T /F`` with a
        parent-kill fallback; POSIX sends SIGKILL to the created process group.
        A missing/already-exited process is tolerated where handled. This may block
        briefly and is not intended to run directly in the Tk event loop.
        """
        with self._lock:
            process = self.process
        if process is None:
            return
        if sys.platform == 'win32':
            result = subprocess.run(
                ['taskkill', '/PID', str(process.pid), '/T', '/F'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode and process.poll() is None:
                process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
