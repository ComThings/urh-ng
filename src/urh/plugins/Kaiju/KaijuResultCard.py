import os
from collections import namedtuple

from PyQt6.QtCore import QSize, Qt, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QFontDatabase, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from urh.plugins.Kaiju.KaijuImageLoader import find_image_url
from urh.plugins.Kaiju.KaijuJob import KaijuJob
from urh.ui.ElidedLabel import ElidedLabel

ICON_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "kaiju.png")

IMAGE_SIZE = 160

# Width of one column of groups: the groups are side by side, up to MAX_GROUP_COLUMNS, when the card is wide enough
GROUP_COLUMN_MIN_WIDTH = 240
MAX_GROUP_COLUMNS = 3

MISSING_VALUE = "-"


def format_frequency(value) -> str:
    """
    Format a frequency in Hz as MHz.

    :param value: frequency in Hz
    :return: the formatted frequency
    """
    return "{:.3f} MHz".format(float(value) / 1e6)


def format_rate(value) -> str:
    """
    Format a symbol rate.

    :param value: rate in bits/s
    :return: the formatted rate
    """
    return "{:g} bit/s".format(float(value))


def format_counter(value) -> str:
    """
    Format a sync counter in hex and decimal, e.g. 0x0230 (560).

    :param value: counter as an int, or a decimal or 0x prefixed string
    :return: the formatted counter
    :raises ValueError: if the value is not an integer
    """
    if isinstance(value, bool):
        raise ValueError("not a counter: {}".format(value))
    if isinstance(value, int):
        counter = value
    else:
        text = str(value).strip()
        counter = int(text, 16 if text.lower().startswith("0x") else 10)
    return "0x{:04X} ({})".format(counter, counter)


# One value of the result card:
# label, sections of the device searched in this order, key in the section, monospace font,
# formatter of the value (None for str), hidden when missing instead of shown as "-"
ResultField = namedtuple("ResultField", "label sections key hex formatter optional")
ResultField.__new__.__defaults__ = (False, None, False)

REMOTE = ("remoteData",)
TX_RX_CONFIGS = ("rxTxConfig", "generatedTxConfig")

# Groups of the result card for a remote: (title, fields)
RESULT_GROUPS = [
    (
        "Identity",
        [
            ResultField("Serial number", REMOTE, "serialNumberHex", True),
            ResultField("Serial (user friendly)", REMOTE, "serialNumberUserFriendly"),
            ResultField("Fixed part", REMOTE, "fixedPartHex", True),
        ],
    ),
    (
        "Rolling code",
        [
            ResultField("Sync counter", REMOTE, "syncCounter", True, format_counter),
            ResultField("Button", REMOTE, "buttonValue"),
            ResultField("Cipher text", REMOTE, "cipherTextHex", True),
            ResultField("Plain text", REMOTE, "plainTextHex", True),
            ResultField("Seed", REMOTE, "seedHex", True),
        ],
    ),
    (
        "Radio / Crypto",
        [
            ResultField("Cipher", REMOTE, "cipher"),
            ResultField("Encoder", REMOTE, "encoder"),
            ResultField("Frequency", TX_RX_CONFIGS, "frequency", False, format_frequency, True),
            ResultField("Modulation", TX_RX_CONFIGS, "modulationName", False, None, True),
            ResultField("Symbol rate", ("rxTxConfig",), "samplingRate", False, format_rate, True),
            ResultField("Data rate", ("generatedTxConfig",), "dataRate", False, format_rate, True),
        ],
    ),
]

# Title of the group listing the fields of tpmsData, no TPMS sample was available to design it
TPMS_GROUP_TITLE = "TPMS"

STATUS_DECODED, STATUS_NOT_DECODED, STATUS_RUNNING, STATUS_STOPPED, STATUS_ERROR = range(5)
STATUS_TEXTS = {
    STATUS_DECODED: "Decoded",
    STATUS_NOT_DECODED: "Not decoded",
    STATUS_RUNNING: "Running",
    STATUS_STOPPED: "Stopped",
    STATUS_ERROR: "Error",
}
STATUS_COLORS = {
    STATUS_DECODED: "#2e7d32",
    STATUS_NOT_DECODED: "#c62828",
    STATUS_RUNNING: "#757575",
    STATUS_STOPPED: "#757575",
    STATUS_ERROR: "#c62828",
}


def kaiju_icon() -> QIcon:
    """
    Return the Kaiju icon. The logo is drawn in the URH-NG highlight green, readable on light and dark themes.

    :return: the icon, a null icon if the file is missing
    :rtype: QIcon
    """
    return QIcon(ICON_FILE)


