
import os
import json
import re
import sys
import random
import string
import pyaudio
import asyncio
import websockets
import threading
import subprocess
import numpy as np
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QComboBox, QLabel, QListWidget, QListWidgetItem,
                             QHBoxLayout, QLineEdit, QPushButton, QWidget, QSizePolicy, 
                             QApplication, QTextEdit, QCheckBox, QSlider, QGroupBox)
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtCore import Qt, QUrl, QThread, pyqtSignal, QTimer
from PyQt5.QtWebEngineWidgets import QWebEngineView

class VoiceClient(QThread):
    """Sesli sohbet istemcisi"""
    message_received = pyqtSignal(str, str)  # username, message
    user_joined = pyqtSignal(str, int)  # username, user_count
    user_left = pyqtSignal(str, int)  # username, user_count
    connection_status = pyqtSignal(bool)  # bağlantı durumu
    
    def __init__(self, room_id, username, server_ip="localhost"):
        super().__init__()
        self.room_id = room_id
        self.username = username
        self.server_ip = server_ip
        self.websocket = None
        self.running = False
        self.message_queue = asyncio.Queue()
        
        # Ses ayarları
        self.CHUNK = 1024
        self.FORMAT = pyaudio.paInt16
        self.CHANNELS = 1
        self.RATE = 44100
        
        self.audio = pyaudio.PyAudio()
        self.recording = False
        self.playing = True  # Ses her zaman açık
        
        # Ses giriş/çıkış stream'leri
        self.input_stream = None
        self.output_stream = None
        
    def setup_audio(self):
        """Ses giriş/çıkış ayarlarını yapılandır"""
        try:
            # Test modu: Ses kartı çakışmasını önlemek için exclusive modu kapat
            self.input_stream = self.audio.open(
                format=self.FORMAT,
                channels=self.CHANNELS,
                rate=self.RATE,
                input=True,
                frames_per_buffer=self.CHUNK,
                input_device_index=None,  # Varsayılan ses kartı
                stream_callback=None
            )
            
            self.output_stream = self.audio.open(
                format=self.FORMAT,
                channels=self.CHANNELS,
                rate=self.RATE,
                output=True,
                frames_per_buffer=self.CHUNK,
                output_device_index=None,  # Varsayılan ses kartı
                stream_callback=None
            )
            
            print(f"Ses ayarları başarılı - Kullanıcı: {self.username}")
            return True
        except Exception as e:
            print(f"Ses ayarları yapılandırılamadı ({self.username}): {e}")
            # Ses hata durumunda bile bağlantıya izin ver (sadece chat modunda)
            return True  # Ses olmasa da çalışsın
    
    def start_recording(self):
        """Mikrofonu aç"""
        self.recording = True
        
    def stop_recording(self):
        """Mikrofonu kapat"""
        self.recording = False
    
    def set_playing(self, enabled):
        """Ses çıkışını aç/kapat - artık kullanılmıyor, ses her zaman açık"""
        pass  # Ses her zaman açık, bu fonksiyon pasif
    
    async def connect_to_server(self):
        """Sunucuya bağlan"""
        try:
            # Port bilgisini dosyadan oku
            port = 8765  # varsayılan
            try:
                with open("server_port.txt", "r") as f:
                    port = int(f.read().strip())
            except FileNotFoundError:
                print("Port dosyası bulunamadı, varsayılan port 8765 kullanılıyor")
            
            # Server IP'si için localhost kullan - farklı bilgisayarlar için değiştirilmeli
            server_ip = self.server_ip  # Constructor'dan gelen IP'yi kullan
            
            self.websocket = await websockets.connect(f"ws://{server_ip}:{port}")
            self.connection_status.emit(True)
            
            # Odaya katıl
            await self.websocket.send(json.dumps({
                "type": "join_room",
                "room_id": self.room_id,
                "username": self.username
            }))
            
            return True
        except Exception as e:
            print(f"Sunucuya bağlanılamadı: {e}")
            self.connection_status.emit(False)
            return False
    
    async def send_text_message(self, message):
        """Metin mesajı gönder"""
        if self.websocket:
            await self.websocket.send(json.dumps({
                "type": "text_message",
                "message": message
            }))
    
    def queue_text_message(self, message):
        """Thread-safe mesaj gönderme"""
        if hasattr(self, 'loop') and self.loop and not self.loop.is_closed():
            future = asyncio.run_coroutine_threadsafe(self.send_text_message(message), self.loop)
            try:
                future.result(timeout=1.0)  # 1 saniye timeout
            except Exception as e:
                print(f"Mesaj gönderme hatası: {e}")
    
    async def handle_messages(self):
        """Sunucudan gelen mesajları işle"""
        try:
            async for message in self.websocket:
                if isinstance(message, str):
                    # JSON mesajları
                    data = json.loads(message)
                    
                    if data["type"] == "text_message":
                        self.message_received.emit(data["username"], data["message"])
                    
                    elif data["type"] == "user_joined":
                        self.user_joined.emit(data["username"], data["user_count"])
                    
                    elif data["type"] == "user_left":
                        self.user_left.emit(data["username"], data["user_count"])
                
                elif isinstance(message, bytes):
                    # Ses verisi - her zaman çal (ses daima açık)
                    if self.output_stream:
                        try:
                            self.output_stream.write(message)
                        except Exception as e:
                            print(f"Ses çalma hatası ({self.username}): {e}")
                            # Ses çalma hatası, devam et
                        
        except websockets.exceptions.ConnectionClosed:
            print("Sunucu bağlantısı kesildi")
            self.connection_status.emit(False)
    
    async def send_audio_data(self):
        """Mikrofon verisini gönder"""
        while self.running and self.websocket:
            if self.recording and self.input_stream:
                try:
                    data = self.input_stream.read(self.CHUNK, exception_on_overflow=False)
                    
                    # Ses seviyesi kontrolü (çok sessizse gönderme)
                    audio_data = np.frombuffer(data, dtype=np.int16)
                    
                    # Güvenli volume hesaplama
                    if len(audio_data) > 0:
                        mean_val = np.mean(audio_data.astype(np.float64)**2)
                        if mean_val > 0:
                            volume = np.sqrt(mean_val)
                        else:
                            volume = 0
                    else:
                        volume = 0
                    
                    if volume > 100:  # Minimum ses seviyesi
                        await self.websocket.send(data)
                        
                except Exception as e:
                    print(f"Ses gönderme hatası ({self.username}): {e}")
                    # Ses hatası durumunda mikrofonu kapat
                    self.recording = False
            
            await asyncio.sleep(0.01)  # 10ms delay
    
    def run(self):
        """Thread'i çalıştır"""
        self.running = True
        
        if not self.setup_audio():
            self.connection_status.emit(False)
            return
        
        # Async event loop oluştur
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        
        try:
            self.loop.run_until_complete(self.main_loop())
        except Exception as e:
            print(f"Voice client hatası: {e}")
        finally:
            try:
                # Pending task'ları temizle
                pending = asyncio.all_tasks(self.loop)
                for task in pending:
                    task.cancel()
                
                if pending:
                    self.loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                
                self.loop.close()
            except Exception:
                pass
    
    async def main_loop(self):
        """Ana döngü"""
        if await self.connect_to_server():
            # Eş zamanlı olarak mesaj alma ve ses gönderme
            await asyncio.gather(
                self.handle_messages(),
                self.send_audio_data()
            )
    
    def stop(self):
        """Client'ı durdur"""
        self.running = False
        self.recording = False
        
        try:
            if self.input_stream:
                self.input_stream.stop_stream()
                self.input_stream.close()
        except Exception:
            pass
        
        try:
            if self.output_stream:
                self.output_stream.stop_stream()
                self.output_stream.close()
        except Exception:
            pass
        
        try:
            if self.audio:
                self.audio.terminate()
        except Exception:
            pass
        
        # WebSocket kapatma - daha güvenli yaklaşım
        if self.websocket:
            try:
                if hasattr(self, 'loop') and self.loop and not self.loop.is_closed():
                    future = asyncio.run_coroutine_threadsafe(self.websocket.close(), self.loop)
                    future.result(timeout=0.5)
            except Exception:
                # Websocket kapatma başarısız olsa da devam et
                pass
        
        # Thread sonlandır
        if self.isRunning():
            self.quit()
            self.wait(1000)  # 1 saniye bekle

