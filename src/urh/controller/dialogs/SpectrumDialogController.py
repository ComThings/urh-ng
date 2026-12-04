from collections import deque

import numpy as np
from PyQt6.QtCore import QTimer, pyqtSlot, Qt
from PyQt6.QtGui import (
    QWheelEvent,
    QIcon,
    QPixmap,
    QPen,
    QColor,
    QPainterPath,
    QBrush,
    QFont,
    QPainter,
)
from PyQt6.QtWidgets import (
    QGraphicsScene,
    QGraphicsView,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QGroupBox,
    QWidget,
    QLabel,
    QProgressBar,
    QFrame,
    QSpinBox,
)

from urh.controller.dialogs.DualSDRDialog import DualSDRDialog
from urh.dev.VirtualDevice import VirtualDevice, Mode
from urh.signalprocessing.Spectrogram import Spectrogram
from urh.ui.painting.FFTSceneManager import FFTSceneManager
from urh.ui.views.LiveGraphicView import LiveGraphicView


class WaterfallView(QGraphicsView):
    """Render a scrolling spectrogram with a bounded history for one receiver."""

    HISTORY = 20 * Spectrogram.DEFAULT_FFT_WINDOW_SIZE

    def __init__(self, parent):
        super().__init__(parent)
        scene = QGraphicsScene(self)
        # Rows are appended and dropped in order as the visible window moves.
        # A spatial index would have to be rebuilt repeatedly during capture.
        scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.setScene(scene)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.rows = deque()
        self.clear()

    def clear(self):
        """Drop all rows and reset the visible history to its starting position."""
        self.rows.clear()
        self.scene().clear()
        self.next_y = 0
        self.scene().setSceneRect(0, 0, Spectrogram.DEFAULT_FFT_WINDOW_SIZE, self.HISTORY)
        self.fitInView(self.sceneRect())

    def append_samples(self, samples):
        """Add a spectrogram block and discard rows that have scrolled out of view."""
        spectrogram = Spectrogram(samples)
        spectrogram.data_min, spectrogram.data_max = -80, 10
        try:
            pixmap = QPixmap.fromImage(spectrogram.create_spectrogram_image(transpose=True))
        except MemoryError:
            self.clear()
            return
        if pixmap.isNull():
            return

        scene = self.scene()
        item = scene.addPixmap(pixmap)
        item.setY(self.next_y)
        self.next_y += pixmap.height()
        self.rows.append(item)

        top = self.next_y - self.HISTORY
        while self.rows and self.rows[0].y() + self.rows[0].pixmap().height() <= top:
            scene.removeItem(self.rows.popleft())
        if top > 0:
            scene.setSceneRect(0, top, Spectrogram.DEFAULT_FFT_WINDOW_SIZE, self.HISTORY)
            self.ensureVisible(item)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.sceneRect())


