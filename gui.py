# -*- coding: utf-8 -*-

# standard
import copy
import logging
import os
import re
import sys
import tempfile
import string
import psutil

# 3rd party
import yaml
from PyQt5 import QtCore, QtGui, QtWidgets
import requests

# local
from yacpdb import board
import chest
from conf import Conf, ConfigurationError
from configuration import ConfigurationController, format_errors
import fancy
from lang import Lang
from widgets.ocr_fen_edit import OcrFenEdit
import yacpdb.legacy.chess
import yacpdb.legacy.popeye
import model
import options
import pbm
import yacpdb.indexer.cruncher
import yacpdb.entry
from widgets import (PlainTextEdit, ClickableLabel, YesNoDialog, YesNoCancelDialog, 
                     DraggableLabel, DraggableLabelWithHoverEffect)
import exporters.pdf as pdf
import exporters.xfen2img as xfen2img
import exporters.latex as latex
import exporters.html

# indexer
import yacpdb.indexer.metadata
from base import read_resource_file, get_write_dir


class SigWrapper(QtCore.QObject):
    sigLangChanged = QtCore.pyqtSignal()
    sigModelChanged = QtCore.pyqtSignal()
    sigFocusOnPieces = QtCore.pyqtSignal()
    sigFocusOnPopeye = QtCore.pyqtSignal()
    sigFocusOnStipulation = QtCore.pyqtSignal()
    sigFocusOnSolution = QtCore.pyqtSignal()
    sigDemoModeExit = QtCore.pyqtSignal()


