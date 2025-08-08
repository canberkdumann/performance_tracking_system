import sys
import os
import json
import subprocess
import socket
from PyQt5.QtWidgets import QMessageBox, QDialog, QVBoxLayout, QLabel, QLineEdit, QPushButton

from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QListWidget, 
    QListWidgetItem, QMenu, QAction, QPushButton, QInputDialog, QComboBox, QDialogButtonBox, QDialog, QLineEdit, QTableWidget, QTableWidgetItem, QSizePolicy
)
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtGui import QIcon, QPixmap, QCursor, QFont, QDrag
from PyQt5.QtCore import Qt, QSize, QDateTime, QLocale, QByteArray, QDataStream, QIODevice, QBuffer, QMimeData, QUrl
from PyQt5.QtWebEngineWidgets import QWebEngineView
import webbrowser
import re


class DraggableListWidget(QListWidget):
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QListWidget.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setIconSize(QSize(64, 64))

    def startDrag(self, supportedActions):
        item = self.currentItem()
        widget = self.itemWidget(item)
        if widget:
            avatar_label = widget.layout().itemAt(0).widget()
            info_label = widget.layout().itemAt(1).widget()
            pixmap = avatar_label.pixmap()
            info_html = info_label.text()
            bg = widget.styleSheet()

            # Save all info as JSON
            task_data = {
                "info_html": info_html,
                "bg": bg,
            }
            json_bytes = json.dumps(task_data).encode("utf-8")

            # Save avatar image
            img_bytes = QByteArray()
            buffer = QBuffer(img_bytes)
            buffer.open(QIODevice.WriteOnly)
            pixmap.save(buffer, "PNG")
            buffer.close()

            # Combine both
            data = QByteArray()
            stream = QDataStream(data, QIODevice.WriteOnly)
            stream.writeBytes(json_bytes)
            stream.writeBytes(img_bytes)

            mime_data = QMimeData()
            mime_data.setData("application/x-kanban-card", data)

            drag = QDrag(self)
            drag.setMimeData(mime_data)
            drag.setPixmap(pixmap.scaled(48, 48))
            drag.exec_(Qt.MoveAction)


    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-kanban-card"):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat("application/x-kanban-card"):
            event.acceptProposedAction()

    def dropEvent(self, event):
        data = event.mimeData().data("application/x-kanban-card")
        stream = QDataStream(data, QIODevice.ReadOnly)
        json_bytes = stream.readBytes()
        img_bytes = stream.readBytes()

        task_data = json.loads(bytes(json_bytes).decode("utf-8"))
        info_html = task_data["info_html"]
        bg = task_data["bg"]

        pixmap = QPixmap()
        pixmap.loadFromData(img_bytes, "PNG")

        widget = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        avatar = QLabel()
        avatar.setPixmap(pixmap)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setFixedSize(80, 80)

        info_label = QLabel()
        info_label.setText(info_html)
        info_label.setWordWrap(True)
        info_label.setStyleSheet("background-color: transparent; padding: 10px;")

        layout.addWidget(avatar)
        layout.addWidget(info_label)

        widget.setLayout(layout)
        widget.setStyleSheet(bg)

        item = QListWidgetItem()
        item.setSizeHint(widget.sizeHint())
        self.addItem(item)
        self.setItemWidget(item, widget)

        source_widget = event.source()
        if source_widget and source_widget != self:
            item = source_widget.currentItem()
            source_widget.takeItem(source_widget.row(item))

        event.acceptProposedAction()

    def contextMenuEvent(self, event):
        item = self.itemAt(event.pos())
        if item:
            menu = QMenu(self)
            edit_action = QAction("Düzenle", self)
            delete_action = QAction("Sil", self)
            edit_action.triggered.connect(lambda: self.edit_item(item))
            delete_action.triggered.connect(lambda: self.delete_item(item))
            menu.addAction(edit_action)
            menu.addAction(delete_action)
            menu.exec_(event.globalPos())

    def delete_item(self, item):
        row = self.row(item)
        self.takeItem(row)

    def edit_item(self, item):
        widget = self.itemWidget(item)
        if widget is None:
            return
        layout = widget.layout()
        avatar_label = layout.itemAt(0).widget()
        info_label = layout.itemAt(1).widget()
        pixmap = avatar_label.pixmap()
        info_html = info_label.text()

        # Extract fields from info_html
        import re
        def extract(pattern, text, default=""):
            m = re.search(pattern, text)
            return m.group(1).strip() if m else default

        priority = extract(r"Öncelik:</b>\s*(.*?)<br>", info_html, "Orta")
        description = extract(r"Açıklama:</b>\s*(.*?)<br>", info_html, "")
        user = extract(r"Kişi:</b>\s*(.*?)<br>", info_html, "")

        parent = self.parentWidget()
        users = parent.users if hasattr(parent, "users") else {}
        dialog = TaskDialog(users, description, priority, user)

        if dialog.exec_():
            text, priority, user, icon = dialog.get_data()
            locale = QLocale(QLocale.Turkish)
            timestamp = locale.toString(QDateTime.currentDateTime(), "dd.MM.yyyy hh:mm")

            bg_color = {
                "Düşük": "#d0f0c0",
                "Orta": "#fff9c4",
                "Yüksek": "#ffcdd2"
            }.get(priority, "#ffffff")

            new_widget = QWidget()
            new_layout = QVBoxLayout()
            new_layout.setContentsMargins(10, 10, 10, 10)
            new_layout.setSpacing(10)

            avatar = QLabel()
            avatar.setPixmap(icon.pixmap(80, 80))
            avatar.setAlignment(Qt.AlignCenter)
            avatar.setFixedSize(80, 80)

            info = QLabel(f"<b>Öncelik:</b> {priority}<br><b>Açıklama:</b> {text}<br><b>Kişi:</b> {user}<br><b>Tarih:</b> {timestamp}")
            info.setWordWrap(True)
            info.setStyleSheet("background-color: transparent; padding: 10px;")

            new_layout.addWidget(avatar)
            new_layout.addWidget(info)

            new_widget.setLayout(new_layout)
            new_widget.setStyleSheet(f"background-color: {bg_color}; border: 1px solid #ccc; border-radius: 10px;")

            item.setSizeHint(new_widget.sizeHint())
            self.setItemWidget(item, new_widget)