def result_status(result: dict) -> tuple:
    """
    Classify the result of a job.

    :param result: result of a job: request, status, task, device, error
    :return: (one of the STATUS_* constants, reason shown in tooltips)
    :rtype: tuple[int, str]
    """
    if "error" in result:
        if result["error"] == KaijuJob.CANCELED_MESSAGE:
            return STATUS_STOPPED, result["error"]
        return STATUS_ERROR, result["error"]
    if "device" in result:
        task = result.get("task") or {}
        if task.get("complete"):
            return STATUS_DECODED, ""
        return STATUS_NOT_DECODED, task.get("failedReason") or task.get("status", "")
    return STATUS_RUNNING, result.get("status", "")


def field_value(device: dict, field: ResultField):
    """
    Read the value of a field of the result card in a device.

    :param device: device read from Kaiju
    :param field: field to read
    :return: the formatted value, None if missing
    :rtype: str | None
    """
    for section in field.sections:
        data = device.get(section)
        if not isinstance(data, dict):
            continue
        value = data.get(field.key)
        if value is None or value == "":
            continue
        if field.formatter is not None:
            try:
                return field.formatter(value)
            except (TypeError, ValueError):
                pass
        return str(value)
    return None


class ValueField(QWidget):
    """
    Selectable value elided in the middle, with a button copying the full value.
    """

    def __init__(self, monospace=False, parent=None):
        """
        :param monospace: show the value with a fixed width font, for hex values
        :param parent: parent widget
        """
        super().__init__(parent)
        self.value = ""
        self.label = ElidedLabel(elide_mode=Qt.TextElideMode.ElideMiddle)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        if monospace:
            self.label.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.btn_copy = QToolButton()
        self.btn_copy.setAutoRaise(True)
        self.btn_copy.setIcon(QIcon.fromTheme("edit-copy"))
        if self.btn_copy.icon().isNull():
            self.btn_copy.setText("⧉")
        self.btn_copy.setIconSize(QSize(12, 12))
        self.btn_copy.setToolTip(self.tr("Copy"))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.btn_copy)

        self.btn_copy.clicked.connect(self.on_btn_copy_clicked)
        self.set_value(None)

    def set_value(self, value):
        """
        Show a value, "-" when it is missing.

        :param value: the value, None if missing
        :return: None
        """
        self.value = "" if value is None else str(value)
        self.label.setText(self.value or MISSING_VALUE)
        self.btn_copy.setEnabled(bool(self.value))

    @pyqtSlot()
    def on_btn_copy_clicked(self):
        QApplication.clipboard().setText(self.value)


class ImageDialog(QDialog):
    """
    Show the picture of a remote at full size.
    """

    def __init__(self, pixmap: QPixmap, title: str, parent=None):
        """
        :param pixmap: picture to show
        :param title: window title
        :param parent: parent widget
        """
        super().__init__(parent)
        self.setWindowTitle(title)
        self.pixmap = pixmap
        self.label = QLabel()
        self.label.setPixmap(pixmap)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.label.customContextMenuRequested.connect(self.on_context_menu_requested)
        scroll = QScrollArea()
        scroll.setWidget(self.label)
        scroll.setWidgetResizable(True)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll)
        self.resize(min(pixmap.width() + 40, 1000), min(pixmap.height() + 40, 800))

    @pyqtSlot("QPoint")
    def on_context_menu_requested(self, pos):
        menu = QMenu(self)
        save_action = menu.addAction(self.tr("Save image as..."))
        if menu.exec(self.label.mapToGlobal(pos)) == save_action:
            save_pixmap(self, self.pixmap)


def save_pixmap(parent, pixmap: QPixmap) -> bool:
    """
    Ask for a file name and save a picture.

    :param parent: parent of the dialogs
    :param pixmap: picture to save
    :return: True if the picture was saved
    """
    filename, _ = QFileDialog.getSaveFileName(
        parent, parent.tr("Save image as"), "remote.png", parent.tr("Images (*.png *.jpg *.bmp)")
    )
    if not filename:
        return False
    if not pixmap.save(filename):
        QMessageBox.warning(parent, "Kaiju", parent.tr("Cannot save {}.").format(filename))
        return False
    return True