class Mainframe(QtWidgets.QMainWindow):

    sigWrapper = SigWrapper()
    fontSize = 24

    fonts = {
        'normal': {
            'd': QtGui.QFont('GC2004D', fontSize),
            'y': QtGui.QFont('GC2004Y', fontSize),
            'x': QtGui.QFont('GC2004X', fontSize)
        },
    }
    currentFontSet = 'normal'
    currentlyDragged = None
    transform_names = [
        'Shift_up',
        'Shift_down',
        'Shift_left',
        'Shift_right',
        'Rotate_CW',
        'Rotate_CCW',
        'Mirror_vertical',
        'Mirror_horizontal',
        'Invert_colors',
        'Clear',
        'Game_array']
    transform_icons = ['up-arrow', 'down-arrow', 'left-arrow',
                       'right-arrow', 'redo', 'undo',
                       'resize-x', 'resize-y', 'shuffle', 'expand',
                       'chess']
    selectedPiece = None
    predicateStorage = yacpdb.indexer.metadata.PredicateStorage()

    def fontset():
        return Mainframe.fonts[Mainframe.currentFontSet]
    fontset = staticmethod(fontset)

    def __init__(self):
        super(Mainframe, self).__init__()
        if 'font-size' in Conf.values:
            Mainframe.fontSize = Conf.value('font-size')

        Mainframe.fonts = {
            'normal': {
                'd': QtGui.QFont('GC2004D', Mainframe.fontSize),
                'y': QtGui.QFont('GC2004Y', Mainframe.fontSize),
                'x': QtGui.QFont('GC2004X', Mainframe.fontSize)
            },
        }

        Mainframe.model = model.Model()

        self.initLayout()
        self.initActions()
        self.configuration = ConfigurationController(self)
        self.initMenus()
        self.initToolbar()
        self.initSignals()
        self.initFrame()

        self.updateTitle()
        self.entryList.rebuild()
        self.show()

    def initLayout(self):

        logging.debug("Mainframe.initLayout()")

        # widgets
        hbox = QtWidgets.QHBoxLayout()

        # left pane
        widgetLeftPane = QtWidgets.QWidget()
        vboxLeftPane = QtWidgets.QVBoxLayout()
        vboxLeftPane.setSpacing(0)
        vboxLeftPane.setContentsMargins(0, 0, 0, 0)
        self.fenView = FenView(self)
        self.boardView = BoardView(self)
        self.infoView = InfoView()
        self.chessBox = ChessBox()
        self.glyphsView = GlyphsView(self)

        vboxLeftPane.addWidget(self.fenView)
        vboxLeftPane.addWidget(self.boardView)

        self.tabBar1 = QtWidgets.QTabWidget()
        self.tabBar1.setTabPosition(1)
        self.tabBar1.addTab(self.infoView, Lang.value('TC_Info'))
        self.tabBar1.addTab(self.chessBox, Lang.value('TC_Pieces'))
        self.tabBar1.addTab(self.glyphsView, Lang.value('TC_Glyphs'))

        vboxLeftPane.addWidget(self.tabBar1, 1)
        widgetLeftPane.setLayout(vboxLeftPane)

        # right pane
        self.easyEditView = MetadataView()
        self.versionsView = VersionsView()
        self.solutionView = SolutionView()
        self.popeyeView = PopeyeView()
        self.yamlView = YamlView()
        self.publishingView = PublishingView()
        self.texView = LaTeXView()
        self.chestView = chest.ChestView(Conf, Lang, Mainframe)
        self.tabBar2 = QtWidgets.QTabWidget()
        self.tabBar2.addTab(self.popeyeView, Lang.value('TC_Popeye'))
        self.tabBar2.addTab(self.solutionView, Lang.value('TC_Solution'))
        self.tabBar2.addTab(self.easyEditView, Lang.value('TC_Edit'))
        self.tabBar2.addTab(self.versionsView, Lang.value('TC_Versions'))
        self.tabBar2.addTab(self.yamlView, Lang.value('TC_YAML'))
        self.tabBar2.addTab(self.publishingView, Lang.value('TC_Publishing'))
        self.tabBar2.addTab(self.chestView, Lang.value('TC_Chest'))
        self.tabBar2.addTab(self.texView, Lang.value('TC_LaTeX'))
        splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.entryList = EntryListView(self.yamlView)
        self.entryList.init()

        splitter.addWidget(self.tabBar2)
        splitter.addWidget(self.entryList)

        # putting panes together
        hbox.addWidget(widgetLeftPane)
        hbox.addWidget(splitter, 1)

        cw = QtWidgets.QWidget()
        self.setCentralWidget(cw)
        self.centralWidget().setLayout(hbox)

    def initActions(self):

        logging.debug("Mainframe.initActions()")

        # create new collection
        self.newAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/add-new-document.svg'),
            Lang.value('MI_New'),
            self)
        self.newAction.setShortcut('Ctrl+N')
        self.newAction.triggered.connect(self.onNewFile)

        # open collection
        self.openAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/open-file.svg'),
            Lang.value('MI_Open'),
            self)
        self.openAction.setShortcut('Ctrl+O')
        self.openAction.triggered.connect(self.onOpenFile)

        # save collection
        self.saveAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/save-file.svg'),
            Lang.value('MI_Save'),
            self)
        self.saveAction.setShortcut('Ctrl+S')
        self.saveAction.triggered.connect(self.onSaveFile)

        # save as collection
        self.saveAsAction = QtWidgets.QAction(
            Lang.value('MI_Save_as'),
            self)
        self.saveAsAction.triggered.connect(self.onSaveFileAs)

        # save template
        self.saveTemplateAction = QtWidgets.QAction(
            Lang.value('MI_Save_template'), self)
        self.saveTemplateAction.triggered.connect(self.onSaveTemplate)

        # import PBM - inactive
        self.importPbmAction = QtWidgets.QAction(Lang.value('MI_Import_PBM'), self)
        self.importPbmAction.triggered.connect(self.onImportPbm)

        # import CCV - inactive
        self.importCcvAction = QtWidgets.QAction(Lang.value('MI_Import_CCV'), self)
        self.importCcvAction.triggered.connect(self.onImportCcv)

        # export HTML
        self.exportHtmlAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/html-document.svg'),
            Lang.value('MI_Export_HTML'), self)
        self.exportHtmlAction.triggered.connect(self.onExportHtml)

        # export PDF
        self.exportPdfAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/pdf.svg'),
            Lang.value('MI_Export_PDF'),
            self)
        self.exportPdfAction.triggered.connect(self.onExportPdf)

        # export LaTeX
        self.exportLaTeXAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/latex.svg'),
            Lang.value('MI_Export_LaTeX'),
            self)
        self.exportLaTeXAction.triggered.connect(self.onExportLaTeX)

        # export diagram as PNG
        self.exportImgAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/png.svg'),
            Lang.value('MI_Export_Image'), self)
        self.exportImgAction.triggered.connect(self.onExportImg)

        self.addEntryAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/plus.svg'),
            Lang.value('MI_Add_entry'),
            self)
        self.addEntryAction.triggered.connect(self.onAddEntry)

        # delete entry
        self.deleteEntryAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/minus.svg'),
            Lang.value('MI_Delete_entry'),
            self)
        self.deleteEntryAction.triggered.connect(self.onDeleteEntry)

        self.editSolutionAction = QtWidgets.QAction(
            Lang.value('PS_Edit'),
            self)
        self.editSolutionAction.setShortcut('Ctrl+E')
        self.editSolutionAction.triggered.connect(self.popeyeView.onEdit)

        self.removeFairyConditionsAction = QtWidgets.QAction(QtGui.QIcon(':/icons/burning-witch.svg'),
                                                             Lang.value('MI_Remove_fairy_conditions'), self)
        self.removeFairyConditionsAction.triggered.connect(self.popeyeView.removeFairyConditions)

        # demo mode
        self.demoModeAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/fullscreen.svg'),
            Lang.value('MI_Demo_mode'),
            self)
        self.demoModeAction.setShortcut('Ctrl+D')
        self.demoModeAction.triggered.connect(self.onDemoMode)

        # quit/exit
        self.exitAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/logout.svg'),
            Lang.value('MI_Exit'),
            self)
        self.exitAction.setShortcut('Ctrl+Q')
        self.exitAction.triggered.connect(self.close)

        self.startPopeyeAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/key.svg'),
            Lang.value('MI_Run_Popeye'),
            self)
        self.startPopeyeAction.setShortcut('F7')
        self.startPopeyeAction.triggered.connect(self.popeyeView.startPopeye)
        self.stopPopeyeAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/stop.svg'),
            Lang.value('MI_Stop_Popeye'),
            self)
        self.stopPopeyeAction.triggered.connect(self.popeyeView.stopPopeye)
        self.listLegalBlackMoves = QtWidgets.QAction(
            QtGui.QIcon(':/icons/fork-arrow-down.svg'),
            Lang.value('MI_Legal_black_moves'),
            self)
        self.listLegalBlackMoves.triggered.connect(
            self.popeyeView.makeListLegal('black'))
        self.listLegalWhiteMoves = QtWidgets.QAction(
            QtGui.QIcon(':/icons/fork-arrow-up.svg'),
            Lang.value('MI_Legal_white_moves'),
            self)
        self.listLegalWhiteMoves.triggered.connect(
            self.popeyeView.makeListLegal('white'))
        self.optionsAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/settings.svg'),
            Lang.value('MI_Options'),
            self)
        self.optionsAction.triggered.connect(self.popeyeView.onOptions)
        self.twinsAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/gemini.svg'),
            Lang.value('MI_Twins'),
            self)
        self.twinsAction.triggered.connect(self.popeyeView.onTwins)

        self.runAxr = QtWidgets.QAction(
            QtGui.QIcon(':/icons/pointing-right.svg'),
            Lang.value('PS_AXR'),
            self)
        self.runAxr.triggered.connect(self.onAxr)

        self.popeyeView.setActions(
            {
                'start': self.startPopeyeAction,
                'stop': self.stopPopeyeAction,
                'legalb': self.listLegalBlackMoves,
                'legalw': self.listLegalWhiteMoves,
                'options': self.optionsAction,
                'twins': self.twinsAction})

        langs = Conf.value('languages')
        self.langActions = []
        for key in sorted(langs.keys()):
            self.langActions.append(
                QtWidgets.QAction(QtGui.QIcon(':/icons/lang/' + key + '.svg'), langs[key], self)
            )
            self.langActions[-1].triggered.connect(self.makeSetNewLang(key))
            self.langActions[-1].setCheckable(True)
            self.langActions[-1].setChecked(key == Lang.current)

    def initMenus(self):

        logging.debug("Mainframe.initMenus()")

        # Menus
        menubar = self.menuBar()
        # File menu
        self.fileMenu = menubar.addMenu(Lang.value('MI_File'))
        list(map(self.fileMenu.addAction,
                 [self.newAction,
                  self.openAction,
                  self.saveAction,
                  self.saveAsAction,
                  self.saveTemplateAction]))
        self.fileMenu.addSeparator()
        self.configurationMenu = self.configuration.add_menu(self.fileMenu)
        self.langMenu = self.fileMenu.addMenu(QtGui.QIcon(':/icons/translate.svg'),
                                              Lang.value('MI_Language'))
        list(map(self.langMenu.addAction, self.langActions))
        self.fileMenu.addSeparator()
        # self.importMenu = self.fileMenu.addMenu(Lang.value('MI_Import'))
        # self.importMenu.addAction(self.importPbmAction)
        # self.importMenu.addAction(self.importCcvAction)
        self.exportMenu = self.fileMenu.addMenu(Lang.value('MI_Export'))
        self.exportMenu.addAction(self.exportPdfAction)
        self.exportMenu.addAction(self.exportLaTeXAction)
        self.exportMenu.addAction(self.exportHtmlAction)
        self.exportMenu.addAction(self.exportImgAction)
        self.fileMenu.addSeparator()
        self.fileMenu.addAction(self.demoModeAction)
        self.fileMenu.addAction(self.exitAction)

        # Entry menu
        self.editMenu = menubar.addMenu(Lang.value('MI_Edit'))
        list(map(self.editMenu.addAction, [
            self.addEntryAction, self.deleteEntryAction]))
        self.editMenu.addSeparator()
        self.editMenu.addAction(self.editSolutionAction)
        self.editMenu.addSeparator()

        # Popeye menu
        self.popeyeMenu = menubar.addMenu(Lang.value('MI_Popeye'))
        list(map(self.popeyeMenu.addAction,
                 [self.startPopeyeAction,
                  self.stopPopeyeAction,
                  self.listLegalBlackMoves,
                  self.listLegalWhiteMoves,
                  self.optionsAction,
                  self.twinsAction,
                  self.removeFairyConditionsAction],
                 ))

        # help menu
        menubar.addSeparator()
        self.helpMenu = menubar.addMenu(Lang.value('MI_Help'))
        self.aboutAction = QtWidgets.QAction(
            QtGui.QIcon(':/icons/information.svg'),
            Lang.value('MI_About'),
            self)
        self.aboutAction.triggered.connect(self.onAbout)
        self.helpMenu.addAction(self.aboutAction)

    def initToolbar(self):
        logging.debug("Mainframe.initToolbar()")
        self.toolbar = self.addToolBar('')
        self.toolbar.setObjectName('thetoolbar')
        list(map(self.toolbar.addAction, [
            self.newAction, self.openAction, self.saveAction]))
        self.toolbar.addSeparator()
        list(map(self.toolbar.addAction, [
            self.addEntryAction, self.deleteEntryAction]))
        self.toolbar.addSeparator()
        list(map(self.toolbar.addAction,
                 [self.startPopeyeAction,
                  self.stopPopeyeAction,
                  self.listLegalBlackMoves,
                  self.listLegalWhiteMoves,
                  self.optionsAction,
                  self.twinsAction,
                  self.removeFairyConditionsAction,
                  self.runAxr]))
        self.toolbar.addSeparator()
        self.quickOptionsView = QuickOptionsView(self)
        self.quickOptionsView.embedTo(self.toolbar)
        self.quickOptionsAnchor = self.toolbar.addSeparator()
        self.createTransformActions()

    def initSignals(self):
        logging.debug("Mainframe.initSignals()")
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigFocusOnPieces.connect(self.onFocusOnPieces)
        Mainframe.sigWrapper.sigFocusOnStipulation.connect(
            self.onFocusOnStipulation)
        Mainframe.sigWrapper.sigFocusOnPopeye.connect(self.onFocusOnPopeye)
        Mainframe.sigWrapper.sigFocusOnSolution.connect(self.onFocusOnSolution)
        Mainframe.sigWrapper.sigDemoModeExit.connect(self.onDemoModeExit)

    def initFrame(self):
        logging.debug("Mainframe.initFrame()")

        # window banner
        self.setWindowIcon(QtGui.QIcon(QtGui.QPixmap(':/icons/olive.svg')))

        # restoring windows and toolbars geometry
        settings = QtCore.QSettings()
        if settings.value("geometry") != None:
            self.restoreGeometry(settings.value("geometry"))
        if settings.value("windowState") != None:
            self.restoreState(settings.value("windowState"))
        if settings.value("overviewColumnWidths") != None:
            self.entryList.setColumnWidthsFromString(
                settings.value("overviewColumnWidths"))

    def updateTitle(self):
        docname = Lang.value('WT_New_Collection')
        if Mainframe.model.filename != '':
            head, tail = os.path.split(Mainframe.model.filename)
            docname = tail + ' (' + head + ')'
        title = docname + \
                ' [' + [Lang.value('WT_Saved'), Lang.value('WT_Not_saved')][Mainframe.model.is_dirty] + \
                '] - olive ' + Conf.value('version')
        self.setWindowTitle(title)

    def openCollection(self, fileName):
        try:
            f = open(str(fileName), 'r', encoding="utf8")
            Mainframe.model = model.Model()
            Mainframe.model.delete(0)
            for data in yaml.safe_load_all(f):
                data = yacpdb.entry.convert_v1_0_v1_1(data)
                Mainframe.model.add(model.makeSafe(data), False)
            f.close()
            Mainframe.model.is_dirty = False
            Conf.values['collections-dir'] = os.path.split(fileName)[0]
        except IOError:
            msg = Lang.value('MSG_IO_failed')
            logging.exception(msg)
            msgBox(msg)
            Mainframe.model = model.Model()
        except yaml.YAMLError as e:
            msgBox(Lang.value('MSG_YAML_failed') % e)
            Mainframe.model = model.Model()
        else:
            if len(Mainframe.model.entries) == 0:
                Mainframe.model = model.Model()
            Mainframe.model.filename = str(fileName)
        finally:
            self.entryList.rebuild()
            Mainframe.sigWrapper.sigModelChanged.emit()

    def factoryDraggableLabel(self, id):
        return DraggableLabel(id)

    def makeSetNewLang(self, newlang):
        def setNewLang():
            self.langActions[
                sorted(
                    Conf.value('languages').keys()).index(
                    Lang.current)].setChecked(False)
            self.langActions[sorted(Conf.value('languages').keys()).index(
                newlang)].setChecked(True)
            Lang.current = newlang
            Mainframe.sigWrapper.sigLangChanged.emit()

        return setNewLang

    def onModelChanged(self):
        self.updateTitle()

    def onAbout(self):
        dialog = AboutDialog()
        dialog.exec_()

    def onLangChanged(self):
        # tab captions
        self.tabBar1.setTabText(0, Lang.value('TC_Info'))
        self.tabBar1.setTabText(1, Lang.value('TC_Pieces'))
        self.tabBar1.setTabText(2, Lang.value('TC_Glyphs'))
        self.tabBar2.setTabText(0, Lang.value('TC_Popeye'))
        self.tabBar2.setTabText(1, Lang.value('TC_Solution'))
        self.tabBar2.setTabText(2, Lang.value('TC_Edit'))
        self.tabBar2.setTabText(3, Lang.value('TC_Versions'))
        self.tabBar2.setTabText(4, Lang.value('TC_YAML'))
        self.tabBar2.setTabText(5, Lang.value('TC_Publishing'))
        self.tabBar2.setTabText(6, Lang.value('TC_Chest'))
        self.tabBar2.setTabText(7, Lang.value('TC_LaTeX'))

        # actions
        self.exitAction.setText(Lang.value('MI_Exit'))
        self.demoModeAction.setText(Lang.value('MI_Demo_mode'))
        self.newAction.setText(Lang.value('MI_New'))
        self.openAction.setText(Lang.value('MI_Open'))
        self.saveAction.setText(Lang.value('MI_Save'))
        self.saveAsAction.setText(Lang.value('MI_Save_as'))
        self.saveTemplateAction.setText(Lang.value('MI_Save_template'))
        self.addEntryAction.setText(Lang.value('MI_Add_entry'))
        self.deleteEntryAction.setText(Lang.value('MI_Delete_entry'))
        self.editSolutionAction.setText(Lang.value('PS_Edit'))
        self.removeFairyConditionsAction.setText(Lang.value('MI_Remove_fairy_conditions'))
        self.startPopeyeAction.setText(Lang.value('MI_Run_Popeye'))
        self.stopPopeyeAction.setText(Lang.value('MI_Stop_Popeye'))
        self.listLegalWhiteMoves.setText(Lang.value('MI_Legal_white_moves'))
        self.listLegalBlackMoves.setText(Lang.value('MI_Legal_black_moves'))
        self.optionsAction.setText(Lang.value('MI_Options'))
        self.twinsAction.setText(Lang.value('MI_Twins'))
        self.aboutAction.setText(Lang.value('MI_About'))
        self.importPbmAction.setText(Lang.value('MI_Import_PBM'))
        self.importCcvAction.setText(Lang.value('MI_Import_CCV'))
        self.exportHtmlAction.setText(Lang.value('MI_Export_HTML'))
        self.exportPdfAction.setText(Lang.value('MI_Export_PDF'))
        self.exportLaTeXAction.setText(Lang.value('MI_Export_LaTeX'))
        self.exportImgAction.setText(Lang.value('MI_Export_Image'))

        for i, k in enumerate(Mainframe.transform_names):
            self.transforms[i].setText(Lang.value('MI_' + k))

        # menus
        self.fileMenu.setTitle(Lang.value('MI_File'))
        self.configuration.retranslate()
        self.langMenu.setTitle(Lang.value('MI_Language'))
        self.editMenu.setTitle(Lang.value('MI_Edit'))
        self.popeyeMenu.setTitle(Lang.value('MI_Popeye'))
        self.helpMenu.setTitle(Lang.value('MI_Help'))
        # self.importMenu.setTitle(Lang.value('MI_Import'))
        self.exportMenu.setTitle(Lang.value('MI_Export'))

        # window title
        self.updateTitle()
        Conf.values['default-lang'] = Lang.current

    def onNewFile(self):
        if not self.doDirtyCheck():
            return
        Mainframe.model = model.Model()
        self.entryList.rebuild()
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onOpenFile(self):
        if not self.doDirtyCheck():
            return
        fileName = QtWidgets.QFileDialog.getOpenFileName(
            self, Lang.value('MI_Open'), Conf.value('collections-dir'), "(*.olv)")[0]
        if not fileName:
            return
        self.openCollection(fileName)

    def onSaveFile(self):
        if Mainframe.model.filename != '':
            f = open(Mainframe.model.filename, 'wb')
            try:
                for i in range(len(Mainframe.model.entries)):
                    f.write(bytes("---\n", encoding="ascii"))
                    f.write(yaml.dump(Mainframe.model.entries[i], encoding="utf8", allow_unicode=True))
                    Mainframe.model.dirty_flags[i] = False
                Mainframe.model.is_dirty = False
                self.entryList.removeDirtyMarks()
                Conf.values['collections-dir'] = os.path.split(Mainframe.model.filename)[0]
            finally:
                f.close()
                Mainframe.sigWrapper.sigModelChanged.emit()
        else:
            self.onSaveFileAs()

    def onSaveFileAs(self):
        fileName = QtWidgets.QFileDialog.getSaveFileName(
            self, Lang.value('MI_Save_as'), Conf.value('collections-dir'), "(*.olv)")[0]
        if not fileName:
            return
        Mainframe.model.filename = str(fileName)
        self.onSaveFile()

    def onSaveTemplate(self):
        Mainframe.model.defaultEntry = copy.deepcopy(Mainframe.model.cur())
        try:
            Mainframe.model.saveDefaultEntry()
        except IOError:
            msg = Lang.value('MSG_IO_failed');
            logging.exception(msg)
            msgBox(msg)

    def doDirtyCheck(self):
        if not Mainframe.model.is_dirty:
            return True
        dialog = YesNoCancelDialog(Lang.value('MSG_Not_saved'))
        if (dialog.exec_()):
            if 'Yes' == dialog.outcome:
                self.onSaveFile()
                return True
            if 'No' == dialog.outcome:
                return True
            return False  # ie cancel the caller
        else:
            return False
        return False

    def getOpenFileNameAndEncoding(self, title, dir, filter):
        dialog = QtWidgets.QFileDialog()
        dialog.setOption(QtWidgets.QFileDialog.DontUseNativeDialog, True)
        dialog.setFilter(filter)
        dialog.setWindowTitle(title)

        encodings = Conf.value('import-post-decode')
        keys = sorted(encodings.keys())
        combo = QtWidgets.QComboBox()
        combo.addItems(["%s (%s)" % (k, encodings[k]) for k in keys])
        combo.setCurrentIndex(
            keys.index(
                Conf.value('import-post-decode-default')))

        grid = dialog.layout()
        grid.addWidget(QtWidgets.QLabel(Lang.value('MISC_Encoding')), 4, 0)
        grid.addWidget(combo, 4, 1)

        fileName = False
        if dialog.exec_() and len(dialog.selectedFiles()):
            fileName = dialog.selectedFiles()[0][0]
        return fileName, keys[combo.currentIndex()]

    def onImportPbm(self):
        if not self.doDirtyCheck():
            return
        default_dir = './collections/'
        if Mainframe.model.filename != '':
            default_dir, tail = os.path.split(Mainframe.model.filename)
        # fileName = QtWidgets.QFileDialog.getOpenFileName(self, Lang.value('MI_Import_PBM'), default_dir, "(*.pbm)")
        fileName, encoding = self.getOpenFileNameAndEncoding(
            Lang.value('MI_Import_PBM'), default_dir, "(*.pbm)")
        if not fileName:
            return
        try:
            Mainframe.model = model.Model()
            Mainframe.model.delete(0)
            file = open(str(fileName))
            pbm.PBM_ENCODING = encoding
            for data in pbm.PbmEntries(file):
                Mainframe.model.add(model.makeSafe(data), False)
            file.close()
            Mainframe.model.is_dirty = False
        except IOError:
            msg = Lang.value('MSG_IO_failed');
            logging.exception(msg)
            msgBox(msg)
        except:
            msgBox(Lang.value('MSG_PBM_import_failed'))
        finally:
            if len(Mainframe.model.entries) == 0:
                Mainframe.model = model.Model()
            self.entryList.rebuild()
            Mainframe.sigWrapper.sigModelChanged.emit()

    def onImportCcv(self):
        if not self.doDirtyCheck():
            return
        default_dir = './collections/'
        if Mainframe.model.filename != '':
            default_dir, tail = os.path.split(Mainframe.model.filename)
        fileName, encoding = self.getOpenFileNameAndEncoding(
            Lang.value('MI_Import_CCV'), default_dir, "(*.ccv)")
        if not fileName:
            return
        try:
            Mainframe.model = model.Model()
            Mainframe.model.delete(0)
            for data in fancy.readCvv(fileName, encoding):
                Mainframe.model.add(model.makeSafe(data), False)
            Mainframe.model.is_dirty = False
        except IOError:
            msg = Lang.value('MSG_IO_failed');
            logging.exception(msg)
            msgBox(msg)
        except:
            msgBox(Lang.value('MSG_CCV_import_failed'))
        finally:
            if len(Mainframe.model.entries) == 0:
                Mainframe.model = model.Model()
            self.entryList.rebuild()
            Mainframe.sigWrapper.sigModelChanged.emit()

    def onExportHtml(self):
        head, tail = os.path.split(Mainframe.model.filename)
        default_dir = './collections/' + tail.replace('.olv', '.html')
        fileName = QtWidgets.QFileDialog.getSaveFileName(self, Lang.value('MI_Export') + ' ' +
                                                         Lang.value('MI_Export_HTML'), default_dir, "(*.html)")[0]
        if not fileName:
            return
        try:
            with open(str(fileName), 'w', encoding='utf-8') as f:
                f.write(exporters.html.render_many(Mainframe.model.entries, self.publishingView.settings()))
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(fileName))
        except Exception as ex:
            msg = Lang.value('MSG_IO_failed')
            logging.exception(ex)
            msgBox(msg)

    def onExportLaTeX(self):
        head, tail = os.path.split(Mainframe.model.filename)
        default_dir = './collections/' + tail.replace('.olv', '') + '.tex'
        fileName = QtWidgets.QFileDialog.getSaveFileName(
            self,
            Lang.value('MI_Export') +
            ' ' +
            Lang.value('MI_Export_LaTeX'),
            default_dir,
            "(*.tex)")[0]
        if not fileName:
            return
        try:
            f = open(str(fileName), 'w', encoding='utf-8')
            f.write(latex.head())

            for i in range(0, len(Mainframe.model.entries)):
                f.write(latex.entry(Mainframe.model.entries[i], Lang))
                if i % 3 == 2:
                    if i != len(Mainframe.model.entries):
                        f.write("\n\putsol\n\n")
                else:
                    f.write("\\hfill\n")

            f.write(latex.tail())
            f.close()
            # QtGui.QDesktopServices.openUrl(QtCore.QUrl(fileName))
        except IOError:
            msg = Lang.value('MSG_IO_failed');
            logging.exception(msg)
            msgBox(msg)
        except:
            msg = Lang.value('MSG_LaTeX_export_failed');
            logging.exception(msg)
            msgBox(msg)

    def onExportPdf(self):
        # default_dir = './collections/'
        head, tail = os.path.split(Mainframe.model.filename)
        default_dir = './collections/' + tail.replace('.olv', '') + '.pdf'
        fileName = QtWidgets.QFileDialog.getSaveFileName(
            self,
            Lang.value('MI_Export') +
            ' ' +
            Lang.value('MI_Export_PDF'),
            default_dir,
            "(*.pdf)")[0]
        if not fileName:
            return
        try:
            ed = pdf.ExportDocument(Mainframe.model.entries, Lang, Conf)
            ed.doExport(str(fileName))
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(fileName))
        except IOError:
            msg = Lang.value('MSG_IO_failed')
            logging.exception(msg)
            msgBox(msg)
        except:
            msg = Lang.value('MSG_PDF_export_failed')
            logging.exception(msg)
            msgBox(msg)

    def onExportImg(self):
        fileName = QtWidgets.QFileDialog.getSaveFileName(self, Lang.value(
            'MI_Export') + ' / ' + Lang.value('MI_Export_Image'), '', "(*.png)")[0]
        if not fileName:
            return
        try:
            xfen2img.convert(Mainframe.model.board.toFen(Mainframe.model.overridden_glyphs()), str(fileName))
        except IOError:
            msg = Lang.value('MSG_IO_failed')
            logging.exception(msg)
            msgBox(msg)
        except:
            msg = Lang.value('MSG_Image_export_failed')
            logging.exception(Lang.value('MSG_Image_export_failed'))
            msgBox(msg)

    def onAddEntry(self):
        idx = Mainframe.model.current + 1
        Mainframe.model.insert(
            copy.deepcopy(
                Mainframe.model.defaultEntry),
            True,
            idx)
        self.entryList.insertItem(idx)

    def onDeleteEntry(self):
        dialog = YesNoDialog(Lang.value('MSG_Confirm_delete_entry'))
        if not dialog.exec_():
            return
        self.entryList.skip_current_item_changed = True
        idx = Mainframe.model.current
        Mainframe.model.delete(idx)
        self.entryList.deleteItem(idx)
        self.entryList.skip_current_item_changed = False
        if len(Mainframe.model.entries) == 0:
            Mainframe.model.insert(
                copy.deepcopy(
                    Mainframe.model.defaultEntry), True, 0)
            self.entryList.insertItem(idx)
        else:
            self.entryList.setCurrentItem(
                self.entryList.topLevelItem(
                    Mainframe.model.current))
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onFocusOnPieces(self):
        self.tabBar1.setCurrentWidget(self.chessBox)

    def onFocusOnStipulation(self):
        self.tabBar2.setCurrentWidget(self.popeyeView)

    def onFocusOnPopeye(self):
        self.tabBar2.setCurrentWidget(self.popeyeView)

    def onFocusOnSolution(self):
        self.tabBar2.setCurrentWidget(self.solutionView)

    def createTransformActions(self):
        self.transforms = []
        for i, k in enumerate(Mainframe.transform_names):
            action = QtWidgets.QAction(QtGui.QIcon(':/icons/' + Mainframe.transform_icons[i] + '.svg'),
                                       Lang.value('MI_' + k), self)
            if k == 'Clear':
                action.setShortcut('Ctrl+Space')
            elif k == 'Game_array':
                action.setShortcut('Ctrl+Shift+Space')
            self.transforms.append(action)
            self.transforms[-1].triggered.connect(
                self.createTransformsCallable(k))
            self.toolbar.addAction(self.transforms[-1])
            self.editMenu.addAction(self.transforms[-1])

    def createTransformsCallable(self, command):
        def callable():
            t = board.Board.getTransformByName(command)
            if t != None:
                Mainframe.model.board.transform(t)
                model.transformEntryOptionsAndTwins(Mainframe.model.cur(), t)
            elif command == 'Clear':
                Mainframe.model.board.clear()
            elif command == 'Invert_colors':
                Mainframe.model.board.invertColors()
            elif command == 'Game_array':
                Mainframe.model.board.fromFen("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR")
            else:
                pass
            Mainframe.model.onBoardChanged()
            Mainframe.sigWrapper.sigModelChanged.emit()

        return callable

    def validateConfiguration(self, name, values):
        if name != 'values':
            return
        for language in values['languages']:
            if any(language not in translations for translations in Lang.values.values()):
                raise ConfigurationError('CFG_Translation_missing', language)
        try:
            for row in values['fairy-zoo']:
                for declaration in row:
                    if declaration:
                        piece = model.Piece.fromAlgebraic(declaration)
                        if piece.color not in ('white', 'black', 'neutral'):
                            raise ConfigurationError('CFG_Zoo_piece', declaration)
                        glyph = ChessBoxItem.getShortGlyph(piece)
                        model.FairyHelper.instance.fontinfo[glyph]['family']
        except (KeyError, ValueError, IndexError, AttributeError) as error:
            raise ConfigurationError('CFG_Zoo_piece', declaration) from error

    def applyConfiguration(self, changed, previous):
        if 'values' in changed:
            Mainframe.fontSize = Conf.values.get('font-size', 24)
            for font in Mainframe.fonts['normal'].values():
                font.setPointSize(Mainframe.fontSize)
            self.chessBox.changeZoo(Conf.value('fairy-zoo'))
            self.chessBox.updateXFenOverrides()
            for item in self.chessBox.findChildren(ChessBoxItem):
                item.changePiece(item.piece)
            self.langMenu.clear()
            for action in self.langActions:
                action.deleteLater()
            self.langActions = []
            Lang.current = Conf.value('default-lang')
            for key, label in sorted(Conf.value('languages').items()):
                action = QtWidgets.QAction(QtGui.QIcon(':/icons/lang/' + key + '.svg'), label, self)
                action.setCheckable(True)
                action.setChecked(key == Lang.current)
                action.triggered.connect(self.makeSetNewLang(key))
                self.langActions.append(action)
                self.langMenu.addAction(action)
            Mainframe.sigWrapper.sigLangChanged.emit()
            old = self.quickOptionsView
            Mainframe.sigWrapper.sigModelChanged.disconnect(old.onModelChanged)
            # Keep the quick options at their original place in the toolbar.
            for action in old.actions:
                self.toolbar.removeAction(action)
                action.deleteLater()
            self.quickOptionsView = QuickOptionsView(self)
            for action in self.quickOptionsView.actions:
                self.toolbar.insertAction(self.quickOptionsAnchor, action)
            self.quickOptionsView.onModelChanged()
            self.updateTitle()
            # Repaint without emitting model changes (which regenerate solver input).
            for view in self.findChildren(BoardView):
                view.onModelChanged()
            self.fenView.onModelChanged()
        if 'popeye' in changed:
            old_input = self.popeyeView.generatedInput(previous['popeye']['sticky-options'])
            if self.popeyeView.input.toPlainText() == old_input:
                self.popeyeView.input.setPlainText(self.popeyeView.generatedInput())
            widget = self.popeyeView.inputPyPath
            widget.value = Conf.popeye['path']
            widget.setText(widget.value)
            blocker = QtCore.QSignalBlocker(self.popeyeView.inputMemory)
            self.popeyeView.inputMemory.setText(str(Conf.popeye['memory']))
            del blocker
        if 'chest' in changed:
            widget = self.chestView.inputChestPath
            widget.value = Conf.chest['path']
            widget.setText(widget.value)
            blocker = QtCore.QSignalBlocker(self.chestView.inputOptions)
            self.chestView.inputOptions.setText(Conf.chest['options'])
            del blocker

    def closeEvent(self, event):
        if not self.doDirtyCheck():
            event.ignore()
            return

        if not self.popeyeView.areActionsEnabled():
            self.popeyeView.stopPopeye()

        settings = QtCore.QSettings()
        settings.setValue("geometry", self.saveGeometry())
        settings.setValue("windowState", self.saveState())
        settings.setValue(
            "overviewColumnWidths",
            self.entryList.getColumnWidths())

        self.chessBox.sync()
        errors = Conf.write(self.validateConfiguration)
        if errors:
            QtWidgets.QMessageBox.warning(
                self, Lang.value('MI_Configuration'),
                Lang.value('MSG_Configuration_save_failed') + '\n\n' + format_errors(errors))
        event.accept()

    def onAxr(self):
        Mainframe.sigWrapper.sigFocusOnSolution.emit()
        try:
            a0 = yacpdb.indexer.cruncher.Analyzer0(Conf.value("analyzers"), Mainframe.predicateStorage)
            e = Mainframe.model.cur()
            rs = a0.runOne(e)
            for k in rs.counts:
                if rs.counts[k] > 1:
                    k += " x %d" % rs.counts[k]
                if "keywords" not in e:
                    e["keywords"] = []
                if k not in e["keywords"]:
                    e["keywords"].append(k)
            Mainframe.sigWrapper.sigModelChanged.emit()

        except Exception as ex:
            logging.exception("AXR failure")
            msgBox(str(ex))

    def onDemoMode(self):
        if 'demo' not in Mainframe.fonts:
            fontSize = (Mainframe.app.desktop().screenGeometry().height() - 400) >> 3
            Mainframe.fonts['demo'] = {
                'd': QtGui.QFont('GC2004D', fontSize),
                'y': QtGui.QFont('GC2004Y', fontSize),
                'x': QtGui.QFont('GC2004X', fontSize)}
        Mainframe.currentFontSet = 'demo'
        self.hide()
        self.demoFrame = DemoFrame()
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onDemoModeExit(self):
        Mainframe.currentFontSet = 'normal'
        self.demoFrame.close()
        Mainframe.sigWrapper.sigModelChanged.emit()
        self.update()
        self.show()


