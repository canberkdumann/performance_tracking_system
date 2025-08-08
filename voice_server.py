#!/usr/bin/env python3
"""
Sesli Sohbet Sunucusu
Real-time voice chat server using WebSockets
"""

import asyncio
import websockets
import json
import logging
from typing import Set, Dict, Any
import uuid
import socket

# Loglama ayarları
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def find_free_port(start_port=8765):
    """Boş port bul"""
    for port in range(start_port, start_port + 100):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(('localhost', port))
                return port
        except OSError:
            continue
    raise RuntimeError("Boş port bulunamadı")

class VoiceChatServer:
    def __init__(self):
        self.rooms: Dict[str, Set] = {}
        self.user_rooms: Dict = {}
        self.user_names: Dict = {}
        
    async def register_user(self, websocket, room_id: str, username: str):
        """Kullanıcıyı odaya kaydet"""
        if room_id not in self.rooms:
            self.rooms[room_id] = set()
        
        self.rooms[room_id].add(websocket)
        self.user_rooms[websocket] = room_id
        self.user_names[websocket] = username
        
        logger.info(f"Kullanıcı {username} odaya katıldı: {room_id}")
        
        # Diğer kullanıcılara bildir
        await self.broadcast_to_room(room_id, {
            "type": "user_joined",
            "username": username,
            "user_count": len(self.rooms[room_id])
        }, exclude=websocket)
        
        # Yeni kullanıcıya mevcut kullanıcıları bildir
        await websocket.send(json.dumps({
            "type": "room_info",
            "user_count": len(self.rooms[room_id]),
            "users": [self.user_names[ws] for ws in self.rooms[room_id] if ws != websocket]
        }))
    
    async def unregister_user(self, websocket):
        """Kullanıcıyı sistemden çıkar"""
        if websocket in self.user_rooms:
            room_id = self.user_rooms[websocket]
            username = self.user_names.get(websocket, "Bilinmeyen")
            
            self.rooms[room_id].discard(websocket)
            del self.user_rooms[websocket]
            del self.user_names[websocket]
            
            logger.info(f"Kullanıcı {username} odadan ayrıldı: {room_id}")
            
            # Diğer kullanıcılara bildir
            if self.rooms[room_id]:  # Eğer odada başka kullanıcı varsa
                await self.broadcast_to_room(room_id, {
                    "type": "user_left",
                    "username": username,
                    "user_count": len(self.rooms[room_id])
                })
            else:
                # Oda boşsa sil
                del self.rooms[room_id]
    
    async def broadcast_to_room(self, room_id: str, message: Dict[str, Any], exclude=None):
        """Odadaki tüm kullanıcılara mesaj gönder"""
        if room_id not in self.rooms:
            return
            
        message_str = json.dumps(message)
        disconnected = set()
        
        for websocket in self.rooms[room_id]:
            if websocket == exclude:
                continue
            try:
                await websocket.send(message_str)
            except websockets.exceptions.ConnectionClosed:
                disconnected.add(websocket)
        
        # Bağlantısı kopan kullanıcıları temizle
        for websocket in disconnected:
            await self.unregister_user(websocket)
    
    async def handle_voice_data(self, websocket, data: bytes):
        """Ses verisini odadaki diğer kullanıcılara ilet"""
        if websocket in self.user_rooms:
            room_id = self.user_rooms[websocket]
            username = self.user_names[websocket]
            
            # Ses verisini diğer kullanıcılara gönder
            for other_websocket in self.rooms[room_id]:
                if other_websocket != websocket:
                    try:
                        await other_websocket.send(data)
                    except websockets.exceptions.ConnectionClosed:
                        pass
    
    async def handle_client(self, websocket):
        """WebSocket bağlantısını işle"""
        logger.info(f"Yeni bağlantı: {websocket.remote_address}")
        
        try:
            async for message in websocket:
                try:
                    if isinstance(message, str):
                        # JSON mesajları işle
                        data = json.loads(message)
                        
                        if data["type"] == "join_room":
                            await self.register_user(
                                websocket, 
                                data["room_id"], 
                                data["username"]
                            )
                        
                        elif data["type"] == "text_message":
                            # Metin mesajını odaya yayınla
                            room_id = self.user_rooms[websocket]
                            await self.broadcast_to_room(room_id, {
                                "type": "text_message",
                                "username": self.user_names[websocket],
                                "message": data["message"]
                            }, exclude=websocket)
                    
                    elif isinstance(message, bytes):
                        # Ses verisi - binary data
                        await self.handle_voice_data(websocket, message)
                        
                except json.JSONDecodeError:
                    logger.error("Geçersiz JSON mesajı alındı")
                except KeyError as e:
                    logger.error(f"Eksik alan: {e}")
                    
        except websockets.exceptions.ConnectionClosed:
            logger.info(f"Bağlantı kapandı: {websocket.remote_address}")
        finally:
            await self.unregister_user(websocket)

async def main():
    """Sunucuyu başlat"""
    server = VoiceChatServer()
    
    # Boş port bul
    port = find_free_port()
    
    logger.info("Sesli sohbet sunucusu başlatılıyor...")
    logger.info(f"Server: ws://localhost:{port}")
    
    start_server = websockets.serve(
        server.handle_client,
        "localhost",
        port,
        ping_interval=20,
        ping_timeout=10
    )
    
    await start_server
    logger.info(f"Sunucu hazır! Port {port} üzerinde bağlantı bekleniyor...")
    
    # Port bilgisini dosyaya yaz
    with open("server_port.txt", "w") as f:
        f.write(str(port))
    
    # Sunucuyu sürekli çalıştır
    await asyncio.Future()  # Bu satır sunucuyu sürekli açık tutar

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Sunucu kapatılıyor...")
