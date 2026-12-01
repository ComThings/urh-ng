import math

from PyQt6.QtCore import Qt, QPoint, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon, QKeySequence, QAction

from urh import settings
from urh.ui.views.EditableGraphicView import EditableGraphicView


class EpicGraphicView(EditableGraphicView):
    """
    Tied to Signal Frame (Interpretation)
    """

    save_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self.save_enabled = True
        self.plugin_manager = None  # type: PluginManager
        self.create_new_signal_enabled = True
        self.participants_assign_enabled = True
        self.cache_qad = True
        self.y_sep = 0

        self.save_action = QAction(self.tr("Save"), self)  # type: QAction
        self.save_action.setIcon(QIcon.fromTheme("document-save"))
        self.save_action.setShortcut(QKeySequence.StandardKey.Save)
        self.save_action.triggered.connect(self.on_save_action_triggered)
        self.save_action.setShortcutContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut
        )
        self.addAction(self.save_action)

    @property
    def sample_rate(self):
        try:
            return self.signal.sample_rate
        except AttributeError:
            return None

    @sample_rate.setter
    def sample_rate(self, value):
        raise ValueError("Not implemented for epic graphic view")

    @property
    def selected_messages(self):
        if self.something_is_selected and self.protocol:
            sb, _, eb, _ = self.protocol.get_bitseq_from_selection(
                self.selection_area.start, abs(self.selection_area.width)
            )
            return self.protocol.messages[sb : eb + 1]
        else:
            return []

    @property
    def messages(self) -> list:
        """
        :return: messages of the signal, empty before demodulation
        :rtype: list of Message
        """
        return self.protocol.messages if self.protocol is not None else []

    def selected_bit_ranges(self) -> list:
        """
        Return the bits whose samples are in the selection, message by message.
        A bit counts as selected when it starts inside the selection.

        :return: (message index, first bit, end bit excluded, pause selected) for each message with selected bits.
                 The pause counts as selected when the selection goes past the last bit of the message.
        :rtype: list of tuple[int, int, int, bool]
        """
        if not self.something_is_selected or not self.messages:
            return []
        start = min(self.selection_area.start, self.selection_area.end)
        end = max(self.selection_area.start, self.selection_area.end)

        result = []
        for i, msg in enumerate(self.messages):
            positions = msg.bit_sample_pos
            num_bits = len(msg.plain_bits)
            if num_bits == 0 or len(positions) < num_bits + 1:
                continue
            first_bit = next((b for b in range(num_bits) if positions[b] >= start), num_bits)
            end_bit = next((b for b in range(num_bits) if positions[b] >= end), num_bits)
            if end_bit > first_bit:
                result.append((i, first_bit, end_bit, end_bit == num_bits and end > positions[num_bits]))
        return result

    def create_context_menu(self):
        menu = super().create_context_menu()
        ranges = self.selected_bit_ranges()
        if self.plugin_manager is None or self.protocol is None or not ranges:
            return menu

        selected_messages = [self.messages[i] for i, _, _, _ in ranges]
        plugin_actions = []
        for plugin in self.plugin_manager.protocol_plugins:
            if plugin.enabled:
                act = plugin.get_interpretation_action(self, self.protocol, selected_messages, 0)
                if isinstance(act, list):
                    plugin_actions.extend(act)
                elif act is not None:
                    plugin_actions.append(act)
        if not plugin_actions:
            return menu

        # Before the separator of the undo and redo actions
        actions = menu.actions()
        anchor = None
        if self.undo_action in actions and actions.index(self.undo_action) > 0:
            anchor = actions[actions.index(self.undo_action) - 1]
        if anchor is None:
            menu.addSeparator()
            menu.addActions(plugin_actions)
        else:
            menu.insertSeparator(anchor)
            menu.insertActions(anchor, plugin_actions)
        return menu

    def is_pos_in_separea(self, pos: QPoint):
        if self.scene_type != 1:
            return False
        padding = settings.SEPARATION_PADDING * self.view_rect().height()
        return self.y_sep - padding <= pos.y() <= self.y_sep + padding

    def _get_sub_path_ranges_and_colors(self, start: float, end: float):
        sub_path_ranges = []
        colors = []
        start = max(0, int(start))
        end = int(math.ceil(end))

        if not self.protocol.messages:
            return None, None

        for message in self.protocol.messages:
            if message.bit_sample_pos[-2] < start:
                continue

            color = (
                None
                if message.participant is None
                else settings.PARTICIPANT_COLORS[message.participant.color_index]
            )

            if color is None:
                continue

            # Append the pause until first bit of message
            sub_path_ranges.append((start, message.bit_sample_pos[0]))
            if start < message.bit_sample_pos[0]:
                colors.append(None)
            else:
                colors.append(color)  # Zoomed inside a message

            if message.bit_sample_pos[-2] > end:
                sub_path_ranges.append((message.bit_sample_pos[0], end))
                colors.append(color)
                break

            # Data part of the message
            sub_path_ranges.append(
                (message.bit_sample_pos[0], message.bit_sample_pos[-2] + 1)
            )
            colors.append(color)

            start = message.bit_sample_pos[-2] + 1

        if sub_path_ranges and sub_path_ranges[-1][1] != end:
            sub_path_ranges.append((sub_path_ranges[-1][1], end))
            colors.append(None)

        sub_path_ranges = sub_path_ranges if sub_path_ranges else None
        colors = colors if colors else None
        return sub_path_ranges, colors

    @pyqtSlot()
    def on_save_action_triggered(self):
        self.save_clicked.emit()
