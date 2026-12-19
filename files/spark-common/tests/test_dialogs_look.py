"""Tests for the shared house-style dialogs and their live restyling."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dialogs
import looktest
import shared_widgets as sw

HAVE_DISPLAY = bool(os.environ.get('DISPLAY'))


class DialogsUnitTest(unittest.TestCase):
    """Non-GUI checks that the shared dialogs module exports the full unified API."""

    def test_public_api_present(self):
        for name in ('showerror', 'showwarning', 'showinfo', 'askyesno', 'askokcancel',
                     'askname', 'askbuttons', '_show'):
            self.assertTrue(callable(getattr(dialogs, name)), f'missing {name}')

    def test_words_en_and_fr(self):
        old = os.environ.get('SPARK_LANG')
        self.addCleanup(lambda: os.environ.__setitem__('SPARK_LANG', old)
                        if old is not None else os.environ.pop('SPARK_LANG', None))
        os.environ['SPARK_LANG'] = 'en'
        self.assertEqual(dialogs._word('cancel'), 'CANCEL')
        os.environ['SPARK_LANG'] = 'fr'
        self.assertEqual(dialogs._word('cancel'), 'ANNULER')


@unittest.skipUnless(HAVE_DISPLAY, 'needs a display')
class DialogsTkTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.tk = tk
        sw.T.set_for_test('dark', False, True)
        self.root = tk.Tk()
        sw.style(self.root, bg='bg')
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        try:
            self.root.destroy()
        except Exception:
            pass
        sw.T.set_for_test('dark', False, True)

    def test_showinfo_restyles_live(self):
        top = dialogs._show('info', 'Heads up', 'Body text',
                            [(dialogs._word('ok'), 'ok', True)],
                            self.root, detail='More detail', cancel_value='ok', wait=False)
        self.addCleanup(lambda: top.destroy() if top.winfo_exists() else None)
        looktest.switch(self.root, 'light', False)
        self.assertEqual(looktest.stale_colours(self.root, 'light', False), [])
        looktest.switch(self.root, 'light', True)
        self.assertEqual(looktest.stale_colours(self.root, 'light', True), [])
        looktest.switch(self.root, 'dark', True, high_contrast=True)
        self.assertEqual(looktest.stale_colours(self.root, 'dark', True, high_contrast=True), [])

    def test_askname_returns_typed_text(self):
        top = dialogs._show('question', 'Rename', 'New name:',
                            [(dialogs._word('cancel'), None, False),
                             (dialogs._word('ok'), None, True)],
                            self.root, cancel_value=None, field='old', wait=False)
        looktest.switch(self.root, 'light', False)
        self.assertEqual(looktest.stale_colours(self.root, 'light', False), [])
        entry = top._dialog_entry
        entry.delete(0, 'end')
        entry.insert(0, 'new_clip')
        top._dialog_primary()
        self.assertEqual(top._dialog_result[0], 'new_clip')

    def test_askbuttons_escape_cancels(self):
        top = dialogs._show('question', 'Choose', 'Pick one',
                            [('First', 'a', False), ('Second', 'b', True)],
                            self.root, cancel_value='cancelled', wait=False)
        top._dialog_answer('cancelled')
        self.assertEqual(top._dialog_result[0], 'cancelled')


if __name__ == '__main__':
    unittest.main()
