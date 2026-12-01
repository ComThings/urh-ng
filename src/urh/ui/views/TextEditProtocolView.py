from PyQt6.QtCore import pyqtSignal, Qt, pyqtSlot
from PyQt6.QtGui import QIcon, QKeyEvent, QContextMenuEvent, QTextCursor, QActionGroup
from PyQt6.QtWidgets import QTextEdit, QMenu


class TextEditProtocolView(QTextEdit):
    proto_view_changed = pyqtSignal()
    deletion_wanted = pyqtSignal()
    show_proto_clicked = pyqtSignal()
    participant_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cur_view = 0
        self.participants = None  # type: list[Participant]
        self.messages = None  # type: list[Message]
        self.protocol = None  # type: ProtocolAnalyzer
        self.plugin_manager = None  # type: PluginManager

    @property
    def selected_text(self):
        return self.textCursor().selectedText().replace("\u2028", "\n")

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() == Qt.Key.Key_Delete:
            self.deletion_wanted.emit()
            event.ignore()
        else:
            super().keyPressEvent(event)

    @pyqtSlot()
    def on_bit_action_triggered(self):
        self.cur_view = 0
        self.proto_view_changed.emit()

    @pyqtSlot()
    def on_hex_action_triggered(self):
        self.cur_view = 1
        self.proto_view_changed.emit()

    @pyqtSlot()
    def on_ascii_action_triggered(self):
        self.cur_view = 2
        self.proto_view_changed.emit()

    @pyqtSlot()
    def on_none_participant_action_triggered(self):
        for msg in self.selected_messages:
            msg.participant = None
        self.participant_changed.emit()

    @pyqtSlot()
    def on_participant_action_triggered(self):
        for msg in self.selected_messages:
            msg.participant = self.participant_actions[self.sender()]
        self.participant_changed.emit()

    @pyqtSlot()
    def on_zoom_to_bits_action_triggered(self):
        self.show_proto_clicked.emit()

    @pyqtSlot()
    def on_line_wrap_action_triggered(self):
        line_wrap = self.sender().isChecked()

        if line_wrap:
            self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        else:
            self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)

    def create_context_menu(self) -> QMenu:
        menu = QMenu(self)
        view_group = QActionGroup(self)
        view_menu = menu.addMenu("View")
        bit_action = view_menu.addAction("Bits")
        bit_action.setCheckable(True)
        bit_action.setActionGroup(view_group)
        bit_action.triggered.connect(self.on_bit_action_triggered)

        hex_action = view_menu.addAction("Hex")
        hex_action.setCheckable(True)
        hex_action.setActionGroup(view_group)
        hex_action.triggered.connect(self.on_hex_action_triggered)

        ascii_action = view_menu.addAction("ASCII")
        ascii_action.setCheckable(True)
        ascii_action.setActionGroup(view_group)
        ascii_action.triggered.connect(self.on_ascii_action_triggered)

        if self.cur_view == 0:
            bit_action.setChecked(True)
        elif self.cur_view == 1:
            hex_action.setChecked(True)
        elif self.cur_view == 2:
            ascii_action.setChecked(True)

        menu.addSeparator()

        self.participant_actions = {}
        self.selected_messages = self.__messages_in_selection()
        if self.participants and self.selected_messages:
            if len(self.selected_messages) == 1:
                selected_msg = self.selected_messages[0]
            else:
                selected_msg = None

            participant_group = QActionGroup(self)
            participant_menu = menu.addMenu("Participant")
            none_participant_action = participant_menu.addAction("None")
            none_participant_action.setCheckable(True)
            none_participant_action.setActionGroup(participant_group)
            none_participant_action.triggered.connect(
                self.on_none_participant_action_triggered
            )

            if selected_msg and selected_msg.participant is None:
                none_participant_action.setChecked(True)

            for participant in self.participants:
                pa = participant_menu.addAction(
                    participant.name + " (" + participant.shortname + ")"
                )
                pa.setCheckable(True)
                pa.setActionGroup(participant_group)
                if selected_msg and selected_msg.participant == participant:
                    pa.setChecked(True)

                self.participant_actions[pa] = participant
                pa.triggered.connect(self.on_participant_action_triggered)

        zoom_to_bits_action = menu.addAction("Zoom to bits in signal")
        zoom_to_bits_action.triggered.connect(self.on_zoom_to_bits_action_triggered)
        zoom_to_bits_action.setIcon(QIcon.fromTheme("zoom-in"))

        menu.addSeparator()

        line_wrap_action = menu.addAction(
            "Linewrap (may take a while for long protocols)"
        )
        line_wrap_action.setCheckable(True)
        line_wrap = self.lineWrapMode() == QTextEdit.LineWrapMode.WidgetWidth
        line_wrap_action.setChecked(line_wrap)
        line_wrap_action.triggered.connect(self.on_line_wrap_action_triggered)

        if self.plugin_manager is not None and self.selected_messages:
            plugin_actions = []
            for plugin in self.plugin_manager.protocol_plugins:
                if plugin.enabled:
                    act = plugin.get_interpretation_action(
                        self, self.protocol, self.selected_messages, self.cur_view
                    )
                    if isinstance(act, list):
                        plugin_actions.extend(act)
                    elif act is not None:
                        plugin_actions.append(act)

            if plugin_actions:
                menu.addSeparator()
                for act in plugin_actions:
                    menu.addAction(act)

        return menu

    def __messages_in_selection(self) -> list:
        """
        Return the messages whose lines are covered by the text selection.

        :return: selected messages, empty if nothing is selected
        :rtype: list of Message
        """
        cursor = self.textCursor()
        if not self.messages or cursor.selection().isEmpty():
            return []

        text = self.toPlainText()
        start_msg = text[0 : cursor.selectionStart()].count("\n")
        end_msg = min(text[0 : cursor.selectionEnd()].count("\n") + 1, len(self.messages))
        return [self.messages[i] for i in range(start_msg, end_msg)]

    def selected_bit_ranges(self) -> list:
        """
        Return the bits covered by the text selection, line by line.

        :return: (message index, first bit, end bit excluded, pause selected) for each line with selected bits.
                 The pause counts as selected only when the selection reaches the end of the message.
        :rtype: list of tuple[int, int, int, bool]
        """
        cursor = self.textCursor()
        if not self.messages or cursor.selection().isEmpty():
            return []

        text = self.toPlainText()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        factor = 1 if self.cur_view == 0 else 4 if self.cur_view == 1 else 8
        index = text.count("\n", 0, start)
        line_start = text.rfind("\n", 0, start) + 1
        result = []
        while index < len(self.messages) and line_start <= end:
            line_end = text.find("\n", line_start)
            if line_end == -1:
                line_end = len(text)
            column_start = max(start, line_start) - line_start
            column_end = min(end, line_end) - line_start
            num_bits = len(self.messages[index].plain_bits)
            first_bit = min(column_start * factor, num_bits)
            end_bit = min(column_end * factor, num_bits)
            if end_bit > first_bit:
                pause = end_bit == num_bits and "[" in text[line_start + column_start : line_start + column_end]
                result.append((index, first_bit, end_bit, pause))
            index += 1
            line_start = line_end + 1
        return result

    def contextMenuEvent(self, event: QContextMenuEvent):
        menu = self.create_context_menu()
        menu.exec(self.mapToGlobal(event.pos()))

    def textCursor(self) -> QTextCursor:
        return super().textCursor()
