import os
import threading
import urllib.parse

from PyQt6.QtCore import QItemSelection, QItemSelectionModel, Qt, QUrl, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QAction, QDesktopServices, QIcon
from PyQt6.QtWidgets import QDockWidget, QLineEdit, QMessageBox

from urh.plugins.Kaiju import KaijuPayload
from urh.plugins.Kaiju.KaijuClient import KaijuClient, KaijuError
from urh.plugins.Kaiju.KaijuImageLoader import KaijuImageCache
from urh.plugins.Kaiju.KaijuJob import KaijuJob
from urh.plugins.Kaiju.KaijuResultCard import kaiju_icon
from urh.plugins.Kaiju.KaijuResultsWidget import KaijuResultsWidget
from urh.plugins.Plugin import ProtocolPlugin

DEFAULT_URL = "https://rolling.pandwarf.com/api/v1"

# Page of a task on the Kaiju website, relative to the host of the API URL
RESULT_PAGE_PATH = "/result/{task_id}"

# Index of the Plugins tab in the options dialog
OPTIONS_PLUGINS_TAB_INDEX = 3


class KaijuPlugin(ProtocolPlugin):
    token_checked = pyqtSignal(bool, str)  # success, message

    def __init__(self):
        super().__init__(name="Kaiju")
        self.icon_file = "kaiju.png"

        self.url = self.qsettings.value("url", DEFAULT_URL, type=str)
        self.token = self.qsettings.value("token", "", type=str)
        self.data_format = self.qsettings.value(
            "data_format", KaijuPayload.FORMAT_BITS, type=str
        )
        if self.data_format not in KaijuPayload.FORMATS:
            self.data_format = KaijuPayload.FORMAT_BITS
        self.send_decoded = self.qsettings.value("send_decoded", False, type=bool)
        self.one_request_per_message = self.qsettings.value(
            "one_request_per_message", False, type=bool
        )
        self.send_rf_parameters = self.qsettings.value(
            "send_rf_parameters", True, type=bool
        )
        self.frequency_mhz = self.qsettings.value("frequency_mhz", 0.0, type=float)
        self.poll_interval = self.qsettings.value("poll_interval", 1.0, type=float)
        self.timeout = self.qsettings.value("timeout", 120, type=int)

        self.main_window = None
        # True while the plugin selects messages in the Analysis tab, so they do not jump back to a decode
        self.__selecting_messages = False
        self.dock = None  # type: QDockWidget
        self.results_widget = None  # type: KaijuResultsWidget
        self.image_cache = KaijuImageCache(
            os.path.join(os.path.dirname(self.qsettings.fileName()), "kaiju_image_cache"),
            lambda: (self.url, self.token, self.timeout),
        )

        self.token_checked.connect(self.on_token_checked)
        self.enabled_changed.connect(self.on_enabled_changed)

    @property
    def icon(self) -> QIcon:
        """
        Kaiju icon, readable on light and dark themes.

        :return: the icon
        :rtype: QIcon
        """
        return kaiju_icon()

    @property
    def is_configured(self) -> bool:
        return bool(self.url.strip() and self.token.strip())

    def result_url(self, task_id: str) -> str:
        """
        Return the page of a task on the Kaiju website, on the host of the API URL.

        :param task_id: Kaiju task id
        :return: the URL, "" without task id
        """
        if not task_id:
            return ""
        parts = urllib.parse.urlsplit(self.url.strip() or DEFAULT_URL)
        return "{}://{}{}".format(parts.scheme, parts.netloc, RESULT_PAGE_PATH.format(task_id=task_id))

    def home_url(self) -> str:
        """
        Return the home page of the Kaiju website, on the host of the API URL.

        :return: the URL
        """
        parts = urllib.parse.urlsplit(self.url.strip() or DEFAULT_URL)
        return "{}://{}/".format(parts.scheme, parts.netloc)

    def create_client(self, timeout: float = 30) -> KaijuClient:
        """
        Create a client with the current settings.

        :param timeout: timeout of each HTTP request, in seconds
        :return: the client
        """
        return KaijuClient(self.url, self.token, timeout=timeout)

    def create_job(self, body: dict, task_id: str = "") -> KaijuJob:
        """
        Create a job with the current settings. The job is not started.

        :param body: analyze/detailed request body, None when only polling an existing task
        :param task_id: task to poll instead of sending the body, "" to send the body
        :return: the job
        """
        return KaijuJob(self.create_client(), body, self.poll_interval, self.timeout, task_id)

    # region Settings

    def create_connects(self):
        frame = self.settings_frame
        frame.lineEditUrl.setText(self.url)
        frame.lineEditUrl.setPlaceholderText(DEFAULT_URL)
        frame.lineEditToken.setText(self.token)
        frame.comboBoxFormat.setCurrentIndex(
            KaijuPayload.FORMATS.index(self.data_format)
        )
        frame.checkBoxDecoded.setChecked(self.send_decoded)
        frame.checkBoxOneRequestPerMessage.setChecked(self.one_request_per_message)
        frame.checkBoxRfParameters.setChecked(self.send_rf_parameters)
        frame.spinBoxFrequency.setValue(self.frequency_mhz)
        frame.spinBoxPollInterval.setValue(self.poll_interval)
        frame.spinBoxTimeout.setValue(self.timeout)
        self.__update_settings_enabled_state()

        frame.lineEditUrl.editingFinished.connect(self.on_url_edited)
        frame.lineEditToken.textChanged.connect(self.on_token_changed)
        frame.checkBoxShowToken.toggled.connect(self.on_show_token_toggled)
        frame.btnTestToken.clicked.connect(self.on_btn_test_token_clicked)
        frame.btnOpenKaijuWebsite.setIcon(kaiju_icon())
        frame.btnOpenKaijuWebsite.clicked.connect(self.on_btn_open_kaiju_website_clicked)
        frame.comboBoxFormat.currentIndexChanged.connect(self.on_format_changed)
        frame.checkBoxDecoded.toggled.connect(self.on_decoded_toggled)
        frame.checkBoxOneRequestPerMessage.toggled.connect(
            self.on_one_request_per_message_toggled
        )
        frame.checkBoxRfParameters.toggled.connect(self.on_rf_parameters_toggled)
        frame.spinBoxFrequency.valueChanged.connect(self.on_frequency_changed)
        frame.spinBoxPollInterval.valueChanged.connect(self.on_poll_interval_changed)
        frame.spinBoxTimeout.valueChanged.connect(self.on_timeout_changed)
        frame.btnClearImageCache.clicked.connect(self.on_btn_clear_image_cache_clicked)

    def __update_settings_enabled_state(self):
        """
        Disable the settings that do not apply to the selected data format.

        :return: None
        """
        frame = self.settings_frame
        is_durations = self.data_format == KaijuPayload.FORMAT_DURATIONS
        frame.checkBoxDecoded.setEnabled(not is_durations)
        frame.spinBoxFrequency.setEnabled(self.send_rf_parameters)

    @pyqtSlot()
    def on_url_edited(self):
        self.url = self.settings_frame.lineEditUrl.text().strip() or DEFAULT_URL
        self.settings_frame.lineEditUrl.setText(self.url)
        self.qsettings.setValue("url", self.url)

    @pyqtSlot()
    def on_btn_open_kaiju_website_clicked(self):
        self.on_url_edited()
        QDesktopServices.openUrl(QUrl(self.home_url()))

    @pyqtSlot(str)
    def on_token_changed(self, text: str):
        self.token = text.strip()
        self.qsettings.setValue("token", self.token)
        self.settings_frame.labelTestResult.clear()

    @pyqtSlot(bool)
    def on_show_token_toggled(self, checked: bool):
        self.settings_frame.lineEditToken.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )

    @pyqtSlot(int)
    def on_format_changed(self, index: int):
        self.data_format = KaijuPayload.FORMATS[index]
        self.qsettings.setValue("data_format", self.data_format)
        self.__update_settings_enabled_state()

    @pyqtSlot(bool)
    def on_decoded_toggled(self, checked: bool):
        self.send_decoded = checked
        self.qsettings.setValue("send_decoded", checked)

    @pyqtSlot(bool)
    def on_one_request_per_message_toggled(self, checked: bool):
        self.one_request_per_message = checked
        self.qsettings.setValue("one_request_per_message", checked)

    @pyqtSlot(bool)
    def on_rf_parameters_toggled(self, checked: bool):
        self.send_rf_parameters = checked
        self.qsettings.setValue("send_rf_parameters", checked)
        self.__update_settings_enabled_state()

    @pyqtSlot(float)
    def on_frequency_changed(self, value: float):
        self.frequency_mhz = value
        self.qsettings.setValue("frequency_mhz", value)

    @pyqtSlot(float)
    def on_poll_interval_changed(self, value: float):
        self.poll_interval = value
        self.qsettings.setValue("poll_interval", value)

    @pyqtSlot(int)
    def on_timeout_changed(self, value: int):
        self.timeout = value
        self.qsettings.setValue("timeout", value)

    @pyqtSlot()
    def on_btn_clear_image_cache_clicked(self):
        removed = self.image_cache.clear()
        self.settings_frame.labelImageCache.setText(
            "{} cached image{} deleted.".format(removed, "s" if removed != 1 else "")
        )

    @pyqtSlot()
    def on_btn_test_token_clicked(self):
        self.on_url_edited()
        if not self.token:
            self.on_token_checked(False, "Enter your API token first.")
            return

        self.settings_frame.btnTestToken.setEnabled(False)
        self.settings_frame.labelTestResult.setText("Connecting...")
        client = self.create_client(timeout=15)
        threading.Thread(target=self.__check_token, args=(client,), daemon=True).start()

    def __check_token(self, client: KaijuClient):
        """
        Check the token in a background thread and report the result with token_checked.

        :param client: client to check
        :return: None
        """
        try:
            client.check_token()
            self.token_checked.emit(True, "Token accepted.")
        except KaijuError as e:
            self.token_checked.emit(False, str(e))

    @pyqtSlot(bool, str)
    def on_token_checked(self, success: bool, message: str):
        try:
            frame = self.settings_frame
            frame.btnTestToken.setEnabled(True)
            frame.labelTestResult.setStyleSheet("" if success else "color: red")
            frame.labelTestResult.setText(message)
        except RuntimeError:
            pass  # options dialog closed in the meantime

    # endregion

    # region Dock

    def set_main_window(self, main_window):
        self.main_window = main_window
        self.on_enabled_changed()

    @pyqtSlot()
    def on_enabled_changed(self):
        if self.main_window is None:
            return

        if self.enabled and self.dock is None:
            self.__create_dock()
        elif not self.enabled and self.dock is not None:
            self.__remove_dock()

    def __create_dock(self):
        """
        Add the Kaiju dock at the bottom of the main window and its toggle action to the Edit menu.

        :return: None
        """
        self.results_widget = KaijuResultsWidget(
            job_factory=self.create_job,
            image_cache=self.image_cache,
            go_to_messages=self.go_to_messages,
            send_selection=self.send_selection,
            result_url=self.result_url,
            clear_selection=self.clear_selection,
        )
        self.dock = QDockWidget("Kaiju", self.main_window)
        self.dock.setObjectName("dockKaiju")
        self.dock.setWindowIcon(self.icon)
        self.dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.dock.setWidget(self.results_widget)
        for checkbox, key in (
            (self.results_widget.chk_jump_to_messages, "jump_to_messages"),
            (self.results_widget.chk_jump_to_decode, "jump_to_decode"),
        ):
            checkbox.setChecked(self.qsettings.value(key, False, type=bool))
            checkbox.toggled.connect(lambda checked, k=key: self.qsettings.setValue(k, checked))
        table = self.__analysis_table()
        if table is not None:
            table.selectionModel().selectionChanged.connect(self.on_analysis_selection_changed)
        self.main_window.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.dock)

        action = self.dock.toggleViewAction()
        action.setIcon(self.icon)
        action.setText("Kaiju panel")
        action.setToolTip("Show or hide the results of the Kaiju rolling code analyzer")
        menu = self.__view_menu()
        if menu is not None:
            # After Show file tree and Fullscreen, the other actions showing parts of the window
            anchor = getattr(self.main_window.ui, "actionFullscreen_mode", None)
            actions = menu.actions()
            if anchor in actions and actions.index(anchor) + 1 < len(actions):
                menu.insertAction(actions[actions.index(anchor) + 1], action)
            else:
                menu.addAction(action)

    def __remove_dock(self):
        """
        Remove the Kaiju dock and its toggle action, stop following its jobs.

        :return: None
        """
        for job in self.results_widget.jobs:
            job.cancel()
        table = self.__analysis_table()
        if table is not None:
            try:
                table.selectionModel().selectionChanged.disconnect(self.on_analysis_selection_changed)
            except TypeError:
                pass
        menu = self.__view_menu()
        if menu is not None:
            menu.removeAction(self.dock.toggleViewAction())
        self.main_window.removeDockWidget(self.dock)
        self.dock.deleteLater()
        self.dock = None
        self.results_widget = None

    def __view_menu(self):
        """
        Return the menu holding the actions showing parts of the main window. URH has no View menu,
        Show file tree and Fullscreen are in the Edit menu.

        :return: the menu, None if the main window has none
        :rtype: QMenu | None
        """
        return getattr(getattr(self.main_window, "ui", None), "menuEdit", None)

    def __analysis_table(self):
        """
        Return the protocol table of the Analysis tab.

        :return: the table, None if the main window has none
        :rtype: ProtocolTableView | None
        """
        controller = getattr(self.main_window, "compare_frame_controller", None)
        return controller.ui.tblViewProtocol if controller is not None else None

    @pyqtSlot()
    def on_analysis_selection_changed(self):
        widget = self.results_widget
        if widget is None or self.__selecting_messages or not widget.chk_jump_to_decode.isChecked():
            return
        table = self.__analysis_table()
        rows = table.selected_rows
        if not rows:
            return
        row = table.currentIndex().row() if table.currentIndex().row() in rows else rows[0]
        messages = self.main_window.compare_frame_controller.proto_analyzer.messages
        if row < len(messages) and widget.select_job_of_message(messages[row]):
            self.show_dock()

    def show_dock(self):
        """
        Show the Kaiju dock and bring it to the front.

        :return: None
        """
        if self.dock is None:
            return
        self.dock.show()
        self.dock.raise_()

    def go_to_messages(self, messages: list) -> bool:
        """
        Select messages in the protocol table of the Analysis tab and show this tab.

        :param messages: messages to select
        :type messages: list of Message
        :return: False if none of the messages is shown in the Analysis tab
        """
        controller = getattr(self.main_window, "compare_frame_controller", None)
        if controller is None:
            return False
        shown = controller.proto_analyzer.messages
        rows = [i for i, msg in enumerate(shown) if any(msg is m for m in messages)]
        if not rows:
            return False

        ui = getattr(self.main_window, "ui", None)
        if ui is not None and hasattr(ui, "tab_protocol"):
            ui.tabWidget.setCurrentWidget(ui.tab_protocol)

        table = controller.ui.tblViewProtocol
        model = table.model()
        last_column = max(model.columnCount() - 1, 0)
        selection = QItemSelection()
        for row in rows:
            selection.select(model.index(row, 0), model.index(row, last_column))
        self.__selecting_messages = True
        try:
            table.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        finally:
            self.__selecting_messages = False
        table.scrollTo(model.index(rows[0], 0))
        return True

    # endregion

    # region Actions

    def get_action(self, parent, undo_stack, sel_range, protocol, view: int):
        """
        Return the action sending the messages selected in the Analysis tab to Kaiju.

        :param parent: protocol table of the Analysis tab
        :type parent: ProtocolTableView
        :param undo_stack: not used, sending data cannot be undone
        :param sel_range: not used, whole messages are sent
        :param protocol: protocol shown in the table
        :type protocol: ProtocolAnalyzer
        :param view: not used
        :return: the action, or None if no message is selected
        :rtype: QAction | None
        """
        rows = parent.selected_rows
        if not rows:
            return None

        messages = [protocol.messages[row] for row in rows]
        return self.__create_action(parent, messages, self.__row_protocols(parent, rows))

    @staticmethod
    def __row_protocols(table, rows: list) -> list:
        """
        Return the protocol owning each row of the protocol table of the Analysis tab.

        :param table: protocol table of the Analysis tab
        :param rows: rows of the table
        :return: protocol of each row, None if unknown
        :rtype: list of ProtocolAnalyzer
        """
        controller = getattr(table, "controller", None)
        rows_for_protocols = getattr(controller, "rows_for_protocols", {})
        return [
            next((p for p, p_rows in rows_for_protocols.items() if row in p_rows), None)
            for row in rows
        ]

    def get_interpretation_action(self, parent, protocol, messages: list, view: int):
        """
        Return the actions sending the data selected in the Interpretation tab to Kaiju, in every signal.
        When only a part of the messages is selected, a first action sends the selected bits only.

        :param parent: text view showing the demodulated data, or signal view
        :param protocol: protocol of the signal
        :type protocol: ProtocolAnalyzer
        :param messages: messages covered by the selection of parent
        :type messages: list of Message
        :param view: not used, the views know their view
        :return: the action sending the whole messages, preceded by the one sending the selected bits
        :rtype: QAction | list of QAction
        """
        selection = self.interpretation_selection(parent)
        if not selection:
            return self.__create_action(parent, messages, [protocol] * len(messages))

        all_messages, all_protocols = [], []
        for selected_protocol, ranges in selection:
            all_messages.extend(selected_protocol.messages[i] for i, _, _, _ in ranges)
            all_protocols.extend([selected_protocol] * len(ranges))
        whole_action = self.__create_action(parent, all_messages, all_protocols)
        if all(
            start == 0 and end == len(p.messages[i].plain_bits)
            for p, ranges in selection
            for i, start, end, _ in ranges
        ):
            return whole_action

        num_bits = sum(end - start for _, ranges in selection for _, start, end, _ in ranges)
        text = "Send selected {} bit{} to Kaiju".format(num_bits, "s" if num_bits > 1 else "")
        action = QAction(self.icon, text, parent)
        action.setToolTip("Analyze only the selected part of the messages with Kaiju")
        action.triggered.connect(lambda: self.send_parts(parent, selection))
        return [action, whole_action]

    def interpretation_selection(self, clicked_view=None) -> list:
        """
        Return the bits selected in every signal of the Interpretation tab. In each signal, the selection of the
        clicked view is used, else the selection of the signal view, else the one of the text view.

        :param clicked_view: view of the Interpretation tab the context menu was opened in, None if any
        :return: (protocol, bit ranges) for each signal with a selection, in the order of the signals.
                 Bit ranges are (message index, first bit, end bit excluded, keep pause).
        :rtype: list of tuple[ProtocolAnalyzer, list]
        """
        controller = getattr(self.main_window, "signal_tab_controller", None)
        frames = controller.signal_frames if controller is not None else []
        result = []
        for frame in frames:
            views = [frame.ui.txtEdProto, frame.ui.gvSignal]
            if clicked_view in views:
                ranges = clicked_view.selected_bit_ranges()
            else:
                ranges = frame.ui.gvSignal.selected_bit_ranges() or frame.ui.txtEdProto.selected_bit_ranges()
            if ranges:
                result.append((frame.proto_analyzer, ranges))

        # A view outside of the signal frames, e.g. without main window
        if clicked_view is not None and not frames and hasattr(clicked_view, "selected_bit_ranges"):
            ranges = clicked_view.selected_bit_ranges()
            if ranges and getattr(clicked_view, "protocol", None) is not None:
                result.append((clicked_view.protocol, ranges))
        return result

    def clear_selection(self):
        """
        Unselect the messages and the signal parts selected in every signal of the Interpretation tab,
        and the rows selected in the Analysis tab.

        :return: None
        """
        controller = getattr(self.main_window, "signal_tab_controller", None)
        for frame in controller.signal_frames if controller is not None else []:
            cursor = frame.ui.txtEdProto.textCursor()
            cursor.clearSelection()
            frame.ui.txtEdProto.setTextCursor(cursor)
            frame.ui.gvSignal.clear_horizontal_selection()
        table = self.__analysis_table()
        if table is not None:
            table.clearSelection()

    def send_parts(self, parent, selection: list):
        """
        Send parts of the messages of one or more signals to Kaiju.

        :param parent: view the request comes from, used for message boxes
        :param selection: (protocol, bit ranges) for each signal, see interpretation_selection()
        :return: the started jobs
        :rtype: list of KaijuJob
        """
        originals, parts, protocols, bit_ranges = [], [], [], []
        for protocol, ranges in selection:
            for i, start, end, pause in ranges:
                message = protocol.messages[i]
                originals.append(message)
                parts.append(KaijuPayload.slice_message(message, start, end, pause))
                protocols.append(protocol)
                bit_ranges.append((start, end))
        return self.send(parent, parts, protocols, originals, bit_ranges)

    def send_bit_ranges(self, parent, protocol, ranges: list):
        """
        Send parts of the messages of a signal to Kaiju.

        :param parent: view the request comes from, used for message boxes
        :param protocol: protocol of the signal
        :type protocol: ProtocolAnalyzer
        :param ranges: (message index, first bit, end bit excluded, keep pause) for each part
        :return: the started jobs
        :rtype: list of KaijuJob
        """
        return self.send_parts(parent, [(protocol, ranges)])

    def send_selection(self):
        """
        Send the data selected in the current tab: the selected text or signal part of the Interpretation tab
        (whole messages or parts of them) or the selected rows of the Analysis tab.

        :return: the started jobs, empty if nothing is selected
        :rtype: list of KaijuJob
        """
        ui = getattr(self.main_window, "ui", None)
        current = ui.tabWidget.currentWidget() if ui is not None else None

        if current is getattr(ui, "tab_interpretation", None):
            selection = self.interpretation_selection()
            if selection:
                return self.send_parts(self.main_window.signal_tab_controller, selection)
        elif current is getattr(ui, "tab_protocol", None):
            controller = self.main_window.compare_frame_controller
            table = controller.ui.tblViewProtocol
            rows = table.selected_rows
            if rows:
                messages = [controller.proto_analyzer.messages[row] for row in rows]
                return self.send(table, messages, self.__row_protocols(table, rows))

        QMessageBox.information(
            self.results_widget,
            "Kaiju",
            "Select messages or a part of them (text or signal) in the Interpretation tab, "
            "or messages in the Analysis tab, then send them to Kaiju.",
        )
        return []

    def __create_action(self, parent, messages: list, protocols: list) -> QAction:
        """
        Create the context menu action sending messages to Kaiju.

        :param parent: widget showing the messages
        :param messages: messages to send
        :param protocols: protocol owning each message, None if unknown
        :return: the action
        """
        n = len(messages)
        text = "Send {} message{} to Kaiju".format(n, "s" if n > 1 else "")
        action = QAction(self.icon, text, parent)
        action.setToolTip("Analyze the selected messages with the Kaiju rolling code analyzer")
        action.triggered.connect(lambda: self.send(parent, messages, protocols))
        return action

    def send(self, parent, messages: list, protocols: list, originals: list = None, bit_ranges: list = None):
        """
        Send messages to Kaiju and show the results in the Kaiju dock.

        :param parent: widget the request comes from, used for message boxes
        :param messages: messages to send
        :type messages: list of Message
        :param protocols: protocol owning each message, None if unknown
        :type protocols: list of ProtocolAnalyzer
        :param originals: message each sent message was cut from, None when whole messages are sent
        :type originals: list of Message
        :param bit_ranges: (first bit, end bit excluded) cut from each original message, None for whole messages
        :type bit_ranges: list of tuple[int, int]
        :return: the started jobs
        :rtype: list of KaijuJob
        """
        originals = originals or messages
        bit_ranges = bit_ranges or [None] * len(messages)
        main_window = parent.window()
        if not self.is_configured:
            self.__ask_for_token(parent, main_window)
            return []

        signals = [getattr(p, "signal", None) for p in protocols]
        frequency = self.frequency_mhz * 1e6 or self.__project_frequency(main_window)

        if self.one_request_per_message:
            groups = [[i] for i in range(len(messages))]
        else:
            groups = [list(range(len(messages)))]

        try:
            bodies = [
                KaijuPayload.build_request_body(
                    [messages[i] for i in group],
                    [signals[i] for i in group],
                    self.data_format,
                    self.send_decoded,
                    self.send_rf_parameters,
                    frequency,
                )
                for group in groups
            ]
        except ValueError as e:
            QMessageBox.warning(parent, "Kaiju", str(e))
            return []

        jobs = []
        for group, body in zip(groups, bodies):
            job = self.create_job(body)
            source = self.__describe(
                [originals[i] for i in group], [protocols[i] for i in group], [bit_ranges[i] for i in group]
            )
            if self.results_widget is not None:
                self.results_widget.add_job(job, source, [originals[i] for i in group])
            job.start()
            jobs.append(job)

        self.show_dock()
        if hasattr(main_window, "statusBar"):
            main_window.statusBar().showMessage("Sent to Kaiju, results in the Kaiju panel.", 5000)
        return jobs

    @staticmethod
    def __describe(messages: list, protocols: list, bit_ranges: list) -> str:
        """
        Describe sent messages as the name of their protocol and their numbers,
        e.g. "remote #1, #2" or "remote #3 bits 8-71" for a part of a message.

        :param messages: sent messages, or the messages the sent parts were cut from
        :param protocols: protocol owning each message, None if unknown
        :param bit_ranges: (first bit, end bit excluded) of each sent part, None for a whole message
        :return: the description
        """
        parts = {}
        for msg, proto, bit_range in zip(messages, protocols, bit_ranges):
            name = proto.name if proto is not None else "?"
            index = next(
                (i for i, m in enumerate(getattr(proto, "messages", [])) if m is msg), -1
            )
            number = "#{}".format(index + 1) if index >= 0 else "?"
            if bit_range is not None:
                number += " bits {}-{}".format(bit_range[0], bit_range[1] - 1)
            parts.setdefault(name, []).append(number)
        return "; ".join("{} {}".format(name, ", ".join(nums)) for name, nums in parts.items())

    @staticmethod
    def __project_frequency(main_window) -> float:
        """
        Return the frequency configured in the project.

        :param main_window: main window of URH
        :return: frequency in Hz, 0 if unknown
        """
        project_manager = getattr(main_window, "project_manager", None)
        if project_manager is None:
            return 0
        return float(project_manager.device_conf.get("frequency", 0) or 0)

    @staticmethod
    def __ask_for_token(parent, main_window):
        """
        Tell the user to configure the API token and offer to open the plugin settings.

        :param parent: parent of the message box
        :param main_window: main window of URH
        :return: None
        """
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Kaiju")
        box.setText(
            "Set your Kaiju API token in Edit > Options > Plugins > Kaiju before sending data.\n\n"
            "Find it in Kaiju: profile dropdown > My Profile > API token."
        )
        open_button = None
        if hasattr(main_window, "show_options_dialog_specific_tab"):
            open_button = box.addButton("Open settings", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if open_button is not None and box.clickedButton() == open_button:
            main_window.show_options_dialog_specific_tab(OPTIONS_PLUGINS_TAB_INDEX)

    # endregion
