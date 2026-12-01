import hashlib
import os
import tarfile
import tempfile
from zipfile import ZipFile

import numpy as np
from PyQt6.QtCore import QDir
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QFileDialog

from tests.QtTestCase import QtTestCase
from urh import settings
from urh.signalprocessing.IQArray import IQArray
from urh.util import FileOperator


class TestFileOperator(QtTestCase):
    def test_save_wav(self):
        temp_dir = tempfile.gettempdir()
        os.chdir(temp_dir)
        self.assertFalse(os.path.isfile("test.wav"))
        FileOperator.save_data(np.array([1, 2], dtype=np.int16), "test.wav")
        self.assertTrue(os.path.isfile("test.wav"))
        os.remove("test.wav")

    def test_uncompress_archives(self):
        temp_dir = tempfile.gettempdir()
        os.chdir(temp_dir)

        with tarfile.open("test.tar.gz", "w:gz") as tar:
            for name in ["1.complex", "2.complex", "3.complex"]:
                data = np.ones(10, dtype=np.complex64)
                data.tofile(name)
                tar.add(name)

        with ZipFile("test.zip", "w") as zip:
            for name in ["4.complex", "5.complex"]:
                data = np.ones(20, dtype=np.complex64)
                data.tofile(name)
                zip.write(name)

        self.form.add_files(
            FileOperator.uncompress_archives(
                ["test.tar.gz", "test.zip"], QDir.tempPath()
            )
        )
        self.assertEqual(len(self.form.signal_tab_controller.signal_frames), 5)

        tar_md5 = hashlib.md5(
            open(os.path.join(temp_dir, "test.tar.gz"), "rb").read()
        ).hexdigest()
        self.form.signal_tab_controller.signal_frames[0].signal.iq_array = IQArray(
            np.ones(5, dtype=np.complex64)
        )
        self.form.signal_tab_controller.signal_frames[0].signal.changed = True
        self.form.signal_tab_controller.signal_frames[0].ui.btnSaveSignal.click()

        tar_md5_after_save = hashlib.md5(
            open(os.path.join(temp_dir, "test.tar.gz"), "rb").read()
        ).hexdigest()
        self.assertNotEqual(tar_md5, tar_md5_after_save)

        zip_md5 = hashlib.md5(
            open(os.path.join(temp_dir, "test.zip"), "rb").read()
        ).hexdigest()
        self.form.signal_tab_controller.signal_frames[4].signal.iq_array = IQArray(
            np.ones(5, dtype=np.complex64)
        )
        self.form.signal_tab_controller.signal_frames[4].signal.changed = True
        self.form.signal_tab_controller.signal_frames[4].ui.btnSaveSignal.click()

        zip_md5_after_save = hashlib.md5(
            open(os.path.join(temp_dir, "test.zip"), "rb").read()
        ).hexdigest()
        self.assertNotEqual(zip_md5, zip_md5_after_save)

    def test_get_open_dialog(self):
        d1 = FileOperator.get_open_dialog(directory_mode=False)
        self.assertEqual(d1.fileMode(), QFileDialog.FileMode.ExistingFiles)

        d2 = FileOperator.get_open_dialog(directory_mode=True)
        self.assertEqual(d2.fileMode(), QFileDialog.FileMode.Directory)

    def test_recent_paths_are_separate_and_persisted(self):
        keys = (
            FileOperator.RECENT_OPEN_KEY,
            FileOperator.RECENT_FOLDER_KEY,
            FileOperator.RECENT_SAVE_KEY,
            FileOperator.LEGACY_RECENT_PATH_KEY,
        )
        original_values = {key: settings.read(key, "", str) for key in keys}
        temp_dirs = [tempfile.mkdtemp() for _ in range(4)]
        try:
            for key in keys:
                settings.write(key, "")
            open_dir, folder_dir, save_dir, legacy_dir = temp_dirs

            # Before a dialog saves its own folder, it starts in the legacy shared folder
            settings.write(FileOperator.LEGACY_RECENT_PATH_KEY, legacy_dir)
            self.assertEqual(FileOperator.get_recent_path(FileOperator.RECENT_SAVE_KEY), legacy_dir)

            FileOperator.set_recent_path(FileOperator.RECENT_OPEN_KEY, open_dir)
            FileOperator.set_recent_path(FileOperator.RECENT_FOLDER_KEY, folder_dir)
            FileOperator.set_recent_path(FileOperator.RECENT_SAVE_KEY, save_dir)

            # A missing folder is not remembered
            FileOperator.set_recent_path(FileOperator.RECENT_SAVE_KEY, os.path.join(save_dir, "missing"))

            self.assertEqual(FileOperator.get_recent_path(FileOperator.RECENT_OPEN_KEY), open_dir)
            self.assertEqual(FileOperator.get_recent_path(FileOperator.RECENT_FOLDER_KEY), folder_dir)
            self.assertEqual(FileOperator.get_recent_path(FileOperator.RECENT_SAVE_KEY), save_dir)

            open_dialog = FileOperator.get_open_dialog(directory_mode=False)
            folder_dialog = FileOperator.get_open_dialog(directory_mode=True)
            self.assertEqual(QDir(open_dialog.directory().absolutePath()), QDir(open_dir))
            self.assertEqual(QDir(folder_dialog.directory().absolutePath()), QDir(folder_dir))
        finally:
            for key, value in original_values.items():
                settings.write(key, value)
            for temp_dir in temp_dirs:
                os.rmdir(temp_dir)
