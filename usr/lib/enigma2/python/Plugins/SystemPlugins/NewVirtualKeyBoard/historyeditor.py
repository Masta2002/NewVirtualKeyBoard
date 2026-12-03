#!/usr/bin/python
# -*- coding: utf-8 -*-

# Stand-alone search history editor: delete / rename / add entries, sort
# A-Z / Z-A, manual reordering (GREEN) and a T9 jump on the number keys.
# Reachable from the settings screen (setup.py), next to "Clear search
# history". All file I/O goes through SearchHistory (suggestions.py) - this
# screen only ever holds and rearranges the in-memory list, then writes it
# back as a whole on SAVE.

from enigma import gRGB
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Screens.ChoiceBox import ChoiceBox
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Tools.NumericalTextInput import NumericalTextInput

from Plugins.SystemPlugins.NewVirtualKeyBoard import _
from Plugins.SystemPlugins.NewVirtualKeyBoard.suggestions import SearchHistory
from Plugins.SystemPlugins.NewVirtualKeyBoard.tools import (byTier, findT9JumpIndex, getReorderOnReuseEnabled,
    isFHD, pluginPath, scaleSkin, setReorderOnReuseEnabled, trace_error)
# local-looking but a plain module import (no cycle: VirtualKeyBoard.py never
# imports this file) - toNative for PY2 byte-string safety, TextList to reuse
# the exact same one-text-per-row list the keyboard's own history panel uses,
# HelpScreen/NewVirtualKeyBoard to reuse the keyboard's own help popup and
# text entry screen instead of building new ones
from Plugins.SystemPlugins.NewVirtualKeyBoard.VirtualKeyBoard import HelpScreen, NewVirtualKeyBoard, TextList, toNative


class PlainTextInput(NewVirtualKeyBoard):
    # text entry for renaming / adding a history entry - NewVirtualKeyBoard's
    # own save() also adds the typed text to the real search history and
    # overwrites "remember last search" on every Enter (it's the system's
    # generic keyboard, used everywhere), which must not happen just because
    # an entry is being edited here; this is the override point its own
    # docstring already names for exactly this ("subclasses ... override it")
    def save(self):
        try:
            text = self['text'].getText()
        except Exception:
            text = ''
        self.close(text)