class VoiceRoomDialog(QDialog):
    def __init__(self, room_id, username, server_ip="localhost", parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"🎤 Sesli Sohbet - {room_id}")
        self.setMinimumSize(650, 550)
        
        # Pencere özelliklerini ayarla - minimize'ı devre dışı bırak ve pencereyi her zaman üstte tut
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowStaysOnTopHint)
        
        self.room_id = room_id
        self.username = username
        self.server_ip = server_ip
        self.voice_client = None
        
        self.setup_ui()
        self.connect_to_voice_room()
    
    def setup_ui(self):
        """Kullanıcı arayüzünü oluştur"""
        layout = QVBoxLayout()
        
        # Bağlantı durumu
        self.status_label = QLabel("Bağlantı kuruluyor...")
        self.status_label.setStyleSheet("color: orange; font-weight: bold;")
        layout.addWidget(self.status_label)
        
        # Oda ID'si gösterimi - kopyalanabilir
        room_id_group = QGroupBox("Oda Bilgileri")
        room_id_layout = QVBoxLayout()
        
        self.room_id_display = QLineEdit(f"{self.room_id}")
        self.room_id_display.setReadOnly(True)
        self.room_id_display.setAlignment(Qt.AlignCenter)
        self.room_id_display.setStyleSheet("""
            background-color: #f8f9fa; 
            border: 2px solid #007bff; 
            padding: 10px; 
            font-size: 16px; 
            font-weight: bold; 
            color: #007bff;
            border-radius: 5px;
        """)
        room_id_layout.addWidget(QLabel("Oda ID (Bu kodu arkadaşlarınızla paylaşın):"))
        room_id_layout.addWidget(self.room_id_display)
        
        # Kopyala butonu
        copy_layout = QHBoxLayout()
        self.copy_button = QPushButton("📋 Oda ID'sini Kopyala")
        self.copy_button.clicked.connect(self.copy_room_id)
        self.copy_button.setStyleSheet("background-color: #28a745; color: white; padding: 8px; font-weight: bold;")
        copy_layout.addWidget(self.copy_button)
        copy_layout.addStretch()
        room_id_layout.addLayout(copy_layout)
        
        room_id_group.setLayout(room_id_layout)
        layout.addWidget(room_id_group)
        
        # Kullanıcı listesi
        user_group = QGroupBox("Odadaki Kullanıcılar")
        user_layout = QVBoxLayout()
        self.user_list = QLabel(f"• {self.username} (Sen)")
        user_layout.addWidget(self.user_list)
        user_group.setLayout(user_layout)
        layout.addWidget(user_group)
        
        # Ses kontrolleri
        audio_group = QGroupBox("Ses Kontrolleri")
        audio_layout = QVBoxLayout()
        
        # Sadece mikrofon kontrolü - tek buton
        mic_layout = QHBoxLayout()
        self.mic_button = QPushButton("🎤 Mikrofonu Aç")
        self.mic_button.setCheckable(True)
        self.mic_button.clicked.connect(self.toggle_microphone)
        self.mic_button.setStyleSheet("font-size: 16px; padding: 15px; font-weight: bold;")
        mic_layout.addWidget(self.mic_button)
        
        # Ses durumu göstergesi
        self.audio_status = QLabel("🔊 Ses: Açık (Diğer kullanıcıları duyabilirsiniz)")
        self.audio_status.setStyleSheet("color: green; font-size: 12px; text-align: center;")
        mic_layout.addWidget(self.audio_status)
        
        audio_layout.addLayout(mic_layout)
        audio_group.setLayout(audio_layout)
        layout.addWidget(audio_group)
        
        # Chat alanı
        chat_group = QGroupBox("Sohbet")
        chat_layout = QVBoxLayout()
        
        self.chat_display = QTextEdit()
        self.chat_display.setReadOnly(True)
        self.chat_display.setMaximumHeight(150)
        chat_layout.addWidget(self.chat_display)
        
        # Mesaj giriş
        msg_layout = QHBoxLayout()
        self.message_input = QLineEdit()
        self.message_input.setPlaceholderText("Mesajınızı yazın...")
        self.message_input.returnPressed.connect(self.send_message)
        self.send_btn = QPushButton("Gönder")
        self.send_btn.clicked.connect(self.send_message)
        
        msg_layout.addWidget(self.message_input)
        msg_layout.addWidget(self.send_btn)
        chat_layout.addLayout(msg_layout)
        
        chat_group.setLayout(chat_layout)
        layout.addWidget(chat_group)
        
        # Oda bilgileri - sadece gerekli kısım
        info_layout = QHBoxLayout()
        
        self.close_btn = QPushButton("❌ Odadan Ayrıl")
        self.close_btn.clicked.connect(self.close_room)
        self.close_btn.setStyleSheet("background-color: #dc3545; color: white; padding: 8px 15px; font-weight: bold; border-radius: 5px;")
        
        info_layout.addStretch()
        info_layout.addWidget(self.close_btn)
        
        layout.addLayout(info_layout)
        self.setLayout(layout)
    
    def connect_to_voice_room(self):
        """Sesli sohbet odasına bağlan"""
        self.voice_client = VoiceClient(self.room_id, self.username, self.server_ip)
        
        # Sinyal bağlantıları
        self.voice_client.message_received.connect(self.on_message_received)
        self.voice_client.user_joined.connect(self.on_user_joined)
        self.voice_client.user_left.connect(self.on_user_left)
        self.voice_client.connection_status.connect(self.on_connection_status)
        
        self.voice_client.start()
    
    def toggle_microphone(self):
        """Mikrofonu aç/kapat"""
        if self.voice_client:
            if self.mic_button.isChecked():
                self.voice_client.start_recording()
                self.mic_button.setText("🔇 Mikrofonu Kapat")
                self.mic_button.setStyleSheet("font-size: 16px; padding: 15px; font-weight: bold; background-color: #dc3545; color: white;")
            else:
                self.voice_client.stop_recording()
                self.mic_button.setText("🎤 Mikrofonu Aç")
                self.mic_button.setStyleSheet("font-size: 16px; padding: 15px; font-weight: bold;")
    
    # toggle_speaker fonksiyonu kaldırıldı - artık ses her zaman açık
    
    def copy_room_id(self):
        """Oda ID'sini panoya kopyala"""
        from PyQt5.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        clipboard.setText(self.room_id)
        
        # Geçici olarak buton metnini değiştir
        original_text = self.copy_button.text()
        self.copy_button.setText("✅ Kopyalandı!")
        self.copy_button.setStyleSheet("background-color: #17a2b8; color: white; padding: 8px; font-weight: bold;")
        
        # 2 saniye sonra eski haline döndür
        QTimer.singleShot(2000, lambda: [
            self.copy_button.setText(original_text),
            self.copy_button.setStyleSheet("background-color: #28a745; color: white; padding: 8px; font-weight: bold;")
        ])
    
    def send_message(self):
        """Metin mesajı gönder"""
        text = self.message_input.text().strip()
        if text and self.voice_client:
            # Thread-safe mesaj gönderme kullan
            self.voice_client.queue_text_message(text)
            self.chat_display.append(f"<b>{self.username}:</b> {text}")
            self.message_input.clear()
    
    def on_message_received(self, username, message):
        """Mesaj alındığında"""
        self.chat_display.append(f"<b>{username}:</b> {message}")
    
    def on_user_joined(self, username, user_count):
        """Kullanıcı katıldığında"""
        self.chat_display.append(f"<i>{username} odaya katıldı. ({user_count} kişi)</i>")
        self.update_user_list()
    
    def on_user_left(self, username, user_count):
        """Kullanıcı ayrıldığında"""
        self.chat_display.append(f"<i>{username} odadan ayrıldı. ({user_count} kişi)</i>")
        self.update_user_list()
    
    def on_connection_status(self, connected):
        """Bağlantı durumu değiştiğinde"""
        if connected:
            self.status_label.setText("✅ Bağlantı başarılı!")
            self.status_label.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.status_label.setText("❌ Bağlantı kurulamadı!")
            self.status_label.setStyleSheet("color: red; font-weight: bold;")
    
    def update_user_list(self):
        """Kullanıcı listesini güncelle"""
        # Bu gerçek bir uygulamada sunucudan alınacak
        pass
    
    def close_room(self):
        """Odayı kapat"""
        try:
            if self.voice_client:
                self.voice_client.stop()
        except Exception as e:
            print(f"Voice client kapatma hatası: {e}")
        
        # Ana paneli tekrar göster
        if self.parent():
            self.parent().show_main_panel()
        
        self.close()
    
    def closeEvent(self, event):
        """Pencere kapatıldığında"""
        try:
            if self.voice_client:
                self.voice_client.stop()
        except Exception as e:
            print(f"Voice client kapatma hatası: {e}")
        
        # Ana paneli tekrar göster
        if self.parent():
            self.parent().show_main_panel()
            
        event.accept()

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

class MainPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("🎤 Sesli Sohbet Sistemi")
        self.setMinimumSize(500, 400)
        
        # Pencere ayarları - minimize butonunu kaldır ve pencereyi her zaman üstte tut
        self.setWindowFlags(Qt.Window | Qt.WindowCloseButtonHint | Qt.WindowStaysOnTopHint)
        
        layout = QVBoxLayout()
        layout.addStretch(1)

        # Başlık
        title = QLabel("🎤 Sesli Sohbet Sistemi")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 24px; font-weight: bold; color: #2c3e50; margin: 20px;")
        layout.addWidget(title)

        # Kullanıcı adı girişi
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Kullanıcı adınızı girin...")
        self.username_input.setStyleSheet("padding: 10px; font-size: 14px; margin: 10px;")
        layout.addWidget(QLabel("Kullanıcı Adı:"))
        layout.addWidget(self.username_input)

        # Sunucu IP ayarı (farklı bilgisayarlar için)
        server_group = QGroupBox("Sunucu Ayarları")
        server_layout = QVBoxLayout()
        
        self.server_ip_input = QLineEdit()
        self.server_ip_input.setPlaceholderText("localhost (aynı bilgisayar) veya sunucu IP adresi")
        self.server_ip_input.setText("localhost")
        self.server_ip_input.setStyleSheet("padding: 8px; font-size: 12px;")
        server_layout.addWidget(QLabel("Sunucu IP Adresi:"))
        server_layout.addWidget(self.server_ip_input)
        
        server_group.setLayout(server_layout)
        layout.addWidget(server_group)

        # Oda seçenekleri
        room_group = QGroupBox("Oda Seçenekleri")
        room_layout = QVBoxLayout()

        # Yeni oda oluştur
        self.create_btn = QPushButton("🆕 Yeni Oda Oluştur")
        self.create_btn.setFixedHeight(50)
        self.create_btn.setStyleSheet("font-size: 16px; font-weight: bold; background-color: #27ae60; color: white; padding: 10px;")
        self.create_btn.clicked.connect(self.create_voice_room)
        room_layout.addWidget(self.create_btn)

        # Odaya katıl
        join_layout = QHBoxLayout()
        self.room_id_input = QLineEdit()
        self.room_id_input.setPlaceholderText("Oda ID'sini girin...")
        self.room_id_input.setStyleSheet("padding: 8px; font-size: 14px;")
        
        self.join_btn = QPushButton("👥 Odaya Katıl")
        self.join_btn.setFixedHeight(40)
        self.join_btn.setStyleSheet("font-size: 14px; font-weight: bold; background-color: #3498db; color: white; padding: 10px;")
        self.join_btn.clicked.connect(self.join_voice_room)
        
        join_layout.addWidget(self.room_id_input)
        join_layout.addWidget(self.join_btn)
        room_layout.addLayout(join_layout)
        
        room_group.setLayout(room_layout)
        layout.addWidget(room_group)

        # Son oluşturulan oda bilgisi - daha görünür
        self.room_info_group = QGroupBox("Son Oluşturulan Oda")
        room_info_layout = QVBoxLayout()
        
        self.room_info = QLineEdit()
        self.room_info.setReadOnly(True)
        self.room_info.setAlignment(Qt.AlignCenter)
        self.room_info.setStyleSheet("""
            background-color: #e8f5e8; 
            border: 2px solid #28a745; 
            padding: 12px; 
            font-size: 14px; 
            font-weight: bold; 
            color: #155724;
            border-radius: 5px;
        """)
        room_info_layout.addWidget(self.room_info)
        
        # Ana panelde de kopyala butonu
        self.main_copy_button = QPushButton("📋 Oda ID'sini Kopyala")
        self.main_copy_button.clicked.connect(self.copy_main_room_id)
        self.main_copy_button.setStyleSheet("background-color: #007bff; color: white; padding: 8px; font-weight: bold;")
        self.main_copy_button.hide()  # Başlangıçta gizli
        room_info_layout.addWidget(self.main_copy_button)
        
        self.room_info_group.setLayout(room_info_layout)
        self.room_info_group.hide()  # Başlangıçta gizli
        layout.addWidget(self.room_info_group)

        # Sunucu kontrolü
        server_group = QGroupBox("Sunucu Kontrolü")
        server_layout = QHBoxLayout()
        
        self.start_server_btn = QPushButton("🖥️ Sunucuyu Başlat")
        self.start_server_btn.clicked.connect(self.start_server)
        self.start_server_btn.setStyleSheet("background-color: #e74c3c; color: white; padding: 8px;")
        
        self.server_status = QLabel("Sunucu Durumu: ❌ Kapalı")
        self.server_status.setStyleSheet("color: red; font-weight: bold;")
        
        server_layout.addWidget(self.start_server_btn)
        server_layout.addWidget(self.server_status)
        server_group.setLayout(server_layout)
        layout.addWidget(server_group)

        layout.addStretch(1)
        self.setLayout(layout)

    def start_server(self):
        """Sunucuyu başlat"""
        self.server_status.setText("Sunucu Durumu: 🟡 Başlatılıyor...")
        self.server_status.setStyleSheet("color: orange; font-weight: bold;")
        
        # Sunucuyu arka planda başlat
        threading.Thread(target=self.run_server, daemon=True).start()
    
    def run_server(self):
        """Sunucuyu arka planda çalıştır"""
        try:
            import subprocess
            import time
            
            # Önce mevcut server process'lerini kontrol et
            try:
                import psutil
                for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                    if proc.info['name'] and 'python' in proc.info['name'].lower():
                        cmdline = proc.info.get('cmdline', [])
                        if any('voice_server.py' in arg for arg in cmdline):
                            print(f"Mevcut sunucu bulundu (PID: {proc.info['pid']}), kapatılıyor...")
                            proc.terminate()
                            time.sleep(1)
            except ImportError:
                print("psutil kütüphanesi yok, mevcut sunucu kontrolü atlanıyor")
            
            # Sunucuyu başlat
            process = subprocess.Popen([
                "D:/Users/vb40976/AppData/Local/Programs/Python/Python313/python.exe",
                "d:\\Users\\vb40976\\Desktop\\perfo meet\\voice_server.py"
            ], 
            creationflags=subprocess.CREATE_NEW_CONSOLE,  # Yeni konsol penceresi
            cwd="d:\\Users\\vb40976\\Desktop\\perfo meet"
            )
            
            # Sunucu durumunu güncelle
            def update_status():
                self.server_status.setText("Sunucu Durumu: ✅ Çalışıyor")
                self.server_status.setStyleSheet("color: green; font-weight: bold;")
            
            QTimer.singleShot(3000, update_status)
            
        except Exception as e:
            print(f"Sunucu başlatma hatası: {e}")
            self.server_status.setText("Sunucu Durumu: ❌ Hata!")
            self.server_status.setStyleSheet("color: red; font-weight: bold;")

    def create_voice_room(self):
        """Yeni sesli sohbet odası oluştur"""
        username = self.username_input.text().strip()
        if not username:
            self.username_input.setStyleSheet("padding: 10px; font-size: 14px; margin: 10px; border: 2px solid red;")
            return
        
        self.username_input.setStyleSheet("padding: 10px; font-size: 14px; margin: 10px;")
        
        self.current_room_id = "Room" + ''.join(random.choices(string.ascii_letters + string.digits, k=8))
        
        # Oda bilgisini göster
        self.room_info.setText(f"Oda ID: {self.current_room_id}")
        self.room_info_group.show()
        self.main_copy_button.show()
        
        # Sesli sohbet odasını aç
        self.open_voice_room(self.current_room_id, username)
    
    def copy_main_room_id(self):
        """Ana panelden oda ID'sini kopyala"""
        if hasattr(self, 'current_room_id'):
            clipboard = QApplication.clipboard()
            clipboard.setText(self.current_room_id)
            
            # Geçici olarak buton metnini değiştir
            original_text = self.main_copy_button.text()
            self.main_copy_button.setText("✅ Kopyalandı!")
            self.main_copy_button.setStyleSheet("background-color: #17a2b8; color: white; padding: 8px; font-weight: bold;")
            
            # 2 saniye sonra eski haline döndür
            QTimer.singleShot(2000, lambda: [
                self.main_copy_button.setText(original_text),
                self.main_copy_button.setStyleSheet("background-color: #007bff; color: white; padding: 8px; font-weight: bold;")
            ])

    def join_voice_room(self):
        """Mevcut odaya katıl"""
        username = self.username_input.text().strip()
        room_id = self.room_id_input.text().strip()
        
        if not username:
            self.username_input.setStyleSheet("padding: 10px; font-size: 14px; margin: 10px; border: 2px solid red;")
            return
        
        if not room_id:
            self.room_id_input.setStyleSheet("padding: 8px; font-size: 14px; border: 2px solid red;")
            return
        
        self.username_input.setStyleSheet("padding: 10px; font-size: 14px; margin: 10px;")
        self.room_id_input.setStyleSheet("padding: 8px; font-size: 14px;")
        
        # Sesli sohbet odasını aç
        self.open_voice_room(room_id, username)

    def open_voice_room(self, room_id, username):
        """Sesli sohbet odasını aç"""
        # Ana paneli gizle
        self.hide()
        
        # Server IP'sini al
        server_ip = self.server_ip_input.text().strip() or "localhost"
        
        self.voice_dialog = VoiceRoomDialog(room_id, username, server_ip, self)
        # Modal olmayan pencere olarak aç
        self.voice_dialog.show()
        
        # Oda penceresi kapandığında ana paneli tekrar göster
        self.voice_dialog.finished.connect(self.show_main_panel)
    
    def show_main_panel(self):
        """Ana paneli tekrar göster"""
        self.show()
        self.raise_()  # Pencereyi öne getir
        self.activateWindow()  # Pencereyi aktif yap

if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainPanel()
    window.show()
    sys.exit(app.exec_())