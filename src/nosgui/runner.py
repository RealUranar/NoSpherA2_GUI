import codecs, json, os, sys
from pathlib import Path
from PySide6 import QtCore


class Runner(QtCore.QObject):
    """One NoSpherA2 job in a worker process; streams the -out log, Cancel kills the worker."""
    output = QtCore.Signal(str)
    done = QtCore.Signal(int, bool)  # exit code, crashed or killed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = QtCore.QProcess(self)
        self.proc.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(
            lambda: self.output.emit(bytes(self.proc.readAllStandardOutput()).decode(errors="replace")))
        self.proc.finished.connect(self._finished)
        self.timer = QtCore.QTimer(self, interval=300, timeout=self._poll)

    def running(self):
        return self.proc.state() != QtCore.QProcess.NotRunning

    def start(self, dll, cwd, argv):
        """Raises ValueError for an -out without a file name, before anything starts."""
        if "-out" in argv:
            i = argv.index("-out")
            if i + 1 >= len(argv) or argv[i + 1].startswith("-"):
                raise ValueError("-out needs a file name")
            self.log = Path(cwd, argv[i + 1])
        else:
            self.log = Path(cwd, "NoSpherA2.log")
            argv = [*argv, "-out", str(self.log)]
        # the previous run's log stays until NoSpherA2 rewrites it; stream only once it has changed
        self.old = self._stamp()
        self.pos, self.decoder = 0, codecs.getincrementaldecoder("utf-8")(errors="replace")
        self.proc.setWorkingDirectory(str(cwd))
        exe = Path(sys.executable)
        if exe.name.lower() == "pythonw.exe":  # the worker needs real stdout for NoSpherA2's errors
            exe = exe.with_name("python.exe")
        self.proc.start(str(exe), ["-m", "nosgui.worker"])
        self.proc.write(json.dumps({"dll": str(dll), "cwd": str(cwd), "argv": argv}).encode())
        self.proc.closeWriteChannel()
        self.timer.start()

    def cancel(self):
        self.proc.kill()

    def _stamp(self):
        try:
            s = os.stat(self.log)
            return s.st_mtime_ns, s.st_size
        except OSError:
            return None

    def _poll(self):
        if self.old is not None:
            if self._stamp() in (self.old, None):
                return
            self.old = None
        try:
            with open(self.log, "rb") as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return
        self.pos += len(data)
        if text := self.decoder.decode(data):
            self.output.emit(text)

    def _finished(self, code, status):
        self.timer.stop()
        self._poll()
        self.done.emit(code, status != QtCore.QProcess.NormalExit)
