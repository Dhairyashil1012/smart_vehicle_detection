# detector.py
import cv2
from ultralytics import YOLO
import numpy as np
import sqlite3
from datetime import datetime
import threading

# Vehicle mapping for YOLO class names
VEHICLE_CLASSES_MAP = {
    "car": "car",
    "truck": "truck",
    "bus": "bus",
    "motorbike": "motorbike"
}

# Global latest counts for API
latest_counts = {"car": 0, "truck": 0, "bus": 0, "motorbike": 0}

# Load YOLOv8 model
model = YOLO("yolov8n.pt", task="detect")  # path to weights

DB_PATH = "vehicle_counts.db"

# Initialize SQLite database
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS counts (
            timestamp TEXT,
            car INTEGER,
            truck INTEGER,
            bus INTEGER,
            motorbike INTEGER
        )
    """)
    conn.commit()
    conn.close()

# Log counts to SQLite
def log_counts(counts):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        INSERT INTO counts (timestamp, car, truck, bus, motorbike)
        VALUES (?, ?, ?, ?, ?)
    """, (datetime.now().isoformat(), counts["car"], counts["truck"], counts["bus"], counts["motorbike"]))
    conn.commit()
    conn.close()

# Process a single frame and return annotated frame
def process_frame(frame):
    global latest_counts
    results = model(frame)[0]

    counts = {v: 0 for v in VEHICLE_CLASSES_MAP.values()}

    if hasattr(results, "boxes") and results.boxes is not None:
        for box, cls_id, conf in zip(results.boxes.xyxy, results.boxes.cls, results.boxes.conf):
            class_id = int(cls_id)
            class_name = model.names[class_id]

            if class_name in VEHICLE_CLASSES_MAP:
                mapped_name = VEHICLE_CLASSES_MAP[class_name]
                counts[mapped_name] += 1

                x1, y1, x2, y2 = map(int, box)
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                label = f"{mapped_name} {conf:.2f}"
                cv2.putText(frame, label, (x1, y1 - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

    latest_counts = counts
    log_counts(counts)

    overlay_text = " | ".join([f"{k.capitalize()}s: {v}" for k, v in counts.items()])
    cv2.putText(frame, overlay_text, (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
    return frame

# Generator function for StreamingResponse
def generate_frames(source=0):
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video source {source}")

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = process_frame(frame)
        ret, buffer = cv2.imencode(".jpg", frame)
        frame_bytes = buffer.tobytes()

        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

    cap.release()

# Return latest counts
def get_latest_counts():
    return latest_counts