class QuickOptionsView():  # for clarity this View is not a widget

    def __init__(self, mainframeInstance):
        self.actions = []
        for q in (p for p in Conf.value("popeye-toolbar-options") if p['enabled']):
            action = QtWidgets.QAction(QtGui.QIcon(':/icons/' + q['icon']), q['option'], mainframeInstance)
            action.setCheckable(True)
            action.triggered.connect(self.makeToggleOption(q['option']))
            self.actions.append(action)

        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)

        self.skipModelChanged = False

    def makeToggleOption(self, option):
        def toggleOption():
            Mainframe.model.toggleOption(option)
            self.skipModelChanged = True
            Mainframe.sigWrapper.sigModelChanged.emit()
            self.skipModelChanged = False

        return toggleOption

    def embedTo(self, toolbar):
        for action in self.actions:
            toolbar.addAction(action)

    def onModelChanged(self):
        if self.skipModelChanged:
            return

        for action in self.actions:
            action.setChecked(action.text() in Mainframe.model.cur().get('options', []))


class AboutDialog(QtWidgets.QDialog):

    def __init__(self):
        super(AboutDialog, self).__init__()
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QtGui.QPalette.Light)
        vbox = QtWidgets.QVBoxLayout()
        lblLogo = QtWidgets.QLabel()
        iconLogo = QtGui.QIcon(':/icons/olive.svg')
        lblLogo.setPixmap(iconLogo.pixmap(256, 256))
        vbox.addWidget(lblLogo, QtCore.Qt.AlignCenter)
        grid = QtWidgets.QGridLayout()

        grid.addWidget(ClickableLabel('Version:'))
        grid.addWidget(ClickableLabel("Olive %s (%s)" % (Conf.value('version'), os.name)), 0, 1)

        grid.addWidget(ClickableLabel(''))
        grid.addWidget(ClickableLabel("Python %d.%d.%d" % (sys.version_info.major,
                                                           sys.version_info.minor, sys.version_info.micro,)))
        grid.addWidget(ClickableLabel(''))
        grid.addWidget(ClickableLabel("Qt %s" % (QtCore.QT_VERSION_STR)))

        grid.addWidget(ClickableLabel('License:'))
        grid.addWidget(ClickableLabel('<a href="https://www.gnu.org/licenses/gpl-3.0.en.html">GNU GPL</a>'))

        grid.addWidget(ClickableLabel('Info & Issues:'))
        grid.addWidget(ClickableLabel('<a href="https://github.com/dturevski/olive-gui">GitHub</a>'))

        w = QtWidgets.QWidget()
        w.setLayout(grid)
        vbox.addWidget(w)

        vbox.addWidget(ClickableLabel('© 2011-2026'))

        vbox.addStretch(1)
        buttonOk = QtWidgets.QPushButton(Lang.value('CO_OK'), self)
        buttonOk.clicked.connect(self.accept)
        vbox.addWidget(buttonOk)

        self.setLayout(vbox)
        self.setWindowTitle(Lang.value('MI_About'))
        self.setWindowIcon(QtGui.QIcon(QtGui.QPixmap(':/icons/information.svg')))





class FenView(OcrFenEdit):

    def __init__(self, mainframe):
        super(FenView, self).__init__()
        self.parent = mainframe
        self.skipModelChanged = False
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        self.textChanged.connect(self.onTextChanged)

    def onModelChanged(self):
        self.invalidateRecognition()
        if self.skipModelChanged:
            return
        self.skipModelChanged = True
        fen = Mainframe.model.board.toFen(Mainframe.model.overridden_glyphs())
        fen = fen.replace('S', Conf.value('horsehead-glyph').upper()). \
            replace('s', Conf.value('horsehead-glyph').lower())
        self.setText(fen)
        self.skipModelChanged = False

    def onTextChanged(self, text):
        if self.skipModelChanged:
            return
        self.parent.chessBox.updateXFenOverrides()
        Mainframe.model.board.fromFen(text)
        self.skipModelChanged = True
        Mainframe.model.onBoardChanged()
        Mainframe.sigWrapper.sigModelChanged.emit()
        self.skipModelChanged = False


