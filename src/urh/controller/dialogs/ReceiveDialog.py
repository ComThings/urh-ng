from pathlib import Path

import numpy as np
from PyQt6.QtCore import Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from urh.controller.dialogs.DualSDRDialog import DualSDRDialog
from urh.dev.VirtualDevice import Mode, VirtualDevice
from urh.ui.painting.LiveSceneManager import LiveSceneManager
from urh.ui.views.LiveGraphicView import LiveGraphicView
from urh.util import FileOperator
from urh.util.Formatter import Formatter
from datetime import datetime
from urh.signalprocessing.RecordedFile import RecordedFile


class ReceiveDialog(DualSDRDialog):
    files_recorded = pyqtSignal(list)

    def __init__(self, project_manager, parent=None, testing_mode=False):
        try:
            super().__init__(
                project_manager, is_tx=False, parent=parent, testing_mode=testing_mode
            )
        except ValueError:
            return

        self.graphics_view = self.ui.graphicsViewReceive
        self.ui.stackedWidget.setCurrentWidget(self.ui.page_receive)
        self.hide_send_ui_items()
        self.already_saved = True
        self.recorded_files = []
        self.pair_recording = None
        self.last_capture_dual = False

        self.setWindowTitle("Record Signal")
        self.setWindowIcon(QIcon.fromTheme("media-record"))

        # set really in on_device_started
        self.scene_manager = None  # type: LiveSceneManager
        self.init_dual_sdr(project_manager, Mode.receive)
        self.init_dual_waveforms()
        self.pin_capture_buttons()
        self.create_connects()
        self.device_settings_widget.update_for_new_device(overwrite_settings=False)

    def create_connects(self):
        super().create_connects()
        self.ui.btnSave.clicked.connect(self.on_save_clicked)

    def save_before_close(self):
        has_recording = (
            self.pair_recording is not None
            if self.last_capture_dual
            else self.device.current_index > 0
        )
        if not self.already_saved and has_recording:
            reply = QMessageBox.question(
                self,
                self.tr("Save data?"),
                self.tr("Do you want to save the data you have captured so far?"),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Abort,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self.on_save_clicked()
                if not self.already_saved:
                    return False
            elif reply == QMessageBox.StandardButton.Abort:
                return False

        self.files_recorded.emit(self.recorded_files)
        return True

    def update_view(self):
        if super().update_view():
            self.draw_waveform(self.device, self.scene_manager, self.graphics_view)
        if (
            self.dual_capture.isChecked()
            and self.second_device.current_index > 0
            and self.second_scene.plot_data.size
        ):
            self.draw_waveform(self.second_device, self.second_scene, self.second_view)

    @staticmethod
    def draw_waveform(device, scene_manager, view):
        """Draw the samples currently available from one receiver."""
        scene_manager.end = device.current_index
        scene_manager.init_scene()
        scene_manager.show_full_scene()
        view.update()

    def init_dual_waveforms(self):
        """Create the shared settings-and-waveform grid and SDR 2's live scene."""
        self.waveform_grid = QWidget(self.ui.scrollAreaWidgetContents_2)
        grid = QGridLayout(self.waveform_grid)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 2)

        self.first_group = QGroupBox(self.tr("SDR 1"), self.waveform_grid)
        QVBoxLayout(self.first_group)
        grid.addWidget(self.first_group, 0, 0)
        self.second_view = LiveGraphicView(self.waveform_grid)
        self.second_view.setMinimumHeight(180)
        self.second_view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.second_scene = LiveSceneManager(np.empty(0, dtype=np.int8), self)
        self.second_view.scene_manager = self.second_scene
        self.second_view.setScene(self.second_scene.scene)
        grid.addWidget(self.second_view, 1, 1)
        self.waveform_grid.hide()
        self.ui.scrollAreaWidgetContents_2.layout().insertWidget(3, self.waveform_grid)

    def pin_capture_buttons(self):
        """Keep the capture buttons outside the settings and waveform scroll area."""
        buttons = QHBoxLayout()
        # Reuse the generated buttons so their shortcuts, state, and slots follow
        # the same capture lifecycle in either layout.
        for button in (self.ui.btnStart, self.ui.btnStop, self.ui.btnSave, self.ui.btnClear):
            buttons.addWidget(button)
        self.close_button = QToolButton(self)
        self.close_button.setText(self.tr("Close"))
        self.close_button.setIcon(QIcon.fromTheme("window-close"))
        self.close_button.setIconSize(self.ui.btnClear.iconSize())
        self.close_button.setToolButtonStyle(self.ui.btnClear.toolButtonStyle())
        self.close_button.setMinimumSize(self.ui.btnClear.minimumSize())
        # Use the normal close event so active and unsaved captures are handled.
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)
        buttons.addStretch(1)
        self.ui.verticalLayout.insertLayout(0, buttons)

    def on_dual_capture_toggled(self, checked):
        """Move the existing settings and primary plot between the two layouts."""
        super().on_dual_capture_toggled(checked)
        left = self.ui.scrollAreaWidgetContents_2.layout()
        if checked:
            self.single_splitter_sizes = self.ui.splitter.sizes()
            self.single_plot_pane_width = self.ui.layoutWidget.maximumWidth()
            # Use one scroll area for each settings/plot row so their positions
            # stay aligned while scrolling the two radios.
            self.first_group.layout().addWidget(self.device_settings_widget)
            grid = self.waveform_grid.layout()
            grid.addWidget(self.second_group, 1, 0)
            grid.addWidget(self.graphics_view, 0, 1)
            left.insertWidget(1, self.waveform_grid)
            self.waveform_grid.show()
            self.ui.stackedWidget.hide()
            self.ui.layoutWidget.setMaximumWidth(self.ui.layoutWidget.sizeHint().width())
        else:
            left.insertWidget(0, self.device_settings_widget)
            left.insertWidget(2, self.second_group)
            self.ui.page_receive.layout().addWidget(self.graphics_view)
            self.waveform_grid.hide()
            self.ui.stackedWidget.show()
            self.ui.layoutWidget.setMaximumWidth(self.single_plot_pane_width)
            self.ui.splitter.setSizes(self.single_splitter_sizes)
        self.device_settings_widget.show()
        self.graphics_view.show()
        self.second_group.setVisible(checked)

    def on_slider_y_scale_value_changed(self, new_value):
        self.second_view.scale(1, new_value / self.current_y_slider_value)
        self.second_view.centerOn(0, 0)
        super().on_slider_y_scale_value_changed(new_value)

    def _eliminate_graphic_view(self):
        self.second_scene.eliminate()
        self.second_view.eliminate()
        super()._eliminate_graphic_view()

    def init_device(self):
        self.device = VirtualDevice(
            self.backend_handler,
            self.selected_device_name,
            Mode.receive,
            device_ip="192.168.10.2",
            parent=self,
        )
        self._create_device_connects()
        self.update_dual_option()
        self.scene_manager = LiveSceneManager(
            np.array([], dtype=self.device.data_type), parent=self
        )

    @pyqtSlot()
    def on_start_clicked(self):
        super().on_start_clicked()
        if self.last_capture_dual and not self.dual_capture.isChecked():
            self.device.free_data()
            self.device.current_index = 0
        self.start_receivers()

    @pyqtSlot()
    def on_device_started(self):
        self.scene_manager.plot_data = (
            self.device.data.real if self.device.data is not None else None
        )

        super().on_device_started()

        self.pair_recording = None
        self.last_capture_dual = self.capture_barrier is not None
        self.second_scene.clear_path()
        self.second_scene.end = 0
        self.already_saved = False
        self.ui.btnStart.setEnabled(False)
        self.ui.btnClear.setEnabled(not self.last_capture_dual)
        self.set_device_ui_items_enabled(False)
        if self.last_capture_dual:
            self.second_scene.plot_data = self.second_device.data.real
            self.second_view.capturing_data = True
            self.second_settings.setEnabled(False)
        else:
            self.second_scene.plot_data = np.empty(0, dtype=np.int8)

    def on_device_stopped(self):
        dual_running = self.capture_barrier is not None
        super().on_device_stopped()
        self.ui.btnClear.setEnabled(True)
        if dual_running:
            self.second_view.capturing_data = False
            self.second_settings.setEnabled(True)
            self.prepare_pair_recording()
        if self.last_capture_dual:
            self.ui.btnSave.setEnabled(self.pair_recording is not None)

    def prepare_pair_recording(self):
        """Keep both captures at the shorter nominal duration for the next Save."""
        devices = (self.device, self.second_device)
        if not all(device.current_index > 0 for device in devices):
            return
        # Use the shorter nominal duration, keeping each radio's own sample rate.
        rates = [int(device.sample_rate) for device in devices]
        limiting = min(range(2), key=lambda i: devices[i].current_index / rates[i])
        samples = devices[limiting].current_index
        stamp = min(device.data_timestamp or self.dual_start_time for device in devices)
        self.pair_recording = [
            (
                self.recording_name(device, stamp),
                device.data[: samples * rate // rates[limiting]],
                rate,
                device.data_timestamp or stamp,
            )
            for device, rate in zip(devices, rates)
        ]

    @pyqtSlot()
    def on_clear_clicked(self):
        self.scene_manager.clear_path()
        self.second_scene.clear_path()
        self.second_scene.end = 0
        if self.second_device is not None:
            self.second_device.current_index = 0
        self.pair_recording = None
        self.already_saved = True
        self.reset()

    @staticmethod
    def recording_name(dev, timestamp):
        """Build URH's usual recording name from the timestamp and radio settings."""
        big_val = Formatter.big_value_with_suffix
        timestamp_str = datetime.fromtimestamp(timestamp).strftime("%Y%m%d_%H%M%S")
        initial_name = "{0}-{1}-{2}Hz-{3}Sps".format(
            dev.name, timestamp_str, big_val(dev.frequency), big_val(dev.sample_rate)
        )

        if dev.bandwidth_is_adjustable:
            initial_name += "-{}Hz".format(big_val(dev.bandwidth))

        return initial_name.replace(
            Formatter.local_decimal_seperator(), "_"
        ).replace("_000", "")

    @pyqtSlot()
    def on_save_clicked(self):
        if self.last_capture_dual:
            if self.pair_recording is not None:
                self.save_pair()
            return

        dev = self.device
        data = dev.data[: dev.current_index]
        filename = FileOperator.ask_signal_file_name_and_save(
            self.recording_name(dev, dev.data_timestamp),
            data, sample_rate=dev.sample_rate, parent=self
        )
        self.already_saved = True
        if filename is not None:
            self.add_recorded_file(filename, dev.sample_rate, dev.data_timestamp)

    def add_recorded_file(self, filename, rate, timestamp):
        """Register a saved file once for import when the dialog closes."""
        if all(record.filename != filename for record in self.recorded_files):
            self.recorded_files.append(RecordedFile(filename, rate, timestamp))

    def save_pair(self):
        """Save both streams under their normal names and roll back a partial save."""
        directory = QFileDialog.getExistingDirectory(self, self.tr("Save both IQ files"))
        if not directory:
            return

        created = []
        try:
            for name, data, rate, timestamp in self.pair_recording:
                extension = FileOperator.SIGNAL_FILE_EXTENSIONS_BY_TYPE[data.dtype.type]
                suffix = 1
                while True:
                    stem = name if suffix == 1 else "{}-{}".format(name, suffix)
                    filename = Path(directory) / (stem + extension)
                    # Identical settings can produce the same name for both radios.
                    # Exclusive creation also protects files from earlier captures.
                    try:
                        output = filename.open("xb")
                    except FileExistsError:
                        suffix += 1
                        continue
                    created.append((filename, rate, timestamp))
                    with output:
                        data.tofile(output)
                    break
        except OSError as error:
            for filename, _, _ in created:
                try:
                    filename.unlink()
                except OSError:
                    pass
            QMessageBox.warning(self, self.tr("Could not save both IQ files"), str(error))
            return

        for filename, rate, timestamp in created:
            self.add_recorded_file(str(filename), rate, timestamp)
        self.already_saved = True
