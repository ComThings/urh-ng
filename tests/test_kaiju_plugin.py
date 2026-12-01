import base64
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from unittest import mock

from PyQt6.QtCore import QPoint, QSettings, Qt
from PyQt6.QtGui import QDesktopServices, QTextCursor
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox

from tests.QtTestCase import QtTestCase
from urh.plugins.Kaiju import KaijuImageLoader, KaijuPayload
from urh.plugins.Kaiju import KaijuPlugin as KaijuPluginModule
from urh.plugins.Kaiju.KaijuClient import KaijuClient, KaijuError
from urh.plugins.Kaiju.KaijuImageLoader import KaijuImageCache, download_image, find_image_url
from urh.plugins.Kaiju.KaijuPlugin import KaijuPlugin
from urh.plugins.Kaiju.KaijuResultCard import format_counter
from urh.plugins.Kaiju.KaijuResultsWidget import (
    COLUMN_BRAND_MODEL,
    COLUMN_CIPHER,
    COLUMN_COUNTER,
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

# 1x1 transparent PNG
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
IMAGE_PATH = "/static/assets/images/remotes/gate_opener/remote.png"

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
    "imageUrl": IMAGE_PATH,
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

    def __reply_image(self) -> bool:
        """
        Answer the static files, served without authentication like the static files of Kaiju.
        """
        if not self.path.startswith("/static/"):
            return False
        self.server.image_requests.append((self.path, self.headers.get("Authorization")))
        if self.path == IMAGE_PATH:
            body, content_type, length = PNG_BYTES, "image/png", len(PNG_BYTES)
        elif self.path == "/static/page.html":
            body, content_type, length = b"<html></html>", "text/html", 13
        elif self.path == "/static/huge.png":
            body, content_type, length = PNG_BYTES, "image/png", KaijuImageLoader.MAX_IMAGE_SIZE + 1
        else:
            self.__reply(404, {"message": "Not found."})
            return True
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass
        return True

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
        if self.__reply_image() or not self.__authorized():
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
        self.server.image_requests = []
        self.server.polls = 0
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return "http://127.0.0.1:{}/api/v1".format(self.server.server_address[1])

    @property
    def requests(self) -> list:
        return self.server.requests

    @property
    def image_requests(self) -> list:
        return self.server.image_requests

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
        self.assertEqual(body["origin"], "API URH-NG")

    def test_build_body_skips_invalid_rf_parameters(self):
        msg = Message([1, 0, 1, 1, 0, 0, 0, 0], pause=0, message_type=MessageType("test"), samples_per_symbol=100)
        body = KaijuPayload.build_request_body(
            [msg], [FakeSignal(1e6, "PSK")], KaijuPayload.FORMAT_HEX, False, True, 2.4e9
        )
        self.assertEqual(
            body, {"rawHexStream": "b0", "origin": "API URH-NG", "samplingRate": 10000}
        )

    def test_slice_message_keeps_sample_positions(self):
        msg = Message([1, 1, 0, 1, 0, 0], pause=500, message_type=None, samples_per_symbol=100)
        msg.bit_sample_pos = [0, 100, 200, 310, 400, 500, 600]
        part = KaijuPayload.slice_message(msg, 1, 4, keep_pause=True)
        self.assertEqual(part.plain_bits_str, "101")
        self.assertEqual(part.pause, 0)  # the part does not reach the end of the message
        self.assertEqual(KaijuPayload.message_durations(part, 1e6), [100, -110, 90])
        end = KaijuPayload.slice_message(msg, 3, 6, keep_pause=True)
        self.assertEqual(end.pause, 500)
        self.assertEqual(KaijuPayload.slice_message(msg, 3, 6, keep_pause=False).pause, 0)

    def test_durations_need_signal(self):
        msg = Message([1, 0], pause=0, message_type=None)
        with self.assertRaises(ValueError):
            KaijuPayload.build_request_body([msg], [None], KaijuPayload.FORMAT_DURATIONS, False, False)


class TestFormatCounter(unittest.TestCase):
    def test_int_and_strings(self):
        self.assertEqual(format_counter(560), "0x0230 (560)")
        self.assertEqual(format_counter("560"), "0x0230 (560)")
        self.assertEqual(format_counter("0x230"), "0x0230 (560)")
        self.assertEqual(format_counter(0x12345), "0x12345 (74565)")

    def test_not_a_counter(self):
        for value in ("abc", 1.5, True):
            with self.assertRaises((TypeError, ValueError)):
                format_counter(value)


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


class TestKaijuImageDownload(unittest.TestCase):
    def setUp(self):
        self.server = FakeKaijuServer()

    def tearDown(self):
        self.server.stop()

    def test_find_image_url(self):
        self.assertEqual(find_image_url({"remoteData": REMOTE_DATA}), IMAGE_PATH)
        self.assertEqual(find_image_url({"remoteData": dict(REMOTE_DATA, imageUrl="")}), "")
        self.assertEqual(find_image_url({"tpmsData": {"brand": "x"}}), "")

    def test_download_relative_url_with_token(self):
        data, content_type = download_image(IMAGE_PATH, self.server.url, TOKEN, 5)
        self.assertEqual(data, PNG_BYTES)
        self.assertEqual(content_type, "image/png")
        # Same host as the API: the token is sent
        self.assertEqual(self.server.image_requests, [(IMAGE_PATH, "Token " + TOKEN)])

    def test_token_not_sent_to_foreign_host(self):
        port = self.server.server.server_address[1]
        url = "http://localhost:{}{}".format(port, IMAGE_PATH)
        data, _ = download_image(url, self.server.url, TOKEN, 5)
        self.assertEqual(data, PNG_BYTES)
        self.assertEqual(self.server.image_requests, [(IMAGE_PATH, None)])

    def test_not_found(self):
        with self.assertRaises(KaijuError) as context:
            download_image("/static/missing.png", self.server.url, TOKEN, 5)
        self.assertEqual(context.exception.status, 404)

    def test_not_an_image(self):
        with self.assertRaises(KaijuError) as context:
            download_image("/static/page.html", self.server.url, TOKEN, 5)
        self.assertIn("text/html", str(context.exception))

    def test_oversized(self):
        # Announced by Content-Length
        with self.assertRaises(KaijuError) as context:
            download_image("/static/huge.png", self.server.url, TOKEN, 5)
        self.assertIn("too large", str(context.exception))
        # Found while reading
        with mock.patch.object(KaijuImageLoader, "MAX_IMAGE_SIZE", 10):
            with self.assertRaises(KaijuError) as context:
                download_image(IMAGE_PATH, self.server.url, TOKEN, 5)
        self.assertIn("too large", str(context.exception))

    def test_refuse_other_schemes(self):
        with self.assertRaises(KaijuError):
            download_image("file:///etc/passwd", self.server.url, TOKEN, 5)


class TestKaijuPluginGUI(QtTestCase):
    def setUp(self):
        super().setUp()
        self.server = FakeKaijuServer()
        self.add_signal_to_form("esaver.complex16s")
        self.sframe = self.form.signal_tab_controller.signal_frames[0]
        self.cframe = self.form.compare_frame_controller
        self.cache_dir = tempfile.mkdtemp()

        self.plugin = KaijuPlugin()
        self.plugin.plugin_path = os.path.dirname(os.path.realpath(KaijuPluginModule.__file__))
        self.plugin.image_cache.cache_dir = self.cache_dir
        self.settings_dir = tempfile.mkdtemp()
        self.plugin.qsettings = QSettings(os.path.join(self.settings_dir, "kaiju.ini"), QSettings.Format.IniFormat)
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
        shutil.rmtree(self.cache_dir, ignore_errors=True)
        shutil.rmtree(self.settings_dir, ignore_errors=True)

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
        self.assertEqual(item.text(COLUMN_COUNTER), "0x0230 (560)")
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
        self.assertEqual(card.fields["syncCounter@remoteData"].value, "0x0230 (560)")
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

    def test_image_download_and_cache_hit(self):
        self.send_message(1)
        card = self.plugin.results_widget.result_card
        self.wait_for(lambda: card.image.pixmap_full is not None)
        self.assertIsNotNone(card.image.pixmap_full)
        self.assertEqual(len(self.server.image_requests), 1)
        cached_files = os.listdir(self.cache_dir)
        self.assertEqual(len(cached_files), 1)
        self.assertTrue(cached_files[0].endswith(".png"))

        # Memory cache: no new download
        self.assertTrue(self.plugin.image_cache.request(IMAGE_PATH))
        # Disk cache, e.g. after a restart: no new download
        cache = KaijuImageCache(self.cache_dir, lambda: (self.server.url, TOKEN, 5))
        self.assertEqual(cache.cached(IMAGE_PATH), PNG_BYTES)
        self.assertEqual(len(self.server.image_requests), 1)

        self.assertEqual(self.plugin.image_cache.clear(), 1)
        self.assertEqual(os.listdir(self.cache_dir), [])
        self.assertIsNone(self.plugin.image_cache.cached(IMAGE_PATH))

    def test_image_download_failure_shows_placeholder(self):
        card = self.plugin.results_widget.result_card
        card.show_result(
            {"request": None, "device": {"remoteData": dict(REMOTE_DATA, imageUrl="/static/missing.png")}}
        )
        self.wait_for(lambda: "404" in card.image.toolTip())
        self.assertIn("404", card.image.toolTip())
        self.assertIsNone(card.image.pixmap_full)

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

    def select_text(self, text_view, start_line: int, start_column: int, end_line: int, end_column: int):
        lines = text_view.toPlainText().split("\n")
        start = sum(len(line) + 1 for line in lines[:start_line]) + start_column
        end = sum(len(line) + 1 for line in lines[:end_line]) + end_column
        cursor = text_view.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        text_view.setTextCursor(cursor)

    def test_selected_bit_ranges(self):
        text_view = self.sframe.ui.txtEdProto
        messages = self.sframe.proto_analyzer.messages
        self.select_text(text_view, 0, 4, 0, 20)
        self.assertEqual(text_view.selected_bit_ranges(), [(0, 4, 20, False)])

        # Over two lines: the end of the first message, with its pause, and the start of the second one
        first_line = text_view.toPlainText().split("\n")[0]
        self.select_text(text_view, 0, 10, 1, 5)
        ranges = text_view.selected_bit_ranges()
        self.assertEqual(len(ranges), 2)
        self.assertEqual(ranges[0][:3], (0, 10, len(messages[0].plain_bits)))
        self.assertEqual(ranges[0][3], "[" in first_line)
        self.assertEqual(ranges[1], (1, 0, 5, False))

    def test_send_part_of_message_from_interpretation_tab(self):
        text_view = self.sframe.ui.txtEdProto
        message = self.sframe.proto_analyzer.messages[0]
        self.select_text(text_view, 0, 4, 0, 20)

        actions = self.plugin.get_interpretation_action(text_view, self.sframe.proto_analyzer, [message], 0)
        self.assertEqual([a.text() for a in actions], ["Send selected 16 bits to Kaiju", "Send 1 message to Kaiju"])
        actions[0].trigger()
        widget = self.plugin.results_widget
        self.wait_for_jobs(widget.jobs)

        self.assertEqual(self.server.requests[0]["rawBitStream"], message.plain_bits_str[4:20])
        item = widget.tree_requests.topLevelItem(0)
        self.assertIn("#1 bits 4-19", item.text(COLUMN_SOURCE))
        self.assertEqual(item.text(COLUMN_STATUS), "Decoded")
        # Go to messages selects the message the part was cut from
        self.assertTrue(widget.result_card.btn_go_to_messages.isEnabled())

        # A whole line selected gives the whole message only
        self.select_text(text_view, 0, 0, 0, len(message.plain_bits_str))
        action = self.plugin.get_interpretation_action(text_view, self.sframe.proto_analyzer, [message], 0)
        self.assertEqual(action.text(), "Send 1 message to Kaiju")

    def test_send_selected_from_panel(self):
        widget = self.plugin.results_widget
        self.assertTrue(widget.btn_send_selection.isVisibleTo(widget))

        # Interpretation tab: the selected bits
        self.form.ui.tabWidget.setCurrentWidget(self.form.ui.tab_interpretation)
        self.select_text(self.sframe.ui.txtEdProto, 1, 0, 1, 12)
        widget.btn_send_selection.click()
        self.wait_for_jobs(widget.jobs)
        self.assertEqual(
            self.server.requests[-1]["rawBitStream"], self.sframe.proto_analyzer.messages[1].plain_bits_str[:12]
        )

        # Analysis tab: the selected rows
        self.form.ui.tabWidget.setCurrentWidget(self.form.ui.tab_protocol)
        table = self.cframe.ui.tblViewProtocol
        table.selectRow(2)
        widget.btn_send_selection.click()
        self.wait_for_jobs(widget.jobs)
        self.assertEqual(len(self.server.requests), 2)
        self.assertEqual(self.server.requests[-1]["rawBitStream"], self.cframe.proto_analyzer.messages[2].plain_bits_str)

        # Nothing selected
        table.clearSelection()
        with mock.patch.object(QMessageBox, "information") as information:
            self.assertEqual(self.plugin.send_selection(), [])
        information.assert_called_once()
        self.assertEqual(len(self.server.requests), 2)

    def test_open_result_on_kaiju_website(self):
        port = self.server.server.server_address[1]
        self.assertEqual(
            self.plugin.result_url(TASK_ID), "http://127.0.0.1:{}/result/{}".format(port, TASK_ID)
        )
        self.plugin.url = KaijuPluginModule.DEFAULT_URL
        self.assertEqual(
            self.plugin.result_url(TASK_ID), "https://rolling.pandwarf.com/result/{}".format(TASK_ID)
        )
        self.assertEqual(self.plugin.result_url(""), "")
        self.plugin.url = self.server.url

        self.send_message(1)
        card = self.plugin.results_widget.result_card
        url = self.plugin.result_url(TASK_ID)
        self.assertTrue(card.btn_open_in_kaiju.isEnabled())
        self.assertEqual(card.btn_open_in_kaiju.toolTip(), url)
        with mock.patch.object(QDesktopServices, "openUrl", return_value=True) as open_url:
            card.btn_open_in_kaiju.click()
        open_url.assert_called_once()
        self.assertEqual(open_url.call_args[0][0].toString(), url)

        # No task id yet: no link
        card.show_result({"request": None, "status": "Sending..."})
        self.assertFalse(card.btn_open_in_kaiju.isEnabled())

    def test_open_kaiju_home_page_from_settings(self):
        port = self.server.server.server_address[1]
        self.assertEqual(self.plugin.home_url(), "http://127.0.0.1:{}/".format(port))

        frame = self.plugin.settings_frame
        frame.lineEditUrl.setText(KaijuPluginModule.DEFAULT_URL)
        with mock.patch.object(QDesktopServices, "openUrl", return_value=True) as open_url:
            frame.btnOpenKaijuWebsite.click()
        # The URL being edited is applied before opening the website
        open_url.assert_called_once()
        self.assertEqual(open_url.call_args[0][0].toString(), "https://rolling.pandwarf.com/")

    def test_jump_to_messages_and_to_decode(self):
        widget = self.plugin.results_widget
        tree = widget.tree_requests
        table = self.cframe.ui.tblViewProtocol
        self.assertFalse(widget.chk_jump_to_messages.isChecked())
        self.assertFalse(widget.chk_jump_to_decode.isChecked())
        self.assertFalse(widget.chk_jump_to_messages.icon().isNull())
        self.assertIn("Jump to the messages", widget.chk_jump_to_messages.toolTip())
        self.assertIn("Jump to the decode", widget.chk_jump_to_decode.toolTip())

        self.send_message(1)
        self.send_message(2)
        table.clearSelection()

        # Unchecked: nothing jumps
        tree.setCurrentItem(tree.topLevelItem(0))
        self.assertEqual(table.selected_rows, [])
        table.selectRow(2)
        self.assertIs(tree.currentItem(), tree.topLevelItem(0))

        # Clicking a request selects its messages, a new request does not jump
        widget.chk_jump_to_messages.setChecked(True)
        tree.setCurrentItem(tree.topLevelItem(1))
        self.assertEqual(table.selected_rows, [2])
        tree.setCurrentItem(tree.topLevelItem(0))
        self.assertEqual(table.selected_rows, [1])
        self.assertEqual(self.form.ui.tabWidget.currentWidget(), self.form.ui.tab_protocol)

        # Clicking a message selects its latest request
        widget.chk_jump_to_messages.setChecked(False)
        widget.chk_jump_to_decode.setChecked(True)
        table.selectRow(2)
        self.assertIs(tree.currentItem(), tree.topLevelItem(1))
        table.selectRow(0)  # never sent: the request stays selected
        self.assertIs(tree.currentItem(), tree.topLevelItem(1))
        table.selectRow(1)
        self.assertIs(tree.currentItem(), tree.topLevelItem(0))

        # A new request does not jump to its messages
        widget.chk_jump_to_messages.setChecked(True)
        table.clearSelection()
        self.send_message(0)
        self.assertEqual(table.selected_rows, [])
        widget.chk_jump_to_messages.setChecked(False)
        table.selectRow(0)
        self.assertIs(tree.currentItem(), tree.topLevelItem(2))

        # Both checked: no ping-pong between the two selections
        widget.chk_jump_to_messages.setChecked(True)
        tree.setCurrentItem(tree.topLevelItem(1))
        self.assertEqual(table.selected_rows, [2])
        self.assertIs(tree.currentItem(), tree.topLevelItem(1))
        table.selectRow(1)
        self.assertIs(tree.currentItem(), tree.topLevelItem(0))
        self.assertEqual(table.selected_rows, [1])

        # The choices are kept in the plugin settings and restored with the dock
        self.plugin.enabled = False
        self.plugin.enabled = True
        self.assertTrue(self.plugin.results_widget.chk_jump_to_messages.isChecked())
        self.assertTrue(self.plugin.results_widget.chk_jump_to_decode.isChecked())

    def select_samples(self, start: int, end: int):
        view = self.sframe.ui.gvSignal
        view.set_horizontal_selection(start, end - start)
        return view

    def test_signal_selection_bit_ranges(self):
        messages = self.sframe.proto_analyzer.messages
        first, second = messages[0].bit_sample_pos, messages[1].bit_sample_pos
        num_bits = len(messages[0].plain_bits)

        view = self.select_samples(first[4], first[20])
        self.assertEqual(view.selected_bit_ranges(), [(0, 4, 20, False)])

        # From the middle of the first message, over its pause, to the start of the second one
        view = self.select_samples(first[10], second[5])
        self.assertEqual(view.selected_bit_ranges(), [(0, 10, num_bits, True), (1, 0, 5, False)])

        view.clear_horizontal_selection()
        self.assertEqual(view.selected_bit_ranges(), [])

    def test_send_signal_selection_from_context_menu(self):
        self.assertIs(self.sframe.ui.gvSignal.plugin_manager, self.form.plugin_manager)
        message = self.sframe.proto_analyzer.messages[0]
        view = self.select_samples(message.bit_sample_pos[4], message.bit_sample_pos[20])
        view.plugin_manager = mock.Mock(protocol_plugins=[self.plugin])
        view.context_menu_position = QPoint(0, 0)

        menu = view.create_context_menu()
        texts = [a.text() for a in menu.actions()]
        self.assertIn("Send selected 16 bits to Kaiju", texts)
        self.assertIn("Send 1 message to Kaiju", texts)
        # Before the undo action
        self.assertLess(texts.index("Send selected 16 bits to Kaiju"), menu.actions().index(view.undo_action))

        next(a for a in menu.actions() if a.text() == "Send selected 16 bits to Kaiju").trigger()
        widget = self.plugin.results_widget
        self.wait_for_jobs(widget.jobs)
        self.assertEqual(self.server.requests[0]["rawBitStream"], message.plain_bits_str[4:20])
        item = widget.tree_requests.topLevelItem(0)
        self.assertIn("#1 bits 4-19", item.text(COLUMN_SOURCE))
        self.assertEqual(item.text(COLUMN_STATUS), "Decoded")

        # Without a selection, no Kaiju action
        view.clear_horizontal_selection()
        texts = [a.text() for a in view.create_context_menu().actions()]
        self.assertFalse(any("Kaiju" in text for text in texts))

    def test_send_selected_from_panel_uses_signal_selection(self):
        self.form.ui.tabWidget.setCurrentWidget(self.form.ui.tab_interpretation)
        cursor = self.sframe.ui.txtEdProto.textCursor()
        cursor.clearSelection()
        self.sframe.ui.txtEdProto.setTextCursor(cursor)
        message = self.sframe.proto_analyzer.messages[1]
        self.select_samples(message.bit_sample_pos[0], message.bit_sample_pos[8])

        self.plugin.results_widget.btn_send_selection.click()
        self.wait_for_jobs(self.plugin.results_widget.jobs)
        self.assertEqual(self.server.requests[-1]["rawBitStream"], message.plain_bits_str[:8])

    def add_second_signal(self):
        self.add_signal_to_form("ask.complex")
        frame = self.form.signal_tab_controller.signal_frames[1]
        self.assertTrue(frame.proto_analyzer.messages)
        return frame

    def test_send_selections_of_several_signals(self):
        second = self.add_second_signal()
        first_messages, second_messages = self.sframe.proto_analyzer.messages, second.proto_analyzer.messages
        # Part of a message in the text of the first signal, part of the signal of the second one
        self.select_text(self.sframe.ui.txtEdProto, 1, 2, 1, 14)
        positions = second_messages[0].bit_sample_pos
        second.ui.gvSignal.set_horizontal_selection(positions[0], positions[6] - positions[0])

        selection = self.plugin.interpretation_selection(self.sframe.ui.txtEdProto)
        self.assertEqual([p for p, _ in selection], [self.sframe.proto_analyzer, second.proto_analyzer])

        actions = self.plugin.get_interpretation_action(
            self.sframe.ui.txtEdProto, self.sframe.proto_analyzer, [first_messages[1]], 0
        )
        self.assertEqual([a.text() for a in actions], ["Send selected 18 bits to Kaiju", "Send 2 messages to Kaiju"])
        actions[0].trigger()
        widget = self.plugin.results_widget
        self.wait_for_jobs(widget.jobs)
        self.assertEqual(
            self.server.requests[-1]["rawBitStream"],
            first_messages[1].plain_bits_str[2:14] + "\n" + second_messages[0].plain_bits_str[:6],
        )
        source = widget.tree_requests.topLevelItem(0).text(COLUMN_SOURCE)
        self.assertIn("#2 bits 2-13", source)
        self.assertIn("#1 bits 0-5", source)

        # Whole messages of both signals
        self.select_text(self.sframe.ui.txtEdProto, 0, 0, 0, len(first_messages[0].plain_bits_str))
        second.ui.gvSignal.clear_horizontal_selection()
        self.select_text(second.ui.txtEdProto, 0, 0, 0, len(second_messages[0].plain_bits_str))
        action = self.plugin.get_interpretation_action(
            second.ui.txtEdProto, second.proto_analyzer, [second_messages[0]], 0
        )
        self.assertEqual(action.text(), "Send 2 messages to Kaiju")
        action.trigger()
        self.wait_for_jobs(widget.jobs)
        self.assertEqual(
            self.server.requests[-1]["rawBitStream"],
            first_messages[0].plain_bits_str + "\n" + second_messages[0].plain_bits_str,
        )

        # The panel button sends the selections of both signals too
        self.form.ui.tabWidget.setCurrentWidget(self.form.ui.tab_interpretation)
        widget.btn_send_selection.click()
        self.wait_for_jobs(widget.jobs)
        self.assertEqual(
            self.server.requests[-1]["rawBitStream"],
            first_messages[0].plain_bits_str + "\n" + second_messages[0].plain_bits_str,
        )

    def test_unselect_all(self):
        second = self.add_second_signal()
        self.select_text(self.sframe.ui.txtEdProto, 0, 0, 0, 10)
        positions = second.proto_analyzer.messages[0].bit_sample_pos
        second.ui.gvSignal.set_horizontal_selection(positions[0], positions[6] - positions[0])
        self.cframe.ui.tblViewProtocol.selectRow(1)
        widget = self.plugin.results_widget
        self.assertTrue(widget.btn_clear_selection.isVisibleTo(widget))
        self.assertTrue(self.plugin.interpretation_selection())

        widget.btn_clear_selection.click()
        self.assertEqual(self.plugin.interpretation_selection(), [])
        for frame in self.form.signal_tab_controller.signal_frames:
            self.assertEqual(frame.ui.txtEdProto.selected_bit_ranges(), [])
            self.assertEqual(frame.ui.gvSignal.selected_bit_ranges(), [])
        self.assertEqual(self.cframe.ui.tblViewProtocol.selected_rows, [])

        with mock.patch.object(QMessageBox, "information") as information:
            self.form.ui.tabWidget.setCurrentWidget(self.form.ui.tab_interpretation)
            self.assertEqual(self.plugin.send_selection(), [])
        information.assert_called_once()