class EntryListView(QtWidgets.QTreeWidget):

    def __init__(self, yamlView):
        super(EntryListView, self).__init__()
        self.yamlView = yamlView
        self.setAlternatingRowColors(True)

        self.clipboard = QtWidgets.QApplication.clipboard()

        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        self.currentItemChanged.connect(self.onCurrentItemChanged)

        # self.setSelectionMode(QtWidgets.QAbstractItemView.MultiSelection)
        self.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)

        self.skipModelChanged = False
        self.skip_current_item_changed = False

    def mousePressEvent(self, e):
        if e.buttons() != QtCore.Qt.RightButton:
            return QtWidgets.QTreeWidget.mousePressEvent(self, e)

        hasSelection = len(self.selectionModel().selectedRows()) > 0

        menu = QtWidgets.QMenu('')

        copyAction = QtWidgets.QAction(Lang.value('MI_Copy'), self)
        copyAction.triggered.connect(self.onCopy)
        copyAction.setEnabled(hasSelection)
        menu.addAction(copyAction)

        cutAction = QtWidgets.QAction(Lang.value('MI_Cut'), self)
        cutAction.triggered.connect(self.onCut)
        cutAction.setEnabled(hasSelection)
        menu.addAction(cutAction)

        pasteAction = QtWidgets.QAction(Lang.value('MI_Paste'), self)
        pasteAction.triggered.connect(self.onPaste)
        pasteAction.setEnabled(len(self.clipboard.text()) > 0)
        menu.addAction(pasteAction)

        saveSelection = QtWidgets.QAction(Lang.value('MI_Save_selection_as'), self)
        saveSelection.triggered.connect(self.onSaveSelectionAs)
        saveSelection.setEnabled(hasSelection)
        menu.addAction(saveSelection)

        menu.addSeparator()
        menu.addAction(Lang.value('MI_Validate_YACPDB'), self.yamlView.onValidate)

        menu.exec_(e.globalPos())

    def keyPressEvent(self, event):
        if event.key() == (QtCore.Qt.Key_Control and QtCore.Qt.Key_C):
            self.onCopy()
        elif event.key() == (QtCore.Qt.Key_Control and QtCore.Qt.Key_V):
            self.onPaste()
        elif event.key() == (QtCore.Qt.Key_Control and QtCore.Qt.Key_X):
            self.onCut()
        else:
            super().keyPressEvent(event)

    def getSelectionAsYaml(self):
        text = ''
        for idx in sorted([x.row()
                           for x in self.selectionModel().selectedRows()]):
            text = text + "---\n"
            text = text + yaml.dump(
                Mainframe.model.entries[idx], encoding=None, allow_unicode=True
            )
        return text

    def onCopy(self):
        self.clipboard.setText(self.getSelectionAsYaml())

    def onCut(self):
        self.onCopy()
        selection = sorted([x.row()
                            for x in self.selectionModel().selectedRows()])
        selection.reverse()
        for idx in selection:
            Mainframe.model.delete(idx)
        if len(Mainframe.model.entries) == 0:
            Mainframe.model = model.Model()
        self.rebuild()
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onPaste(self):
        try:
            data = yaml.safe_load_all(str(self.clipboard.text()))
            if isinstance(data, dict):
                data = [data]
        except yaml.YAMLError as e:
            msgBox(Lang.value('MSG_YAML_failed') % e)
            return
        for entry in data:
            entry = model.makeSafe(entry)
            Mainframe.model.insert(entry, True, Mainframe.model.current + 1)
        self.rebuild()
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onSaveSelectionAs(self):
        default_dir = './collections/'
        if Mainframe.model.filename != '':
            default_dir, tail = os.path.split(Mainframe.model.filename)
        fileName = QtWidgets.QFileDialog.getSaveFileName(
            self, Lang.value('MI_Save_selection_as'), default_dir, "(*.olv)")[0]
        if not fileName:
            return

        f = open(str(fileName), 'w', encoding='utf-8')
        try:
            f.write(self.getSelectionAsYaml())
        except IOError:
            msg = Lang.value('MSG_IO_failed');
            logging.exception(msg)
            msgBox(msg)
        finally:
            f.close()

    def init(self):
        self.setColumnCount(len(self.getHeaderLabels()))
        self.onLangChanged()

    def getColumnWidths(self):
        return ";".join([str(self.columnWidth(i)) for i in range(self.columnCount())])

    def setColumnWidthsFromString(self, widths):
        try:
            intList = [int(s) for s in widths.split(";")]
            for i, w in enumerate(intList):
                self.setColumnWidth(i, w)
        except:
            pass

    def getHeaderLabels(self):
        return ['',
                Lang.value('EP_Authors'),
                Lang.value('EP_Source'),
                Lang.value('EP_Date'),
                Lang.value('EP_Distinction'),
                Lang.value('EP_Stipulation'),
                Lang.value('EP_Pieces_count'),
                Lang.value('SS_Comments').strip(string.punctuation),]

    def onLangChanged(self):
        self.setHeaderLabels(self.getHeaderLabels())
        for i in range(len(Mainframe.model.entries)):
            if 'distinction' in Mainframe.model.entries[i]:
                d = model.Distinction.fromString(
                    Mainframe.model.entries[i]['distinction'])
                # 4 is the index of the distinction column
                if self.topLevelItem(i) is not None:
                    self.topLevelItem(i).setText(4, d.toStringInLang(Lang))

    def removeDirtyMarks(self):
        for i in range(len(Mainframe.model.entries)):
            self.topLevelItem(i).setText(0, str(i + 1))

    def rebuild(self):
        self.clear()
        for i in range(len(Mainframe.model.entries)):
            newItem = QtWidgets.QTreeWidgetItem()
            for j, text in enumerate(self.createItem(i)):
                newItem.setText(j, text)
            self.addTopLevelItem(newItem)
        self.skipModelChanged = True
        self.setCurrentItem(self.topLevelItem(Mainframe.model.current))

    def insertItem(self, idx):
        newItem = QtWidgets.QTreeWidgetItem()
        for j, text in enumerate(self.createItem(idx)):
            newItem.setText(j, text)
        self.insertTopLevelItem(idx, newItem)

        for j in range(idx + 1, len(Mainframe.model.entries)):
            self.topLevelItem(j).setText(
                0, str(j + 1) + ['', '*'][Mainframe.model.dirty_flags[j]])
        self.skipModelChanged = True
        self.setCurrentItem(self.topLevelItem(Mainframe.model.current))

    def deleteItem(self, idx):
        self.takeTopLevelItem(idx)
        for j in range(idx, len(Mainframe.model.entries)):
            self.topLevelItem(j).setText(
                0, str(j + 1) + ['', '*'][Mainframe.model.dirty_flags[j]])
        # which item is current now depends and handled by the caller
        # (Mainframe)

    def createItem(self, idx):
        item = []
        item.append(str(idx + 1) + ['', '*'][Mainframe.model.dirty_flags[idx]])

        authorsTxt = ''
        if 'authors' in Mainframe.model.entries[idx]:
            authorsTxt = '; '.join(Mainframe.model.entries[idx]['authors'])
        item.append(authorsTxt)

        e = Mainframe.model.entries[idx]
        item.append(e.get('source', {}).get('name', ''))
        item.append(model.formatDate(e.get('source', {}).get('date', {})))
        d = model.Distinction.fromString(e.get('award', {}).get('distinction', ''))
        item.append(d.toStringInLang(Lang))
        item.append(e.get('stipulation', ''))
        item.append(Mainframe.model.pieces_counts[idx])
        item.append(self.getSingleCommentsLine(e))

        return item

    def onModelChanged(self):
        if self.skipModelChanged:
            self.skipModelChanged = False
            return

        for i, text in enumerate(self.createItem(Mainframe.model.current)):
            try:
                self.topLevelItem(Mainframe.model.current).setText(i, text)
            except AttributeError:
                pass

    def onCurrentItemChanged(self, current, prev):
        if current is None:  # happens when deleting
            return
        if self.skip_current_item_changed:
            return

        # stupid hack:
        text = current.text(0)
        if (text[-1] == '*'):
            text = text[:-1]
        Mainframe.model.setNewCurrent(int(text) - 1)

        self.skipModelChanged = True
        Mainframe.sigWrapper.sigModelChanged.emit()

    def getSingleCommentsLine(self, entry):
        if not "comments" in entry:
            return ""
        return re.sub(r'\s+', ' ', ' '.join(entry["comments"]))


class ChessBoxItem(QtWidgets.QLabel):

    def __init__(self, piece):
        super(ChessBoxItem, self).__init__()
        self.changePiece(piece)

    def getShortGlyph(piece):
        glyph = piece.toFen(Mainframe.model.overridden_glyphs())
        if len(glyph) > 1:
            glyph = glyph[1:-1]
        return glyph

    getShortGlyph = staticmethod(getShortGlyph)

    def changePiece(self, piece):
        if piece is None:
            self.setFont(Mainframe.fontset()['d'])
            self.setText("\xA3")
            self.setToolTip('')
        else:
            glyph = ChessBoxItem.getShortGlyph(piece)
            self.setFont(
                Mainframe.fontset()[
                    model.FairyHelper.instance.fontinfo[glyph]['family']])
            self.setText(model.FairyHelper.instance.to_html(glyph, 0, piece.specs))
            self.setToolTip(str(piece))

        self.piece = piece

    # mouseMoveEvent works as well but with slightly different mechanics
    def mousePressEvent(self, e):
        if self.piece is None:
            return
        if e.buttons() != QtCore.Qt.LeftButton:
            return

        Mainframe.currentlyDragged = self.piece
        mimeData = QtCore.QMimeData()
        drag = QtGui.QDrag(self)
        drag.setMimeData(mimeData)
        drag.setHotSpot(e.pos() - self.rect().topLeft())
        drag.exec_(QtCore.Qt.MoveAction)
        Mainframe.currentlyDragged = None


class ChessBoxItemManagable(ChessBoxItem):

    def __init__(self, piece, id, manager):
        self.id, self.manager = id, manager
        super(ChessBoxItemManagable, self).__init__(piece)

    def mousePressEvent(self, e):
        if not self.piece is None:
            super(ChessBoxItemManagable, self).mousePressEvent(e)
        if e.buttons() != QtCore.Qt.RightButton:
            return

        menu = QtWidgets.QMenu(Lang.value('MI_Fairy_pieces'))

        populateFromCurrent = QtWidgets.QAction(
            Lang.value('MI_Populate_from_current'), self)
        populateFromCurrent.triggered.connect(self.manager.populateFromCurrent)
        menu.addAction(populateFromCurrent)
        menu.addSeparator()

        if self.piece is None:
            addNewAction = QtWidgets.QAction(Lang.value('MI_Add_piece'), self)
            addNewAction.triggered.connect(self.choose)
            menu.addAction(addNewAction)
        else:
            deleteAction = QtWidgets.QAction(Lang.value('MI_Delete_piece'), self)
            deleteAction.triggered.connect(self.remove)
            menu.addAction(deleteAction)
        deleteAllAction = QtWidgets.QAction(
            Lang.value('MI_Delete_all_pieces'), self)
        deleteAllAction.triggered.connect(self.manager.deleteAll)
        menu.addAction(deleteAllAction)

        menu.addSeparator()
        for i in range(len(Conf.zoos)):
            action = QtWidgets.QAction(Conf.zoos[i]['name'], self)
            action.triggered.connect(self.manager.makeChangeZooCallable(i))
            menu.addAction(action)

        menu.exec_(e.globalPos())

    def remove(self):
        self.changePiece(None)

    def choose(self):
        dialog = AddFairyPieceDialog(Lang)
        if (dialog.exec_()):
            self.changePiece(dialog.getPiece())


