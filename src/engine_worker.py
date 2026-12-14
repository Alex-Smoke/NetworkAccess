from PySide6.QtCore import QThread, Signal


class EngineWorker(QThread):
    completed = Signal(str, bool, str)

    def __init__(self, engine, action, parent=None):
        super().__init__(parent)

        self.engine = engine
        self.action = action

    def run(self):
        try:
            if self.action == "start":
                success = self.engine.start()

            elif self.action == "stop":
                success = self.engine.stop()

            else:
                raise ValueError("Unknown action")

            error = ""

            if not success:
                error = str(self.engine.last_error or "Operation failed")

            self.completed.emit(self.action, bool(success), error)

        except Exception as error:
            self.completed.emit(self.action, False, str(error))
