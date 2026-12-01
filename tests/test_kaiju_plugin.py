import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from unittest import mock

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox

from tests.QtTestCase import QtTestCase
from urh.plugins.Kaiju import KaijuPayload
from urh.plugins.Kaiju import KaijuPlugin as KaijuPluginModule
from urh.plugins.Kaiju.KaijuClient import KaijuClient, KaijuError
from urh.plugins.Kaiju.KaijuPlugin import KaijuPlugin
from urh.plugins.Kaiju.KaijuResultsWidget import (
    COLUMN_BRAND_MODEL,
    COLUMN_CIPHER,
    COLUMN_SERIAL,
    COLUMN_SOURCE,
    COLUMN_STATUS,
    HIDDEN_COLUMNS,
)
from urh.signalprocessing.Message import Message
from urh.signalprocessing.MessageType import MessageType

TOKEN = "0123456789abcdef"
TASK_ID = "4b54d46c-67ad-4f11-975d-dca0114eca11"
SLOW_TASK_ID = "11111111-2222-3333-4444-555555555555"  # never ends
OTHER_TASK_ID = "d7565a1c-5151-4b8c-b753-88e7bbba5930"  # already finished

REMOTE_DATA = {
    "name": "Erone TX26",
    "manufacturerCodeId": 42,
    "type": "Gate Opener",
    "brand": "Erone",
    "model": "TX26",
    "serialNumberHex": "0x000C630",
    "syncCounter": 560,
    "buttonValue": 1,
    "cipher": "KeeLoq",
    "encoder": "PWM 198",
    "rollingCodePossible": {"eligible": True, "message": "Rolling codes generation is available."},
}
RX_TX_CONFIG = {"frequency": 433920000, "samplingRate": 4000, "modulationName": "ASK/OOK", "rawBitStream": "1011"}