class BoardView(QtWidgets.QWidget):

    def __init__(self, parent):
        super(BoardView, self).__init__()
        self.parent = parent
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        self.skipModelChanged = False

        vbox = QtWidgets.QVBoxLayout()
        vbox.setSpacing(0)

        labelTop = QtWidgets.QLabel("\xA3\xA6\xA6\xA6\xA6\xA6\xA6\xA6\xA6\xA3")
        labelTop.setFont(Mainframe.fontset()['d'])

        labelBottom = QtWidgets.QLabel(
            "\x4F\xA7\xA8\xA9\xAA\xAB\xAC\xAD\xAE\xAF\x4F")
        labelBottom.setFont(Mainframe.fontset()['y'])

        hbox = QtWidgets.QHBoxLayout()
        hbox.setSpacing(0)

        vboxEdgeLeft = QtWidgets.QVBoxLayout()
        vboxEdgeLeft.setSpacing(0)
        centerWidget = QtWidgets.QWidget()
        centerWidget.setBackgroundRole(QtGui.QPalette.Light)
        centerWidget.setAutoFillBackground(True)
        centerGrid = QtWidgets.QGridLayout()
        centerGrid.setVerticalSpacing(0)
        centerGrid.setHorizontalSpacing(0)
        centerGrid.setContentsMargins(0, 0, 0, 0)
        centerWidget.setLayout(centerGrid)
        self.labels = []
        for i in range(8):
            for j in range(8):
                lbl = self.parent.factoryDraggableLabel(j + i * 8)
                lbl.setTextAndFont(["\xA3", "\xA4"][(i + j) % 2], 'd')
                # lbl.setDragEnabled(True)
                lbl.setAcceptDrops(True)
                centerGrid.addWidget(lbl, i, j)
                self.labels.append(lbl)

        vboxEdgeRight = QtWidgets.QVBoxLayout()
        vboxEdgeRight.setSpacing(0)
        for i in range(8):
            labelLeft = QtWidgets.QLabel(chr(110 - i))
            labelLeft.setFont(Mainframe.fontset()['y'])
            vboxEdgeLeft.addWidget(labelLeft)
            labelRight = QtWidgets.QLabel("\xA5")
            labelRight.setFont(Mainframe.fontset()['d'])
            vboxEdgeRight.addWidget(labelRight)

        # hbox.addLayout(vboxEdgeLeft)
        hbox.addWidget(centerWidget)
        hbox.addStretch(1)
        # hbox.addLayout(vboxEdgeRight)

        hboxExtra = QtWidgets.QHBoxLayout()
        spacer = QtWidgets.QLabel("\xA3")
        spacer.setFont(Mainframe.fontset()['d'])
        self.labelStipulation = BoardView.StipulationLabel()
        self.labelStipulation.setWordWrap(True)
        self.labelPiecesCount = QtWidgets.QLabel("")
        # hboxExtra.addWidget(spacer)
        hboxExtra.addWidget(self.labelStipulation)
        hboxExtra.addStretch(1)
        hboxExtra.addWidget(self.labelPiecesCount)
        # hboxExtra.addWidget(spacer)

        # vbox.addWidget(labelTop)
        vbox.addLayout(hbox)
        # vbox.addWidget(labelBottom)
        vbox.addLayout(hboxExtra)

        self.setLayout(vbox)

    def onModelChanged(self):
        if self.skipModelChanged:
            self.skipModelChanged = False
            return

        overridden_glyphs = Mainframe.model.overridden_glyphs()
        for i, lbl in enumerate(self.labels):
            if Mainframe.model.board.board[i] is None:
                lbl.setFont(Mainframe.fontset()['d'])
                lbl.setText(["\xA3", "\xA4"][((i >> 3) + (i % 8)) % 2])
            else:
                glyph = Mainframe.model.board.board[i].toFen(overridden_glyphs)
                if len(glyph) > 1:
                    glyph = glyph[1:-1]
                lbl.setFont(Mainframe.fontset()[model.FairyHelper.instance.fontinfo[glyph]['family']])
                text = model.FairyHelper.instance.to_html(glyph, i, Mainframe.model.board.board[i].specs)
                lbl.setText(text)
        entry = Mainframe.model.cur()
        self.labelStipulation.setTextFormat(QtCore.Qt.PlainText)
        self.labelStipulation.setText(model.displayStipulation(entry))
        self.labelStipulation.setToolTip(entry.get('stipulation', '')
                                       if entry.get('non-standard-stipulation') else '')
        self.labelPiecesCount.setText(Mainframe.model.board.getPiecesCount())

    class StipulationLabel(QtWidgets.QLabel):

        def __init__(self):
            self.skipModelChanged = False
            super(BoardView.StipulationLabel, self).__init__()

        def mousePressEvent(self, e):
            if e.buttons() == QtCore.Qt.LeftButton:
                dialog = BoardView.StipulationLabel.Dialog(Lang)
                dialog.move(self.mapToGlobal(e.pos()))
                if (dialog.exec_()):
                    if self.skipModelChanged:
                        return
                    Mainframe.model.cur()['stipulation'] = dialog.input.currentText().strip()
                    self.skipModelChanged = True
                    Mainframe.model.markDirty()
                    Mainframe.sigWrapper.sigModelChanged.emit()
                    self.skipModelChanged = False

        class Dialog(options.OkCancelDialog):

            def __init__(self, Lang):
                self.input = PopeyeView.createStipulationInput()
                self.input.setEditText(Mainframe.model.cur()["stipulation"])
                form = QtWidgets.QVBoxLayout()
                form.addWidget(self.input)
                self.mainWidget = QtWidgets.QWidget()
                self.mainWidget.setLayout(form)
                super(BoardView.StipulationLabel.Dialog, self).__init__(Lang)
                self.setWindowTitle(Lang.value('EP_Stipulation'))
                self.input.setFocus()


class InfoView(QtWidgets.QTextEdit):

    def __init__(self):
        super(InfoView, self).__init__()
        self.setReadOnly(True)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onModelChanged)

    def onModelChanged(self):
        chunks = [self.meta(), self.solver(), self.legend()]
        self.setText("<br/><br/>".join([x for x in chunks if x != '']))

    def meta(self):
        return pdf.ExportDocument.header(Mainframe.model.cur(), Lang, Conf)

    def solver(self):
        return pdf.ExportDocument.solver(Mainframe.model.cur(), Lang)

    def legend(self):
        return pdf.ExportDocument.legend(Mainframe.model.board)


class GlyphsView(PlainTextEdit):

    def __init__(self, mainframe):
        super(PlainTextEdit, self).__init__()
        self.parent = mainframe
        self.skipModelChanged = False
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        self.textChanged.connect(self.onTextChanged)

    def onModelChanged(self):
        if self.skipModelChanged:
            return
        self.skipModelChanged = True
        e = Mainframe.model.cur()
        self.setText(yaml.dump(e['glyphs'], default_flow_style=False) if 'glyphs' in e else "")
        self.skipModelChanged = False

    def onTextChanged(self):
        if self.skipModelChanged:
            return
        glyphs = {}
        try:
            parsed = yaml.safe_load(self.toPlainText())
            if isinstance(parsed, dict):
                for key, value in parsed.items():
                    glyph = str(value).lower()
                    if model.FairyHelper.instance.is_proper_glyph(glyph):
                        glyphs[str(key).lower()] = glyph
        except yaml.YAMLError:
            glyphs = {}
        if glyphs:
            Mainframe.model.cur()['glyphs'] = glyphs
        elif 'glyphs' in Mainframe.model.cur():
            del Mainframe.model.cur()['glyphs']
        self.skipModelChanged = True
        Mainframe.model.onBoardChanged()
        Mainframe.sigWrapper.sigModelChanged.emit()
        # todo:
        #   self.parent.chessBox.updateXFenOverrides() ?
        #   sigGlyphsChanged to update the piece box?
        self.skipModelChanged = False


class ChessBox(QtWidgets.QWidget):
    rows, cols = 3, 7

    def __init__(self):
        super(ChessBox, self).__init__()
        self.gboxOrtho = QtWidgets.QGroupBox(Lang.value('TC_Pieces_Ortho'))
        self.gboxFairy = QtWidgets.QGroupBox(Lang.value('TC_Pieces_Fairy'))
        self.gridOrtho = QtWidgets.QGridLayout()
        self.gridFairy = QtWidgets.QGridLayout()
        self.gridFairy.setVerticalSpacing(0)
        self.gridFairy.setHorizontalSpacing(0)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)

        self.items = []

        for i, color in enumerate(['white', 'black']):
            for j, name in enumerate('KQRBSP'):
                item = ChessBoxItem(model.Piece(name, color, []))
                self.gridOrtho.addWidget(item, i, j)
        for i in range(ChessBox.rows):
            for j in range(ChessBox.cols):
                x = i * ChessBox.cols + j
                item = ChessBoxItemManagable(None, i * ChessBox.cols + j, self)
                if '' != Conf.value('fairy-zoo')[i][j]:
                    item.changePiece(
                        model.Piece.fromAlgebraic(
                            Conf.value('fairy-zoo')[i][j]))
                self.items.append(item)
                self.gridFairy.addWidget(item, i, j)

        # a stretcher
        self.gridFairy.addWidget(QtWidgets.QWidget(), ChessBox.rows, ChessBox.cols)
        self.gridFairy.setRowStretch(ChessBox.rows, 1)
        self.gridFairy.setColumnStretch(ChessBox.cols, 1)

        self.gboxFairy.setLayout(self.gridFairy)
        self.gboxOrtho.setLayout(self.gridOrtho)
        vbox = QtWidgets.QVBoxLayout()
        vbox.addWidget(self.gboxOrtho)
        vbox.addWidget(self.gboxFairy)
        vbox.addStretch(10)
        self.setLayout(vbox)

    def onLangChanged(self):
        self.gboxOrtho.setTitle(Lang.value('TC_Pieces_Ortho'))
        self.gboxFairy.setTitle(Lang.value('TC_Pieces_Fairy'))

    def deleteAll(self):
        for item in self.items:
            if item.piece is not None:
                item.changePiece(None)

    def updateXFenOverrides(self):
        model.FairyHelper.instance.overrides = {}
        for item in self.items:
            if item.piece is not None:
                glyph = ChessBoxItem.getShortGlyph(item.piece).lower()
                model.FairyHelper.instance.overrides[glyph] = {
                    'name': item.piece.name, 'specs': item.piece.specs}

    def makeChangeZooCallable(self, zoo_idx):
        def callable():
            self.changeZoo(Conf.zoos[zoo_idx]['pieces'])

        return callable

    def changeZoo(self, zoo):
        for i in range(ChessBox.rows):
            for j in range(ChessBox.cols):
                piece = None
                if zoo[i][j] != '':
                    piece = model.Piece.fromAlgebraic(zoo[i][j])
                self.items[i * ChessBox.cols + j].changePiece(piece)

    def sync(self):
        zoo = Conf.value('fairy-zoo')
        for i in range(ChessBox.rows):
            for j in range(ChessBox.cols):
                if not self.items[i * ChessBox.cols + j].piece is None:
                    zoo[i][j] = self.items[
                        i * ChessBox.cols + j].piece.serialize()
                else:
                    zoo[i][j] = ''

    def populateFromCurrent(self):
        self.deleteAll()
        i, unique = 0, {}
        for piece in model.getFairyPieces(Mainframe.model.cur()):
            k = str(piece)
            if (len(self.items) > i) and k not in unique:
                unique[k] = True
                self.items[i].changePiece(piece)
                i += 1

    def onModelChanged(self):
        # we care only about the glyphs overrides, but let's repaint everything for simplicity
        for item in self.items:
            item.changePiece(item.piece)


class AddFairyPieceDialog(options.OkCancelDialog):

    def __init__(self, Lang):
        form = QtWidgets.QFormLayout()
        self.comboColor = QtWidgets.QComboBox()
        self.comboColor.addItems(model.COLORS)
        form.addRow(Lang.value('PP_Color'), self.comboColor)

        glyphs = model.FairyHelper.instance.glyphs
        self.piece_types = sorted(glyphs.keys())
        self.comboType = QtWidgets.QComboBox()
        self.comboType.addItems(
            [x + ' (' + glyphs[x]['name'] + ')' for x in self.piece_types])
        form.addRow(Lang.value('PP_Type'), self.comboType)

        vbox = QtWidgets.QVBoxLayout()
        vbox.addLayout(form, 1)
        vbox.addWidget(QtWidgets.QLabel(Lang.value('PP_Fairy_properties')))

        hbox = QtWidgets.QHBoxLayout()
        self.checkboxes = [QtWidgets.QCheckBox(x) for x in model.FAIRYSPECS]
        def split_list(lst, n):
            k, m = divmod(len(lst), n)
            return [lst[i*k + min(i, m):(i+1)*k + min(i+1, m)] for i in range(n)]
        columns = 3
        for column in split_list(self.checkboxes, columns):
            vbox_column = QtWidgets.QVBoxLayout()
            for checkbox in column:
                vbox_column.addWidget(checkbox)
            vbox_column.addWidget(QtWidgets.QWidget(), 1) # stretcher
            hbox.addLayout(vbox_column)
        vbox.addLayout(hbox)

        self.mainWidget = QtWidgets.QWidget()
        self.mainWidget.setLayout(vbox)
        super(AddFairyPieceDialog, self).__init__(Lang)

        self.setWindowTitle(Lang.value('MI_Add_piece'))
        self.setWindowIcon(QtGui.QIcon(QtGui.QPixmap(':/icons/chess.svg')))

    def getPiece(self):
        color = self.comboColor.currentText()
        type = str(self.piece_types[self.comboType.currentIndex()])
        specs = [
            x for i, x in enumerate(
                model.FAIRYSPECS) if self.checkboxes[i].isChecked()]
        return model.Piece(type, color, specs)


