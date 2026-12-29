"""Display-language controls and Qt's built-in button and menu translations."""
from PySide6.QtCore import QLibraryInfo, Qt, QTranslator
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu, QMessageBox

import host
from i18n import LANGUAGES, language, set_language, tr
from theme import button


def configure_qt(app):
    from editors import font
    from theme import STYLE
    previous = getattr(app, 'language_translator', None)
    if previous is not None:
        app.removeTranslator(previous)
        previous.deleteLater()
        app.language_translator = None
    code = language()
    if code != 'en':
        translator = QTranslator(app)
        locations = (QLibraryInfo.path(QLibraryInfo.TranslationsPath),
                     str(host.ROOT / 'PySide6' / 'translations'),
                     str(host.BINARY_ROOT / 'PySide6' / 'Qt' / 'translations'))
        resource = 'qtbase_' + code.replace('-', '_') + '.qm'
        if any(translator.load(resource, folder) for folder in locations):
            app.installTranslator(translator)
            app.language_translator = translator
        else:
            translator.deleteLater()
    faces = ({'en': 'Helvetica Neue', 'ja': 'Hiragino Sans', 'zh-CN': 'PingFang SC',
              'ko': 'Apple SD Gothic Neo'} if host.MAC else
             {'en': 'Segoe UI', 'ja': 'Yu Gothic UI', 'zh-CN': 'Microsoft YaHei UI',
              'ko': 'Malgun Gothic'})
    app.setFont(font(faces[code], 14))
    ui_faces = '"Helvetica Neue","Apple SD Gothic Neo"' if host.MAC else '"Segoe UI","Malgun Gothic"'
    app.setStyleSheet(STYLE.replace(ui_faces, f'"{faces[code]}",' + ui_faces))


def language_menu(parent, callback):
    menu = QMenu(tr('Language'), parent)
    menu.setObjectName('languageMenu')
    group = QActionGroup(menu)
    group.setExclusive(True)
    for code, label in LANGUAGES.items():
        action = menu.addAction(label)
        action.setCheckable(True)
        action.setData(code)
        action.setChecked(code == language())
        group.addAction(action)

    def selected(action):
        if action.data() != language():
            callback(action.data())
        # A pending save or cancelled switch must leave the active choice checked.
        for option in group.actions():
            option.setChecked(option.data() == language())

    group.triggered.connect(selected)
    return menu


def language_button(parent, callback):
    control = button(LANGUAGES[language()] + '  ▾', sym='globe', role='inline', tip=tr('Language'))
    control.setObjectName('languageButton')
    control.setFocusPolicy(Qt.StrongFocus)
    control.setAccessibleName(tr('Language') + ' · ' + LANGUAGES[language()])
    control.setMenu(language_menu(parent, callback))
    return control


def change_language(parent, code):
    from PySide6.QtWidgets import QApplication
    try:
        set_language(code)
    except (OSError, ValueError) as exc:
        QMessageBox.warning(parent, tr('Language'), tr('Could not save the display language.') + '\n' + str(exc))
        return False
    configure_qt(QApplication.instance())
    return True


class EditorLabels:
    """Bind only static UI labels. Never inspect or translate manuscript text."""
    def __init__(self):
        self.labels = []

    def bind(self, setter, source):
        self.labels.append((setter, source))
        setter(host.shortcut_label(tr(source)))

    def button(self, source, fn=None, sym=None, role='plain', tip=''):
        control = button(tr(source), fn, sym, role, tr(tip))
        if source:
            self.bind(control.setText, source)
        if tip:
            self.bind(control.setToolTip, tip)
            if not source:
                self.bind(control.setAccessibleName, tip)
        return control

    def action(self, menu, source, callback):
        action = menu.addAction(tr(source), callback)
        self.bind(action.setText, source)
        return action

    def refresh(self):
        for setter, source in self.labels:
            setter(host.shortcut_label(tr(source)))


def refresh_language_controls(control, menus):
    control.setText(LANGUAGES[language()] + '  ▾')
    control.setAccessibleName(tr('Language') + ' · ' + LANGUAGES[language()])
    control.setToolTip(tr('Language'))
    for menu in menus:
        menu.setTitle(tr('Language'))
        for choice in menu.actions():
            choice.setChecked(choice.data() == language())
