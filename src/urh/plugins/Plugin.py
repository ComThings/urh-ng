import logging
import os

from PyQt6 import uic
from PyQt6.QtCore import QObject, pyqtSignal, Qt, QSettings
from PyQt6.QtGui import QIcon, QUndoCommand, QUndoStack

from urh.util.Logger import logger


class Plugin(QObject):
    enabled_changed = pyqtSignal()

    def __init__(self, name: str):
        super().__init__()
        self.__enabled = False
        self.name = name
        self.plugin_path = ""
        self.description = ""
        self.icon_file = ""  # icon file name in the plugin folder, "" for no icon
        self.__settings_frame = None
        self.qsettings = QSettings(
            QSettings.Format.IniFormat,
            QSettings.Scope.UserScope,
            "urh",
            self.name + "-plugin",
        )

    @property
    def settings_frame(self):
        if self.__settings_frame is None:
            logging.getLogger().setLevel(logging.WARNING)
            self.__settings_frame = uic.loadUi(
                os.path.join(self.plugin_path, "settings.ui")
            )
            logging.getLogger().setLevel(logger.level)

            self.create_connects()
        return self.__settings_frame

    @property
    def enabled(self) -> bool:
        return self.__enabled

    @enabled.setter
    def enabled(self, value: bool):
        # PyQt6 enums are always truthy, so compare check states explicitly
        if isinstance(value, Qt.CheckState):
            value = value == Qt.CheckState.Checked
        value = bool(value)
        if value != self.__enabled:
            self.__enabled = value
            self.enabled_changed.emit()

    @property
    def icon(self) -> QIcon:
        """
        Icon of the plugin, loaded from icon_file in the plugin folder.

        :return: the icon, a null icon if the plugin has none
        :rtype: QIcon
        """
        if not self.icon_file:
            return QIcon()
        return QIcon(os.path.join(self.plugin_path, self.icon_file))

    def load_description(self):
        descr_file = os.path.join(self.plugin_path, "descr.txt")
        try:
            with open(descr_file, "r") as f:
                self.description = f.read()
        except Exception as e:
            print(e)

    def destroy_settings_frame(self):
        self.__settings_frame = None

    def create_connects(self):
        pass

    def set_analysis_tab_widget(self, tab_widget):
        """
        Give the plugin access to the tab widget of the Analysis tab, so it can add its own tab.
        The default implementation ignores it.

        :param tab_widget: tab widget of the Analysis tab
        :type tab_widget: QTabWidget
        :return: None
        """
        pass

    def set_main_window(self, main_window):
        """
        Give the plugin access to the main window, so it can add dock widgets or menu actions.
        The default implementation ignores it.

        :param main_window: main window of URH
        :type main_window: QMainWindow
        :return: None
        """
        pass


class ProtocolPlugin(Plugin):
    def __init__(self, name: str):
        Plugin.__init__(self, name)

    def get_action(
        self, parent, undo_stack: QUndoStack, sel_range, groups, view: int
    ) -> QUndoCommand:
        """
        :type parent: QTableView
        :type undo_stack: QUndoStack
        :type groups: list of ProtocolGroups
        """
        raise NotImplementedError("Abstract Method.")

    def get_interpretation_action(self, parent, protocol, messages: list, view: int):
        """
        Return the context menu action of the plugin for the data selected in the Interpretation tab,
        in the demodulated text or in the signal view.
        The default implementation returns None, so the plugin has no entry in this menu.

        :param parent: text view showing the demodulated data, or signal view.
                       Both give the selected bits with selected_bit_ranges().
        :type parent: TextEditProtocolView | EpicGraphicView
        :param protocol: protocol of the signal shown in the text view
        :type protocol: ProtocolAnalyzer
        :param messages: messages covered by the text selection
        :type messages: list of Message
        :param view: current view of the data (0 = bits, 1 = hex, 2 = ASCII)
        :return: the action or the actions to add to the context menu, or None
        :rtype: QAction | list of QAction | None
        """
        return None


class SDRPlugin(Plugin):
    def __init__(self, name: str):
        Plugin.__init__(self, name)


class SignalEditorPlugin(Plugin):
    def __init__(self, name: str):
        Plugin.__init__(self, name)