class MetadataView(QtWidgets.QWidget):

    def __init__(self):
        super(MetadataView, self).__init__()
        grid = QtWidgets.QGridLayout()
        # authors
        self.labelAuthors = QtWidgets.QLabel(
            Lang.value('EP_Authors') +
            ':<br/><br/>' +
            Lang.value('EE_Authors_memo'))
        self.inputAuthors = PlainTextEdit()
        grid.addWidget(self.labelAuthors, 0, 0)
        grid.addWidget(self.inputAuthors, 0, 1)

        self.labelSource = QtWidgets.QLabel(Lang.value('EP_Source') + ':')
        self.memoSource = QtWidgets.QLabel(Lang.value('EE_Source_memo'))
        self.inputSource = QtWidgets.QLineEdit()
        self.inputIssueId = QtWidgets.QLineEdit()
        self.inputIssueId.setFixedWidth(
            self.inputIssueId.minimumSizeHint().width())
        self.inputSourceId = QtWidgets.QLineEdit()
        self.inputSourceId.setFixedWidth(
            self.inputSourceId.minimumSizeHint().width())
        tmpWidget = QtWidgets.QWidget()
        hbox = QtWidgets.QHBoxLayout()
        hbox.setContentsMargins(0, 0, 0, 0)
        hbox.addWidget(self.inputSource)
        hbox.addWidget(self.inputIssueId)
        hbox.addWidget(self.inputSourceId)
        hbox.addWidget(self.memoSource)
        tmpWidget.setLayout(hbox)
        grid.addWidget(self.labelSource, 1, 0)
        grid.addWidget(tmpWidget, 1, 1)

        self.labelDate = QtWidgets.QLabel(Lang.value('EP_Date') + ':')
        self.memoDate = QtWidgets.QLabel(Lang.value('EE_Date_memo'))
        self.inputDateYear = QtWidgets.QLineEdit()
        self.inputDateYear.setMaxLength(9)
        self.inputDateYear.setValidator(MetadataView.ValidYear(self.inputDateYear))
        self.inputDateYear.setFixedWidth(
            self.inputDateYear.minimumSizeHint().width())
        self.inputDateMonth = QtWidgets.QComboBox()
        self.inputDateMonth.addItems([''])
        self.inputDateMonth.addItems([str(x) for x in range(1, 13)])
        self.inputDateDay = QtWidgets.QComboBox()
        self.inputDateDay.addItems([''])
        self.inputDateDay.addItems(["%02d" % x for x in range(1, 32)])
        tmpWidget = QtWidgets.QWidget()
        hbox = QtWidgets.QHBoxLayout()
        hbox.setContentsMargins(0, 0, 0, 0)
        hbox.addWidget(self.inputDateYear, 1)
        hbox.addWidget(self.inputDateMonth)
        hbox.addWidget(self.inputDateDay)
        hbox.addWidget(self.memoDate)
        hbox.addStretch(1)
        tmpWidget.setLayout(hbox)
        grid.addWidget(self.labelDate, 2, 0)
        grid.addWidget(tmpWidget, 2, 1)

        self.labelTourney = QtWidgets.QLabel(Lang.value('EE_Tourney') + ':')
        self.inputTourney = QtWidgets.QLineEdit()
        grid.addWidget(self.labelTourney, 3, 0)
        grid.addWidget(self.inputTourney, 3, 1)

        self.labelDistinction = QtWidgets.QLabel(
            Lang.value('EP_Distinction') + ':')
        self.inputDistinction = DistinctionWidget()
        grid.addWidget(self.labelDistinction, 4, 0)
        grid.addWidget(self.inputDistinction, 4, 1)

        self.labelJudges = QtWidgets.QLabel(Lang.value('EE_Judges') + ':')
        self.inputJudges = PlainTextEdit()
        grid.addWidget(self.labelJudges, 5, 0)
        grid.addWidget(self.inputJudges, 5, 1)

        self.labelComments = QtWidgets.QLabel(Lang.value('SS_Comments'))
        self.inputComments = PlainTextEdit()
        grid.addWidget(self.labelComments, 6, 0)
        grid.addWidget(self.inputComments, 6, 1)

        # stretcher
        grid.addWidget(QtWidgets.QWidget(), 7, 1)
        grid.setRowStretch(6, 1)

        self.setLayout(grid)

        self.skipModelChanged = False
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)

        self.inputAuthors.textChanged.connect(self.onChanged)
        self.inputSource.textChanged.connect(self.onChanged)
        self.inputIssueId.textChanged.connect(self.onChanged)
        self.inputSourceId.textChanged.connect(self.onChanged)
        self.inputDateYear.textChanged.connect(self.onChanged)
        self.inputDateMonth.currentIndexChanged.connect(self.onChanged)
        self.inputDateDay.currentIndexChanged.connect(self.onChanged)
        self.inputTourney.textChanged.connect(self.onChanged)
        self.inputJudges.textChanged.connect(self.onChanged)
        self.inputComments.textChanged.connect(self.onChanged)

    class ValidYear(QtGui.QValidator):

        acceptable = [re.compile("^" + x + "$") for x in ["", "[0-9]{4}", "[0-9]{4}\\-[0-9]{4}"]]
        intermediate = [re.compile("^" + x + "$") for x in ["[0-9]{0,3}", "[0-9]{4}\\-[0-9]{0,3}"]]

        def __init__(self, parent):
            QtGui.QValidator.__init__(self, parent)

        def matches(self, rs, s):
            return True in [True for r in rs if r.match(s)]

        def validate(self, s, pos):
            if self.matches(MetadataView.ValidYear.acceptable, s):
                return QtGui.QValidator.Acceptable, s, pos
            elif self.matches(MetadataView.ValidYear.intermediate, s):
                return QtGui.QValidator.Intermediate, s, pos
            else:
                return QtGui.QValidator.Invalid, s, pos

    def onModelChanged(self):
        if self.skipModelChanged:
            return

        self.skipModelChanged = True
        e = Mainframe.model.cur()

        self.inputAuthors.setText("\n".join(e.get('authors', [])))

        source = e.get('source', {})
        self.inputSource.setText(source.get('name', ''))
        self.inputIssueId.setText(source.get('issue', ''))
        self.inputSourceId.setText(source.get('problemid', ''))
        date = source.get('date', {})
        self.inputDateYear.setText(str(date.get('year', '')))
        self.inputDateMonth.setCurrentIndex(date.get('month', 0))
        self.inputDateDay.setCurrentIndex(date.get('day', 0))
        award = e.get('award', {})
        self.inputTourney.setText(award.get('tourney', {}).get('name', ''))
        self.inputJudges.setText("\n".join(award.get('judges', [])))
        if 'comments' in Mainframe.model.cur():
            self.inputComments.setText("\n\n".join(
                Mainframe.model.cur()['comments']))
        else:
            self.inputComments.setText("")

        self.skipModelChanged = False

    def onChanged(self):
        if self.skipModelChanged:
            return

        Mainframe.model.cur()['authors'] = model.splitAndStrip(self.inputAuthors.toPlainText())

        e = Mainframe.model.cur()

        e['source'] = model.mergeInto(e.get('source', {}), {
            'name': self.inputSource.text(),
            'issue': self.inputIssueId.text(),
            'problemid': self.inputSourceId.text(),
        })

        year = self.inputDateYear.text().strip()
        if year != '':
            date = {'year': model.parseYear(year)}
            if self.inputDateMonth.currentIndex() != 0:
                date['month'] = self.inputDateMonth.currentIndex()
                if self.inputDateDay.currentIndex() != 0:
                    date['day'] = self.inputDateDay.currentIndex()
            e['source']['date'] = date
        elif 'date' in Mainframe.model.cur():
            del Mainframe.model.cur()['date']

        tourney = self.inputTourney.text().strip()
        e['award'] = model.mergeInto(e.get('award', {}), {
            'tourney': {'name': tourney} if tourney != '' else {},
            'judges': model.splitAndStrip(self.inputJudges.toPlainText()),
        })

        for k in ['authors', 'source', 'award']:
            if k in e and len(e[k]) == 0:
                del e[k]

        e['comments'] = [x.strip() for x in str(
            self.inputComments.toPlainText()).split("\n\n") if x.strip() != '']
        if len(e['comments']) == 0:
            del e['comments']

        self.skipModelChanged = True
        Mainframe.model.markDirty()
        Mainframe.sigWrapper.sigModelChanged.emit()
        self.skipModelChanged = False

    def onLangChanged(self):
        self.labelAuthors.setText(
            Lang.value('EP_Authors') +
            ':<br/><br/>' +
            Lang.value('EE_Authors_memo'))
        self.labelAuthors.setToolTip(Lang.value('EE_Authors_memo'))
        self.labelSource.setText(Lang.value('EP_Source') + ':')
        self.memoSource.setText(Lang.value('EE_Source_memo'))
        self.labelDate.setText(Lang.value('EP_Date') + ':')
        self.memoDate.setText(Lang.value('EE_Date_memo'))
        self.labelDistinction.setText(Lang.value('EP_Distinction') + ':')
        self.labelTourney.setText(Lang.value('EE_Tourney') + ':')
        self.labelJudges.setText(Lang.value('EE_Judges') + ':')
        self.labelComments.setText(Lang.value('SS_Comments'))


class VersionsView(QtWidgets.QWidget):

    def __init__(self):
        super().__init__()
        self.skipModelChanged = False
        grid = QtWidgets.QGridLayout()
        self.labels, self.inputs = {}, {}
        self.fields = (
            ('version-of', 'EP_Version_of'),
            ('versionists', 'EP_Versionists'),
            ('correction-of', 'EP_Correction_of'),
            ('correctors', 'EP_Correctors'),
            ('after', 'EP_After'),
            ('anticipated-by', 'EP_Anticipated_by'),
        )
        for row, (field, caption) in enumerate(self.fields):
            label = QtWidgets.QLabel()
            if field in ('versionists', 'correctors'):
                widget = PlainTextEdit()
            else:
                widget = QtWidgets.QLineEdit()
                widget.setValidator(QtGui.QRegularExpressionValidator(
                    QtCore.QRegularExpression('[0-9]*'), widget))
            self.labels[field], self.inputs[field] = label, widget
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1)
            widget.textChanged.connect(self.onChanged)
            if field in ('versionists', 'correctors'):
                grid.setRowStretch(row, 1)
        self.memo = QtWidgets.QLabel()
        self.memo.setWordWrap(True)
        grid.addWidget(self.memo, len(self.fields), 0, 1, 2)
        grid.setColumnStretch(1, 1)
        self.setLayout(grid)
        self.onLangChanged()
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)

    def onModelChanged(self):
        if self.skipModelChanged:
            return
        self.skipModelChanged = True
        try:
            entry = Mainframe.model.cur()
            for field, widget in self.inputs.items():
                if field in ('versionists', 'correctors'):
                    widget.setPlainText('\n'.join(entry.get(field, [])))
                else:
                    widget.setText(str(entry.get(field, '')))
        finally:
            self.skipModelChanged = False

    def onChanged(self):
        if self.skipModelChanged:
            return
        entry = Mainframe.model.cur()
        # Choosing either parent through the controls replaces the other parent.
        # Loading a local draft never silently removes its fields.
        for field, other in (('version-of', 'correction-of'), ('correction-of', 'version-of')):
            if self.sender() is self.inputs[field] and self.inputs[field].text().strip():
                widget = self.inputs[other]
                previous = widget.blockSignals(True)
                widget.clear()
                widget.blockSignals(previous)
        for field, widget in self.inputs.items():
            if field in ('versionists', 'correctors'):
                value = model.splitAndStrip(widget.toPlainText())
            else:
                text = widget.text().strip()
                # Keep any nonnumeric value loaded from a local file intact.
                value = int(text) if text.isascii() and text.isdigit() else text
            if value != '' and value != []:
                entry[field] = value
            else:
                entry.pop(field, None)
        self.skipModelChanged = True
        try:
            Mainframe.model.markDirty()
            Mainframe.sigWrapper.sigModelChanged.emit()
        finally:
            self.skipModelChanged = False

    def onLangChanged(self):
        for field, caption in self.fields:
            self.labels[field].setText(Lang.value(caption) + ':')
            hint = Lang.value('EE_Persons_memo' if field in ('versionists', 'correctors')
                              else 'EE_Reference_memo')
            self.inputs[field].setPlaceholderText(hint)
            self.inputs[field].setToolTip(hint)
        self.memo.setText(Lang.value('EE_Versions_memo'))


class DistinctionWidget(QtWidgets.QWidget):
    names = ['', 'Place', 'Prize', 'HM', 'Comm.']
    lang_entries = ['', 'DSTN_Place', 'DSTN_Prize', 'DSTN_HM', 'DSTN_Comm']

    def __init__(self):
        super(DistinctionWidget, self).__init__()
        hbox = QtWidgets.QHBoxLayout()
        self.special = QtWidgets.QCheckBox(Lang.value('DSTN_Special'))
        hbox.addWidget(self.special)
        self.lo = QtWidgets.QSpinBox()
        hbox.addWidget(self.lo)
        self.hi = QtWidgets.QSpinBox()
        hbox.addWidget(self.hi)
        self.name = QtWidgets.QComboBox()
        self.name.addItems(
            ['X' * 15 for i in DistinctionWidget.names])  # spacers
        hbox.addWidget(self.name)
        self.comment = QtWidgets.QLineEdit()
        hbox.addWidget(self.comment)
        hbox.addStretch(1)
        self.setLayout(hbox)

        self.special.stateChanged.connect(self.onChanged)
        self.name.currentIndexChanged.connect(self.onChanged)
        self.lo.valueChanged.connect(self.onChanged)
        self.hi.valueChanged.connect(self.onChanged)
        self.comment.textChanged.connect(self.onChanged)

        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)
        self.skipModelChanged = False
        self.onLangChanged()

    def onChanged(self):
        if self.skipModelChanged:
            return
        distinction = self.get()
        e = Mainframe.model.cur()
        award = e.get('award', {})
        if award.get('distinction', '') == distinction:
            return
        self.skipModelChanged = True
        e['award'] = model.mergeInto(award, {'distinction': distinction})
        Mainframe.model.markDirty()
        Mainframe.sigWrapper.sigModelChanged.emit()
        self.skipModelChanged = False

    def set(self, distinction):
        self.special.setChecked(distinction.special)
        self.lo.setValue(distinction.lo)
        self.hi.setValue(distinction.hi)
        self.name.setCurrentIndex(
            DistinctionWidget.names.index(
                distinction.name))
        self.comment.setText(distinction.comment)

    def get(self):
        distinction = model.Distinction()
        distinction.special = self.special.isChecked()
        distinction.name = DistinctionWidget.names[self.name.currentIndex()]
        distinction.lo = self.lo.value()
        distinction.hi = self.hi.value()
        distinction.comment = self.comment.text().strip()
        return str(distinction)

    def onModelChanged(self):
        if self.skipModelChanged:
            return
        distinction = model.Distinction.fromString(Mainframe.model.cur().get('award', {}).get('distinction', ''))
        self.skipModelChanged = True
        self.set(distinction)
        self.skipModelChanged = False

    def onLangChanged(self):
        self.special.setText(Lang.value('DSTN_Special'))
        for i, le in enumerate(DistinctionWidget.lang_entries):
            if le != '':
                self.name.setItemText(i, Lang.value(le))
            else:
                self.name.setItemText(i, '')


class KeywordsInputWidget(PlainTextEdit):

    def __init__(self):
        super(PlainTextEdit, self).__init__()
        self.kwdMenu = QtWidgets.QMenu(Lang.value('MI_Add_keyword'))
        # for section in sorted(Conf.keywords.keys()):
        for section in list(Conf.keywords.keys()):
            submenu = self.kwdMenu.addMenu(section)
            for keyword in sorted(Conf.keywords[section]):
                action = QtWidgets.QAction(keyword, self)
                action.triggered.connect(self.createCallable(keyword))
                submenu.addAction(action)

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        self.kwdMenu.setTitle(Lang.value('MI_Add_keyword'))
        menu.addMenu(self.kwdMenu)
        menu.exec_(e.globalPos())

    def createCallable(self, keyword):
        def callable():
            keywords = [
                x.strip() for x in str(
                    self.toPlainText()).split("\n") if x.strip() != '']
            keywords.append(keyword)
            self.setText("\n".join(keywords))

        return callable


class LaTeXView(QtWidgets.QSplitter):
    def __init__(self):
        super(LaTeXView, self).__init__(QtCore.Qt.Horizontal)

        self.LaTeXSource = QtWidgets.QPlainTextEdit()
        self.LaTeXSource.setReadOnly(True)

        self.addWidget(self.LaTeXSource)

        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onModelChanged)

        self.skipModelChanged = False

    def onModelChanged(self):
        self.setFont(QtGui.QFont("Courier", 10))

        self.LaTeXSource.setPlainText(latex.head())

        e = Mainframe.model.cur()

        self.LaTeXSource.appendPlainText(latex.entry(e, Lang))

        self.LaTeXSource.appendPlainText(latex.tail())

        self.skipModelChanged = False