class SearchHistoryEditor(Screen):

    def __prepareSkin(self):
        suffix = byTier('', '_wqhd', '_sd')
        icons = [pluginPath('images', 'key_%s%s.png' % (colour, suffix)) for colour in ('red', 'green', 'yellow', 'blue')]
        if isFHD():
            width, height = 1000, 862
            titleH, titleFont = 56, 34
            listY, listH = 60, 650
            statusY, statusH, statusFont = 714, 60, 22
            buttonY, icon, labelOffset, labelW, labelH, labelFont = 786, 38, 42, 200, 64, 24
            buttonX = (12, 260, 508, 756)
        else:
            width, height = 660, 570
            titleH, titleFont = 36, 22
            listY, listH = 40, 430
            statusY, statusH, statusFont = 474, 42, 16
            buttonY, icon, labelOffset, labelW, labelH, labelFont = 522, 25, 28, 132, 44, 16
            buttonX = (6, 170, 334, 498)
        # status line and button labels are two lines high: long translations wrap
        out = ['<screen name="NVKSearchHistoryEditor" position="center,center" size="%d,%d" backgroundColor="#16000000" transparent="0" title="Search history" flags="wfNoBorder">' % (width, height)]
        out.append('<widget source="Title" render="Label" position="0,0" size="%d,%d" font="Regular;%d" halign="center" valign="center" foregroundColor="#ffffff" backgroundColor="#3f434f" transparent="0" />' % (width, titleH, titleFont))
        out.append('<widget name="list" position="0,%d" size="%d,%d" backgroundColor="#3f4450" transparent="0" scrollbarMode="showOnDemand" enableWrapAround="1" />' % (listY, width, listH))
        out.append('<widget name="status" zPosition="2" position="0,%d" size="%d,%d" transparent="0" font="Regular;%d" valign="center" halign="center" foregroundColor="#ffffff" backgroundColor="#0f64b2" />' % (statusY, width, statusH, statusFont))
        for x, colour, pixmap in zip(buttonX, ('red', 'green', 'yellow', 'blue'), icons):
            out.append('<widget name="key_%s_icon" position="%d,%d" size="%d,%d" pixmap="%s" zPosition="3" transparent="1" alphatest="blend" />' % (colour, x, buttonY + (labelH - icon) // 2, icon, icon, pixmap))
            out.append('<widget name="key_%s" position="%d,%d" size="%d,%d" zPosition="4" halign="left" valign="center" font="Regular;%d" transparent="1" foregroundColor="#ffffff" backgroundColor="#16000000" />' % (colour, x + labelOffset, buttonY, labelW, labelH, labelFont))
        out.append('</screen>')
        return scaleSkin('\n'.join(out))

    def __init__(self, session, historyFile=None, keyboard=None):
        # keyboard: the running NewVirtualKeyBoard this was opened from
        # (setup.py), so its own history panel can be refreshed once this
        # editor closes; None when opened standalone (e.g. from a shortcut)
        self.skin = self.__prepareSkin()
        Screen.__init__(self, session)
        # own name: skins (MetrixHD) style E2iPlayer's "SearchHistoryEditor"
        self.skinName = 'NVKSearchHistoryEditor'
        self.keyboard = keyboard

        self.history = SearchHistory(historyFile)
        self.entries = list(self.history.entries())
        self.sortMode = 0          # 0 unsorted (as loaded), 1 A-Z, 2 Z-A, 3 manual
        self.dirty = False
        self.numberInput = NumericalTextInput()
        self.reorderOnReuse = getReorderOnReuseEnabled(self.history.path)
        self.manualReorderMode = False
        self.manualReorderItemPicked = False

        self.IDS_ENABLE_REORDERING = _("Enable reordering")
        self.IDS_DISABLE_REORDERING = _("Disable reordering")

        self['status'] = Label('')
        self['key_red'] = Label(_("Delete"))
        self['key_green'] = Label(self.IDS_ENABLE_REORDERING)
        self['key_yellow'] = Label(_("Save"))
        self['key_blue'] = Label(_("Rename"))
        for colour in ('red', 'green', 'yellow', 'blue'):
            self['key_%s_icon' % colour] = Pixmap()
        self['list'] = TextList()

        actions = {
            'ok': self.keyOK,
            'back': self.keyExit,
            'cancel': self.keyExit,
            'red': self.keyDelete,
            'green': self.keyToggleManualSort,
            'yellow': self.keySave,
            'blue': self.keyRename,
            'up': self.keyUp,
            'down': self.keyDown,
            'menu': self.keyMenu,
            # NVKActions (this plugin's own keymap.xml): KEY_INFO/KEY_HELP ->
            # vk_help - not every image has a generic 'info' action in the
            # contexts used here (VTi), same reasoning as the keyboard itself
            'vk_help': self.keyHelp,
        }
        for digit in '123456789':
            actions[digit] = self.makeNumberJump(digit)
        self['actions'] = ActionMap(['OkCancelActions', 'WizardActions', 'ColorActions', 'NumberActions', 'MenuActions', 'NVKActions'], actions, -2)
        self.onLayoutFinish.append(self.onStart)

    # ---- setup -------------------------------------------------------------------

    def onStart(self):
        self.setTitle(_("Edit search history"))
        self.refreshList(0)

    def makeNumberJump(self, digit):
        return lambda: self.keyNumberJump(digit)

    def safeSetText(self, widget, value):
        try:
            widget.setText(toNative(value))
        except Exception:
            trace_error()

    def getCurrentIndex(self):
        try:
            idx = self['list'].getCurrentIndex()
            if idx is None or idx < 0 or idx >= len(self.entries):
                return None
            return idx
        except Exception:
            trace_error()
            return None

    def refreshList(self, selectedIndex=None, updateStatusText=True):
        self['list'].setList([(toNative(entry),) for entry in self.entries])
        if selectedIndex is not None and self.entries:
            selectedIndex = max(0, min(selectedIndex, len(self.entries) - 1))
            self['list'].moveToIndex(selectedIndex)
        if updateStatusText:
            self.updateStatus()

    def updateStatus(self):
        modes = {0: _("unsorted"), 1: _("A-Z"), 2: _("Z-A"), 3: _("manual")}
        state = _("changed") if self.dirty else _("saved")
        reuseMode = _("to top") if self.reorderOnReuse else _("fixed")
        text = _("Entries: %d | Sort: %s | Status: %s | Reuse jumps: %s") % (len(self.entries), modes.get(self.sortMode, '?'), state, reuseMode)
        self.safeSetText(self['status'], text)

    def showCarryingStatus(self, idx):
        self.safeSetText(self['status'], _("Carrying: %s | UP/DOWN=Move, OK=Drop") % self.entries[idx])

    def openInfoMessage(self, text, msgType=MessageBox.TYPE_INFO, timeout=4, callback=None):
        try:
            if callback:
                self.session.openWithCallback(callback, MessageBox, toNative(text), type=msgType, timeout=timeout)
            else:
                self.session.open(MessageBox, toNative(text), type=msgType, timeout=timeout)
        except Exception:
            trace_error()
            if callback:
                callback()

    def removeDuplicates(self):
        clean = []
        known = set()
        removed = 0
        for entry in self.entries:
            entry = (entry or '').strip()
            key = entry.lower()
            if not entry or key in known:
                removed += 1
                continue
            known.add(key)
            clean.append(entry)
        if removed:
            self.entries = clean
            self.dirty = True
        return removed

    # ---- moving / navigation ------------------------------------------------------

    def keyUp(self):
        self.moveCursor(-1)

    def keyDown(self):
        self.moveCursor(1)

    def moveCursor(self, step):
        if not self.entries:
            return
        if self.manualReorderMode and self.manualReorderItemPicked:
            idx = self.getCurrentIndex()
            if idx is None:
                return
            newIdx = (idx + step) % len(self.entries)
            if newIdx == idx:
                return
            self.entries[idx], self.entries[newIdx] = self.entries[newIdx], self.entries[idx]
            self.dirty = True
            self.refreshList(newIdx, updateStatusText=False)
            self.showCarryingStatus(newIdx)
        else:
            self['list'].moveSelection(step)

    def keyNumberJump(self, digit):
        if self.manualReorderMode or not self.entries:
            return
        letter = self.numberInput.getKey(int(digit))
        if not letter:
            return
        currentIdx = self.getCurrentIndex()
        idx = findT9JumpIndex(len(self.entries), currentIdx, letter, lambda i: self.entries[i])
        if idx >= 0:
            self['list'].moveToIndex(idx)

    def keyOK(self):
        if self.manualReorderMode:
            self.keyManualPickOrDrop()
        else:
            self.keyRename()

    # ---- manual reordering (GREEN) -------------------------------------------------

    def keyToggleManualSort(self):
        if self.manualReorderMode:
            self.keyStopManualSort()
        else:
            self.keyStartManualSort()

    def keyStartManualSort(self):
        removed = self.removeDuplicates()
        fixed = self.fixOrderAfterSort()
        self.manualReorderMode = True
        self.manualReorderItemPicked = False
        self.sortMode = 3
        self.refreshList(self.getCurrentIndex())
        self.safeSetText(self['key_green'], self.IDS_DISABLE_REORDERING)
        self.notifyAfterSort(removed, fixed)

    def keyStopManualSort(self):
        self.manualReorderMode = False
        self.manualReorderItemPicked = False
        self.setCarryColor(False)
        self.safeSetText(self['key_green'], self.IDS_ENABLE_REORDERING)
        self.updateStatus()

    def keyManualPickOrDrop(self):
        idx = self.getCurrentIndex()
        if idx is None:
            return
        self.manualReorderItemPicked = not self.manualReorderItemPicked
        self.setCarryColor(self.manualReorderItemPicked)
        if self.manualReorderItemPicked:
            self.showCarryingStatus(idx)
        else:
            self.dirty = True
            self.updateStatus()

    def setCarryColor(self, active):
        try:
            instance = self['list'].instance
            if instance is None:
                return
            idx = self.getCurrentIndex()
            instance.setForegroundColorSelected(gRGB(0xFF0505) if active else gRGB(0xFFFFFF))
            self.refreshList(idx, updateStatusText=False)
        except Exception:
            trace_error()

    # ---- sorting / MENU options -----------------------------------------------------

    def fixOrderAfterSort(self):
        # an explicit sort / manual reorder must not be undone by the next
        # unrelated search bumping a reused entry back to the top
        if self.reorderOnReuse:
            self.reorderOnReuse = False
            setReorderOnReuseEnabled(self.history.path, False)
            return True
        return False

    def notifyAfterSort(self, removed, fixed):
        parts = []
        if removed:
            parts.append(_("%d duplicate entries removed.") % removed)
        if fixed:
            parts.append(_("The order is now fixed - MENU lets you unfix it again."))
        if parts:
            self.openInfoMessage(' '.join(parts))

    def applySortMode(self, mode):
        try:
            currentIdx = self.getCurrentIndex() or 0
            fixed = False
            if mode == 1:
                removed = self.removeDuplicates()
                self.entries.sort(key=lambda entry: entry.lower())
                fixed = self.fixOrderAfterSort()
            elif mode == 2:
                removed = self.removeDuplicates()
                self.entries.sort(key=lambda entry: entry.lower(), reverse=True)
                fixed = self.fixOrderAfterSort()
            else:
                mode = 0
                self.entries = list(self.history.entries())
                removed = self.removeDuplicates()
            self.sortMode = mode
            self.dirty = (mode != 0) or bool(removed)
            self.refreshList(currentIdx)
            self.notifyAfterSort(removed, fixed)
        except Exception:
            trace_error()

    def keyResetSort(self):
        if self.manualReorderMode:
            return
        if self.dirty:
            self.session.openWithCallback(self.keyResetSortConfirmed, MessageBox, _("Revert to the saved order? Unsaved changes will be lost."), MessageBox.TYPE_YESNO, default=False)
            return
        self.applySortMode(0)

    def keyResetSortConfirmed(self, confirmed):
        if confirmed:
            self.applySortMode(0)

    def keyToggleReorderOnReuse(self):
        try:
            self.reorderOnReuse = not self.reorderOnReuse
            setReorderOnReuseEnabled(self.history.path, self.reorderOnReuse)
            self.updateStatus()
            if self.reorderOnReuse:
                msg = _("Reused entries move back to the top again.")
            else:
                msg = _("Order stays fixed - useful for browsing by letter jump.")
            self.openInfoMessage(msg)
        except Exception:
            trace_error()

    def keyMenu(self):
        if self.manualReorderMode:
            self.keyStopManualSort()
            return
        options = [
            (_("Add new entry"), 'ADD_NEW'),
            (_("Sort A-Z"), 'SORT_AZ'),
            (_("Sort Z-A"), 'SORT_ZA'),
            (_("Reset to saved order"), 'RESET_SORT'),
            (self.IDS_ENABLE_REORDERING, 'SORT_MANUAL'),
            (_("Fix order") if self.reorderOnReuse else _("Unfix order"), 'TOGGLE_REORDER'),
        ]
        self.session.openWithCallback(self.menuCallback, ChoiceBox, title=_("Search history - options"), list=options)

    def menuCallback(self, result):
        if result is None:
            return
        action = result[1]
        if action == 'ADD_NEW':
            self.keyAddNew()
        elif action == 'SORT_AZ':
            self.applySortMode(1)
        elif action == 'SORT_ZA':
            self.applySortMode(2)
        elif action == 'RESET_SORT':
            self.keyResetSort()
        elif action == 'SORT_MANUAL':
            self.keyStartManualSort()
        elif action == 'TOGGLE_REORDER':
            self.keyToggleReorderOnReuse()

    # ---- add / rename / delete -----------------------------------------------------

    def keyAddNew(self):
        self.session.openWithCallback(self.addDone, PlainTextInput, title=_("New entry"), text='')

    def addDone(self, newText=None):
        if newText is None:
            return
        newText = toNative(newText).strip()
        if not newText:
            self.openInfoMessage(_("Empty entries are not allowed."), MessageBox.TYPE_ERROR)
            return
        self.entries.insert(0, newText)
        removed = self.removeDuplicates()
        self.dirty = True
        self.refreshList(0)
        if removed:
            self.openInfoMessage(_("%d duplicate entry removed.") % removed)

    def keyRename(self):
        if self.manualReorderMode:
            self.keyManualPickOrDrop()
            return
        idx = self.getCurrentIndex()
        if idx is None:
            self.openInfoMessage(_("Please select an entry."))
            return
        self.session.openWithCallback(lambda newText=None: self.renameDone(idx, newText), PlainTextInput, title=_("Edit entry"), text=self.entries[idx])

    def renameDone(self, idx, newText):
        if newText is None:
            return
        newText = toNative(newText).strip()
        if not newText:
            self.openInfoMessage(_("Empty entries are not allowed."), MessageBox.TYPE_ERROR)
            return
        if 0 <= idx < len(self.entries):
            self.entries[idx] = newText
            removed = self.removeDuplicates()
            self.dirty = True
            self.refreshList(min(idx, max(0, len(self.entries) - 1)))
            if removed:
                self.openInfoMessage(_("%d duplicate entry removed.") % removed)

    def keyDelete(self):
        if self.manualReorderMode:
            return
        idx = self.getCurrentIndex()
        if idx is None:
            self.openInfoMessage(_("Please select an entry."))
            return
        message = _("Delete entry") + '\n' + toNative(self.entries[idx])
        self.session.openWithCallback(lambda ret=None: self.deleteConfirmed(ret, idx), MessageBox, message, type=MessageBox.TYPE_YESNO)

    def deleteConfirmed(self, ret, idx):
        if not ret or not (0 <= idx < len(self.entries)):
            return
        del self.entries[idx]
        self.dirty = True
        self.refreshList(idx)

    # ---- save / exit / help ---------------------------------------------------------

    def keySave(self, closeAfter=False):
        if self.manualReorderMode:
            return
        callback = self.closeAfterSave if closeAfter else None
        try:
            removed = self.removeDuplicates()
            self.history.replaceAll(self.entries)
            self.dirty = False
            self.refreshList(self.getCurrentIndex())
            if removed:
                self.openInfoMessage(_("Search history saved. %d duplicate entries removed.") % removed, callback=callback)
            else:
                self.openInfoMessage(_("Search history saved."), callback=callback)
        except Exception:
            trace_error()
            # not closeAfter's callback here - a failed save must not close
            # the editor as if it had succeeded
            self.openInfoMessage(_("Error while saving."), MessageBox.TYPE_ERROR)

    def closeAfterSave(self, ret=None):
        self.close(True)

    def keyExit(self):
        if self.manualReorderMode:
            self.keyStopManualSort()
            return
        if self.dirty:
            self.session.openWithCallback(self.exitConfirmed, MessageBox, _("There are unsaved changes. Save now?"), MessageBox.TYPE_YESNO)
        else:
            self.close(None)

    def exitConfirmed(self, ret):
        if ret:
            self.keySave(closeAfter=True)
        else:
            self.close(None)

    def keyHelp(self):
        rows = [
            (_("OK - Edit the selected entry (same as BLUE) - or drop it while manually reordering"), 'key_ok'),
            (_("Exit - Close the editor - or stop manual reordering if it's active"), 'key_exit'),
            (_("Red - Delete the selected entry"), 'key_red'),
            (_("Green - Enable / disable manual reordering"), 'key_green'),
            (_("Yellow - Save all changes to disk"), 'key_yellow'),
            (_("Blue - Edit the selected entry (same as OK)"), 'key_blue'),
            (_("Menu - Add new entry, sort A-Z/Z-A, reset, reordering, fix/unfix order"), 'key_menu'),
            (_("Info - Show this help"), 'key_info'),
            (_("0-9 - Jump to entries starting with that letter"), 'key_0-9'),
        ]
        self.session.open(HelpScreen, _("Help"), rows)