class SpectrumDialogController(DualSDRDialog):
    def __init__(self, project_manager, parent=None, testing_mode=False):
        super().__init__(
            project_manager, is_tx=False, parent=parent, testing_mode=testing_mode
        )

        self.graphics_view = self.ui.graphicsViewFFT
        # update_view takes tens of ms (FFT, waterfall, time/constellation views, modulation
        # detection). A 1 ms timer stays permanently overdue and, on Windows, starves input and
        # paint events: the GUI freezes for many seconds after Start.
        self.update_interval = 30
        self.ui.stackedWidget.setCurrentWidget(self.ui.page_spectrum)
        self.hide_receive_ui_items()
        self.hide_send_ui_items()

        self.setWindowTitle("Spectrum Analyzer")
        self.setWindowIcon(QIcon(":/icons/icons/spectrum.svg"))
        self.ui.btnStart.setToolTip(self.tr("Start"))
        self.ui.btnStop.setToolTip(self.tr("Stop"))
        self.pin_capture_buttons()
        # Only the buttons were visible in this box; the log below the SDR panels
        # takes the remaining height.
        self.ui.groupBox.hide()
        settings_layout = self.ui.scrollAreaWidgetContents_2.layout()
        settings_layout.setStretchFactor(self.ui.txtEditErrors, 1)
        self.ui.txtEditErrors.setPlaceholderText(self.tr("Device log"))

        self.scene_manager = FFTSceneManager(
            parent=self, graphic_view=self.graphics_view
        )
        self.graphics_view.setScene(self.scene_manager.scene)
        self.graphics_view.scene_manager = self.scene_manager

        layout = self.ui.page_spectrum.layout()
        # Replace the generated single view with two views that each own their history.
        original_waterfall = self.ui.graphicsViewSpectrogram
        layout.removeWidget(original_waterfall)
        original_waterfall.hide()
        original_waterfall.deleteLater()
        self.ui.graphicsViewSpectrogram = WaterfallView(self.ui.page_spectrum)
        self.ui.graphicsViewSpectrogram.setObjectName("graphicsViewSpectrogram")
        self.second_waterfall = WaterfallView(self.ui.page_spectrum)
        plots = QWidget(self.ui.page_spectrum)
        self.plots_layout = QGridLayout(plots)
        self.plots_layout.setContentsMargins(0, 0, 0, 0)
        self.plots_layout.setColumnStretch(0, 1)
        self.plots_layout.setColumnStretch(1, 1)
        self.plots_layout.setRowStretch(0, 1)
        self.plots_layout.setRowStretch(1, 1)
        self.plots_layout.addWidget(self.second_waterfall, 1, 1)
        layout.insertWidget(1, plots, 1)

        self._mod_counter = 0
        self.__setup_extras()
        self.init_dual_sdr(project_manager, Mode.spectrum)
        self.init_spectrum_settings_layout()
        self.first_spectrum_label = QLabel(self.tr("SDR 1"))
        self.second_spectrum_label = QLabel(self.tr("SDR 2"))
        self.second_spectrum_view = LiveGraphicView(parent=self.ui.page_spectrum)
        self.second_scene_manager = FFTSceneManager(self, self.second_spectrum_view)
        self.second_spectrum_view.scene_manager = self.second_scene_manager
        self.second_spectrum_view.setScene(self.second_scene_manager.scene)
        self.second_spectrum_view.freq_clicked.connect(self.set_second_frequency)
        layout.removeWidget(self.graphics_view)
        self.first_spectrum_column = self.plot_column(
            self.first_spectrum_label, self.graphics_view
        )
        self.second_spectrum_column = self.plot_column(
            self.second_spectrum_label, self.second_spectrum_view
        )
        self.plots_layout.addWidget(self.second_spectrum_column, 0, 1)
        self.set_dual_spectrum_visible(False)

        self.gain_timer = QTimer(self)
        self.gain_timer.setSingleShot(True)
        self.if_gain_timer = QTimer(self)
        self.if_gain_timer.setSingleShot(True)
        self.bb_gain_timer = QTimer(self)
        self.bb_gain_timer.setSingleShot(True)

        self.create_connects()
        self.device_settings_widget.update_for_new_device(overwrite_settings=False)

    def init_spectrum_settings_layout(self):
        """Keep SDR 1 in a bordered panel below the dual-capture checkbox."""
        self.first_group = QGroupBox(self.tr("SDR 1"), self.ui.scrollAreaWidgetContents_2)
        settings_layout = QVBoxLayout(self.first_group)
        settings_layout.addWidget(self.device_settings_widget)
        self.ui.scrollAreaWidgetContents_2.layout().insertWidget(1, self.first_group)

    # ── Extra views ──────────────────────────────────────────

    def __setup_extras(self):
        layout = self.ui.page_spectrum.layout()

        self._time_view = QGraphicsView()
        self._time_scene = QGraphicsScene()
        self._time_view.setScene(self._time_scene)
        self._time_view.setMaximumHeight(120)
        self._time_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._time_view.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.first_time_label = QLabel(self.tr("SDR 1 IQ"))

        self.second_time_view = QGraphicsView()
        self.second_time_scene = QGraphicsScene(self.second_time_view)
        self.second_time_view.setScene(self.second_time_scene)
        self.second_time_view.setMaximumHeight(120)
        self.second_time_view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.second_time_view.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._const_view, self._const_scene = self.create_constellation_view()
        self.second_const_view, self.second_const_scene = self.create_constellation_view()
        # Reserve constellation space inside each SDR column.
        self.first_time_group = self.plot_column(
            self.first_time_label, self.iq_plot_row(self._time_view, self._const_view)
        )
        self.second_time_group = self.plot_column(
            QLabel(self.tr("SDR 2 IQ")),
            self.iq_plot_row(self.second_time_view, self.second_const_view),
        )
        self.plots_layout.addWidget(self.second_time_group, 2, 1)

        # Modulation bar
        bar = QFrame()
        bar.setMaximumHeight(28)
        h = QHBoxLayout(bar)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(6)

        self._mod_label = QLabel("--")
        self._mod_label.setFont(QFont("Monospace", 9, QFont.Weight.Bold))
        self._mod_label.setFixedWidth(32)
        h.addWidget(self._mod_label)

        self._mod_bars = {}
        for name, color in [
            ("OOK", "#4CAF50"),
            ("ASK", "#FF9800"),
            ("FSK", "#2196F3"),
            ("PSK", "#9C27B0"),
        ]:
            lbl = QLabel(name)
            lbl.setFixedWidth(24)
            lbl.setStyleSheet(f"color:{color};font-size:9px;")
            pb = QProgressBar()
            pb.setRange(0, 100)
            pb.setValue(0)
            pb.setFixedHeight(10)
            pb.setFixedWidth(50)
            pb.setTextVisible(False)
            pb.setStyleSheet(
                f"QProgressBar::chunk{{background:{color};}}"
                "QProgressBar{background:#222;border:none;}"
            )
            h.addWidget(lbl)
            h.addWidget(pb)
            self._mod_bars[name] = pb

        h.addWidget(QLabel(" Trig:"))
        self._trigger_spin = QSpinBox()
        self._trigger_spin.setRange(-120, 0)
        self._trigger_spin.setValue(-40)
        self._trigger_spin.setSuffix(" dB")
        self._trigger_spin.setFixedWidth(72)
        h.addWidget(self._trigger_spin)

        h.addStretch()

        layout.addWidget(bar)

    # ── Spectrogram ──────────────────────────────────────────

    # ── Time Domain ──────────────────────────────────────────

    @staticmethod
    def __update_time(iq, view, scene):
        if iq is None or len(iq) < 2:
            return
        try:
            scene.clear()
            w = max(view.viewport().width(), 40)
            h = max(view.viewport().height(), 40)
            mid = h / 2.0
            i_d = np.real(iq).astype(np.float64)
            q_d = np.imag(iq).astype(np.float64)
            pk = max(float(np.max(np.abs(i_d))), float(np.max(np.abs(q_d))), 1e-10)
            sy = (h * 0.44) / pk
            sx = w / max(len(iq) - 1, 1)
            step = max(1, len(iq) // w)
            for data, col in [(i_d, QColor(0, 200, 255)), (q_d, QColor(255, 140, 0))]:
                p = QPainterPath()
                p.moveTo(0, mid - float(data[0]) * sy)
                for j in range(step, len(data), step):
                    p.lineTo(j * sx, mid - float(data[j]) * sy)
                scene.addPath(p, QPen(col, 1))
            scene.addLine(
                0,
                mid,
                w,
                mid,
                QPen(QColor(80, 80, 80), 0.5, Qt.PenStyle.DashLine),
            )
            scene.setSceneRect(0, 0, w, h)
            view.fitInView(0, 0, w, h, Qt.AspectRatioMode.IgnoreAspectRatio)
        except Exception:
            pass

    # ── Constellation ────────────────────────────────────────

    @staticmethod
    def create_constellation_view():
        """Create one receiver's square I/Q scatter plot."""
        view = QGraphicsView()
        scene = QGraphicsScene(view)
        view.setScene(scene)
        view.setMaximumHeight(120)
        view.setFixedWidth(120)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        return view, scene

    @staticmethod
    def iq_plot_row(time_view, constellation_view):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(time_view, 1)
        layout.addWidget(constellation_view)
        return row

    @staticmethod
    def __update_const(iq, view, scene):
        if iq is None or len(iq) < 2:
            return
        try:
            scene.clear()
            sz = max(view.viewport().width(), 40)
            cx = cy = sz / 2.0
            i_d = np.real(iq).astype(np.float64)
            q_d = np.imag(iq).astype(np.float64)
            pk = max(float(np.max(np.abs(i_d))), float(np.max(np.abs(q_d))), 1e-10)
            sc = (sz * 0.44) / pk
            pg = QPen(QColor(60, 60, 60), 0.5, Qt.PenStyle.DashLine)
            scene.addLine(0, cy, sz, cy, pg)
            scene.addLine(cx, 0, cx, sz, pg)
            br = QBrush(QColor(0, 255, 100, 140))
            pn = QPen(Qt.PenStyle.NoPen)
            step = max(1, len(iq) // 512)
            for j in range(0, len(iq), step):
                scene.addEllipse(
                    cx + float(i_d[j]) * sc - 1,
                    cy - float(q_d[j]) * sc - 1,
                    2,
                    2,
                    pn,
                    br,
                )
            scene.setSceneRect(0, 0, sz, sz)
            view.fitInView(
                0, 0, sz, sz, Qt.AspectRatioMode.IgnoreAspectRatio
            )
        except Exception:
            pass

    # ── Modulation detection ─────────────────────────────────

    def __update_mod(self, iq, fft_x, fft_y):
        """Detect modulation using IQ samples AND the already-computed FFT."""
        self._mod_counter += 1
        if self._mod_counter % 6 != 0:
            return
        if iq is None or len(iq) < 4:
            return
        try:
            mag = np.abs(iq)
            mx = float(np.max(mag))
            if mx < 1e-10:
                return

            pwr_db = float(20 * np.log10(mx + 1e-20))
            if pwr_db < self._trigger_spin.value():
                self._mod_label.setText("--")
                self._mod_label.setStyleSheet("color:gray;")
                for b in self._mod_bars.values():
                    b.setValue(0)
                return

            mn = mag / mx
            zero_r = float(np.sum(mn < 0.1)) / len(iq)
            amp_cv = float(np.std(mn)) / (float(np.mean(mn)) + 1e-10)

            # ── FSK detection from the REAL FFT data ──
            # Use the already-computed FFT (same data the display shows).
            # This is the most reliable FSK indicator: two visible peaks.
            nfp = 0
            if fft_y is not None and len(fft_y) > 4:
                fft_db = 20 * np.log10(np.where(fft_y > 0, fft_y, 1e-20))
                fft_max_db = float(np.max(fft_db))
                # Peaks must be within 30dB of max and at least 2% of FFT width apart
                peak_thr = fft_max_db - 30
                min_dist = max(len(fft_db) // 50, 2)
                mid = fft_db[1:-1]
                candidates = (
                    np.flatnonzero(
                        (mid > fft_db[:-2]) & (mid > fft_db[2:]) & (mid > peak_thr)
                    )
                    + 1
                )
                # Candidates are ascending, so the closest accepted peak is the last one
                peaks = []
                for i in candidates:
                    if not peaks or i - peaks[-1] >= min_dist:
                        peaks.append(i)
                nfp = len(peaks)

            # ── Instantaneous frequency histogram ──
            ph = np.diff(np.unwrap(np.angle(iq)))
            fp = 0
            if len(ph) > 4:
                nbins = min(32, max(4, len(ph) // 4))
                hist, _ = np.histogram(ph, bins=nbins)
                hs = np.convolve(hist.astype(float), [1, 3, 1], mode="same")
                thr = float(np.max(hs)) * 0.12
                for i in range(1, len(hs) - 1):
                    if hs[i] > hs[i - 1] and hs[i] > hs[i + 1] and hs[i] > thr:
                        fp += 1

            # ── PSK: only sharp jumps close to pi/2 or pi ──
            # FSK has smooth phase ramps, PSK has abrupt discontinuities.
            # Use second derivative of phase to distinguish:
            # PSK jumps create spikes in |diff(diff(phase))|
            psk_score_raw = 0
            if len(ph) > 4:
                ph2 = np.diff(ph)  # second derivative
                # Sharp jumps: |ph2| > 1.5 (FSK ramps give |ph2| ~ 0)
                n_sharp = int(np.sum(np.abs(ph2) > 1.5))
                psk_score_raw = n_sharp / max(len(ph2), 1)

            # ── Constellation shape analysis ──
            # FSK: ring/circle (constant amplitude, varying phase)
            # PSK: discrete clusters
            # OOK/ASK: radial spread through origin
            passes_origin = float(np.sum(mn < 0.15)) / len(iq)

            # ── Scoring ──
            ook = min(100, int(zero_r * 300 + max(0, amp_cv - 0.20) * 120))
            ask = 0
            if zero_r < 0.08:
                ask = min(100, int(max(0, amp_cv - 0.12) * 200))

            fsk = 0
            if amp_cv < 0.30:
                fsk_base = 0
                if nfp >= 2:
                    fsk_base += 55  # two FFT peaks = strong FSK
                if fp >= 2:
                    fsk_base += 40  # two freq histogram peaks
                if passes_origin < 0.05:
                    fsk_base += 10  # doesn't pass through 0 = constant envelope
                fsk_base += int(max(0, 0.20 - amp_cv) * 20)
                fsk = min(100, fsk_base)

            psk = 0
            # PSK only if NO FSK features and sharp phase discontinuities
            if amp_cv < 0.30 and nfp < 2 and fp < 2 and fsk < 20:
                psk = min(100, int(psk_score_raw * 600 + max(0, 0.15 - amp_cv) * 50))

            tot = ook + ask + fsk + psk
            if tot > 0:
                ook, ask, fsk, psk = (int(v * 100 / tot) for v in (ook, ask, fsk, psk))

            self._mod_bars["OOK"].setValue(ook)
            self._mod_bars["ASK"].setValue(ask)
            self._mod_bars["FSK"].setValue(fsk)
            self._mod_bars["PSK"].setValue(psk)

            sc = {"OOK": ook, "ASK": ask, "FSK": fsk, "PSK": psk}
            dom = max(sc, key=sc.get)
            self._mod_label.setText(dom)
            cl = {
                "OOK": "#4CAF50",
                "ASK": "#FF9800",
                "FSK": "#2196F3",
                "PSK": "#9C27B0",
            }
            self._mod_label.setStyleSheet(f"color:{cl[dom]};")
        except Exception:
            pass

    # ── Main update ──────────────────────────────────────────

    def update_view(self):
        if super().update_view():
            if self.dual_capture.isChecked() and self.second_device.current_index > 0:
                second = self.second_device
                self.draw_spectrum(
                    second, self.second_scene_manager, self.second_spectrum_view
                )
                self.second_waterfall.append_samples(second.data)
                end = second.current_index
                samples = second.data[max(0, end - 2048) : end].astype(np.float32)
                iq_second = samples[:, 0] + 1j * samples[:, 1]
                self.__update_time(
                    iq_second,
                    self.second_time_view, self.second_time_scene,
                )
                self.__update_const(
                    iq_second, self.second_const_view, self.second_const_scene
                )
            x, y = self.draw_spectrum(self.device, self.scene_manager, self.graphics_view)
            if x is None or y is None:
                return

            self.ui.graphicsViewSpectrogram.append_samples(self.device.data)

            # Get IQ samples from device buffer.
            # In spectrum mode, receive_buffer is circular. Use
            # current_index to find which portion has real data
            # (the rest may be zero-padded from initialization).
            iq = np.array([], dtype=np.complex64)
            iq_info = ""
            try:
                d = self.device.data
                if d is not None and len(d) > 0:
                    # Get the write position in the circular buffer
                    ci = 0
                    try:
                        ci = self.device.current_index
                    except Exception:
                        ci = len(d)

                    if ci <= 0:
                        # current_index=0 means buffer just wrapped —
                        # entire buffer has valid data from previous fill
                        ci = len(d)

                    # Extract the filled portion as complex64
                    filled = d[:ci]
                    if hasattr(filled, "as_complex64"):
                        iq = filled.as_complex64()
                    elif isinstance(filled, np.ndarray) and np.iscomplexobj(filled):
                        iq = np.array(filled, dtype=np.complex64)
                    elif isinstance(filled, np.ndarray) and filled.ndim == 2:
                        iq = filled[:, 0].astype(np.float32) + 1j * filled[:, 1].astype(
                            np.float32
                        )
                    elif isinstance(filled, np.ndarray):
                        iq = filled[0::2].astype(np.float32) + 1j * filled[1::2].astype(
                            np.float32
                        )

                    # Limit to last 2048 samples for performance
                    if len(iq) > 2048:
                        iq = iq[-2048:]

                    iq_info = f"IQ:{len(iq)} ci:{ci}"
                else:
                    iq_info = "IQ:no data"
            except Exception as e:
                iq_info = f"IQ:err {type(e).__name__}"
                iq = np.array([], dtype=np.complex64)

            # Time domain + constellation + modulation
            if len(iq) >= 2:
                self.__update_time(iq, self._time_view, self._time_scene)
                self.__update_const(iq, self._const_view, self._const_scene)
                self.__update_mod(iq, x, y)

    # ── Unchanged overrides ──────────────────────────────────

    def _eliminate_graphic_view(self):
        super()._eliminate_graphic_view()
        self.second_scene_manager.eliminate()
        self.second_spectrum_view.eliminate()
        self.ui.graphicsViewSpectrogram.clear()
        self.second_waterfall.clear()

    def create_connects(self):
        super().create_connects()
        self.graphics_view.freq_clicked.connect(self.on_graphics_view_freq_clicked)
        self.graphics_view.wheel_event_triggered.connect(
            self.on_graphics_view_wheel_event_triggered
        )
        self.device_settings_widget.ui.sliderGain.valueChanged.connect(
            self.on_slider_gain_value_changed
        )
        self.device_settings_widget.ui.sliderBasebandGain.valueChanged.connect(
            self.on_slider_baseband_gain_value_changed
        )
        self.device_settings_widget.ui.sliderIFGain.valueChanged.connect(
            self.on_slider_if_gain_value_changed
        )
        self.device_settings_widget.ui.spinBoxFreq.editingFinished.connect(
            self.on_spinbox_frequency_editing_finished
        )
        self.gain_timer.timeout.connect(
            self.device_settings_widget.ui.spinBoxGain.editingFinished.emit
        )
        self.if_gain_timer.timeout.connect(
            self.device_settings_widget.ui.spinBoxIFGain.editingFinished.emit
        )
        self.bb_gain_timer.timeout.connect(
            self.device_settings_widget.ui.spinBoxBasebandGain.editingFinished.emit
        )

    def init_device(self):
        self.device = VirtualDevice(
            self.backend_handler,
            self.selected_device_name,
            Mode.spectrum,
            device_ip="192.168.10.2",
            parent=self,
        )
        self._create_device_connects()
        self.update_dual_option()

    def set_dual_spectrum_visible(self, visible):
        """Show the secondary plots and channel labels when dual capture is enabled."""
        self.first_spectrum_label.setVisible(visible)
        self.second_spectrum_column.setVisible(visible)
        self.second_waterfall.setVisible(visible)
        self.first_time_label.setVisible(visible)
        self.second_time_group.setVisible(visible)
        # A shared grid keeps the divider aligned through the FFT, waterfall and IQ.
        span = 1 if visible else 2
        for row, widget in enumerate((
            self.first_spectrum_column, self.ui.graphicsViewSpectrogram, self.first_time_group
        )):
            self.plots_layout.addWidget(widget, row, 0, 1, span)

    @staticmethod
    def plot_column(label, view):
        """Keep a channel label and its plot in the same layout column."""
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label)
        layout.addWidget(view, 1)
        return column

    def on_dual_capture_toggled(self, checked):
        super().on_dual_capture_toggled(checked)
        self.set_dual_spectrum_visible(checked)

    def init_second_radio(self):
        super().init_second_radio()
        ui = self.second_settings.ui
        ui.spinBoxFreq.editingFinished.connect(self.clear_second_spectrum)
        gain_timer = QTimer(self.second_settings)
        gain_timer.setSingleShot(True)
        gain_timer.setInterval(250)
        ui.sliderGain.valueChanged.connect(lambda _: gain_timer.start())
        gain_timer.timeout.connect(ui.spinBoxGain.editingFinished.emit)

    def set_second_frequency(self, frequency):
        """Apply a frequency selected from SDR 2's spectrum to SDR 2's controls."""
        frequency_box = self.second_settings.ui.spinBoxFreq
        frequency_box.setValue(frequency)
        frequency_box.editingFinished.emit()

    def clear_second_spectrum(self):
        """Reset SDR 2's FFT, IQ waveform, and waterfall after a retune or Clear."""
        self.second_scene_manager.scene.center_freq = self.second_device.frequency
        self.second_scene_manager.clear_path()
        self.second_scene_manager.clear_peak()
        self.second_time_scene.clear()
        self.second_const_scene.clear()
        self.second_waterfall.clear()

    def draw_spectrum(self, device, manager, view):
        """Plot one receiver's FFT on a frequency axis centered on its own tuning."""
        x, y = device.spectrum
        if x is None or y is None:
            return x, y
        manager.scene.center_freq = device.frequency
        manager.scene.frequencies = x
        manager.plot_data = y
        manager.init_scene()
        manager.show_full_scene()
        self.fit_spectrum(view)
        return x, y

    def fit_spectrum(self, view):
        """Fit the frequency axis and reapply the amplitude scale on each redraw."""
        if view.sceneRect().isEmpty():
            return
        view.resetTransform()
        view.fitInView(view.sceneRect())
        view.scale(1, self.current_y_slider_value)
        view.centerOn(view.sceneRect().center())

    @pyqtSlot(int)
    def on_slider_y_scale_value_changed(self, new_value):
        self.current_y_slider_value = new_value
        self.fit_spectrum(self.graphics_view)
        if self.dual_capture.isChecked():
            self.fit_spectrum(self.second_spectrum_view)

    @pyqtSlot(QWheelEvent)
    def on_graphics_view_wheel_event_triggered(self, event: QWheelEvent):
        self.ui.sliderYscale.wheelEvent(event)

    @pyqtSlot(float)
    def on_graphics_view_freq_clicked(self, freq: float):
        self.device_settings_widget.ui.spinBoxFreq.setValue(freq)
        self.device_settings_widget.ui.spinBoxFreq.editingFinished.emit()

    @pyqtSlot()
    def on_spinbox_frequency_editing_finished(self):
        frequency = self.device_settings_widget.ui.spinBoxFreq.value()
        self.device.frequency = frequency
        self.scene_manager.scene.center_freq = frequency
        self.scene_manager.clear_path()
        self.scene_manager.clear_peak()

    @pyqtSlot()
    def on_start_clicked(self):
        super().on_start_clicked()
        self.start_receivers()

    @pyqtSlot()
    def on_device_started(self):
        self.ui.graphicsViewSpectrogram.clear()
        super().on_device_started()
        if self.capture_barrier is not None:
            self.clear_second_spectrum()
        self.device_settings_widget.ui.spinBoxPort.setEnabled(False)
        self.device_settings_widget.ui.lineEditIP.setEnabled(False)
        self.device_settings_widget.ui.cbDevice.setEnabled(False)
        self.ui.btnStart.setEnabled(False)

    @pyqtSlot()
    def on_device_stopped(self):
        self.device_settings_widget.ui.spinBoxPort.setEnabled(True)
        self.device_settings_widget.ui.lineEditIP.setEnabled(True)
        self.device_settings_widget.ui.cbDevice.setEnabled(True)
        super().on_device_stopped()

    @pyqtSlot()
    def on_clear_clicked(self):
        self.ui.graphicsViewSpectrogram.clear()
        self.scene_manager.clear_path()
        self.scene_manager.clear_peak()
        if self.second_device is not None:
            self.clear_second_spectrum()
        self._time_scene.clear()
        self._const_scene.clear()

    @pyqtSlot(int)
    def on_slider_gain_value_changed(self, value: int):
        self.gain_timer.start(250)

    @pyqtSlot(int)
    def on_slider_if_gain_value_changed(self, value: int):
        self.if_gain_timer.start(250)

    @pyqtSlot(int)
    def on_slider_baseband_gain_value_changed(self, value: int):
        self.bb_gain_timer.start(250)
