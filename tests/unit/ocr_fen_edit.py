import os
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5 import QtCore, QtGui, QtWidgets, QtTest

import gui
import model
from conf import Conf
from lang import Lang
from yacpdb import chess_ocr


class OcrFenEditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Conf.read()
        Lang.read()
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def setUp(self):
        Lang.current = 'en'
        gui.Mainframe.model = model.Model()
        parent = type('Frame', (), {'chessBox': type('Box', (), {'updateXFenOverrides': lambda _: None})()})()
        self.field = gui.FenView(parent)
        self.field.setText('8/8/8/8/8/8/8/K7')
        self.addCleanup(self.cleanup)

    def cleanup(self):
        QtCore.QThreadPool.globalInstance().waitForDone(5000)
        self.app.processEvents()
        if self.field._error is not None:
            self.field._error[0].close()
        # Qt 5 offscreen QTest leaves the shortcut modifier in application state.
        QtTest.QTest.keyRelease(self.field, QtCore.Qt.Key_Control, QtCore.Qt.NoModifier)
        self.app.clipboard().clear()
        self.field.close()
        self.field.deleteLater()
        self.app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        Lang.current = 'en'

    def wait_until(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            self.app.processEvents()
            QtTest.QTest.qWait(5)
        self.assertTrue(condition())

    def put_image(self):
        image = QtGui.QImage(256, 256, QtGui.QImage.Format_RGB32)
        image.fill(QtCore.Qt.white)
        self.app.clipboard().setImage(image)

    def test_text_paste_keyboard_and_image_paste_update_board_with_undo(self):
        self.app.clipboard().setText('8/8/8/8/8/8/8/7k')
        self.field.selectAll()
        QtTest.QTest.keyClick(self.field, QtCore.Qt.Key_V, QtCore.Qt.ControlModifier)
        self.assertEqual('8/8/8/8/8/8/8/7k', gui.Mainframe.model.board.toFen({}))
        self.put_image()
        with patch.object(chess_ocr, 'recognize', return_value=['8/8/8/8/8/8/8/8', 'K7/8/8/8/8/8/8/8']):
            QtTest.QTest.keyClick(self.field, QtCore.Qt.Key_V, QtCore.Qt.ControlModifier)
            self.wait_until(lambda: not self.field._jobs)
        self.assertEqual('8/8/8/8/8/8/8/8', gui.Mainframe.model.board.toFen({}))
        self.field.undo()
        self.assertEqual('8/8/8/8/8/8/8/7k', self.field.text())

    def test_late_results_do_not_overwrite_edits_or_entry_changes(self):
        for change in (lambda: self.field.setText('8/8/8/8/8/8/8/7k'),
                       lambda: gui.Mainframe.sigWrapper.sigModelChanged.emit()):
            self.put_image()
            release = threading.Event()
            def recognize(_):
                release.wait(3)
                return ['8/8/8/8/8/8/8/8']
            with patch.object(chess_ocr, 'recognize', side_effect=recognize):
                self.field.paste()
                change()
                expected = self.field.text()
                release.set()
                self.wait_until(lambda: not self.field._jobs)
            self.assertEqual(expected, self.field.text())

    def test_errors_and_busy_hint_refresh_in_all_languages(self):
        self.put_image()
        release = threading.Event()
        def recognize(_):
            release.wait(3)
            raise chess_ocr.RecognitionError('confidence')
        with patch.object(chess_ocr, 'recognize', side_effect=recognize):
            self.field.paste()
            for language in Conf.value('languages'):
                Lang.current = language
                gui.Mainframe.sigWrapper.sigLangChanged.emit()
                self.assertEqual(Lang.value('OCR_Busy'), self.field.camera.toolTip())
            release.set()
            self.wait_until(lambda: self.field._error is not None)
        self.assertEqual('8/8/8/8/8/8/8/K7', self.field.text())
        for language in Conf.value('languages'):
            Lang.current = language
            gui.Mainframe.sigWrapper.sigLangChanged.emit()
            dialog = self.field._error[0]
            self.assertEqual(Lang.value('OCR_Title'), dialog.windowTitle())
            self.assertEqual(Lang.value('OCR_Error_confidence'), dialog.text())
            self.assertEqual(Lang.value('CO_OK'), dialog.button(QtWidgets.QMessageBox.Ok).text())
            self.assertEqual(Lang.value('OCR_Hint'), self.field.toolTip())

    def test_context_menu_image_paste_and_camera_action(self):
        self.put_image()
        def choose_paste(menu, pos):
            Lang.current = 'ru'
            gui.Mainframe.sigWrapper.sigLangChanged.emit()
            action = next(a for a in menu.actions() if a.text() == Lang.value('OCR_Paste'))
            self.assertTrue(action.isEnabled())
            action.trigger()
        with patch.object(chess_ocr, 'recognize', return_value=['8/8/8/8/8/8/8/8']):
            with patch.object(QtWidgets.QMenu, 'exec_', choose_paste):
                self.field.contextMenuEvent(QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Mouse, QtCore.QPoint()))
            self.wait_until(lambda: not self.field._jobs)
            self.field.camera.trigger()
            self.wait_until(lambda: not self.field._jobs)
        self.assertEqual('8/8/8/8/8/8/8/8', self.field.text())

    def test_unexpected_failure_is_translated_and_preserves_position(self):
        self.put_image()
        with patch.object(chess_ocr, 'recognize', side_effect=RuntimeError('Untranslated library error')):
            self.field.paste()
            self.wait_until(lambda: self.field._error is not None)
        self.assertEqual('8/8/8/8/8/8/8/K7', self.field.text())
        self.assertEqual(Lang.value('OCR_Error_unavailable'), self.field._error[0].text())

    def test_large_clipboard_image_is_rejected_before_inference(self):
        self.put_image()
        with patch.object(chess_ocr, 'MAX_PIXELS', 100), patch.object(chess_ocr, 'recognize') as recognize:
            self.field.paste()
        recognize.assert_not_called()
        self.assertEqual(Lang.value('OCR_Error_dimensions'), self.field._error[0].text())
        self.assertEqual('8/8/8/8/8/8/8/K7', self.field.text())

    def test_translation_coverage(self):
        languages = set(Conf.value('languages'))
        keys = {'OCR_Error_' + code for code in chess_ocr.RecognitionError.messages}
        keys |= {'OCR_Error_unavailable', 'OCR_Title', 'OCR_Hint', 'OCR_Busy', 'OCR_Undo',
                 'OCR_Redo', 'OCR_Cut', 'OCR_Copy', 'OCR_Paste', 'OCR_Delete', 'OCR_Select_all'}
        for key in keys:
            self.assertEqual(languages, set(Lang.values[key]), key)
            self.assertTrue(all(Lang.values[key].values()), key)


if __name__ == '__main__':
    unittest.main()
