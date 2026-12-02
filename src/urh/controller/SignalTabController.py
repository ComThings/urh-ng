from PyQt6.QtCore import QPoint, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtWidgets import QWidget, QSizePolicy, QCheckBox, QHBoxLayout, QMessageBox
from PyQt6.QtGui import QUndoStack

from urh import settings
from urh.controller.widgets.SignalFrame import SignalFrame
from urh.signalprocessing.Signal import Signal
from urh.ui.ui_tab_interpretation import Ui_Interpretation
from urh.util import util


class SignalTabController(QWidget):
    frame_closed = pyqtSignal(SignalFrame)
    not_show_again_changed = pyqtSignal()
    signal_created = pyqtSignal(int, Signal)
    files_dropped = pyqtSignal(list)
    frame_was_dropped = pyqtSignal(int, int)

    @property
    def num_frames(self):
        return len(self.signal_frames)

    @property
    def signal_frames(self):
        """

        :rtype: list of SignalFrame
        """
        splitter = self.ui.splitter
        return [
            splitter.widget(i)
            for i in range(splitter.count())
            if isinstance(splitter.widget(i), SignalFrame)
        ]

    @property
    def signal_undo_stack(self):
        return self.undo_stack

    def __init__(self, project_manager, parent=None):
        super().__init__(parent)
        self.ui = Ui_Interpretation()
        self.ui.setupUi(self)

        self.link_signal_views = QCheckBox(self.tr("Link signal zoom and scrolling"), self)
        self.link_signal_views.setToolTip(
            self.tr("Show the same time range in all open signals.")
        )
        self.link_rf_parameters = QCheckBox(self.tr("Link RF parameters"), self)
        self.link_rf_parameters.setToolTip(
            self.tr("Apply each edited RF parameter to all open signals.")
        )
        # Keep the independent navigation and RF linking options on one row.
        link_controls = QHBoxLayout()
        link_controls.addWidget(self.link_signal_views)
        link_controls.addWidget(self.link_rf_parameters)
        link_controls.addStretch()
        self.ui.verticalLayout.insertLayout(0, link_controls)
        # A zoom can emit several scrollbar changes before settling on its anchor.
        self.view_sync_timer = QTimer(self)
        self.view_sync_timer.setSingleShot(True)
        self.view_sync_timer.timeout.connect(self.sync_signal_views)
        self.pending_view_sync = None
        self.syncing_views = False

        util.set_splitter_stylesheet(self.ui.splitter)

        self.ui.placeholderLabel.setVisible(False)
        self.getting_started_status = None
        self.__set_getting_started_status(True)

        self.undo_stack = QUndoStack()
        self.project_manager = project_manager

        self.drag_pos = None

    def on_files_dropped(self, files):
        self.files_dropped.emit(files)

    def close_frame(self, frame: SignalFrame):
        self.frame_closed.emit(frame)

    def add_signal_frame(self, proto_analyzer, index=-1):
        self.__set_getting_started_status(False)
        sig_frame = SignalFrame(
            proto_analyzer, self.undo_stack, self.project_manager, parent=self
        )
        sframes = self.signal_frames

        if len(proto_analyzer.signal.filename) == 0:
            # new signal from "create signal from selection"
            sig_frame.ui.btnSaveSignal.show()

        self.__create_connects_for_signal_frame(signal_frame=sig_frame)
        sig_frame.signal_created.connect(self.emit_signal_created)
        sig_frame.not_show_again_changed.connect(self.not_show_again_changed.emit)
        sig_frame.ui.lineEditSignalName.setToolTip(
            self.tr("Sourcefile: ") + proto_analyzer.signal.filename
        )
        sig_frame.apply_to_all_clicked.connect(self.on_apply_to_all_clicked)

        prev_signal_frame = sframes[-1] if len(sframes) > 0 else None
        if prev_signal_frame is not None and hasattr(prev_signal_frame, "ui"):
            sig_frame.ui.cbProtoView.setCurrentIndex(
                prev_signal_frame.ui.cbProtoView.currentIndex()
            )

        sig_frame.blockSignals(True)

        index = self.num_frames if index == -1 else index
        sig_frame.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.MinimumExpanding
        )
        self.ui.splitter.insertWidget(index, sig_frame)
        sig_frame.blockSignals(False)

        default_view = settings.read("default_view", 0, int)
        sig_frame.ui.cbProtoView.setCurrentIndex(default_view)

        return sig_frame

    def add_empty_frame(self, filename: str, proto):
        self.__set_getting_started_status(False)
        sig_frame = SignalFrame(
            proto_analyzer=proto,
            undo_stack=self.undo_stack,
            project_manager=self.project_manager,
            parent=self,
        )

        sig_frame.ui.lineEditSignalName.setText(filename)
        self.__create_connects_for_signal_frame(signal_frame=sig_frame)

        self.ui.splitter.insertWidget(self.num_frames, sig_frame)

        return sig_frame

    def __set_getting_started_status(self, getting_started: bool):
        if getting_started == self.getting_started_status:
            return

        self.getting_started_status = getting_started
        self.ui.labelGettingStarted.setVisible(getting_started)

        if not getting_started:
            w = QWidget()
            w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            self.ui.splitter.addWidget(w)

    def __create_connects_for_signal_frame(self, signal_frame: SignalFrame):
        signal_frame.hold_shift = settings.read("hold_shift_to_drag", True, type=bool)
        signal_frame.drag_started.connect(self.frame_dragged)
        signal_frame.frame_dropped.connect(self.frame_dropped)
        signal_frame.files_dropped.connect(self.on_files_dropped)
        signal_frame.closed.connect(self.close_frame)
        if signal_frame.signal is not None:
            signal_frame.linked_rf_frames = self.linked_rf_frames
            for view in (signal_frame.ui.gvSignal, signal_frame.ui.gvSpectrogram):
                def queue_sync(_, frame=signal_frame, source=view):
                    self.queue_signal_view_sync(frame, source)

                view.zoomed.connect(queue_sync)
                view.horizontalScrollBar().valueChanged.connect(queue_sync)

    def linked_rf_frames(self, source):
        """Return the other open signal frames when RF parameter linking is enabled."""
        if self.link_rf_parameters.isChecked():
            return [
                frame for frame in self.signal_frames
                if frame is not source and frame.signal is not None
            ]
        return []

    @staticmethod
    def active_signal_view(frame):
        """Return the waveform or spectrogram currently shown for a signal."""
        page = frame.ui.stackedWidget.currentWidget()
        if page is frame.ui.pageSignal:
            return frame.ui.gvSignal
        if page is frame.ui.pageSpectrogram:
            return frame.ui.gvSpectrogram
        return None

    @staticmethod
    def scene_units_per_second(frame, view):
        """Convert elapsed time to samples in a waveform or bins in a spectrogram."""
        rate = frame.signal.sample_rate
        if view is frame.ui.gvSpectrogram:
            rate /= view.scene_manager.spectrogram.hop_size
        return rate

    def queue_signal_view_sync(self, frame, view):
        """Read the final viewport after Qt moves the zoom anchor and scrollbars."""
        if (
            self.link_signal_views.isChecked()
            and not self.syncing_views
            and view is self.active_signal_view(frame)
        ):
            self.pending_view_sync = (frame, view)
            self.view_sync_timer.start(0)

    def sync_signal_views(self):
        """Copy the visible time window while keeping each view's vertical scale."""
        source, source_view = self.pending_view_sync
        self.pending_view_sync = None
        if (
            not self.link_signal_views.isChecked()
            or source not in self.signal_frames
            or source_view is not self.active_signal_view(source)
        ):
            return
        source_rate = self.scene_units_per_second(source, source_view)
        visible = source_view.view_rect()
        if source_rate <= 0 or visible.width() <= 0:
            return
        self.syncing_views = True
        try:
            # Applying the viewport to a peer emits the same signals as user
            # navigation. Keep those signals from scheduling another update.
            for frame in self.signal_frames:
                if frame is source or frame.signal is None:
                    continue
                view = self.active_signal_view(frame)
                if view is None or view.sceneRect().width() <= 0:
                    continue
                ratio = self.scene_units_per_second(frame, view) / source_rate
                target = view.view_rect()
                # Show the entire recording when the requested window exceeds
                # the length of a shorter peer.
                width = min(ratio * visible.width(), view.sceneRect().width())
                if width <= 0 or target.width() <= 0:
                    continue
                left = view.sceneRect().left() + ratio * (
                    visible.left() - source_view.sceneRect().left()
                )
                factor = target.width() / width
                view.scale(factor, 1)
                view.centerOn(left + width / 2, target.center().y())
                view.zoomed.emit(factor)
        finally:
            self.syncing_views = False

    def set_frame_numbers(self):
        for i, f in enumerate(self.signal_frames):
            f.ui.lSignalNr.setText("{0:d}:".format(i + 1))

    @pyqtSlot()
    def save_all(self):
        if self.num_frames == 0:
            return

        try:
            not_show = settings.read("not_show_save_dialog", False, type=bool)
        except TypeError:
            not_show = False

        if not not_show:
            cb = QCheckBox("Don't ask me again.")
            msg_box = QMessageBox(
                QMessageBox.Icon.Question,
                self.tr("Confirm saving all signals"),
                self.tr("All changed signal files will be overwritten. OK?"),
            )
            msg_box.addButton(QMessageBox.StandardButton.Yes)
            msg_box.addButton(QMessageBox.StandardButton.No)
            msg_box.setCheckBox(cb)

            reply = msg_box.exec()
            not_show_again = cb.isChecked()
            settings.write("not_show_save_dialog", not_show_again)
            self.not_show_again_changed.emit()

            if reply != QMessageBox.StandardButton.Yes:
                return

        for f in self.signal_frames:
            if f.signal is None or f.signal.filename == "":
                continue
            f.signal.save()

    @pyqtSlot()
    def close_all(self):
        for f in self.signal_frames:
            f.my_close()

    @pyqtSlot(Signal)
    def on_apply_to_all_clicked(self, signal: Signal):
        for frame in self.signal_frames:
            if frame.signal is not None:
                frame.signal.noise_min_plot = signal.noise_min_plot
                frame.signal.noise_max_plot = signal.noise_max_plot

                frame.signal.block_protocol_update = True
                proto_needs_update = False

                if frame.signal.modulation_type != signal.modulation_type:
                    frame.signal.modulation_type = signal.modulation_type
                    proto_needs_update = True

                if frame.signal.center != signal.center:
                    frame.signal.center = signal.center
                    proto_needs_update = True

                if frame.signal.tolerance != signal.tolerance:
                    frame.signal.tolerance = signal.tolerance
                    proto_needs_update = True

                if frame.signal.noise_threshold != signal.noise_threshold:
                    frame.signal.noise_threshold_relative = (
                        signal.noise_threshold_relative
                    )
                    proto_needs_update = True

                if frame.signal.samples_per_symbol != signal.samples_per_symbol:
                    frame.signal.samples_per_symbol = signal.samples_per_symbol
                    proto_needs_update = True

                if frame.signal.pause_threshold != signal.pause_threshold:
                    frame.signal.pause_threshold = signal.pause_threshold
                    proto_needs_update = True

                if frame.signal.message_length_divisor != signal.message_length_divisor:
                    frame.signal.message_length_divisor = signal.message_length_divisor
                    proto_needs_update = True

                frame.signal.block_protocol_update = False

                if proto_needs_update:
                    frame.signal.protocol_needs_update.emit()

    @pyqtSlot(QPoint)
    def frame_dragged(self, pos: QPoint):
        self.drag_pos = pos

    @pyqtSlot(QPoint)
    def frame_dropped(self, pos: QPoint):
        start = self.drag_pos
        if start is None:
            return

        end = pos
        start_index = -1
        end_index = -1
        if self.num_frames > 1:
            for i, w in enumerate(self.signal_frames):
                if w.geometry().contains(start):
                    start_index = i

                if w.geometry().contains(end):
                    end_index = i

        self.swap_frames(start_index, end_index)
        self.frame_was_dropped.emit(start_index, end_index)

    @pyqtSlot(int, int)
    def swap_frames(self, from_index: int, to_index: int):
        if from_index != to_index:
            start_sig_widget = self.ui.splitter.widget(from_index)
            self.ui.splitter.insertWidget(to_index, start_sig_widget)

    @pyqtSlot()
    def on_participant_changed(self):
        for sframe in self.signal_frames:
            sframe.on_participant_changed()

    def redraw_spectrograms(self):
        for frame in self.signal_frames:
            if frame.ui.gvSpectrogram.width_spectrogram > 0:
                frame.draw_spectrogram(force_redraw=True)

    @pyqtSlot(Signal)
    def emit_signal_created(self, signal):
        try:
            index = self.signal_frames.index(self.sender()) + 1
        except ValueError:
            index = -1

        self.signal_created.emit(index, signal)
