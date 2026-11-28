"""FEN line edit with local, asynchronous clipboard-image recognition."""
import logging

from PyQt5 import QtCore, QtGui, QtWidgets

from lang import Lang
from yacpdb import chess_ocr


class _Result(QtCore.QObject):
    ready = QtCore.pyqtSignal(int, object, object)


class _Recognition(QtCore.QRunnable):
    def __init__(self, revision, contents):
        super().__init__()
        self.revision, self.contents = revision, contents
        self.result = _Result()

    def run(self):
        try:
            fens = chess_ocr.recognize(self.contents)
            self.result.ready.emit(self.revision, fens[0], None)
        except chess_ocr.RecognitionError as exc:
            self.result.ready.emit(self.revision, None, exc.code)
        except Exception:
            logging.exception('Chess OCR failed')
            self.result.ready.emit(self.revision, None, 'unavailable')


def _camera_icon():
    pixmap = QtGui.QPixmap(20, 20)
    pixmap.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(pixmap)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    painter.setPen(QtGui.QPen(QtWidgets.QApplication.palette().color(QtGui.QPalette.Text), 1.5))
    painter.drawRoundedRect(2, 6, 16, 11, 2, 2)
    painter.drawRect(6, 3, 7, 3)
    painter.drawEllipse(7, 8, 6, 6)
    painter.end()
    return QtGui.QIcon(pixmap)


class OcrFenEdit(QtWidgets.QLineEdit):
    def __init__(self):
        super().__init__()
        self._revision = 0
        self._jobs = {}
        self._error = None
        self._menu_actions = []
        self.camera = self.addAction(_camera_icon(), self.TrailingPosition)
        self.camera.triggered.connect(lambda: self.paste())
        self.textChanged.connect(self.invalidateRecognition)
        self.onLangChanged()

    def invalidateRecognition(self, *args):
        self._revision += 1
        self.onLangChanged()

    def onLangChanged(self):
        busy = self._revision in self._jobs
        hint = Lang.value('OCR_Busy' if busy else 'OCR_Hint')
        self.setCursor(QtCore.Qt.BusyCursor if busy else QtCore.Qt.IBeamCursor)
        self.camera.setIcon(self.style().standardIcon(QtWidgets.QStyle.SP_BrowserReload)
                            if busy else _camera_icon())
        self.setToolTip(hint)
        self.camera.setToolTip(hint)
        self.camera.setText(hint)
        for action, key in self._menu_actions:
            action.setText(Lang.value(key))
        if self._error is not None:
            dialog, code = self._error
            dialog.setWindowTitle(Lang.value('OCR_Title'))
            dialog.setText(Lang.value('OCR_Error_' + code))
            dialog.button(QtWidgets.QMessageBox.Ok).setText(Lang.value('CO_OK'))

    def _show_error(self, code):
        if self._error is not None:
            self._error[0].close()
        dialog = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Warning, '', '',
                                      QtWidgets.QMessageBox.Ok, self)
        self._error = (dialog, code)
        self.onLangChanged()
        dialog.finished.connect(lambda: self._clear_error(dialog))
        dialog.open()

    def _clear_error(self, dialog):
        if self._error and self._error[0] is dialog:
            self._error = None
        dialog.deleteLater()

    def paste(self, mode=QtGui.QClipboard.Clipboard):
        if self.isReadOnly():
            return
        clipboard = QtWidgets.QApplication.clipboard()
        mime = clipboard.mimeData(mode)
        if mime is None or not mime.hasImage():
            if mode == QtGui.QClipboard.Clipboard:
                super().paste()
            elif mime is not None and mime.hasText():
                self.insert(mime.text())
            return
        # Bound the decoded clipboard image before encoding a PNG in memory.
        self.invalidateRecognition()
        image = clipboard.image(mode)
        if image.isNull():
            self._show_error('unreadable')
            return
        if image.width() * image.height() > chess_ocr.MAX_PIXELS:
            self._show_error('dimensions')
            return
        data = QtCore.QByteArray()
        buffer = QtCore.QBuffer(data)
        buffer.open(QtCore.QIODevice.WriteOnly)
        saved = image.save(buffer, 'PNG')
        buffer.close()
        if not saved:
            self._show_error('unreadable')
            return
        if data.size() > chess_ocr.MAX_BYTES:
            self._show_error('size')
            return
        task = _Recognition(self._revision, bytes(data))
        task.result.ready.connect(self._recognized)
        self._jobs[self._revision] = task
        self.onLangChanged()
        QtCore.QThreadPool.globalInstance().start(task)

    @QtCore.pyqtSlot(int, object, object)
    def _recognized(self, revision, fen, error):
        self._jobs.pop(revision, None)
        self.onLangChanged()
        if revision != self._revision:
            return
        if error:
            self._show_error(error)
        else:
            self.selectAll()
            self.insert(fen)

    def keyPressEvent(self, event):
        if event.matches(QtGui.QKeySequence.Paste):
            self.paste()
            event.accept()
        else:
            super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MiddleButton and QtWidgets.QApplication.clipboard().supportsSelection():
            self.setCursorPosition(self.cursorPositionAt(event.pos()))
            self.paste(QtGui.QClipboard.Selection)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):
        menu = QtWidgets.QMenu(self)
        writable = not self.isReadOnly()
        clipboard = QtWidgets.QApplication.clipboard().mimeData()
        can_paste = clipboard is not None and (clipboard.hasImage() or clipboard.hasText())
        entries = [
            ('OCR_Undo', self.undo, self.isUndoAvailable() and writable, QtGui.QKeySequence.Undo),
            ('OCR_Redo', self.redo, self.isRedoAvailable() and writable, QtGui.QKeySequence.Redo),
            None,
            ('OCR_Cut', self.cut, self.hasSelectedText() and writable, QtGui.QKeySequence.Cut),
            ('OCR_Copy', self.copy, self.hasSelectedText(), QtGui.QKeySequence.Copy),
            ('OCR_Paste', self.paste, can_paste and writable, QtGui.QKeySequence.Paste),
            ('OCR_Delete', lambda: self.insert(''), self.hasSelectedText() and writable, None),
            None,
            ('OCR_Select_all', self.selectAll, bool(self.text()), QtGui.QKeySequence.SelectAll),
        ]
        for entry in entries:
            if entry is None:
                menu.addSeparator()
                continue
            key, callback, enabled, shortcut = entry
            action = menu.addAction(Lang.value(key))
            action.triggered.connect(lambda checked=False, callback=callback: callback())
            action.setEnabled(enabled)
            if shortcut is not None:
                action.setShortcut(QtGui.QKeySequence(shortcut))
            self._menu_actions.append((action, key))
        menu.exec_(event.globalPos())
        self._menu_actions = []
        menu.deleteLater()