class SolutionPlainTextEdit(PlainTextEdit):

    def __init__(self):
        self.translations = [('KDTLS → KQRBS', 'KDTLS'), ('RDTFC → KQRBS', 'RDTFC')]
        super(PlainTextEdit, self).__init__()

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        for t in self.translations:
            menu.addAction(t[0], self.makeTranslation(t[1]))
        menu.exec_(e.globalPos())

    def makeTranslation(self, chars):
        patterns = [re.compile('\\b(?P<code>[' + chars + '])(?=[a-h1-8]?[:x*]?[a-h][1-8]\\b)'), # regular or capture (Le4, Tf:e4)
                    re.compile('\\b(?<=[a-h][18]=)(?P<code>[' + chars + '])\\b'), # promotion (e8=D)
                    re.compile('\\b(?P<code>[' + chars + '])(?=[a-h1-8]?\~)\\b') # random (D~, Te~, T4~)
                    ]

        def translate():
            text = self.toPlainText()
            for pattern in patterns:
                text = pattern.sub(lambda m: "KQRBS"[chars.index(m.group('code'))], text)
            self.setText(text)

        return translate

class SolutionView(QtWidgets.QWidget):

    def __init__(self):
        super(SolutionView, self).__init__()
        grid = QtWidgets.QGridLayout()
        self.solution = SolutionPlainTextEdit()
        self.solutionLabel = QtWidgets.QLabel(Lang.value('SS_Solution'))
        self.keywords = KeywordsInputWidget()
        self.keywordsLabel = QtWidgets.QLabel(Lang.value('SS_Keywords'))
        self.comments = PlainTextEdit()
        self.commentsLabel = QtWidgets.QLabel(Lang.value('SS_Comments'))

        grid.addWidget(self.solutionLabel, 0, 0)
        grid.addWidget(self.solution, 1, 0, 3, 1)
        grid.addWidget(self.keywordsLabel, 0, 1)
        grid.addWidget(self.keywords, 1, 1)
        grid.addWidget(self.commentsLabel, 2, 1)
        grid.addWidget(self.comments, 3, 1)

        self.setLayout(grid)

        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)

        self.solution.textChanged.connect(self.onChanged)
        self.keywords.textChanged.connect(self.onChanged)
        self.comments.textChanged.connect(self.onChanged)

        self.skipModelChanged = False

    def onChanged(self):
        if self.skipModelChanged:
            return
        Mainframe.model.cur()['solution'] = str(
            self.solution.toPlainText()).strip()
        Mainframe.model.cur()['keywords'] = [x.strip() for x in str(
            self.keywords.toPlainText()).split("\n") if x.strip() != '']
        Mainframe.model.cur()['comments'] = [x.strip() for x in str(
            self.comments.toPlainText()).split("\n\n") if x.strip() != '']

        for k in ['solution']:
            if Mainframe.model.cur()[k] == '':
                del Mainframe.model.cur()[k]
        for k in ['keywords', 'comments']:
            if len(Mainframe.model.cur()[k]) == 0:
                del Mainframe.model.cur()[k]

        self.skipModelChanged = True
        Mainframe.model.markDirty()
        Mainframe.sigWrapper.sigModelChanged.emit()
        self.skipModelChanged = False

    def onModelChanged(self):
        if self.skipModelChanged:
            return

        self.skipModelChanged = True

        if 'solution' in Mainframe.model.cur():
            self.solution.setText(Mainframe.model.cur()['solution'])
        else:
            self.solution.setText("")
        if 'keywords' in Mainframe.model.cur():
            self.keywords.setText("\n".join(Mainframe.model.cur()['keywords']))
        else:
            self.keywords.setText("")
        if 'comments' in Mainframe.model.cur():
            self.comments.setText(
                "\n\n".join(
                    Mainframe.model.cur()['comments']))
        else:
            self.comments.setText("")

        self.skipModelChanged = False

    def onLangChanged(self):
        self.solutionLabel.setText(Lang.value('SS_Solution'))
        self.keywordsLabel.setText(Lang.value('SS_Keywords'))
        self.commentsLabel.setText(Lang.value('SS_Comments'))


class PopeyeInputWidget(PlainTextEdit):

    def __init__(self):
        super(PlainTextEdit, self).__init__()

    def setActions(self, actions):
        self.actions = actions

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        for k in ['start', 'stop', 'legalb', 'legalw', 'options', 'twins']:
            menu.addAction(self.actions[k])
        menu.exec_(e.globalPos())


class PopeyeView(QtWidgets.QSplitter):
    stipulations = [
        '',
        '#2',
        '#3',
        '#4',
        'h#2',
        'h#3',
        'h#',
        's#2',
        's#',
        'hs#',
        'Ser-h#']

    def makeListLegal(self, color):
        def callable():
            entry = copy.deepcopy(Mainframe.model.cur())

            entry['stipulation'] = '~1'
            if 'twins' in entry:
                del entry['twins']
            if 'options' not in entry:
                entry['options'] = []
            entry['options'] = [
                x for x in entry['options'] if x not in [
                    'SetPlay', 'WhiteToPlay', 'Duplex', 'HalfDuplex']]
            if 'black' == color:
                entry['options'].append('HalfDuplex')

            input = yacpdb.legacy.popeye.create_input(
                entry,
                False,
                copy.deepcopy(Conf.popeye['sticky-options']),
                Mainframe.model.board.toPopeyePiecesClause(),
                model.FairyHelper.instance
            )
            self.runPopeyeInGui(input)

        return callable

    def setActions(self, actions):
        self.actions = actions
        self.setActionEnabled(True)
        self.input.setActions(actions)

    def createStipulationInput():
        comboBox = QtWidgets.QComboBox()
        comboBox.setEditable(True)
        comboBox.addItems(PopeyeView.stipulations)
        return comboBox

    createStipulationInput = staticmethod(createStipulationInput)

    def __init__(self):
        super(PopeyeView, self).__init__(QtCore.Qt.Horizontal)

        self.input = PopeyeInputWidget()
        self.output = PopeyeOutputWidget(self)
        self.output.setReadOnly(True)

        self.sstip = QtWidgets.QCheckBox(Lang.value('PS_SStipulation'))
        self.btnEdit = QtWidgets.QPushButton(Lang.value('PS_Edit'))
        self.btnEdit.clicked.connect(self.onEdit)
        w = QtWidgets.QWidget()

        row = 0
        grid = QtWidgets.QGridLayout()

        self.labelPopeye = QtWidgets.QLabel(Lang.value('TC_Popeye') + ':')
        grid.addWidget(self.labelPopeye, row, 0)
        row += 1

        self.inputPyPath = options.SelectFileWidget(Lang.value('TC_Popeye'), Conf.popeye['path'],
                                                    self.onPopeyePathChanged)
        grid.addWidget(self.inputPyPath, row, 0, 1, 2)
        row += 1

        self.labelMemory = QtWidgets.QLabel(Lang.value('PS_Hashtables') + ':')
        grid.addWidget(self.labelMemory, row, 0)
        self.inputMemory = QtWidgets.QLineEdit()
        self.inputMemory.setText(str(Conf.popeye['memory']))
        self.inputMemory.setValidator(QtGui.QIntValidator(1, 1000000))
        self.inputMemory.textChanged.connect(self.onMemoryChanged)
        grid.addWidget(self.inputMemory, row, 1)
        row += 1

        grid.addWidget(self.input, row, 0, 1, 2)
        row += 1

        self.labelStipulation = QtWidgets.QLabel(
            Lang.value('EP_Stipulation') + ':')
        grid.addWidget(self.labelStipulation, row, 0)
        self.labelIntended = QtWidgets.QLabel(
            Lang.value('EP_Intended_solutions') + ':')
        grid.addWidget(self.labelIntended, row, 1)
        row += 1

        self.inputStipulation = PopeyeView.createStipulationInput()
        grid.addWidget(self.inputStipulation, row, 0)
        self.inputIntended = QtWidgets.QLineEdit()
        grid.addWidget(self.inputIntended, row, 1)
        row += 1

        self.labelNonStandardStipulation = QtWidgets.QLabel()
        grid.addWidget(self.labelNonStandardStipulation, row, 0, 1, 2)
        row += 1
        self.inputNonStandardStipulation = QtWidgets.QLineEdit()
        grid.addWidget(self.inputNonStandardStipulation, row, 0, 1, 2)
        row += 1

        grid.addWidget(self.btnEdit, row, 0)
        row += 1

        # stretcher
        grid.addWidget(QtWidgets.QWidget(), row, 2)
        grid.setRowStretch(row, 1)
        grid.setColumnStretch(2, 1)

        w.setLayout(grid)
        self.addWidget(self.output)
        self.addWidget(w)
        self.setStretchFactor(0, 1)

        self.reset()

        self.sstip.stateChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)

        self.inputIntended.textChanged.connect(self.onChanged)
        self.inputStipulation.editTextChanged.connect(self.onChanged)
        self.inputNonStandardStipulation.textChanged.connect(self.onChanged)

        self.skipModelChanged = False
        self.onLangChanged()

    def onChanged(self):
        if self.skipModelChanged:
            return
        Mainframe.model.cur()['stipulation'] = self.inputStipulation.currentText().strip()
        Mainframe.model.cur()['intended-solutions'] = self.inputIntended.text().strip()
        Mainframe.model.cur()['non-standard-stipulation'] = self.inputNonStandardStipulation.text().strip()
        for k in ['stipulation', 'intended-solutions', 'non-standard-stipulation']:
            if Mainframe.model.cur()[k] == '':
                del Mainframe.model.cur()[k]
        self.skipModelChanged = True
        Mainframe.model.markDirty()
        Mainframe.sigWrapper.sigModelChanged.emit()
        self.skipModelChanged = False

    def onMemoryChanged(self):
        try:
            Conf.popeye['memory'] = model.myint(str(self.inputMemory.text()))
        except:
            pass

    def onPopeyePathChanged(self, newPath):
        Conf.popeye['path'] = newPath

    def onOptions(self):
        entry_options = []
        if 'options' in Mainframe.model.cur():
            entry_options = Mainframe.model.cur()['options']
        dialog = options.OptionsDialog(model.FairyHelper.instance.options, sorted(
            model.FairyHelper.instance.conditions), 14, 3, entry_options, Lang)
        if (dialog.exec_()):
            Mainframe.model.cur()['options'] = dialog.getOptions()
            self.skipModelChanged = True
            Mainframe.model.markDirty()
            Mainframe.sigWrapper.sigModelChanged.emit()
            self.skipModelChanged = False

    def onTwins(self):
        twins = {}
        if 'twins' in Mainframe.model.cur():
            twins = Mainframe.model.cur()['twins']
        dialog = options.TwinsDialog(Mainframe.model.twinsAsText(), Lang)
        if (dialog.exec_()):
            new_twins = dialog.getTwins()
            if len(new_twins):
                Mainframe.model.cur()['twins'] = new_twins
            elif 'twins' in Mainframe.model.cur():
                del Mainframe.model.cur()['twins']
            self.skipModelChanged = True
            Mainframe.model.markDirty()
            Mainframe.sigWrapper.sigModelChanged.emit()
            self.skipModelChanged = False

    def onTchSettings(self):
        pass

    def onEdit(self):
        if self.raw_mode:
            lines = self.raw_output.strip().split("\n")
            if len(lines) < 2:
                return
            Mainframe.model.cur()['solution'] = PopeyeView.trimIndented("\n".join(lines[1:-2]))
        else:
            Mainframe.model.cur()['solution'] = self.solutionOutput.solution

        Mainframe.model.markDirty()
        Mainframe.sigWrapper.sigModelChanged.emit()
        Mainframe.sigWrapper.sigFocusOnSolution.emit()

    def kill_process_tree(self, pid):
        try:
            parent = psutil.Process(pid)
            children = parent.children(recursive=True)
            parent.terminate()
            parent.wait(timeout=5)
            for child in children:
                child.terminate()
            gone, alive = psutil.wait_procs(children, timeout=5)
            for child in alive:
                child.kill()
        except psutil.NoSuchProcess:
            pass

    def stopPopeye(self):
        self.stop_requested = True
        self.kill_process_tree(self.process.processId())
        self.output.insertPlainText("\n" + Lang.value('MSG_Terminated'))

    def reset(self, clear_output=True):
        self.stop_requested = False
        if clear_output:
            self.output.setText("")
        self.raw_output = ''
        self.raw_mode = True
        self.compact_possible = False
        self.solutionOutput = None
        self.current_index = Mainframe.model.current

    def toggleCompact(self):
        self.raw_mode = not self.raw_mode
        self.output.setText([self.solutionOutput.solution,
                             self.raw_output][self.raw_mode])

    def logPopeyeCommunication(self, text):
        try:
            file = getattr(self, 'runConfiguration', Conf.popeye)['comlog']
            if file:
                with open(file, "a") as f:
                    f.write(text)
        except (KeyError, IOError):
            pass

    def runPopeyeInGui(self, input):
        self.runConfiguration = copy.deepcopy(Conf.popeye)
        self.setActionEnabled(False)

        self.reset()
        self.entry_copy = copy.deepcopy(Mainframe.model.cur())

        Mainframe.sigWrapper.sigFocusOnPopeye.emit()

        # writing input to temporary file
        handle, self.temp_filename = tempfile.mkstemp()
        os.write(handle, input.encode('utf8'))
        os.close(handle)

        self.logPopeyeCommunication(input + os.linesep)

        self.process = QtCore.QProcess()
        self.process.readyReadStandardOutput.connect(self.onOut)
        self.process.readyReadStandardError.connect(self.onError)
        self.process.finished.connect(self.onFinished)
        # self.process.closeWriteChannel()
        py_exe = Conf.popeye['path']
        params = ['-maxmem', str(Conf.popeye['memory']) + 'M']
        params.append(self.temp_filename)
        # print py_exe, params
        self.process.error.connect(self.onFailed)
        self.process.start(py_exe, params)

    def startPopeye(self):
        self.runPopeyeInGui(str(self.input.toPlainText()))

    def onFailed(self):
        try:
            os.unlink(self.temp_filename)
        except:
            pass
        self.setActionEnabled(True)
        if not self.stop_requested:
            msgBox(Lang.value('MSG_Popeye_failed') % self.runConfiguration['path'])

    def onOut(self):
        data = bytes(self.process.readAllStandardOutput()).decode("utf8")
        self.logPopeyeCommunication(data)
        self.raw_output += data
        self.output.append(data)
        if len(self.raw_output) > int(self.runConfiguration['stop-max-bytes']):
            self.stopPopeye()

    def onError(self):
        response = str(self.process.readAllStandardError(), encoding="utf8")
        self.logPopeyeCommunication(response)
        self.output.setTextColor(QtGui.QColor(255, 0, 0))
        self.output.append(response)
        self.output.setTextColor(QtGui.QColor(0, 0, 0))

    def onFinished(self):
        try:
            os.unlink(self.temp_filename)
        except:
            pass
        self.setActionEnabled(True)

        if Conf.value('auto-compactify'):
            self.onCompact()

        try:
            self.compact_possible = True
        except (yacpdb.legacy.popeye.ParseError, yacpdb.legacy.chess.UnsupportedError) as e:
            self.compact_possible = False

    def setActionEnabled(self, status):
        self.actions['stop'].setEnabled(not status)
        self.actions['start'].setEnabled(status)
        self.actions['legalb'].setEnabled(status)
        self.actions['legalw'].setEnabled(status)

    def areActionsEnabled(self) -> bool:
        return self.actions['start'].isEnabled()

    def setLegacyNotation(self, notation):
        legacy_notation = {}
        notations = Conf.value('notations')
        for a, b in zip(notations['en'], notations[notation]):
            legacy_notation[a] = b
        yacpdb.legacy.chess.NOTATION = legacy_notation

    def onCompact(self):
        try:
            self.setLegacyNotation(Conf.value('default-notation'))
            self.solution = yacpdb.legacy.popeye.parse_output(
                self.entry_copy, self.raw_output)
            self.solutionOutput = yacpdb.legacy.chess.SolutionOutput(False)
            b = yacpdb.legacy.chess.Board()
            b.from_algebraic(self.entry_copy['algebraic'])
            self.solutionOutput.create_output(self.solution, b)
            self.solutionOutput.solution = PopeyeView.trimIndented(self.solutionOutput.solution)
            self.toggleCompact()
        except (yacpdb.legacy.popeye.ParseError, yacpdb.legacy.chess.UnsupportedError) as e:
            msgBox(Lang.value('MSG_Not_supported') % str(e))
            self.compact_possible = False

    def trimIndented(text):

        def countLeadingSpaces(line):
            r = 0
            for c in line:
                if c != " ":
                    return r
                r += 1
            return len(line)

        lines, minIndent = text.splitlines(False), 1024
        for line in lines:
            if line.strip() == "":
                continue
            ls = countLeadingSpaces(line)
            if ls < minIndent:
                minIndent = ls

        return ("\n".join([line[minIndent:] if line.strip() != "" else "" for line in lines])).strip()

    trimIndented = staticmethod(trimIndented)

    def generatedInput(self, sticky_options=None):
        return yacpdb.legacy.popeye.create_input(
            Mainframe.model.cur(), self.sstip.isChecked(),
            copy.deepcopy(Conf.popeye['sticky-options'] if sticky_options is None else sticky_options),
            Mainframe.model.board.toPopeyePiecesClause(), model.FairyHelper.instance)

    def onModelChanged(self):
        self.input.setText(self.generatedInput())
        if self.skipModelChanged:
            return

        if self.current_index != Mainframe.model.current:
            self.reset(Conf.value("clear-popeye-output-on-entry-change"))

        self.skipModelChanged = True

        if 'stipulation' in Mainframe.model.cur():
            stipulation = Mainframe.model.cur()['stipulation']
            if stipulation in PopeyeView.stipulations:
                self.inputStipulation.setCurrentIndex(
                    PopeyeView.stipulations.index(stipulation))
            self.inputStipulation.setEditText(stipulation)
        else:
            self.inputStipulation.setCurrentIndex(0)

        if 'intended-solutions' in Mainframe.model.cur():
            self.inputIntended.setText(
                str(Mainframe.model.cur()['intended-solutions']))
        else:
            self.inputIntended.setText("")

        self.inputNonStandardStipulation.setText(
            Mainframe.model.cur().get('non-standard-stipulation', ''))

        self.skipModelChanged = False

    def onLangChanged(self):
        self.labelPopeye.setText(Lang.value('TC_Popeye') + ':')
        self.labelMemory.setText(Lang.value('PS_Hashtables') + ':')
        self.labelStipulation.setText(Lang.value('EP_Stipulation') + ':')
        self.labelNonStandardStipulation.setText(Lang.value('EP_Non_standard_stipulation') + ':')
        self.inputNonStandardStipulation.setToolTip(Lang.value('EE_Non_standard_stipulation_memo'))
        self.labelIntended.setText(Lang.value('EP_Intended_solutions') + ':')
        self.btnEdit.setText(Lang.value('PS_Edit'))

    def createChangeNotationCallable(self, notation):
        def callable():
            self.solutionOutput = yacpdb.legacy.chess.SolutionOutput(False)
            self.setLegacyNotation(notation)
            b = yacpdb.legacy.chess.Board()
            b.from_algebraic(self.entry_copy['algebraic'])
            self.solutionOutput.create_output(self.solution, b)
            self.output.setText(self.solutionOutput.solution)

        return callable

    def removeFairyConditions(self):
        if 'options' not in Mainframe.model.cur():
            return
        opts = Mainframe.model.cur()['options']
        count = len(opts)
        opts = list(filter(model.FairyHelper.instance.is_popeye_option, opts))
        if count != len(opts):
            Mainframe.model.cur()['options'] = opts
            Mainframe.model.is_dirty = True
            Mainframe.sigWrapper.sigModelChanged.emit()