class TaskDialog(QDialog):
    def __init__(self, users, description="", priority="Orta", user=""):
        super().__init__()
        self.setWindowTitle("Görev Düzenle")
        self.setMinimumWidth(300)
        layout = QVBoxLayout()

        # Description field
        self.desc_edit = QLineEdit(description)
        layout.addWidget(QLabel("Görev açıklaması:"))
        layout.addWidget(self.desc_edit)

        # Priority field
        self.priority_combo = QComboBox()
        self.priority_combo.addItems(["Yüksek", "Orta", "Düşük"])
        idx = self.priority_combo.findText(priority)
        if idx >= 0:
            self.priority_combo.setCurrentIndex(idx)
        layout.addWidget(QLabel("Görev önceliği:"))
        layout.addWidget(self.priority_combo)

        # User field
        self.user_combo = QComboBox()
        self.user_combo.setIconSize(QSize(64, 64))
        for name, path in users.items():
            pixmap = QPixmap(path).scaled(64, 64, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            icon = QIcon(pixmap)
            self.user_combo.addItem(icon, name)
        idx = self.user_combo.findText(user)
        if idx >= 0:
            self.user_combo.setCurrentIndex(idx)
        layout.addWidget(QLabel("Görevi Atayacağınız Kişi:"))
        layout.addWidget(self.user_combo)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.setLayout(layout)

    def get_data(self):
        text = self.desc_edit.text()
        priority = self.priority_combo.currentText()
        user = self.user_combo.currentText()
        icon = self.user_combo.itemIcon(self.user_combo.currentIndex())
        return text, priority, user, icon




class ChatDialog(QDialog):
    def __init__(self, users, current_user, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Performans Yönetimi Müdürlüğü")
        self.setMinimumSize(700, 500)
        self.users = users
        self.current_user = current_user

        self.chat_file = "group_chat.json"

        layout = QVBoxLayout()

        # Sadece seçili kullanıcıyı göster
        self.sender_combo = QComboBox()
        icon = QIcon(QPixmap(users[current_user]).scaled(32, 32))
        self.sender_combo.addItem(icon, current_user)
        self.sender_combo.setEnabled(False)  # Değiştirilemesin!
        layout.addWidget(QLabel("Kim olarak mesaj göndermek istiyorsun?"))
        layout.addWidget(self.sender_combo)

        # Grup sohbeti mesaj listesi
        self.chat_display = QListWidget()
        layout.addWidget(self.chat_display)

        # Mesaj giriş alanı EN ALTA ALINDI
        hbox = QHBoxLayout()
        self.message_input = QLineEdit()
        self.message_input.returnPressed.connect(self.send_message)  # Enter ile mesaj gönder
        self.send_button = QPushButton("Gönder")
        self.send_button.clicked.connect(self.send_message)
        hbox.addWidget(self.message_input)
        hbox.addWidget(self.send_button)
        layout.addLayout(hbox)

        self.setLayout(layout)
        self.load_chat_history()

        # Kullanıcı değişince mesajları güncelle
        self.sender_combo.currentTextChanged.connect(self.load_chat_history)

    def send_message(self):
        sender = self.sender_combo.currentText()
        text = self.message_input.text().strip()
        if not text:
            return
        self.append_message(sender, text)
        self.save_message(sender, text)
        self.message_input.clear()

    def append_message(self, sender, text):
        # URL'leri otomatik olarak tıklanabilir hale getir
        url_pattern = r'(https?://[^\s]+)'
        def make_link(match):
            url = match.group(1)
            return f'<a href="{url}">{url}</a>'
        text_html = re.sub(url_pattern, make_link, text)

        item = QListWidgetItem()
        widget = QWidget()
        hbox = QHBoxLayout()
        avatar = QLabel()
        avatar.setPixmap(QPixmap(self.users[sender]).scaled(32, 32))
        msg = QLabel(f"<b>{sender}:</b> {text_html}")
        msg.setWordWrap(False)  # Kırpma olmasın, yatayda sığmaya çalışsın
        msg.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        msg.setMinimumWidth(200)
        msg.setMaximumWidth(1200)  # Maksimum genişliği artır!
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        msg.setOpenExternalLinks(True)
        hbox.addWidget(avatar)
        hbox.addWidget(msg)
        hbox.addStretch()
        widget.setLayout(hbox)
        item.setSizeHint(widget.sizeHint())
        self.chat_display.addItem(item)
        self.chat_display.setItemWidget(item, widget)

    def load_chat_history(self):
        self.chat_display.clear()
        if os.path.exists(self.chat_file):
            with open(self.chat_file, "r", encoding="utf-8") as f:
                all_chats = json.load(f)
            for msg in all_chats:
                self.append_message(msg["sender"], msg["text"])

    def save_message(self, sender, text):
        if os.path.exists(self.chat_file):
            with open(self.chat_file, "r", encoding="utf-8") as f:
                all_chats = json.load(f)
        else:
            all_chats = []
        all_chats.append({"sender": sender, "text": text})
        with open(self.chat_file, "w", encoding="utf-8") as f:
            json.dump(all_chats, f, ensure_ascii=False, indent=2)



class KanbanColumn(QWidget):
    def __init__(self, title, users):
        super().__init__()
        self.title = title
        self.users = users
        self.list_widget = DraggableListWidget()

        layout = QVBoxLayout()
        label = QLabel(title)
        label.setFont(QFont("Arial", 18, QFont.Bold))
        label.setAlignment(Qt.AlignCenter)

        add_btn = QPushButton("+ Görev Ekle")
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setStyleSheet("""
            QPushButton {
                background-color: #26a69a;
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #00796b;
            }
        """)
        add_btn.clicked.connect(self.add_task)

        layout.addWidget(label)
        layout.addWidget(self.list_widget)
        layout.addWidget(add_btn)
        self.setLayout(layout)

    def add_task(self):
        dialog = TaskDialog(self.users)
        if dialog.exec_():
            text, priority, user, icon = dialog.get_data()
            locale = QLocale(QLocale.Turkish)
            timestamp = locale.toString(QDateTime.currentDateTime(), "dd.MM.yyyy hh:mm")

            bg_color = {
                "Düşük": "#d0f0c0",
                "Orta": "#fff9c4",
                "Yüksek": "#ffcdd2"
            }.get(priority, "#ffffff")

            widget = QWidget()
            layout = QVBoxLayout()
            layout.setContentsMargins(10, 10, 10, 10)
            layout.setSpacing(10)

            avatar = QLabel()
            avatar.setPixmap(icon.pixmap(80, 80))
            avatar.setAlignment(Qt.AlignCenter)
            avatar.setFixedSize(80, 80)

            info = QLabel(f"<b>Öncelik:</b> {priority}<br><b>Açıklama:</b> {text}<br><b>Kişi:</b> {user}<br><b>Tarih:</b> {timestamp}")
            info.setWordWrap(True)
            info.setStyleSheet("background-color: transparent; padding: 10px;")

            layout.addWidget(avatar)
            layout.addWidget(info)

            widget.setLayout(layout)
            widget.setStyleSheet(f"background-color: {bg_color}; border: 1px solid #ccc; border-radius: 10px;")

            item = QListWidgetItem()
            item.setSizeHint(widget.sizeHint())
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, widget)

    def show_move_menu(self, item):
        menu = QMenu()

        move_to_in_progress_action = QAction("Devam Ediyor'ya Taşı")
        move_to_in_progress_action.triggered.connect(lambda: self.move_task_to(item, 'Devam Ediyor'))

        move_to_completed_action = QAction("Tamamlandı'ya Taşı")
        move_to_completed_action.triggered.connect(lambda: self.move_task_to(item, 'Tamamlandı'))

        menu.addAction(move_to_in_progress_action)
        menu.addAction(move_to_completed_action)

        menu.exec_(QCursor.pos())

    def move_task_to(self, item, target_column_name):
        target_column = self.columns.get(target_column_name)
        if target_column:
            target_column.list_widget.addItem(item)

            source_widget = item.listWidget()
            source_widget.takeItem(source_widget.row(item))



class KanbanBoard(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kanban Görev Takibi")
        self.setGeometry(100, 100, 1200, 700)

        self.users = self.load_users()
        self.columns = {}

        # Kullanıcıyı bir kez seçtir ve kaydet
        self.current_user = self.load_or_select_user()

        # --- Search Bar ---
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("Görevlerde ara...")
        self.search_bar.textChanged.connect(self.filter_tasks)
        self.search_bar.setStyleSheet("""
            QLineEdit {
                font-size: 20px;
                padding: 12px;
                border-radius: 10px;
                border: 2px solid #26a69a;
                background: #e0f7fa;
                margin: 10px 20px 10px 20px;
            }
        """)
        self.search_bar.setMinimumHeight(40)

        # Top bar layout for icons
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(0)

        # Left icon with margin
        left_icon_widget = QWidget()
        left_icon_layout = QVBoxLayout()
        left_icon_layout.setContentsMargins(20, 20, 0, 0)  # margin-left:20px, margin-top:20px
        left_icon_layout.setSpacing(0)
        left_icon = QLabel()
        left_icon.setPixmap(QPixmap("robot5 (1).png").scaled(100, 100, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        left_icon.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        left_icon.setCursor(Qt.PointingHandCursor)  # Show pointer cursor

        # Add hover effect with a border or shadow (optional)
        left_icon.setStyleSheet("""
            QLabel:hover {
                border: 2px solid #26a69a;
                background-color: #e0f7fa;
                border-radius: 10px;
            }
        """)

        # Make it clickable
        left_icon.mousePressEvent = self.open_chat_dialog

        left_icon_layout.addWidget(left_icon)
        left_icon_widget.setLayout(left_icon_layout)
        top_bar.addWidget(left_icon_widget, alignment=Qt.AlignLeft | Qt.AlignTop)

        # Spacer
        top_bar.addStretch(1)

        # Right icon with margin
        right_icon_widget = QWidget()
        right_icon_layout = QVBoxLayout()
        right_icon_layout.setContentsMargins(0, 20, 20, 0)  # margin-right:20px, margin-top:20px
        right_icon_layout.setSpacing(0)
        right_icon = QLabel()
        right_icon.setPixmap(QPixmap("vakifbank-app-icon.png").scaled(70, 70, Qt.KeepAspectRatio, Qt.SmoothTransformation))  # Increased size
        right_icon.setAlignment(Qt.AlignRight | Qt.AlignTop)
        right_icon_layout.addWidget(right_icon)
        right_icon_widget.setLayout(right_icon_layout)
        top_bar.addWidget(right_icon_widget, alignment=Qt.AlignRight | Qt.AlignTop)

        # Main layout
        main_layout = QVBoxLayout()
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self.search_bar)  # <-- Add search bar at the top
        main_layout.addLayout(top_bar)

        columns_layout = QHBoxLayout()
        columns_layout.setSpacing(40)
        columns_layout.setContentsMargins(40, 1, 40, 40)  # Keep columns as before

        for col_name in ["Yapılacak", "Devam Ediyor", "Tamamlandı"]:
            column = KanbanColumn(col_name, self.users)
            self.columns[col_name] = column
            columns_layout.addWidget(column)

        main_layout.addLayout(columns_layout)
        self.setLayout(main_layout)

        # --- Statistics Button ---
        # --- Statistics Button ---
        stats_btn = QPushButton("İstatistik Göster")
        stats_btn.setStyleSheet("""
QPushButton {
    background-color: #ffa726;
    color: white;
    font-weight: bold;
    border-radius: 10px;
    padding: 4px 6px;
    font-size: 15px;
    margin: 5px 10px;
    min-width: 170px;
    max-width: 170px;
    min-height: 50px;
    max-height: 50px;
    qproperty-cursor: PointingHandCursor;
}
QPushButton:hover {
    background-color: #fb8c00;
}
""")
        stats_btn.setCursor(Qt.PointingHandCursor)

        # --- Sesli Toplantı Butonu ---
        meet_btn = QPushButton("Agile Rehberi")
        meet_btn.setStyleSheet("""
QPushButton {
    background-color: #ffa726;
    color: white;
    font-weight: bold;
    border-radius: 10px;
    padding: 8px 16px;
    font-size: 15px;
    margin: 5px 10px;
    min-width: 150px;
    max-width: 150px;
    min-height: 40px;
    max-height: 40px;
    qproperty-cursor: PointingHandCursor;
}
QPushButton:hover {
    background-color: #fb8c00;
}
""")
        meet_btn.setCursor(Qt.PointingHandCursor)

        # --- Sprint Başlat Butonu ---
        sprint_btn = QPushButton("Sprint Başlat")
        sprint_btn.setStyleSheet("""
QPushButton {
    background-color: #ffa726;
    color: white;
    font-weight: bold;
    border-radius: 10px;
    padding: 8px 16px;
    font-size: 15px;
    margin: 5px 10px;
    min-width: 150px;
    max-width: 150px;
    min-height: 40px;
    max-height: 40px;
    qproperty-cursor: PointingHandCursor;
}
QPushButton:hover {
    background-color: #fb8c00;
}
""")
        sprint_btn.setCursor(Qt.PointingHandCursor)
        sprint_btn.clicked.connect(self.start_sprint)  # Fonksiyonunu aşağıda ekle

        # --- Butonları en alta ve yan yana ortala ---
        bottom_btn_layout = QHBoxLayout()
        bottom_btn_layout.addStretch(1)
        bottom_btn_layout.addWidget(stats_btn)
        bottom_btn_layout.addWidget(meet_btn)
        bottom_btn_layout.addWidget(sprint_btn)
        bottom_btn_layout.addStretch(1)
        main_layout.addLayout(bottom_btn_layout)

        stats_btn.clicked.connect(self.show_statistics)
        meet_btn.clicked.connect(self.open_agile_pdf)

    def start_sprint(self):
        # Oda ID'si ve IP adresini hazırla
        room_id = "SprintVoiceRoom"
        ip_addr = socket.gethostbyname(socket.gethostname())

        # voice_chat_app.py'yi başlat
        script_path = os.path.abspath("voice_chat_app.py")
        subprocess.Popen([sys.executable, script_path])

        # Bilgi penceresi oluştur
        dlg = QDialog(self)
        dlg.setWindowTitle("Sprint Başlatıldı")
        dlg.setMinimumWidth(350)
        layout = QVBoxLayout()
        layout.addWidget(QLabel(f"<b>Oda ID:</b> {room_id}"))
        ip_edit = QLineEdit(ip_addr)
        ip_edit.setReadOnly(True)
        layout.addWidget(QLabel("<b>IP Adresiniz:</b>"))
        layout.addWidget(ip_edit)
        copy_btn = QPushButton("IP Adresini Kopyala")
        copy_btn.clicked.connect(lambda: ip_edit.copy())
        layout.addWidget(copy_btn)
        dlg.setLayout(layout)
        dlg.exec_()


    def open_agile_pdf(self):
        import os
        import webbrowser
        pdf_path = os.path.abspath("Birim Zaman Kullanımı Analizi kopyası.pdf")
        webbrowser.open(pdf_path)

    def load_users(self):
        user_dict = {}
        img_dir = "employees"
        if not os.path.exists(img_dir):
            os.makedirs(img_dir)
        for file in os.listdir(img_dir):
            if file.lower().endswith((".png", ".jpg", ".jpeg")):
                name = os.path.splitext(file)[0].replace("_", " ").title()
                user_dict[name] = os.path.join(img_dir, file)
        return user_dict

    def save_tasks(self, filename="tasks.json"):
        data = {}
        for col_name, column in self.columns.items():
            col_tasks = []
            for i in range(column.list_widget.count()):
                item = column.list_widget.item(i)
                widget = column.list_widget.itemWidget(item)
                avatar_label = widget.layout().itemAt(0).widget()
                info_label = widget.layout().itemAt(1).widget()
                pixmap = avatar_label.pixmap()
                info_html = info_label.text()
                bg = widget.styleSheet()

                # Save avatar image as base64 string
                buffer = QBuffer()
                buffer.open(QIODevice.WriteOnly)
                pixmap.save(buffer, "PNG")
                img_bytes = buffer.data()
                img_b64 = img_bytes.toBase64().data().decode("utf-8")
                buffer.close()

                col_tasks.append({
                    "info_html": info_html,
                    "bg": bg,
                    "avatar": img_b64
                })
            data[col_name] = col_tasks
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_tasks(self, filename="tasks.json"):
        if not os.path.exists(filename):
            return
        with open(filename, "r", encoding="utf-8") as f:
            data = json.load(f)
        for col_name, tasks in data.items():
            column = self.columns.get(col_name)
            if not column:
                continue
            for task in tasks:
                widget = QWidget()
                layout = QVBoxLayout()
                layout.setContentsMargins(10, 10, 10, 10)
                layout.setSpacing(10)

                avatar = QLabel()
                img_bytes = QByteArray.fromBase64(task["avatar"].encode("utf-8"))
                pixmap = QPixmap()
                pixmap.loadFromData(img_bytes, "PNG")
                avatar.setPixmap(pixmap)
                avatar.setAlignment(Qt.AlignCenter)
                avatar.setFixedSize(80, 80)

                info_label = QLabel()
                info_label.setText(task["info_html"])
                info_label.setWordWrap(True)
                info_label.setStyleSheet("background-color: transparent; padding: 10px;")

                layout.addWidget(avatar)
                layout.addWidget(info_label)

                widget.setLayout(layout)
                widget.setStyleSheet(task["bg"])

                item = QListWidgetItem()
                item.setSizeHint(widget.sizeHint())
                column.list_widget.addItem(item)
                column.list_widget.setItemWidget(item, widget)


    def filter_tasks(self, text):
        text = text.strip().lower()
        for column in self.columns.values():
            for i in range(column.list_widget.count()):
                item = column.list_widget.item(i)
                widget = column.list_widget.itemWidget(item)
                if widget is None:
                    continue
                info_label = widget.layout().itemAt(1).widget()
                content = info_label.text().lower()
                item.setHidden(text not in content if text else False)
        # Do NOT resize or hide columns here!


    def open_chat_dialog(self, event):
        chat = ChatDialog(self.users, self.current_user, self)
        chat.exec_()

    def open_meeting(self):
        import random, string
        # Benzersiz bir toplantı kimliği üret (Zoom için 9-11 haneli sayı olmalı)
        meeting_id = ''.join(random.choices('1234567890', k=11))
        url = f"https://zoom.us/j/{meeting_id}"
        webbrowser.open(url)

        

    def show_statistics(self):
        import re
        from datetime import datetime, timedelta

        stats = {
            "total": 0,
            "todo": 0,
            "in_progress": 0,
            "completed": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
            "completed_today": 0,
            "completed_7days": 0,
            "users": {}
        }

        today = QDateTime.currentDateTime().date()
        week_ago = today.addDays(-6)
        date_pattern = r"Tarih:</b>\s*([\d\. :]+)"

        for col_name, column in self.columns.items():
            for i in range(column.list_widget.count()):
                item = column.list_widget.item(i)
                widget = column.list_widget.itemWidget(item)
                if widget is None:
                    continue
                info_label = widget.layout().itemAt(1).widget()
                text = info_label.text()
                stats["total"] += 1

                # Column stats
                if col_name == "Yapılacak":
                    stats["todo"] += 1
                elif col_name == "Devam Ediyor":
                    stats["in_progress"] += 1
                elif col_name == "Tamamlandı":
                    stats["completed"] += 1

                # Priority
                prio = re.search(r"Öncelik:</b>\s*(.*?)<br>", text)
                prio = prio.group(1) if prio else "Orta"
                if prio == "Yüksek":
                    stats["high"] += 1
                elif prio == "Orta":
                    stats["medium"] += 1
                elif prio == "Düşük":
                    stats["low"] += 1

                # User
                user = re.search(r"Kişi:</b>\s*(.*?)<br>", text)
                user = user.group(1) if user else "Bilinmiyor"
                if user not in stats["users"]:
                    stats["users"][user] = {"assigned": 0, "completed": 0}
                stats["users"][user]["assigned"] += 1
                if col_name == "Tamamlandı":
                    stats["users"][user]["completed"] += 1

                # Time-based
                date_match = re.search(date_pattern, text)
                if date_match:
                    try:
                        dt = datetime.strptime(date_match.group(1), "%d.%m.%Y %H:%M")
                        task_date = dt.date()
                        today_py = datetime.now().date()
                        week_ago_py = today_py - timedelta(days=6)
                        if col_name == "Tamamlandı":
                            if task_date == today_py:
                                stats["completed_today"] += 1
                            if week_ago_py <= task_date <= today_py:
                                stats["completed_7days"] += 1
                    except Exception:
                        pass

        dlg = StatisticsDialog(stats, self)
        dlg.exec_()

    def load_or_select_user(self):
        user_file = "current_user.json"
        if os.path.exists(user_file):
            with open(user_file, "r", encoding="utf-8") as f:
                return json.load(f)
        # İlk açılışta kullanıcı seçtir
        items = list(self.users.keys())
        user, ok = QInputDialog.getItem(self, "Kullanıcı Seç", "Kim olarak giriş yapıyorsunuz?", items, 0, False)
        if ok and user:
            with open(user_file, "w", encoding="utf-8") as f:
                json.dump(user, f)
            return user
        # Hiç seçim yapılmazsa ilk kullanıcıyı seç
        return items[0] if items else None

        

class StatisticsDialog(QDialog):
    def __init__(self, stats, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Task İstatistikleri")
        self.setMinimumSize(700, 500)
        layout = QVBoxLayout()

        # General Status
        layout.addWidget(QLabel(f"<b>Toplam Task:</b> {stats['total']}"))
        layout.addWidget(QLabel(f"<b>Yapılacak:</b> {stats['todo']}"))
        layout.addWidget(QLabel(f"<b>Devam Ediyor:</b> {stats['in_progress']}"))
        layout.addWidget(QLabel(f"<b>Tamamlandı:</b> {stats['completed']}"))

        # Priority Distribution
        layout.addWidget(QLabel(f"<b>Yüksek Öncelik:</b> {stats['high']}"))
        layout.addWidget(QLabel(f"<b>Orta Öncelik:</b> {stats['medium']}"))
        layout.addWidget(QLabel(f"<b>Düşük Öncelik:</b> {stats['low']}"))

        # Time-based
        layout.addWidget(QLabel(f"<b>Bugün Tamamlananlar:</b> {stats['completed_today']}"))
        layout.addWidget(QLabel(f"<b>Son 7 Gün Tamamlananlar:</b> {stats['completed_7days']}"))

        # Kullanıcı performansları tablosu
        table = QTableWidget()
        table.setColumnCount(4)
        table.setHorizontalHeaderLabels(["Kullanıcılar", "Atanmış Task", "Tamamlanan Task", "Tamamlama Oranı"])

        # ✅ Burada sıralayıp tabloyu dolduruyoruz:
        sorted_users = sorted(
            stats['users'].items(),
            key=lambda item: (item[1]['completed'] / item[1]['assigned']) if item[1]['assigned'] else 0,
            reverse=True
        )

        table.setRowCount(len(sorted_users))
        for row, (user, data) in enumerate(sorted_users):
            table.setItem(row, 0, QTableWidgetItem(user))
            table.setItem(row, 1, QTableWidgetItem(str(data['assigned'])))
            table.setItem(row, 2, QTableWidgetItem(str(data['completed'])))
            rate = f"{int(100 * data['completed'] / data['assigned']) if data['assigned'] else 0}%"
            table.setItem(row, 3, QTableWidgetItem(rate))

        table.setSortingEnabled(False)
        table.resizeColumnsToContents()
        table.setEditTriggers(QTableWidget.NoEditTriggers)

        layout.addWidget(QLabel('<span style="font-size:20px; color:#d32f2f;"><b>Kullanıcı Performansları</b></span>'))
        layout.addWidget(table)

        self.setLayout(layout)



        

class MeetingDialog(QDialog):
    def __init__(self, room_url, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Jitsi Meet - Sesli Toplantı")
        self.setMinimumSize(900, 700)
        layout = QVBoxLayout()
        view = QWebEngineView()
        view.load(QUrl(room_url))
        layout.addWidget(view)
        self.setLayout(layout)



if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = KanbanBoard()
    window.load_tasks()  # Load tasks on startup
    window.show()
    app.aboutToQuit.connect(window.save_tasks)  # Save tasks on exit
    sys.exit(app.exec_())