#!/usr/bin/env python3
import subprocess
import sys
import urllib.request
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget

DATAAXIS_DIR = str(Path(__file__).resolve().parent)


def frontend_up() -> bool:
    try:
        urllib.request.urlopen("http://localhost:5173", timeout=1)
        return True
    except Exception:
        return False


class Worker(QThread):
    done = Signal(str)

    def __init__(self, script):
        super().__init__()
        self.script = script

    def run(self):
        subprocess.run([self.script], cwd=DATAAXIS_DIR)
        self.done.emit(self.script)


class Panel(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DataAxis")
        self.setFixedSize(280, 200)

        self.status = QLabel()
        self.btn_start = QPushButton("Iniciar")
        self.btn_stop = QPushButton("Apagar")
        self.btn_open = QPushButton("Abrir panel web")

        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.btn_start)
        layout.addWidget(self.btn_stop)
        layout.addWidget(self.btn_open)

        self.btn_start.clicked.connect(self.start)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_open.clicked.connect(self.open_web)

        self.refresh_status()

    def refresh_status(self):
        up = frontend_up()
        self.status.setText("Estado: ENCENDIDO" if up else "Estado: APAGADO")
        self.btn_start.setEnabled(not up)
        self.btn_stop.setEnabled(up)
        self.btn_open.setEnabled(up)

    def set_busy(self, msg):
        self.status.setText(msg)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_open.setEnabled(False)

    def open_web(self):
        subprocess.Popen(["xdg-open", "http://localhost:5173"])

    def start(self):
        self.set_busy("Iniciando...")
        self.worker = Worker(f"{DATAAXIS_DIR}/launch.sh")
        self.worker.done.connect(lambda _: self.refresh_status())
        self.worker.start()

    def stop(self):
        self.set_busy("Apagando...")
        self.worker = Worker(f"{DATAAXIS_DIR}/stop.sh")
        self.worker.done.connect(lambda _: self.refresh_status())
        self.worker.start()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    panel = Panel()
    panel.show()
    panel.raise_()
    panel.activateWindow()
    sys.exit(app.exec())