class PublishingView(QtWidgets.QSplitter):

    def loadFontInfo(self, filename):
        fontinfo = {}
        for entry in [x.strip().split("\t") for x in read_resource_file(filename)]:
            fontinfo[entry[0]] = {'postfix': entry[1], 'chars': [
                chr(int(entry[2])), chr(int(entry[3]))]}
        return fontinfo

    def __init__(self):
        super(PublishingView, self).__init__(QtCore.Qt.Horizontal)

        f = open(get_write_dir() + '/conf/chessfonts.yaml', 'r')
        self.config = yaml.safe_load(f)
        f.close()
        for family in self.config['diagram-fonts']:
            self.config['config'][family]['fontinfo'] = self.loadFontInfo(
                self.config['config'][family]['glyphs-tab'])

        self.richText = QtWidgets.QTextEdit()
        self.richText.setReadOnly(True)

        w = QtWidgets.QWidget()
        vbox = QtWidgets.QVBoxLayout()

        self.labelDiaFont = QtWidgets.QLabel()
        vbox.addWidget(self.labelDiaFont)
        self.diaFontSelect = QtWidgets.QComboBox()
        self.diaFontSelect.addItems(
            [self.config['config'][x]['display-name'] for x in self.config['diagram-fonts']])
        self.diaFontSelect.setCurrentIndex(
            self.config['diagram-fonts'].index(self.config['defaults']['diagram']))
        vbox.addWidget(self.diaFontSelect)
        self.labelSolFont = QtWidgets.QLabel()
        vbox.addWidget(self.labelSolFont)
        self.solFontSelect = QtWidgets.QComboBox()
        self.solFontSelect.addItems(
            [self.config['config'][x]['display-name'] for x in self.config['inline-fonts']])
        self.solFontSelect.setCurrentIndex(
            self.config['inline-fonts'].index(self.config['defaults']['inline']))
        vbox.addWidget(self.solFontSelect)
        self.checkboxEdgeLabels = QtWidgets.QCheckBox()
        vbox.addWidget(self.checkboxEdgeLabels)
        self.labelMemo = QtWidgets.QLabel()
        vbox.addWidget(self.labelMemo)
        vbox.addStretch(1)

        w.setLayout(vbox)
        self.addWidget(self.richText)
        self.addWidget(w)
        self.setStretchFactor(0, 1)

        self.diaFontSelect.currentIndexChanged.connect(self.onModelChanged)
        self.solFontSelect.currentIndexChanged.connect(self.onModelChanged)
        self.checkboxEdgeLabels.stateChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)
        Mainframe.sigWrapper.sigLangChanged.connect(self.onLangChanged)

        self.onLangChanged()

    def settings(self):
        return {
            'lang': Lang,
            'conf': Conf,
            'inline_font': self.config['config'][self.config['inline-fonts'][self.solFontSelect.currentIndex()]],
            'diagram_font': self.config['config'][self.config['diagram-fonts'][self.diaFontSelect.currentIndex()]]
        }

    def onModelChanged(self):
        self.richText.setText("")
        self.richText.setFontPointSize(12)
        settings = self.settings()
        can_show_labels = "edge-labels" in settings["diagram_font"]
        self.checkboxEdgeLabels.setVisible(can_show_labels)
        self.richText.insertHtml(exporters.html.render(
            Mainframe.model.cur(), settings, can_show_labels and self.checkboxEdgeLabels.isChecked()))

    def onLangChanged(self):
        self.labelDiaFont.setText(Lang.value('PU_Diagram_font') + ':')
        self.labelSolFont.setText(Lang.value('PU_Inline_font') + ':')
        self.checkboxEdgeLabels.setText(Lang.value('PU_Edge_labels'))
        self.labelMemo.setText(Lang.value('PU_Memo'))
        self.onModelChanged()


class PopeyeOutputWidget(QtWidgets.QTextEdit):

    def __init__(self, parentView):
        self.parentView = parentView
        super(PopeyeOutputWidget, self).__init__()

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        if self.parentView.compact_possible:
            menu.addSeparator()
            if self.parentView.solutionOutput is None:
                menu.addAction(
                    Lang.value('PS_Compact'),
                    self.parentView.onCompact)
            else:
                submenu = menu.addMenu(Lang.value('PS_Notation'))
                submenu.addAction(
                    Lang.value('PS_Original_output'),
                    self.parentView.toggleCompact)
                notations = Conf.value('notations')
                for notation in list(notations.keys()):
                    submenu.addAction(
                        ''.join(
                            notations[notation]),
                        self.parentView.createChangeNotationCallable(notation))
        menu.exec_(e.globalPos())


def msgBox(msg):
    box = QtWidgets.QMessageBox()
    box.setText(msg)
    box.setWindowIcon(QtGui.QIcon(QtGui.QPixmap(':/icons/information.svg')))
    box.exec_()


class YamlView(QtWidgets.QTextEdit):

    def __init__(self):
        super(YamlView, self).__init__()
        self.setReadOnly(True)
        Mainframe.sigWrapper.sigModelChanged.connect(self.onModelChanged)

    def onModelChanged(self):
        self.setPlainText(
            yaml.dump(
                Mainframe.model.cur(),
                encoding=None,
                allow_unicode=True))

    def contextMenuEvent(self, e):
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        menu.addAction(Lang.value('MI_Validate_YACPDB'), self.onValidate)
        menu.exec_(e.globalPos())

    def onValidate(self):
        try:
            r = requests.post(Conf.value('yacpdb')['home'] + 'json.php', verify=False,
                              data={'checkedit': 1,
                                    'id': -1,
                                    'yamlText': self.toPlainText(),
                                    'readonly': 1})
            if r.status_code != 200:
                message = "HTTP error " + str(r.status_code)
            elif r.json()['success']:
                message = "Success"
            else:
                message = "Errors:<ul>" + "".join(["<li>" + err + "</li>" for err in r.json()['errors']]) + "</ul>"
        except requests.exceptions.RequestException as ex:
            message = str(ex)
        msgBox(message)

class DemoFrame(QtWidgets.QWidget):

    def __init__(self):
        super(DemoFrame, self).__init__()
        self.initLayout()
        self.initFrame()
        self.showFullScreen()

    def initLayout(self):
        # left pane
        widgetLeftPane = QtWidgets.QWidget()
        vboxLeftPane = QtWidgets.QVBoxLayout()
        vboxLeftPane.setSpacing(0)
        vboxLeftPane.setContentsMargins(0, 0, 0, 0)
        self.fenView = FenView(self)
        self.boardView = BoardView(self)

        vboxLeftPane.addWidget(self.fenView)
        vboxLeftPane.addWidget(self.boardView)
        widgetLeftPane.setLayout(vboxLeftPane)

        # right pane
        vboxRightPane = QtWidgets.QVBoxLayout()
        self.chessBox = ChessBox()
        vboxRightPane.addWidget(self.chessBox)
        self.toolbar = DemoBoardToolbar()
        vboxRightPane.addWidget(self.toolbar)
        widgetRightPane = QtWidgets.QWidget()
        widgetRightPane.setLayout(vboxRightPane)

        # putting panes together
        hbox = QtWidgets.QHBoxLayout()
        hbox.addWidget(widgetLeftPane)
        hbox.addWidget(widgetRightPane)

        self.setLayout(hbox)

    def initFrame(self):
        self.setWindowIcon(QtGui.QIcon(':/icons/olive.svg'))
        self.setWindowTitle("Demo board")

    def factoryDraggableLabel(self, id):
        return DraggableLabelWithHoverEffect(id)


class DemoBoardToolbar(QtWidgets.QWidget):

    def __init__(self):
        super(DemoBoardToolbar, self).__init__()

        hl = QtWidgets.QHBoxLayout()
        self.setLayout(hl)

        btnClear = QtWidgets.QPushButton(Lang.value('MI_Clear'))
        btnClear.clicked.connect(self.onClear)
        hl.addWidget(btnClear)

        btnPrev = QtWidgets.QPushButton("<<<")
        btnPrev.clicked.connect(self.onPrev)
        hl.addWidget(btnPrev)

        btnNext = QtWidgets.QPushButton(">>>")
        btnNext.clicked.connect(self.onNext)
        hl.addWidget(btnNext)

        btnClose = QtWidgets.QPushButton(Lang.value('MI_Exit'))
        btnClose.clicked.connect(self.onClose)
        hl.addWidget(btnClose)
        self.exitAction = QtWidgets.QAction("close", btnClose)
        self.exitAction.setShortcut('F5')
        self.exitAction.setShortcutContext(QtCore.Qt.WindowShortcut)
        self.exitAction.triggered.connect(self.onClose)

    def onClear(self):
        Mainframe.model.board.clear()
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onNext(self):
        c = len(Mainframe.model.entries)
        Mainframe.model.setNewCurrent((Mainframe.model.current + 1) % c)
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onPrev(self):
        c = len(Mainframe.model.entries)
        Mainframe.model.setNewCurrent((Mainframe.model.current + c - 1) % c)
        Mainframe.sigWrapper.sigModelChanged.emit()

    def onClose(self):
        Mainframe.sigWrapper.sigDemoModeExit.emit()
