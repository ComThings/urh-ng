import locale
import os
import time

from PyQt6.QtCore import QSignalBlocker, Qt, pyqtSlot
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QDialog

from urh import settings
from urh.ui.ui_signal_details import Ui_SignalDetails
from urh.util.Formatter import Formatter


class SignalDetailsDialog(QDialog):
    def __init__(self, signal, parent=None, set_sample_rate=None):
        super().__init__(parent)
        self.signal = signal
        self.set_sample_rate = set_sample_rate
        self.ui = Ui_SignalDetails()
        self.ui.setupUi(self)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowFlags(Qt.WindowType.Window)

        file = self.signal.filename

        self.ui.lblName.setText(self.signal.name)

        if os.path.isfile(file):
            self.ui.lblFile.setText(file)
            self.ui.lblFileSize.setText(
                locale.format_string("%.2fMB", os.path.getsize(file) / (1024**2))
            )
            self.ui.lFileCreated.setText(time.ctime(os.path.getctime(file)))
        else:
            self.ui.lblFile.setText(self.tr("signal file not found"))
            self.ui.lblFileSize.setText("-")
            self.ui.lFileCreated.setText("-")

        self.ui.lblSamplesTotal.setText(
            "{0:n}".format(self.signal.num_samples).replace(",", " ")
        )
        self.ui.dsb_sample_rate.setValue(self.signal.sample_rate)
        self.set_duration()

        self.ui.dsb_sample_rate.valueChanged.connect(
            self.on_dsb_sample_rate_value_changed
        )
        self.signal.sample_rate_changed.connect(self.on_signal_sample_rate_changed)
        self.restoreGeometry(
            settings.read("{}/geometry".format(self.__class__.__name__), type=bytes)
        )

    def closeEvent(self, event: QCloseEvent):
        settings.write(
            "{}/geometry".format(self.__class__.__name__), self.saveGeometry()
        )
        super().closeEvent(event)

    @pyqtSlot(float)
    def on_dsb_sample_rate_value_changed(self, value: float):
        if self.set_sample_rate is None:
            self.signal.sample_rate = value
        else:
            self.set_sample_rate(value)

    @pyqtSlot(float)
    def on_signal_sample_rate_changed(self, value):
        # Reflect linked edits and undo without treating them as new input.
        with QSignalBlocker(self.ui.dsb_sample_rate):
            self.ui.dsb_sample_rate.setValue(value)
        self.set_duration()

    def set_duration(self):
        dur = self.signal.num_samples / self.signal.sample_rate
        self.ui.lDuration.setText(Formatter.science_time(dur))