class RemoteImageLabel(QLabel):
    """
    Picture of the remote, the greyed Kaiju icon while loading or when there is none.
    A click opens the picture at full size.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap_full = None  # type: QPixmap
        self.setFixedSize(IMAGE_SIZE, IMAGE_SIZE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self.on_context_menu_requested)
        self.show_placeholder("")

    def show_placeholder(self, tooltip: str):
        """
        Show the greyed Kaiju icon.

        :param tooltip: why there is no picture, e.g. the download error
        :return: None
        """
        self.pixmap_full = None
        size = QSize(IMAGE_SIZE // 2, IMAGE_SIZE // 2)
        self.setPixmap(kaiju_icon().pixmap(size, QIcon.Mode.Disabled))
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def show_image(self, data: bytes) -> bool:
        """
        Show a picture scaled to the label, keeping its aspect ratio.

        :param data: image bytes
        :return: False if the bytes are not a supported image
        """
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            self.show_placeholder(self.tr("Unsupported image format"))
            return False
        self.pixmap_full = pixmap
        self.setPixmap(
            pixmap.scaled(
                IMAGE_SIZE,
                IMAGE_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.setToolTip(self.tr("Click to show the image at full size"))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        return True

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.pixmap_full is not None:
            ImageDialog(self.pixmap_full, self.tr("Kaiju - remote"), self).exec()
        super().mouseReleaseEvent(event)

    @pyqtSlot("QPoint")
    def on_context_menu_requested(self, pos):
        if self.pixmap_full is None:
            return
        menu = QMenu(self)
        save_action = menu.addAction(self.tr("Save image as..."))
        if menu.exec(self.mapToGlobal(pos)) == save_action:
            save_pixmap(self, self.pixmap_full)


class KaijuResultCard(QScrollArea):
    """
    Readable view of the result of one Kaiju request: picture, identification, rolling code, radio settings.
    """

    go_to_messages_clicked = pyqtSignal()
    poll_task_clicked = pyqtSignal()
    open_in_kaiju_clicked = pyqtSignal()

    def __init__(self, image_cache=None, parent=None):
        """
        :param image_cache: downloads the pictures of the remotes, None to never download them
        :type image_cache: KaijuImageCache
        :param parent: parent widget
        """
        super().__init__(parent)
        self.image_cache = image_cache
        self.image_url = ""
        self.task_id = ""
        self.result_url = ""
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.image = RemoteImageLabel()
        self.label_title = QLabel()
        font = self.label_title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.3)
        self.label_title.setFont(font)
        self.label_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label_subtitle = QLabel()
        self.label_subtitle.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.label_badge = QLabel()
        self.label_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)

        self.label_source = ElidedLabel()
        self.task_id_field = ValueField(monospace=True)
        self.btn_go_to_messages = QPushButton(self.tr("Go to messages"))
        self.btn_go_to_messages.setToolTip(self.tr("Select the sent messages in the Analysis tab"))
        self.btn_open_in_kaiju = QPushButton(kaiju_icon(), self.tr("Open in Kaiju"))
        self.btn_poll_task = QPushButton(self.tr("Poll another task id..."))

        # Source, task id and actions next to the picture, so the header uses its whole width
        info_layout = QFormLayout()
        info_layout.setContentsMargins(0, 6, 0, 0)
        info_layout.addRow(self.tr("Source:"), self.label_source)
        info_layout.addRow(self.tr("Task id:"), self.task_id_field)
        buttons_layout = QHBoxLayout()
        buttons_layout.addWidget(self.btn_go_to_messages)
        buttons_layout.addWidget(self.btn_open_in_kaiju)
        buttons_layout.addWidget(self.btn_poll_task)
        buttons_layout.addStretch(1)

        title_layout = QVBoxLayout()
        title_layout.addWidget(self.label_title)
        title_layout.addWidget(self.label_subtitle)
        title_layout.addWidget(self.label_badge)
        title_layout.addLayout(info_layout)
        title_layout.addLayout(buttons_layout)
        title_layout.addStretch(1)
        header_layout = QHBoxLayout()
        header_layout.addWidget(self.image, 0, Qt.AlignmentFlag.AlignTop)
        header_layout.addSpacing(10)
        header_layout.addLayout(title_layout, 1)

        self.groups = []  # type: list[QGroupBox]
        self.fields = {}  # type: dict[str, ValueField]
        for title, fields in RESULT_GROUPS:
            group = QGroupBox(self.tr(title))
            form = QFormLayout(group)
            for field in fields:
                widget = ValueField(monospace=field.hex)
                form.addRow(self.tr(field.label) + ":", widget)
                self.fields[field.key + "@" + ",".join(field.sections)] = widget
            self.groups.append(group)
        self.group_tpms = QGroupBox(self.tr(TPMS_GROUP_TITLE))
        self.group_tpms.setLayout(QFormLayout())
        self.groups.append(self.group_tpms)
        self.groups_layout = QGridLayout()
        self.groups_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.__columns = 0

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.addLayout(header_layout)
        layout.addLayout(self.groups_layout)
        layout.addStretch(1)
        self.setWidget(content)
        self.__arrange_groups()

        self.btn_go_to_messages.clicked.connect(self.go_to_messages_clicked.emit)
        self.btn_poll_task.clicked.connect(self.poll_task_clicked.emit)
        self.btn_open_in_kaiju.clicked.connect(self.open_in_kaiju_clicked.emit)
        if self.image_cache is not None:
            self.image_cache.loaded.connect(self.on_image_loaded)
            self.image_cache.failed.connect(self.on_image_failed)

        self.show_result(None)

    def __arrange_groups(self):
        """
        Place the groups side by side, as many as the width of the card allows.

        :return: None
        """
        columns = max(1, min(MAX_GROUP_COLUMNS, self.viewport().width() // GROUP_COLUMN_MIN_WIDTH))
        if columns == self.__columns:
            return
        self.__columns = columns
        for group in self.groups:
            self.groups_layout.removeWidget(group)
        for i, group in enumerate(self.groups):
            self.groups_layout.addWidget(group, i // columns, i % columns)

    @property
    def columns(self) -> int:
        return self.__columns

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.__arrange_groups()

    def show_result(
        self, result, task_id: str = "", source: str = "", can_go_to_messages: bool = False, result_url: str = ""
    ):
        """
        Fill the card with the result of a job.

        :param result: result of the job: request, status, task, device, error. None to clear the card.
        :type result: dict | None
        :param task_id: Kaiju task id of the job
        :param source: description of the sent data
        :param can_go_to_messages: enable the Go to messages button
        :param result_url: page of the task on the Kaiju website, "" to disable the Open in Kaiju button
        :return: None
        """
        # Nothing to show without a selected request
        self.widget().setVisible(bool(result))
        result = result or {}
        device = result.get("device") or {}
        remote = device.get("remoteData") if isinstance(device.get("remoteData"), dict) else None
        tpms = device.get("tpmsData") if isinstance(device.get("tpmsData"), dict) else None
        data = remote or tpms or {}

        title = " ".join(str(data[k]) for k in ("brand", "model") if data.get(k))
        self.label_title.setText(title or MISSING_VALUE)
        subtitle = []
        if data.get("type"):
            subtitle.append(str(data["type"]))
        if data.get("name"):
            subtitle.append(str(data["name"]))
        if data.get("manufacturerCodeId") not in (None, ""):
            subtitle.append(self.tr("MFC id {}").format(data["manufacturerCodeId"]))
        self.label_subtitle.setText(" · ".join(subtitle))
        self.label_subtitle.setVisible(bool(subtitle))

        if result:
            status, reason = result_status(result)
            self.label_badge.setText(self.tr(STATUS_TEXTS[status]))
            self.label_badge.setStyleSheet(
                "QLabel {{ color: white; background-color: {}; border-radius: 4px; padding: 2px 8px; }}".format(
                    STATUS_COLORS[status]
                )
            )
            self.label_badge.setToolTip(reason)
            self.label_badge.show()
        else:
            self.label_badge.hide()

        for (_, fields), group in zip(RESULT_GROUPS, self.groups):
            form = group.layout()
            for field in fields:
                value = field_value(device, field)
                widget = self.fields[field.key + "@" + ",".join(field.sections)]
                widget.set_value(value)
                form.setRowVisible(widget, value is not None or not field.optional)
            # A TPMS has no rolling code: only show the groups of a remote
            group.setVisible(tpms is None or remote is not None)
        self.__fill_tpms_group(tpms if remote is None else None)

        self.label_source.setText(source or MISSING_VALUE)
        self.btn_go_to_messages.setEnabled(can_go_to_messages)
        self.task_id = task_id
        self.task_id_field.set_value(task_id or None)
        self.result_url = result_url
        self.btn_open_in_kaiju.setEnabled(bool(result_url))
        self.btn_open_in_kaiju.setToolTip(result_url)

        self.__show_image(find_image_url(device))

    def __fill_tpms_group(self, tpms):
        """
        List every scalar field of tpmsData in the TPMS group.

        :param tpms: tpmsData of the device, None to hide the group
        :return: None
        """
        form = self.group_tpms.layout()
        while form.rowCount() > 0:
            form.removeRow(0)
        self.group_tpms.setVisible(tpms is not None)
        for key, value in (tpms or {}).items():
            if isinstance(value, (dict, list)):
                continue
            widget = ValueField(monospace=key.lower().endswith(("hex", "bin")))
            widget.set_value(None if value == "" else value)
            form.addRow(key + ":", widget)

    def __show_image(self, url: str):
        """
        Show the picture of the remote, download it if needed.

        :param url: URL of the picture as sent by Kaiju, "" if there is none
        :return: None
        """
        self.image_url = url
        if not url:
            self.image.show_placeholder(self.tr("Kaiju sent no image for this remote"))
            return
        if self.image_cache is None:
            self.image.show_placeholder(url)
            return
        self.image.show_placeholder(self.tr("Loading {}").format(url))
        self.image_cache.request(url)

    @pyqtSlot(str, bytes)
    def on_image_loaded(self, url: str, data: bytes):
        if url == self.image_url:
            self.image.show_image(data)

    @pyqtSlot(str, str)
    def on_image_failed(self, url: str, message: str):
        if url == self.image_url:
            self.image.show_placeholder(message)
