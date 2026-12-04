"""Shared dual RTL-SDR controls and receive lifecycle for live dialogs."""

import multiprocessing
import time

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QCheckBox,
    QGroupBox,
    QHBoxLayout,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
)

from urh.controller.dialogs.SendRecvDialog import SendRecvDialog
from urh.controller.widgets.DeviceSettingsWidget import DeviceSettingsWidget
from urh.dev.VirtualDevice import VirtualDevice


class DualSDRDialog(SendRecvDialog):
    """Manage a second native RTL-SDR alongside the dialog's primary receiver."""

    def add_close_button(self, layout):
        """Insert a matching Close control after Clear in the dialog toolbar."""
        clear = self.ui.btnClear
        self.close_button = QToolButton(self)
        self.close_button.setText(self.tr("Close"))
        self.close_button.setIcon(QIcon.fromTheme("window-close"))
        self.close_button.setIconSize(clear.iconSize())
        self.close_button.setToolButtonStyle(clear.toolButtonStyle())
        self.close_button.setMinimumSize(clear.minimumSize())
        # Use the normal close event to stop receivers and handle unsaved captures.
        self.close_button.clicked.connect(self.close)
        layout.insertWidget(layout.indexOf(clear) + 1, self.close_button)
        self.setTabOrder(clear, self.close_button)

    def pin_capture_buttons(self):
        """Keep the capture buttons above the dual-capture checkbox, outside the scroll area."""
        buttons = QHBoxLayout()
        # Reuse the generated buttons so their shortcuts, state, and slots follow
        # the same capture lifecycle in either layout. Hidden buttons stay hidden.
        for button in (self.ui.btnStart, self.ui.btnStop, self.ui.btnSave, self.ui.btnClear):
            buttons.addWidget(button)
        self.add_close_button(buttons)
        buttons.addStretch(1)
        self.ui.verticalLayout.insertLayout(0, buttons)

    def init_dual_sdr(self, project_manager, mode):
        """Insert the dual-capture controls and defer creating SDR 2 until enabled."""
        self.second_mode = mode
        self.second_settings = None
        self.capture_barrier = None
        self.dual_start_time = None
        self.dual_capture = QCheckBox(self.tr("Dual SDR capture"), self)
        self.dual_capture.setToolTip(
            self.tr("Software-coordinated start. Independent RTL-SDR clocks can drift.")
        )
        self.dual_capture.toggled.connect(self.on_dual_capture_toggled)
        self.second_group = QGroupBox(self.tr("SDR 2"), self)
        self.second_group.setLayout(QVBoxLayout())
        self.second_group.hide()
        self.dual_capture.hide()
        self.dual_project_manager = project_manager
        layout = self.ui.scrollAreaWidgetContents_2.layout()
        layout.insertWidget(1, self.dual_capture)
        layout.insertWidget(2, self.second_group)
        self.device_settings_widget.device_list_fetched.connect(
            self.populate_other_radio_list
        )
        self.device_settings_widget.device_list_refresh_changed.connect(
            self.update_dual_refresh_indicators
        )

    @property
    def second_device(self):
        """Return the receiver managed by SDR 2's settings widget, if initialized."""
        return self.second_settings.device if self.second_settings is not None else None

    def update_dual_option(self):
        """Offer dual capture when the selected device uses the native RTL-SDR backend."""
        available = self.device.backend_is_native and self.device.name == "RTL-SDR"
        if not available:
            self.dual_capture.setChecked(False)
        self.dual_capture.setVisible(available)

    def on_dual_capture_toggled(self, checked):
        """Show or hide SDR 2's settings and initialize its selector on first use."""
        self.second_group.setVisible(checked)
        if not checked:
            self.update_dual_refresh_indicators()
            return
        if self.second_settings is None:
            widget = DeviceSettingsWidget(
                self.dual_project_manager,
                is_tx=False,
                backend_handler=self.backend_handler,
                parent=self.second_group,
            )
            source = widget.ui.cbDevice
            source.blockSignals(True)
            source.setCurrentText("RTL-SDR")
            source.blockSignals(False)
            source.setEnabled(False)
            widget.selected_device_changed.connect(self.init_second_radio)
            widget.device_list_fetched.connect(self.populate_other_radio_list)
            widget.device_list_refresh_changed.connect(self.update_dual_refresh_indicators)
            self.second_settings = widget
            self.second_group.layout().insertWidget(0, widget)
            widget.update_for_new_device(overwrite_settings=False)

        self.update_dual_refresh_indicators()
        primary = self.device_settings_widget.ui.comboBoxDeviceIdentifier
        if primary.count():
            if not self.second_settings.ui.comboBoxDeviceIdentifier.count():
                radios = [primary.itemText(index) for index in range(primary.count())]
                self.populate_other_radio_list(self.device, radios)
        else:
            self.device_settings_widget.on_btn_refresh_device_identifier_clicked()

    def update_dual_refresh_indicators(self):
        """Show USB enumeration in both selectors while dual capture is enabled."""
        primary = self.device_settings_widget
        secondary = self.second_settings
        if secondary is None:
            return
        dual = self.dual_capture.isChecked()
        # Each widget keeps its own scan state if both Refresh buttons were used.
        primary.set_shared_device_refresh(dual and secondary.is_refreshing_device_list)
        secondary.set_shared_device_refresh(dual and primary.is_refreshing_device_list)

    def init_second_radio(self):
        """Create a native RTL-SDR receiver in the dialog's receive mode."""
        self.second_settings.device = VirtualDevice(
            self.backend_handler, "RTL-SDR", self.second_mode, parent=self
        )

    def populate_other_radio_list(self, device, radios):
        """Reuse a completed USB scan to fill an empty selector for the other radio."""
        if not self.dual_capture.isChecked() or self.second_settings is None or not radios:
            return
        primary = self.device_settings_widget.ui.comboBoxDeviceIdentifier
        secondary = self.second_settings.ui.comboBoxDeviceIdentifier
        if device is self.device:
            refreshed, other = primary, secondary
        elif device is self.second_device:
            refreshed, other = secondary, primary
        else:
            return
        if other.currentIndex() >= 0:
            return

        other.clear()
        other.addItems(radios)
        # With one dongle the other combo can show the list, but must start unselected.
        if len(radios) > 1:
            other.setCurrentIndex(1 if refreshed.currentIndex() == 0 else 0)
        else:
            other.setCurrentIndex(-1)

    def start_receivers(self):
        """Start the selected receivers and wait for both workers to configure their radios."""
        if not self.dual_capture.isChecked():
            self.device.start()
            return True

        second = self.second_device
        self.second_settings.emit_editing_finished_signals()
        primary = self.device_settings_widget.ui.comboBoxDeviceIdentifier
        primary_index = primary.currentIndex()
        second_index = self.second_settings.ui.comboBoxDeviceIdentifier.currentIndex()
        if min(primary_index, second_index) < 0 or primary_index == second_index:
            QMessageBox.warning(
                self,
                self.tr("Dual SDR capture"),
                self.tr("Refresh the device lists and select a different RTL-SDR for each radio."),
            )
            return False

        for device in (self.device, second):
            device.free_data()
            device.current_index = 0
        # Release both workers together before the USB buffer resets. The samples
        # still come from independent hardware clocks.
        self.capture_barrier = multiprocessing.Barrier(2, timeout=12)
        self.dual_start_time = time.time()
        try:
            second.start(receive_barrier=self.capture_barrier)
            self.device.start(receive_barrier=self.capture_barrier)
        except (OSError, RuntimeError, MemoryError) as error:
            self.stop_second_radio()
            self.device.stop("Could not start both RTL-SDRs")
            QMessageBox.warning(self, self.tr("Dual SDR capture"), str(error))
            return False
        return True

    def stop_second_radio(self):
        """Release a worker waiting for its peer and stop the secondary receiver."""
        if self.capture_barrier is not None:
            self.capture_barrier.abort()
            self.capture_barrier = None
            self.second_device.stop("Stopping dual SDR capture")
            self.append_device_messages(
                self.second_device, self.second_device.read_messages()
            )

    def on_stop_clicked(self):
        if self.capture_barrier is not None:
            self.capture_barrier.abort()
        super().on_stop_clicked()

    def on_device_started(self):
        super().on_device_started()
        self.dual_capture.setEnabled(False)
        if self.capture_barrier is not None:
            self.set_second_identifier_enabled(False)
            self.set_dual_sample_rate_enabled(False)

    def set_second_identifier_enabled(self, enabled):
        """Lock SDR 2's device selector and Refresh button during capture."""
        ui = self.second_settings.ui
        ui.comboBoxDeviceIdentifier.setEnabled(enabled)
        ui.btnRefreshDeviceIdentifier.setEnabled(enabled)

    def set_dual_sample_rate_enabled(self, enabled):
        """Keep both sample rates fixed, including changes through bandwidth locking."""
        for widget in (self.device_settings_widget, self.second_settings):
            widget.ui.spinBoxSampleRate.setEnabled(enabled)
            widget.ui.comboBoxSampleRate.setEnabled(enabled)
            if not enabled:
                widget.ui.spinBoxBandwidth.setEnabled(False)
                widget.ui.btnLockBWSR.setEnabled(False)
            else:
                widget.set_bandwidth_status()

    def on_device_stopped(self):
        was_dual = self.capture_barrier is not None
        self.stop_second_radio()
        self.dual_capture.setEnabled(True)
        if was_dual:
            self.set_second_identifier_enabled(True)
            self.set_dual_sample_rate_enabled(True)
        super().on_device_stopped()

    def update_view(self):
        """Report secondary messages and stop both receivers when either worker exits."""
        updated = super().update_view()
        if self.capture_barrier is not None:
            self.append_device_messages(
                self.second_device, self.second_device.read_messages()
            )
            if not (
                self.second_device.native_receive_active and self.device.native_receive_active
            ):
                message = self.tr("One RTL-SDR stopped. Stopping both radios.")
                self.append_device_messages(self.device, message)
                if self.device_log_view(self.device) is not self.device_log_view(
                    self.second_device
                ):
                    self.append_device_messages(self.second_device, message)
                self.on_stop_clicked()
                return False
        return updated

    def device_log_prefix(self, device):
        """Label each message with its SDR slot and native RTL-SDR device index."""
        slot = self.tr("SDR 2") if device is self.second_device else self.tr("SDR 1")
        if (
            device.backend_is_native
            and device.name == "RTL-SDR"
            and device.device_number >= 0
        ):
            slot += " (#{})".format(device.device_number)
        return "[{}] ".format(slot)

    def closeEvent(self, event):
        if self.capture_barrier is not None:
            self.capture_barrier.abort()
        super().closeEvent(event)
