import json
import time
import uuid

from PyQt6.QtCore import Qt, pyqtSlot
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from urh.plugins.Kaiju.KaijuJob import KaijuJob

# Columns of the request list: (header, key in remoteData)
REMOTE_COLUMNS = [
    ("Type", "type"),
    ("Brand", "brand"),
    ("Model", "model"),
    ("Serial number", "serialNumberHex"),
    ("Sync counter", "syncCounter"),
    ("Button", "buttonValue"),
    ("Cipher", "cipher"),
    ("Encoder", "encoder"),
]
COLUMN_SENT, COLUMN_SOURCE, COLUMN_STATUS = 0, 1, 2
HEADERS = ["Sent", "Source", "Status"] + [header for header, _ in REMOTE_COLUMNS]

# Raw streams are echoed back in rxTxConfig, they are long and add nothing to the result
HIDDEN_DETAIL_KEYS = ("rawBitStream", "rawHexStream", "rawDurationStream")

COLOR_FAILED = QColor(Qt.GlobalColor.red)
COLOR_RUNNING = QColor(Qt.GlobalColor.gray)


class KaijuResultsWidget(QWidget):
    """
    Tab of the Analysis tab listing the requests sent to Kaiju and the remotes it decoded.
    """

    def __init__(self, job_factory=None, parent=None):
        """
        :param job_factory: creates a job polling an existing task: job_factory(body, task_id) -> KaijuJob.
                            Without it, the task id of a request cannot be changed.
        :param parent: parent widget
        """
        super().__init__(parent)
        self.job_factory = job_factory
        self.jobs = []  # type: list[KaijuJob]
        self.results = {}  # type: dict[KaijuJob, dict]

        self.label_info = QLabel(
            self.tr("Select messages, right click and choose <b>Send to Kaiju</b>.")
        )
        self.label_info.setWordWrap(True)
        self.btn_clear = QPushButton(self.tr("Clear"))
        self.btn_clear.setToolTip(self.tr("Remove the finished requests from the list"))
        self.btn_stop = QPushButton(self.tr("Stop polling"))
        self.btn_stop.setToolTip(
            self.tr("Stop polling the selected request. The task keeps running on the Kaiju server.")
        )
        self.btn_stop.setEnabled(False)
        self.btn_poll_task = QPushButton(self.tr("Poll task id..."))
        self.btn_poll_task.setToolTip(
            self.tr(
                "Poll another task id for the selected request and read its result. "
                "Without selection, poll a task id in a new row."
            )
        )
        self.btn_poll_task.setEnabled(job_factory is not None)

        self.tree_requests = QTreeWidget()
        self.tree_requests.setHeaderLabels(HEADERS)
        self.tree_requests.setRootIsDecorated(False)
        self.tree_requests.setAlternatingRowColors(True)
        self.tree_requests.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_requests.header().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )

        self.tree_details = QTreeWidget()
        self.tree_details.setHeaderLabels([self.tr("Field"), self.tr("Value")])
        self.tree_details.header().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.tree_requests)
        splitter.addWidget(self.tree_details)

        top_layout = QHBoxLayout()
        top_layout.addWidget(self.label_info, 1)
        top_layout.addWidget(self.btn_stop)
        top_layout.addWidget(self.btn_poll_task)
        top_layout.addWidget(self.btn_clear)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top_layout)
        layout.addWidget(splitter)

        self.btn_clear.clicked.connect(self.on_btn_clear_clicked)
        self.btn_stop.clicked.connect(self.on_btn_stop_clicked)
        self.btn_poll_task.clicked.connect(self.on_btn_poll_task_clicked)
        self.tree_requests.currentItemChanged.connect(self.on_current_request_changed)
        self.tree_requests.customContextMenuRequested.connect(
            self.on_requests_context_menu_requested
        )

    def add_job(self, job: KaijuJob, source: str):
        """
        List a job and follow its progress. The job must not be started yet.

        :param job: job to follow
        :param source: description of the sent data, e.g. the signal name and message numbers
        :return: None
        """
        item = QTreeWidgetItem(self.tree_requests)
        item.setText(COLUMN_SOURCE, source)
        self.jobs.append(job)
        self.__follow(job, item)
        self.tree_requests.setCurrentItem(item)

    def __follow(self, job: KaijuJob, item: QTreeWidgetItem):
        """
        Reset a row for a job and connect the job signals to it.

        :param job: job shown in the row
        :param item: row of the job
        :return: None
        """
        item.setText(COLUMN_SENT, time.strftime("%H:%M:%S"))
        for i in range(COLUMN_STATUS + 1, len(HEADERS)):
            item.setText(i, "")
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
        item.setText(COLUMN_STATUS, status)
        item.setForeground(COLUMN_STATUS, QBrush(color) if color else QBrush())
        self.results[job]["status"] = status
        if item is self.tree_requests.currentItem():
            self.show_details(job)
        self.__update_buttons()

    def __update_buttons(self):
        """
        Enable the Stop polling button when the selected request is running.

        :return: None
        """
        job = self.__item_job(self.tree_requests.currentItem())
        self.btn_stop.setEnabled(self.is_polling(job))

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
        for i, (_, key) in enumerate(REMOTE_COLUMNS, start=COLUMN_STATUS + 1):
            item.setText(i, "" if data.get(key) is None else str(data.get(key)))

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
        Show every field of the result of a job in the details tree.

        :param job: job to show, None to clear the details
        :return: None
        """
        self.tree_details.clear()
        if job is None:
            return

        result = self.results[job]
        if job.task_id:
            QTreeWidgetItem(self.tree_details, [self.tr("Task id"), job.task_id])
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

        for i in range(self.tree_details.topLevelItemCount()):
            item = self.tree_details.topLevelItem(i)
            item.setExpanded(item.text(0) == "remoteData" or item.text(0) == "tpmsData")

    def __add_detail(self, parent: QTreeWidgetItem, key: str, value):
        """
        Add a JSON value to the details tree, nested objects and lists become child rows.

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

    @pyqtSlot(QTreeWidgetItem, QTreeWidgetItem)
    def on_current_request_changed(self, current: QTreeWidgetItem, _previous):
        self.show_details(self.__item_job(current))
        self.__update_buttons()

    @pyqtSlot()
    def on_btn_stop_clicked(self):
        job = self.__item_job(self.tree_requests.currentItem())
        if job is not None:
            job.cancel()

    @pyqtSlot()
    def on_btn_poll_task_clicked(self):
        self.ask_task_id(self.tree_requests.currentItem())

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
        self.tree_requests.takeTopLevelItem(row)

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
        elif action == cancel_action:
            job.cancel()
        elif action == poll_task_action:
            self.ask_task_id(item)
        elif action == remove_action:
            self.__remove_row(self.tree_requests.indexOfTopLevelItem(item))
