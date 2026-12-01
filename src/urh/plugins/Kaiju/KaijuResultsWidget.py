import json
import time
import uuid

from PyQt6.QtCore import QPointF, QSize, Qt, QUrl, pyqtSlot
from PyQt6.QtGui import QAction, QBrush, QColor, QDesktopServices, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSplitter,
    QStyle,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from urh.plugins.Kaiju.KaijuJob import KaijuJob
from urh.plugins.Kaiju.KaijuResultCard import (
    STATUS_COLORS,
    STATUS_DECODED,
    STATUS_RUNNING,
    KaijuResultCard,
    format_counter,
    kaiju_icon,
    result_status,
)

COLUMN_TIME, COLUMN_STATUS, COLUMN_BRAND_MODEL, COLUMN_SERIAL, COLUMN_COUNTER = range(5)
COLUMN_SOURCE, COLUMN_TYPE, COLUMN_BUTTON, COLUMN_CIPHER, COLUMN_ENCODER = range(5, 10)
HEADERS = [
    "Time",
    "Status",
    "Brand / Model",
    "Serial",
    "Counter",
    "Source",
    "Type",
    "Button",
    "Cipher",
    "Encoder",
]

# Columns showing a key of remoteData (or tpmsData)
REMOTE_COLUMNS = {
    COLUMN_SERIAL: "serialNumberHex",
    COLUMN_COUNTER: "syncCounter",
    COLUMN_TYPE: "type",
    COLUMN_BUTTON: "buttonValue",
    COLUMN_CIPHER: "cipher",
    COLUMN_ENCODER: "encoder",
}

# Columns hidden by default, shown with the context menu of the header
HIDDEN_COLUMNS = (COLUMN_SOURCE, COLUMN_TYPE, COLUMN_BUTTON, COLUMN_CIPHER, COLUMN_ENCODER)

# Raw streams are echoed back in rxTxConfig, they are long and add nothing to the result
HIDDEN_DETAIL_KEYS = ("rawBitStream", "rawHexStream", "rawDurationStream")

COLOR_FAILED = QColor(Qt.GlobalColor.red)
COLOR_RUNNING = QColor(Qt.GlobalColor.gray)

TAB_RESULT, TAB_RAW_JSON, TAB_REQUEST = range(3)


def status_icon(status: int) -> QIcon:
    """
    Return a colored dot for a status of the request list.

    :param status: one of the STATUS_* constants of KaijuResultCard
    :return: the icon
    """
    pixmap = QPixmap(12, 12)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(STATUS_COLORS[status]))
    painter.drawEllipse(1, 1, 10, 10)
    painter.end()
    return QIcon(pixmap)


JUMP_ICON_SIZE = QSize(44, 16)


