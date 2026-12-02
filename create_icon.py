"""Build the companion's vector-drawn Windows icon at multiple resolutions."""
import sys
import struct
from pathlib import Path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'vendor'))
from PySide6.QtCore import Qt, QRectF, QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter, QPainterPath, QLinearGradient, QColor, QPen

def draw(size):
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 256, size / 256)
    gradient = QLinearGradient(200, 0, 45, 256)
    for at, color in [(0, '#5958dc'), (.32, '#ab27b9'), (.62, '#ed2874'), (.84, '#ff8235'), (1, '#ffcf61')]:
        gradient.setColorAt(at, QColor(color))
    p.setPen(Qt.NoPen)
    p.setBrush(gradient)
    p.drawRoundedRect(QRectF(4, 4, 248, 248), 57, 57)
    p.setBrush(Qt.white)
    p.drawRoundedRect(QRectF(102, 49, 52, 105), 26, 26)
    pen = QPen(Qt.white, 12, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(82, 119)
    path.lineTo(82, 130)
    path.cubicTo(82, 191, 174, 191, 174, 130)
    path.lineTo(174, 119)
    p.drawPath(path)
    p.drawLine(128, 177, 128, 205)
    p.drawLine(107, 205, 149, 205)
    p.end()
    return image

draw(512).save(str(ROOT / 'companion-icon.png'))
sizes = [16, 24, 32, 48, 64, 128, 256]
payloads = []
for size in sizes:
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    draw(size).save(buffer, 'PNG')
    payloads.append(bytes(buffer.data()))
offset = 6 + 16 * len(sizes)
entries = []
for size, payload in zip(sizes, payloads):
    entries.append(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(payload), offset))
    offset += len(payload)
(ROOT / 'companion.ico').write_bytes(struct.pack('<HHH', 0, 1, len(sizes)) + b''.join(entries) + b''.join(payloads))
print('Created companion.ico and companion-icon.png')
