"""Executa trabalho bloqueante fora do Qt e entrega o resultado na thread da tela."""

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QTimer

_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="TranscreveAI")


class Tasks(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.jobs = []
        self.timer = QTimer(self)
        self.timer.setInterval(35)
        self.timer.timeout.connect(self._poll)

    def submit(self, action, done, failed):
        self.jobs.append((_POOL.submit(action), done, failed))
        self.timer.start()

    def abandon(self):
        """Esquece os retornos pendentes. A tarefa em si termina na thread dela."""
        self.jobs.clear()
        self.timer.stop()

    def _poll(self):
        for job in self.jobs.copy():
            future, done, failed = job
            if not future.done():
                continue
            self.jobs.remove(job)
            if future.exception():
                failed(future.exception())
            else:
                done(future.result())
        if not self.jobs:
            self.timer.stop()