def jump_icon(from_icon: QIcon, to_icon: QIcon, arrow_color: QColor) -> QIcon:
    """
    Draw an icon showing a jump from one thing to another: [from] -> [to].

    :param from_icon: icon of the clicked thing
    :param to_icon: icon of the thing jumped to
    :param arrow_color: color of the arrow
    :return: the icon, JUMP_ICON_SIZE wide
    """
    width, height = JUMP_ICON_SIZE.width(), JUMP_ICON_SIZE.height()
    pixmap = QPixmap(JUMP_ICON_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.drawPixmap(0, 0, from_icon.pixmap(height, height))
    painter.drawPixmap(width - height, 0, to_icon.pixmap(height, height))
    middle = height / 2
    painter.setPen(QPen(arrow_color, 1.5))
    painter.drawLine(QPointF(height + 2, middle), QPointF(width - height - 4, middle))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(arrow_color)
    tip = width - height - 2
    painter.drawPolygon(QPolygonF([QPointF(tip, middle), QPointF(tip - 5, middle - 4), QPointF(tip - 5, middle + 4)]))
    painter.end()
    return QIcon(pixmap)


class RequestTreeWidget(QTreeWidget):
    """
    Request list drawing a hint while it is empty.
    """

    def __init__(self, placeholder_text: str, parent=None):
        """
        :param placeholder_text: hint drawn while the list is empty
        :param parent: parent widget
        """
        super().__init__(parent)
        self.placeholder_text = placeholder_text

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.topLevelItemCount() > 0:
            return
        painter = QPainter(self.viewport())
        painter.setPen(self.palette().placeholderText().color())
        painter.drawText(
            self.viewport().rect().adjusted(10, 10, -10, -10),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            self.placeholder_text,
        )
        painter.end()


class KaijuResultsWidget(QWidget):
    """
    Content of the Kaiju dock: the requests sent to Kaiju on the left, the result of the selected one on the right.
    """

    def __init__(
        self,
        job_factory=None,
        image_cache=None,
        go_to_messages=None,
        send_selection=None,
        result_url=None,
        clear_selection=None,
        parent=None,
    ):
        """
        :param job_factory: creates a job polling an existing task: job_factory(body, task_id) -> KaijuJob.
                            Without it, the task id of a request cannot be changed.
        :param image_cache: downloads the pictures of the remotes, None to never download them
        :type image_cache: KaijuImageCache
        :param go_to_messages: selects sent messages in the Analysis tab: go_to_messages(messages) -> bool.
                               Without it, the Go to messages button stays disabled.
        :param send_selection: sends the data selected in URH to Kaiju: send_selection() -> list of KaijuJob.
                               Without it, the Send selected to Kaiju button is hidden.
        :param result_url: returns the page of a task on the Kaiju website: result_url(task_id) -> str.
                           Without it, the results cannot be opened on the website.
        :param clear_selection: unselects the messages and samples selected in URH: clear_selection() -> None.
                                Without it, the Unselect all button is hidden.
        :param parent: parent widget
        """
        super().__init__(parent)
        self.job_factory = job_factory
        self.go_to_messages = go_to_messages
        self.send_selection = send_selection
        self.result_url = result_url
        self.clear_selection = clear_selection
        # True while the current request is changed by code, so the selection does not jump to the messages
        self.__selecting_by_code = False
        self.jobs = []  # type: list[KaijuJob]
        self.results = {}  # type: dict[KaijuJob, dict]
        # Description and sent messages of each job, kept apart from results as they are not JSON
        self.sources = {}  # type: dict[KaijuJob, tuple[str, list]]

        style = self.style()
        self.btn_send_selection = self.__tool_button(
            kaiju_icon(),
            self.tr(
                "Send the data selected in the current tab to Kaiju: the selected text or signal part of the "
                "Interpretation tab (whole messages or a part of them) or the selected rows of the Analysis tab."
            ),
        )
        self.btn_send_selection.setText(self.tr("Send selected to Kaiju"))
        self.btn_send_selection.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_send_selection.setVisible(send_selection is not None)
        clear_icon = QIcon.fromTheme("edit-select-none")
        if clear_icon.isNull():
            clear_icon = style.standardIcon(QStyle.StandardPixmap.SP_DialogCancelButton)
        self.btn_clear_selection = self.__tool_button(
            clear_icon,
            self.tr(
                "Unselect all the messages and signal parts selected in the Interpretation tab (in every signal) "
                "and in the Analysis tab, so the next Send selected to Kaiju only sends what you select next."
            ),
        )
        self.btn_clear_selection.setText(self.tr("Unselect all"))
        self.btn_clear_selection.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_clear_selection.setVisible(clear_selection is not None)
        self.btn_stop = self.__tool_button(
            style.standardIcon(QStyle.StandardPixmap.SP_MediaStop),
            self.tr("Stop polling the selected request. The task keeps running on the Kaiju server."),
        )
        self.btn_stop.setEnabled(False)
        self.btn_poll_task = self.__tool_button(
            style.standardIcon(QStyle.StandardPixmap.SP_BrowserReload),
            self.tr(
                "Poll task id...\nPoll another task id for the selected request and read its result. "
                "Without selection, poll a task id in a new row."
            ),
        )
        self.btn_poll_task.setEnabled(job_factory is not None)
        self.btn_clear = self.__tool_button(
            style.standardIcon(QStyle.StandardPixmap.SP_DialogResetButton),
            self.tr("Remove the finished requests from the list"),
        )
        self.label_summary = QLabel()

        messages_icon = style.standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView)
        arrow_color = self.palette().text().color()
        self.chk_jump_to_messages = QCheckBox()
        self.chk_jump_to_messages.setIcon(jump_icon(kaiju_icon(), messages_icon, arrow_color))
        self.chk_jump_to_messages.setIconSize(JUMP_ICON_SIZE)
        self.chk_jump_to_messages.setToolTip(
            self.tr(
                "Jump to the messages: clicking a request in the Kaiju panel selects "
                "the messages it was sent from in the Analysis tab."
            )
        )
        self.chk_jump_to_messages.setEnabled(go_to_messages is not None)
        self.chk_jump_to_decode = QCheckBox()
        self.chk_jump_to_decode.setIcon(jump_icon(messages_icon, kaiju_icon(), arrow_color))
        self.chk_jump_to_decode.setIconSize(JUMP_ICON_SIZE)
        self.chk_jump_to_decode.setToolTip(
            self.tr(
                "Jump to the decode: clicking a message in the Analysis tab selects "
                "the latest Kaiju request sent with this message."
            )
        )

        self.tree_requests = RequestTreeWidget(
            self.tr("Select messages, right click and choose Send to Kaiju.")
        )
        self.tree_requests.setHeaderLabels([self.tr(h) for h in HEADERS])
        self.tree_requests.setRootIsDecorated(False)
        self.tree_requests.setAlternatingRowColors(True)
        self.tree_requests.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header = self.tree_requests.header()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(False)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        for column in HIDDEN_COLUMNS:
            self.tree_requests.setColumnHidden(column, True)

        self.result_card = KaijuResultCard(image_cache)

        self.tree_details = QTreeWidget()
        self.tree_details.setHeaderLabels([self.tr("Field"), self.tr("Value")])
        self.tree_details.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )

        self.tree_request_body = QTreeWidget()
        self.tree_request_body.setHeaderLabels([self.tr("Field"), self.tr("Value")])
        self.tree_request_body.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )

        self.tab_details = QTabWidget()
        self.tab_details.addTab(self.result_card, self.tr("Result"))
        self.tab_details.addTab(self.tree_details, self.tr("Raw JSON"))
        self.tab_details.addTab(self.tree_request_body, self.tr("Request"))

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.tree_requests)
        self.splitter.addWidget(self.tab_details)
        self.splitter.setStretchFactor(0, 35)
        self.splitter.setStretchFactor(1, 65)
        self.splitter.setSizes([350, 650])

        toolbar_layout = QHBoxLayout()
        toolbar_layout.addWidget(self.btn_send_selection)
        toolbar_layout.addWidget(self.btn_clear_selection)
        toolbar_layout.addSpacing(10)
        toolbar_layout.addWidget(self.btn_stop)
        toolbar_layout.addWidget(self.btn_poll_task)
        toolbar_layout.addWidget(self.btn_clear)
        toolbar_layout.addSpacing(10)
        toolbar_layout.addWidget(self.label_summary, 1)
        toolbar_layout.addWidget(self.chk_jump_to_messages)
        toolbar_layout.addSpacing(6)
        toolbar_layout.addWidget(self.chk_jump_to_decode)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.addLayout(toolbar_layout)
        layout.addWidget(self.splitter, 1)

        self.btn_send_selection.clicked.connect(self.on_btn_send_selection_clicked)
        self.btn_clear_selection.clicked.connect(self.on_btn_clear_selection_clicked)
        self.btn_clear.clicked.connect(self.on_btn_clear_clicked)
        self.btn_stop.clicked.connect(self.on_btn_stop_clicked)
        self.btn_poll_task.clicked.connect(self.on_btn_poll_task_clicked)
        self.tree_requests.currentItemChanged.connect(self.on_current_request_changed)
        self.tree_requests.customContextMenuRequested.connect(
            self.on_requests_context_menu_requested
        )
        header.customContextMenuRequested.connect(self.on_header_context_menu_requested)
        self.result_card.go_to_messages_clicked.connect(self.on_go_to_messages_clicked)
        self.result_card.poll_task_clicked.connect(self.on_btn_poll_task_clicked)
        self.result_card.open_in_kaiju_clicked.connect(self.on_open_in_kaiju_clicked)
        self.result_card.btn_poll_task.setEnabled(job_factory is not None)

        self.__update_summary()

    def __tool_button(self, icon: QIcon, tooltip: str) -> QToolButton:
        """
        Create an icon button of the toolbar.

        :param icon: icon of the button
        :param tooltip: tooltip of the button
        :return: the button
        """
        button = QToolButton()
        button.setIcon(icon)
        button.setIconSize(QSize(16, 16))
        button.setAutoRaise(True)
        button.setToolTip(tooltip)
        return button

    def add_job(self, job: KaijuJob, source: str, messages: list = None):
        """
        List a job and follow its progress. The job must not be started yet.

        :param job: job to follow
        :param source: description of the sent data, e.g. the signal name and message numbers
        :param messages: sent messages, used by Go to messages. None if unknown.
        :type messages: list of Message
        :return: None
        """
        item = QTreeWidgetItem(self.tree_requests)
        item.setText(COLUMN_SOURCE, source)
        item.setToolTip(COLUMN_TIME, source)
        self.jobs.append(job)
        self.sources[job] = (source, messages or [])
        self.__follow(job, item)
        self.__select_by_code(item)

    def __select_by_code(self, item: QTreeWidgetItem):
        """
        Make a row current without jumping to its messages.

        :param item: row to select
        :return: None
        """
        self.__selecting_by_code = True
        try:
            self.tree_requests.setCurrentItem(item)
            self.tree_requests.scrollToItem(item)
        finally:
            self.__selecting_by_code = False

    def select_job_of_message(self, message) -> bool:
        """
        Select the latest request sent with a message, for Jump to the decode.

        :param message: message clicked in the Analysis tab
        :type message: Message
        :return: True if a request was sent with this message
        """
        for row in reversed(range(len(self.jobs))):
            _, messages = self.sources.get(self.jobs[row], ("", []))
            if any(m is message for m in messages):
                item = self.tree_requests.topLevelItem(row)
                if item is not self.tree_requests.currentItem():
                    self.__select_by_code(item)
                return True
        return False

    def __follow(self, job: KaijuJob, item: QTreeWidgetItem):
        """
        Reset a row for a job and connect the job signals to it.

        :param job: job shown in the row
        :param item: row of the job
        :return: None
        """
        item.setText(COLUMN_TIME, time.strftime("%H:%M:%S"))
        for column in (COLUMN_BRAND_MODEL,) + tuple(REMOTE_COLUMNS):
            item.setText(column, "")
        item.setToolTip(COLUMN_STATUS, "")
        self.results[job] = {"request": job.body}
        status = self.tr("Polling...") if job.task_id else self.tr("Sending...")
        self.__set_status(job, item, status, COLOR_RUNNING)

        job.task_created.connect(lambda task: self.on_task_updated(job, item, task))
        job.task_updated.connect(lambda task: self.on_task_updated(job, item, task))
        job.finished.connect(
            lambda task, device: self.on_job_finished(job, item, task, device)
        )
        job.failed.connect(lambda message: self.on_job_failed(job, item, message))

    def poll_task_id(self, task_id: str, item: QTreeWidgetItem = None) -> KaijuJob:
        """
        Stop the job of a row and poll another task id in it, then read its result.

        :param task_id: UUID of the Kaiju task to poll
        :param item: row to reuse, None to add a new row
        :return: the started job
        """
        if item is None:
            job = self.job_factory(None, task_id)
            self.add_job(job, self.tr("Task id"))
        else:
            row = self.tree_requests.indexOfTopLevelItem(item)
            old_job = self.jobs[row]
            old_job.cancel()
            del self.results[old_job]  # late signals of the old job are ignored
            job = self.job_factory(old_job.body, task_id)
            self.jobs[row] = job
            self.sources[job] = self.sources.pop(old_job)
            self.__follow(job, item)
        job.start()
        self.__update_buttons()
        return job

    def __item_job(self, item: QTreeWidgetItem):
        """
        Return the job listed in a row.

        :param item: row of the request list
        :return: the job, or None
        :rtype: KaijuJob | None
        """
        if item is None:
            return None
        return self.jobs[self.tree_requests.indexOfTopLevelItem(item)]

    def __set_status(self, job: KaijuJob, item: QTreeWidgetItem, status: str, color=None):
        """
        Show the status of a job in its row and keep it for the details.

        :param job: job of the row
        :param item: row of the job
        :param status: text to show
        :param color: text color of the status, None for the default
        :return: None
        """
        self.results[job]["status"] = status
        item.setText(COLUMN_STATUS, status)
        item.setForeground(COLUMN_STATUS, QBrush(color) if color else QBrush())
        item.setIcon(COLUMN_STATUS, status_icon(result_status(self.results[job])[0]))
        if item is self.tree_requests.currentItem():
            self.show_details(job)
        self.__update_buttons()
        self.__update_summary()

    def __update_buttons(self):
        """
        Enable the Stop polling button when the selected request is running.

        :return: None
        """
        job = self.__item_job(self.tree_requests.currentItem())
        self.btn_stop.setEnabled(self.is_polling(job))

    def __update_summary(self):
        """
        Count the requests in the summary label of the toolbar.

        :return: None
        """
        statuses = [result_status(result)[0] for result in self.results.values()]
        self.label_summary.setText(
            self.tr("{} requests - {} decoded - {} running").format(
                len(statuses), statuses.count(STATUS_DECODED), statuses.count(STATUS_RUNNING)
            )
        )

    def is_polling(self, job: KaijuJob) -> bool:
        """
        Tell whether a listed job still waits for its result.

        :param job: listed job, or None
        :return: True until the job finished or failed
        """
        result = self.results.get(job)
        return result is not None and "device" not in result and "error" not in result

    def on_task_updated(self, job: KaijuJob, item: QTreeWidgetItem, task: dict):
        """
        Show the progress of the Kaiju task of a job.

        :param job: job of the task
        :param item: row of the job
        :param task: task read from Kaiju
        :return: None
        """
        if job not in self.results:
            return  # removed from the list while running
        self.results[job]["task"] = task
        status = "{} ({} %)".format(task.get("status", "?"), task.get("progress", 0))
        self.__set_status(job, item, status, COLOR_RUNNING)

    def on_job_finished(self, job: KaijuJob, item: QTreeWidgetItem, task: dict, device: dict):
        """
        Show the remote decoded by Kaiju.

        :param job: finished job
        :param item: row of the job
        :param task: final task
        :param device: device read from Kaiju
        :return: None
        """
        if job not in self.results:
            return  # removed from the list while running
        self.results[job]["task"] = task
        self.results[job]["device"] = device

        data = device.get("remoteData") or device.get("tpmsData") or {}
        brand_model = " ".join(str(data[k]) for k in ("brand", "model") if data.get(k))
        item.setText(COLUMN_BRAND_MODEL, brand_model)
        for column, key in REMOTE_COLUMNS.items():
            value = data.get(key)
            text = "" if value is None else str(value)
            if column == COLUMN_COUNTER and value not in (None, ""):
                try:
                    text = format_counter(value)
                except (TypeError, ValueError):
                    pass
            item.setText(column, text)

        if task.get("complete"):
            self.__set_status(job, item, self.tr("Decoded"))
        else:
            reason = task.get("failedReason") or task.get("status", "")
            self.__set_status(job, item, self.tr("Not decoded"), COLOR_FAILED)
            item.setToolTip(COLUMN_STATUS, reason)

    def on_job_failed(self, job: KaijuJob, item: QTreeWidgetItem, message: str):
        """
        Show the error that stopped a job.

        :param job: failed job
        :param item: row of the job
        :param message: error message
        :return: None
        """
        if job not in self.results:
            return  # removed from the list while running
        self.results[job]["error"] = message
        item.setToolTip(COLUMN_STATUS, message)
        if message == KaijuJob.CANCELED_MESSAGE:
            self.__set_status(job, item, self.tr("Stopped"))
        else:
            self.__set_status(job, item, self.tr("Error"), COLOR_FAILED)

    def show_details(self, job: KaijuJob):
        """
        Show the result of a job in the Result, Raw JSON and Request tabs.

        :param job: job to show, None to clear the details
        :return: None
        """
        self.tree_details.clear()
        self.tree_request_body.clear()
        if job is None:
            self.result_card.show_result(None)
            return

        result = self.results[job]
        source, messages = self.sources.get(job, ("", []))
        self.result_card.show_result(
            result,
            job.task_id,
            source,
            bool(messages) and self.go_to_messages is not None,
            self.job_result_url(job),
        )

        if job.task_id:
            QTreeWidgetItem(self.tree_details, [self.tr("Task id"), job.task_id])
        if self.job_result_url(job):
            QTreeWidgetItem(self.tree_details, [self.tr("Kaiju website"), self.job_result_url(job)])
        QTreeWidgetItem(self.tree_details, [self.tr("Status"), result.get("status", "")])
        if "error" in result:
            QTreeWidgetItem(self.tree_details, [self.tr("Error"), result["error"]])

        device = result.get("device", {})
        for key in ("remoteData", "tpmsData", "generatedTxConfig", "rxTxConfig"):
            if device.get(key) is not None:
                self.__add_detail(self.tree_details.invisibleRootItem(), key, device[key])
        if "task" in result:
            self.__add_detail(self.tree_details.invisibleRootItem(), "task", result["task"])

        if result["request"] is not None:
            self.__add_detail(self.tree_details.invisibleRootItem(), "request", result["request"])
            for key, value in result["request"].items():
                self.__add_detail(self.tree_request_body.invisibleRootItem(), key, value)
            self.tree_request_body.expandAll()

        for i in range(self.tree_details.topLevelItemCount()):
            item = self.tree_details.topLevelItem(i)
            item.setExpanded(item.text(0) == "remoteData" or item.text(0) == "tpmsData")

    def __add_detail(self, parent: QTreeWidgetItem, key: str, value):
        """
        Add a JSON value to a details tree, nested objects and lists become child rows.

        :param parent: row receiving the value
        :param key: name of the value
        :param value: JSON value
        :return: None
        """
        if key in HIDDEN_DETAIL_KEYS:
            value = "{} chars".format(len(value or ""))

        item = QTreeWidgetItem(parent, [key])
        if isinstance(value, dict):
            for k, v in value.items():
                self.__add_detail(item, k, v)
        elif isinstance(value, list):
            item.setText(1, "{} items".format(len(value)))
            for i, v in enumerate(value):
                self.__add_detail(item, str(i), v)
        else:
            item.setText(1, "" if value is None else str(value))

    def job_result_url(self, job: KaijuJob) -> str:
        """
        Return the page of the task of a job on the Kaiju website.

        :param job: listed job, or None
        :return: the URL, "" if the job has no task id yet or the website is unknown
        """
        if job is None or not job.task_id or self.result_url is None:
            return ""
        return self.result_url(job.task_id)

    def open_in_kaiju(self, job: KaijuJob) -> bool:
        """
        Open the page of the task of a job on the Kaiju website in the web browser.

        :param job: listed job, or None
        :return: True if the browser was asked to open the page
        """
        url = self.job_result_url(job)
        if not url:
            return False
        return QDesktopServices.openUrl(QUrl(url))

    @pyqtSlot()
    def on_open_in_kaiju_clicked(self):
        self.open_in_kaiju(self.__item_job(self.tree_requests.currentItem()))

    @pyqtSlot()
    def on_btn_send_selection_clicked(self):
        if self.send_selection is not None:
            self.send_selection()

    @pyqtSlot()
    def on_btn_clear_selection_clicked(self):
        if self.clear_selection is not None:
            self.clear_selection()

    @pyqtSlot(QTreeWidgetItem, QTreeWidgetItem)
    def on_current_request_changed(self, current: QTreeWidgetItem, _previous):
        job = self.__item_job(current)
        self.show_details(job)
        self.__update_buttons()
        if self.chk_jump_to_messages.isChecked() and not self.__selecting_by_code and job is not None:
            _, messages = self.sources.get(job, ("", []))
            if messages and self.go_to_messages is not None:
                self.go_to_messages(messages)

    @pyqtSlot()
    def on_btn_stop_clicked(self):
        job = self.__item_job(self.tree_requests.currentItem())
        if job is not None:
            job.cancel()

    @pyqtSlot()
    def on_btn_poll_task_clicked(self):
        self.ask_task_id(self.tree_requests.currentItem())

    @pyqtSlot()
    def on_go_to_messages_clicked(self):
        job = self.__item_job(self.tree_requests.currentItem())
        if job is None or self.go_to_messages is None:
            return
        _, messages = self.sources.get(job, ("", []))
        if not self.go_to_messages(messages):
            QMessageBox.information(
                self,
                "Kaiju",
                self.tr("The sent messages are no longer shown in the Analysis tab."),
            )

    def ask_task_id(self, item: QTreeWidgetItem = None):
        """
        Ask for a task id and poll it, in a row or in a new row.

        :param item: row to reuse, None to add a new row
        :return: the started job, or None if the user canceled
        :rtype: KaijuJob | None
        """
        job = self.__item_job(item)
        label = self.tr("Task id to poll:")
        if job is not None:
            label = self.tr("Task id to poll (the current polling is stopped):")
        text, ok = QInputDialog.getText(
            self,
            self.tr("Poll Kaiju task"),
            label,
            QLineEdit.EchoMode.Normal,
            job.task_id if job is not None else "",
        )
        if not ok:
            return None

        try:
            task_id = str(uuid.UUID(text.strip()))
        except ValueError:
            QMessageBox.warning(
                self, "Kaiju", self.tr("{} is not a valid task id.").format(text.strip())
            )
            return None

        return self.poll_task_id(task_id, item)

    @pyqtSlot()
    def on_btn_clear_clicked(self):
        for i in reversed(range(len(self.jobs))):
            if not self.is_polling(self.jobs[i]):
                self.__remove_row(i)

    def __remove_row(self, row: int):
        """
        Remove a request from the list.

        :param row: row of the request
        :return: None
        """
        job = self.jobs.pop(row)
        job.cancel()
        del self.results[job]
        self.sources.pop(job, None)
        self.tree_requests.takeTopLevelItem(row)
        self.__update_summary()
        if not self.jobs:
            self.show_details(None)
            self.__update_buttons()

    def create_header_menu(self) -> QMenu:
        """
        Create the menu showing or hiding the columns of the request list.

        :return: the menu, one checkable action per column
        """
        menu = QMenu(self)
        for column, header in enumerate(HEADERS):
            action = QAction(self.tr(header), menu)
            action.setCheckable(True)
            action.setChecked(not self.tree_requests.isColumnHidden(column))
            # Always keep one column to bring the menu back
            action.setEnabled(column != COLUMN_TIME)
            action.toggled.connect(
                lambda checked, c=column: self.tree_requests.setColumnHidden(c, not checked)
            )
            menu.addAction(action)
        return menu

    @pyqtSlot("QPoint")
    def on_header_context_menu_requested(self, pos):
        self.create_header_menu().exec(self.tree_requests.header().mapToGlobal(pos))

    @pyqtSlot("QPoint")
    def on_requests_context_menu_requested(self, pos):
        item = self.tree_requests.itemAt(pos)
        job = self.__item_job(item)
        if job is None:
            return

        menu = QMenu(self)
        copy_id_action = menu.addAction(self.tr("Copy task id"))
        copy_id_action.setEnabled(bool(job.task_id))
        copy_result_action = menu.addAction(self.tr("Copy result as JSON"))
        open_action = menu.addAction(kaiju_icon(), self.tr("Open in Kaiju website"))
        open_action.setEnabled(bool(self.job_result_url(job)))
        copy_link_action = menu.addAction(self.tr("Copy Kaiju website link"))
        copy_link_action.setEnabled(bool(self.job_result_url(job)))
        menu.addSeparator()
        cancel_action = menu.addAction(self.tr("Stop polling"))
        cancel_action.setEnabled(self.is_polling(job))
        poll_task_action = menu.addAction(self.tr("Poll another task id..."))
        poll_task_action.setEnabled(self.job_factory is not None)
        remove_action = menu.addAction(self.tr("Remove"))

        action = menu.exec(self.tree_requests.viewport().mapToGlobal(pos))
        if action == copy_id_action:
            QApplication.clipboard().setText(job.task_id)
        elif action == copy_result_action:
            QApplication.clipboard().setText(json.dumps(self.results[job], indent=2))
        elif action == open_action:
            self.open_in_kaiju(job)
        elif action == copy_link_action:
            QApplication.clipboard().setText(self.job_result_url(job))
        elif action == cancel_action:
            job.cancel()
        elif action == poll_task_action:
            self.ask_task_id(item)
        elif action == remove_action:
            self.__remove_row(self.tree_requests.indexOfTopLevelItem(item))
