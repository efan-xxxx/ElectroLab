from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from .template_library import CATEGORIES


class LibraryDialog(W.QDialog):
    def __init__(self, library, parent):
        super().__init__(parent)
        self.library = library
        self.setWindowTitle("我的模板")
        self.resize(730, 480)
        layout = W.QVBoxLayout(self)
        self.search = W.QLineEdit(placeholderText="搜索模板名称或分类")
        layout.addWidget(self.search)
        self.listing = W.QListWidget()
        self.listing.setIconSize(C.QSize(84, 54))
        layout.addWidget(self.listing)
        fields = W.QFormLayout()
        self.name = W.QLineEdit()
        self.category = W.QComboBox(editable=True)
        self.category.addItems(CATEGORIES)
        self.favorite = W.QCheckBox("收藏")
        fields.addRow("模板名称", self.name)
        fields.addRow("分类", self.category)
        fields.addRow(self.favorite)
        layout.addLayout(fields)
        buttons = W.QHBoxLayout()
        layout.addLayout(buttons)
        for title, fn in (("导入模板", self.import_files), ("保存属性", self.save),
                          ("设为模块默认", self.default), ("删除", self.remove), ("选用", self.accept)):
            button = W.QPushButton(title)
            button.clicked.connect(fn)
            buttons.addWidget(button)
        self.listing.currentItemChanged.connect(self.select)
        self.search.textChanged.connect(self.reload)
        self.reload()

    def key(self):
        row = self.listing.currentItem()
        return row.data(C.Qt.ItemDataRole.UserRole).id if row else None

    def reload(self, *_):
        self.listing.clear()
        for item in self.library.list():
            if self.search.text().casefold() not in (item.name + " " + item.category).casefold():
                continue
            row = W.QListWidgetItem(f"{'★  ' if item.favorite else ''}{item.name}    ·    {item.category}    ·    {Path(item.source).suffix[1:].upper()}")
            row.setData(C.Qt.ItemDataRole.UserRole, item)
            image = self.library.thumbnail(item.id)
            if image:
                pix = G.QPixmap()
                pix.loadFromData(image)
                row.setIcon(G.QIcon(pix))
            self.listing.addItem(row)
        if self.listing.count():
            self.listing.setCurrentRow(0)

    def select(self, row, previous):
        if row:
            item = row.data(C.Qt.ItemDataRole.UserRole)
            self.name.setText(item.name)
            self.category.setCurrentText(item.category)
            self.favorite.setChecked(bool(item.favorite))

    def import_files(self):
        files, _ = W.QFileDialog.getOpenFileNames(self, "导入 Origin 模板", "", "Origin (*.otp *.otpu *.opju)")
        for file in files:
            try:
                key = self.library.import_file(file, self.category.currentText() or "XRD")
                self.search.clear()
                self.reload()
                for i in range(self.listing.count()):
                    if self.listing.item(i).data(C.Qt.ItemDataRole.UserRole).id == key:
                        self.listing.setCurrentRow(i)
                        break
            except (OSError, ValueError) as error:
                W.QMessageBox.warning(self, "导入失败", str(error))

    def save(self):
        if self.key():
            try:
                self.library.edit(self.key(), self.name.text(), self.category.currentText(), self.favorite.isChecked())
                self.reload()
            except ValueError as error:
                W.QMessageBox.warning(self, "属性", str(error))

    def default(self):
        if self.key():
            module, ok = W.QInputDialog.getItem(self, "默认模板", "分析模块", CATEGORIES, editable=True)
            if ok and module.strip():
                self.library.set_default(module.strip(), self.key())

    def remove(self):
        if self.key() and W.QMessageBox.question(self, "删除库内副本", self.name.text()) == W.QMessageBox.StandardButton.Yes:
            self.library.delete(self.key())
            self.reload()