class FakeKaijuHandler(BaseHTTPRequestHandler):
    """
    Answer like the Kaiju API v1: a task that is queued, then started, then finished.
    """

    def log_message(self, *args):
        pass

    def __reply(self, code: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def __authorized(self) -> bool:
        if self.headers.get("Authorization") != "Token " + TOKEN:
            self.__reply(401, {"message": "Invalid token."})
            return False
        return True

    def do_POST(self):
        if not self.__authorized():
            return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(body)
        if self.path == "/api/v1/analyze/detailed":
            self.server.polls = 0
            self.__reply(201, {"id": TASK_ID, "status": "queued", "progress": 0, "complete": False})
        else:
            self.__reply(404, {"message": "Not found."})

    def do_GET(self):
        if not self.__authorized():
            return
        if self.path == "/api/v1/task/" + TASK_ID:
            self.server.polls += 1
            if self.server.polls < 2:
                task = {"id": TASK_ID, "status": "started", "progress": 50, "complete": False, "endedAt": None}
            else:
                task = {
                    "id": TASK_ID,
                    "status": "finished",
                    "progress": 100,
                    "complete": True,
                    "failedReason": "",
                    "endedAt": "2026-11-16T11:28:58Z",
                }
            self.__reply(200, task)
        elif self.path == "/api/v1/task/" + SLOW_TASK_ID:
            self.__reply(200, {"id": SLOW_TASK_ID, "status": "started", "progress": 10, "endedAt": None})
        elif self.path == "/api/v1/task/" + OTHER_TASK_ID:
            self.__reply(
                200,
                {"id": OTHER_TASK_ID, "status": "finished", "progress": 100, "complete": True, "endedAt": "x"},
            )
        elif self.path == "/api/v1/device/" + TASK_ID:
            self.__reply(
                200,
                {
                    "task": {"id": TASK_ID},
                    "generatedTxConfig": None,
                    "rxTxConfig": RX_TX_CONFIG,
                    "remoteData": REMOTE_DATA,
                },
            )
        elif self.path == "/api/v1/device/" + OTHER_TASK_ID:
            self.__reply(200, {"task": {"id": OTHER_TASK_ID}, "remoteData": dict(REMOTE_DATA, brand="Nice")})
        else:
            self.__reply(404, {"message": "Not found."})


class FakeKaijuServer(object):
    def __init__(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeKaijuHandler)
        self.server.requests = []
        self.server.polls = 0
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return "http://127.0.0.1:{}/api/v1".format(self.server.server_address[1])

    @property
    def requests(self) -> list:
        return self.server.requests

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class FakeSignal(object):
    def __init__(self, sample_rate=1e6, modulation_type="ASK"):
        self.sample_rate = sample_rate
        self.modulation_type = modulation_type


class TestKaijuPayload(unittest.TestCase):
    def test_durations_from_bit_sample_positions(self):
        msg = Message([1, 1, 0, 1, 0, 0], pause=500, message_type=None, samples_per_symbol=100)
        msg.bit_sample_pos = [0, 100, 200, 310, 400, 500, 600]
        # 1 MHz: one sample = 1 µs
        self.assertEqual(KaijuPayload.message_durations(msg, 1e6), [200, -110, 90, -200, -500])

    def test_durations_without_bit_sample_positions(self):
        msg = Message([0, 1, 1], pause=0, message_type=None, samples_per_symbol=50)
        self.assertEqual(KaijuPayload.message_durations(msg, 2e6), [-25, 50])

    def test_duration_stream_merges_levels(self):
        msg1 = Message([1, 0], pause=100, message_type=None, samples_per_symbol=10)
        msg2 = Message([0, 1], pause=0, message_type=None, samples_per_symbol=10)
        stream = KaijuPayload.duration_stream([msg1, msg2], [1e6, 1e6])
        self.assertEqual(stream, "10 -120 10")

    def test_build_bit_body_with_rf_parameters(self):
        msg1 = Message([1, 0, 1, 1], pause=0, message_type=None, samples_per_symbol=250)
        msg2 = Message([0, 0, 1, 1], pause=0, message_type=None, samples_per_symbol=250)
        signal = FakeSignal(1e6, "ASK")
        body = KaijuPayload.build_request_body(
            [msg1, msg2], [signal, signal], KaijuPayload.FORMAT_BITS, False, True, 433.92e6
        )
        self.assertEqual(body["rawBitStream"], "1011\n0011")
        self.assertEqual(body["frequency"], 433920000)
        self.assertEqual(body["samplingRate"], 4000)
        self.assertEqual(body["modulation"], 48)

    def test_build_body_skips_invalid_rf_parameters(self):
        msg = Message([1, 0, 1, 1, 0, 0, 0, 0], pause=0, message_type=MessageType("test"), samples_per_symbol=100)
        body = KaijuPayload.build_request_body(
            [msg], [FakeSignal(1e6, "PSK")], KaijuPayload.FORMAT_HEX, False, True, 2.4e9
        )
        self.assertEqual(body, {"rawHexStream": "b0", "samplingRate": 10000})

    def test_durations_need_signal(self):
        msg = Message([1, 0], pause=0, message_type=None)
        with self.assertRaises(ValueError):
            KaijuPayload.build_request_body([msg], [None], KaijuPayload.FORMAT_DURATIONS, False, False)


class TestKaijuClient(unittest.TestCase):
    def setUp(self):
        self.server = FakeKaijuServer()

    def tearDown(self):
        self.server.stop()

    def test_analyze_and_read_device(self):
        client = KaijuClient(self.server.url, TOKEN)
        task = client.analyze_detailed({"rawBitStream": "1010"})
        self.assertEqual(task["id"], TASK_ID)
        self.assertEqual(self.server.requests, [{"rawBitStream": "1010"}])
        self.assertEqual(client.get_device(TASK_ID)["remoteData"]["brand"], "Erone")

    def test_check_token(self):
        KaijuClient(self.server.url, TOKEN).check_token()
        with self.assertRaises(KaijuError) as context:
            KaijuClient(self.server.url, "wrong").check_token()
        self.assertEqual(context.exception.status, 401)
        self.assertIn("Invalid token.", str(context.exception))

    def test_unreachable_server(self):
        with self.assertRaises(KaijuError):
            KaijuClient("http://127.0.0.1:1/api/v1", TOKEN, timeout=2).check_token()


class TestKaijuPluginGUI(QtTestCase):
    def setUp(self):
        super().setUp()
        self.server = FakeKaijuServer()
        self.add_signal_to_form("esaver.complex16s")
        self.sframe = self.form.signal_tab_controller.signal_frames[0]
        self.cframe = self.form.compare_frame_controller

        self.plugin = KaijuPlugin()
        self.plugin.plugin_path = os.path.dirname(os.path.realpath(KaijuPluginModule.__file__))
        self.plugin.url = self.server.url
        self.plugin.token = TOKEN
        self.plugin.data_format = KaijuPayload.FORMAT_BITS
        self.plugin.send_decoded = False
        self.plugin.one_request_per_message = False
        self.plugin.send_rf_parameters = True
        self.plugin.frequency_mhz = 0
        self.plugin.poll_interval = 0.5
        self.plugin.timeout = 20
        self.plugin.enabled = True
        self.plugin.set_main_window(self.form)

    def tearDown(self):
        self.plugin.enabled = False
        self.server.stop()
        super().tearDown()

    def wait_for_jobs(self, jobs):
        deadline = time.monotonic() + 20
        while any(job.is_running for job in jobs) and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.05)
        QApplication.processEvents()

    def wait_for(self, condition):
        deadline = time.monotonic() + 20
        while not condition() and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.05)
        QApplication.processEvents()

    def send_message(self, row: int = 1) -> list:
        table = self.cframe.ui.tblViewProtocol
        jobs = self.plugin.send(table, [self.cframe.proto_analyzer.messages[row]], [self.cframe.protocol_list[0]])
        self.wait_for_jobs(jobs)
        return jobs

    def test_send_from_analysis_tab(self):
        self.assertIsNotNone(self.plugin.results_widget)
        self.plugin.dock.hide()

        table = self.cframe.ui.tblViewProtocol
        table.selectRow(1)
        action = self.plugin.get_action(table, None, table.selection_range(), self.cframe.proto_analyzer, 0)
        self.assertEqual(action.text(), "Send 1 message to Kaiju")
        self.assertFalse(action.icon().isNull())

        messages = [self.cframe.proto_analyzer.messages[1]]
        jobs = self.plugin.send(table, messages, [self.cframe.protocol_list[0]])
        self.wait_for_jobs(jobs)

        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.server.requests[0]["rawBitStream"], messages[0].plain_bits_str)
        self.assertEqual(self.server.requests[0]["frequency"], int(self.form.project_manager.device_conf["frequency"]))

        # Sending shows the dock
        self.assertFalse(self.plugin.dock.isHidden())
        item = self.plugin.results_widget.tree_requests.topLevelItem(0)
        self.assertEqual(item.text(COLUMN_STATUS), "Decoded")
        self.assertEqual(item.text(COLUMN_BRAND_MODEL), "Erone TX26")
        self.assertEqual(item.text(COLUMN_SERIAL), "0x000C630")
        self.assertIn("#2", item.text(COLUMN_SOURCE))
        self.assertEqual(self.plugin.results_widget.label_summary.text(), "1 requests - 1 decoded - 0 running")

    def test_send_from_interpretation_tab_one_request_per_message(self):
        self.plugin.one_request_per_message = True
        self.plugin.data_format = KaijuPayload.FORMAT_DURATIONS
        text_view = self.sframe.ui.txtEdProto
        self.assertIs(text_view.plugin_manager, self.form.plugin_manager)

        messages = self.sframe.proto_analyzer.messages[:2]
        action = self.plugin.get_interpretation_action(text_view, self.sframe.proto_analyzer, messages, 0)
        self.assertEqual(action.text(), "Send 2 messages to Kaiju")

        jobs = self.plugin.send(text_view, messages, [self.sframe.proto_analyzer] * 2)
        self.wait_for_jobs(jobs)

        self.assertEqual(len(self.server.requests), 2)
        self.assertIn("rawDurationStream", self.server.requests[0])
        self.assertEqual(self.plugin.results_widget.tree_requests.topLevelItemCount(), 2)

    def test_dock_created_and_removed(self):
        dock = self.plugin.dock
        self.assertEqual(dock.objectName(), "dockKaiju")
        self.assertIs(dock.widget(), self.plugin.results_widget)
        self.assertEqual(self.form.dockWidgetArea(dock), Qt.DockWidgetArea.BottomDockWidgetArea)
        self.assertFalse(dock.windowIcon().isNull())
        action = dock.toggleViewAction()
        self.assertIn(action, self.form.ui.menuEdit.actions())
        self.assertFalse(action.icon().isNull())
        # No Kaiju tab in the Analysis tab any more
        tab_widget = self.cframe.ui.tabWidget
        self.assertNotIn("Kaiju", [tab_widget.tabText(i) for i in range(tab_widget.count())])

        self.plugin.enabled = False
        self.assertIsNone(self.plugin.dock)
        self.assertIsNone(self.plugin.results_widget)
        self.assertNotIn(action, self.form.ui.menuEdit.actions())
        self.assertEqual(self.form.dockWidgetArea(dock), Qt.DockWidgetArea.NoDockWidgetArea)

        self.plugin.enabled = True
        self.assertIsNotNone(self.plugin.dock)
        self.assertIn(self.plugin.dock.toggleViewAction(), self.form.ui.menuEdit.actions())

    def test_result_card(self):
        self.send_message(1)
        widget = self.plugin.results_widget
        card = widget.result_card

        self.assertEqual(card.label_title.text(), "Erone TX26")
        self.assertIn("Gate Opener", card.label_subtitle.text())
        self.assertIn("MFC id 42", card.label_subtitle.text())
        self.assertEqual(card.label_badge.text(), "Decoded")
        self.assertEqual(card.fields["serialNumberHex@remoteData"].value, "0x000C630")
        self.assertEqual(card.fields["syncCounter@remoteData"].value, "560")
        self.assertEqual(card.fields["frequency@rxTxConfig,generatedTxConfig"].value, "433.920 MHz")
        self.assertEqual(card.fields["modulationName@rxTxConfig,generatedTxConfig"].value, "ASK/OOK")
        # Missing values are shown as "-"
        self.assertEqual(card.fields["fixedPartHex@remoteData"].label.full_text, "-")
        self.assertFalse(card.fields["fixedPartHex@remoteData"].btn_copy.isEnabled())
        self.assertEqual(card.task_id_field.value, TASK_ID)
        self.assertIn("#2", card.label_source.full_text)
        self.assertFalse(card.group_tpms.isVisibleTo(card))

        # Raw JSON and Request tabs
        raw_keys = [widget.tree_details.topLevelItem(i).text(0) for i in range(widget.tree_details.topLevelItemCount())]
        self.assertIn("remoteData", raw_keys)
        request_values = {
            widget.tree_request_body.topLevelItem(i).text(0): widget.tree_request_body.topLevelItem(i).text(1)
            for i in range(widget.tree_request_body.topLevelItemCount())
        }
        self.assertEqual(
            request_values["rawBitStream"], "{} chars".format(len(self.server.requests[0]["rawBitStream"]))
        )

        # Go to messages selects the sent message in the Analysis tab
        table = self.cframe.ui.tblViewProtocol
        table.clearSelection()
        self.assertTrue(card.btn_go_to_messages.isEnabled())
        card.btn_go_to_messages.click()
        self.assertEqual(table.selected_rows, [1])

    def test_tpms_result(self):
        card = self.plugin.results_widget.result_card
        card.show_result(
            {
                "request": None,
                "task": {"complete": True},
                "device": {"tpmsData": {"brand": "Schrader", "pressure": 2.4, "dataHex": ""}},
            }
        )
        self.assertTrue(card.group_tpms.isVisibleTo(card))
        self.assertFalse(card.groups[0].isVisibleTo(card))
        self.assertEqual(card.group_tpms.layout().rowCount(), 3)
        self.assertEqual(card.label_title.text(), "Schrader")

    def test_hidden_columns_menu(self):
        widget = self.plugin.results_widget
        tree = widget.tree_requests
        for column in HIDDEN_COLUMNS:
            self.assertTrue(tree.isColumnHidden(column))
        self.assertFalse(tree.isColumnHidden(COLUMN_SERIAL))

        actions = widget.create_header_menu().actions()
        self.assertFalse(actions[COLUMN_CIPHER].isChecked())
        actions[COLUMN_CIPHER].setChecked(True)
        self.assertFalse(tree.isColumnHidden(COLUMN_CIPHER))
        actions[COLUMN_SERIAL].setChecked(False)
        self.assertTrue(tree.isColumnHidden(COLUMN_SERIAL))

    def test_stop_polling_and_poll_another_task_id(self):
        widget = self.plugin.results_widget
        job = widget.poll_task_id(SLOW_TASK_ID)
        item = widget.tree_requests.topLevelItem(0)
        self.wait_for(lambda: item.text(COLUMN_STATUS).startswith("started"))
        self.assertTrue(widget.btn_stop.isEnabled())

        widget.btn_stop.click()
        self.wait_for_jobs([job])
        self.assertEqual(item.text(COLUMN_STATUS), "Stopped")
        self.assertFalse(widget.btn_stop.isEnabled())

        new_job = widget.poll_task_id(OTHER_TASK_ID, item)
        self.wait_for_jobs([new_job])
        self.assertEqual(widget.tree_requests.topLevelItemCount(), 1)
        self.assertIs(widget.jobs[0], new_job)
        self.assertEqual(new_job.task_id, OTHER_TASK_ID)
        self.assertEqual(item.text(COLUMN_STATUS), "Decoded")
        self.assertEqual(item.text(COLUMN_BRAND_MODEL), "Nice TX26")
        # Polling a task id never sends a new analysis request
        self.assertEqual(self.server.requests, [])

    def test_restart_sent_request_with_new_task_id(self):
        jobs = self.send_message(0)
        widget = self.plugin.results_widget
        item = widget.tree_requests.topLevelItem(0)

        with mock.patch.object(QInputDialog, "getText", return_value=(OTHER_TASK_ID.upper(), True)):
            new_job = widget.ask_task_id(item)
        self.wait_for_jobs([new_job])
        self.assertEqual(new_job.body, jobs[0].body)
        self.assertEqual(item.text(COLUMN_BRAND_MODEL), "Nice TX26")
        self.assertEqual(len(self.server.requests), 1)
        # The source of the request is kept, so Go to messages still works
        self.assertTrue(widget.result_card.btn_go_to_messages.isEnabled())

        with mock.patch.object(QInputDialog, "getText", return_value=("not a task id", True)), mock.patch.object(
            QMessageBox, "warning"
        ) as warning:
            self.assertIsNone(widget.ask_task_id(item))
        warning.assert_called_once()
