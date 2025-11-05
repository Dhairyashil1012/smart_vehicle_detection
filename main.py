# main.py
from fastapi import FastAPI, Request, UploadFile, File, Form, Body
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from detector import generate_frames, get_latest_counts, init_db
import os
import shutil
import sqlite3
import csv

# Initialize DB
init_db()

app = FastAPI(title="Smart Vehicle Detection Advanced")

# Upload folder
UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Static folder
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

# Global video source
VIDEO_SOURCE = 0

# Alert thresholds
ALERT_THRESHOLDS = {"car": 10, "truck": 5, "bus": 3, "motorbike": 8}

# ---------- Frontend ---------- #
@app.get("/")
def index():
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Smart Vehicle Detection Advanced</title>
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    </head>
    <body class="p-4">
        <h1>Smart Vehicle Detection System</h1>

        <form id="sourceForm" method="POST" enctype="multipart/form-data">
            <label>Choose Video Source:</label>
            <select name="source_type" id="source_type" class="form-select mb-2">
                <option value="webcam">Webcam</option>
                <option value="file">Upload Video</option>
                <option value="path">Video Path</option>
            </select>

            <div id="fileInputDiv" style="display:none;" class="mb-2">
                <input type="file" name="video_file" class="form-control">
            </div>

            <div id="pathInputDiv" style="display:none;" class="mb-2">
                <input type="text" name="video_path" placeholder="Enter video path" class="form-control">
            </div>

            <button type="submit" class="btn btn-primary mb-4">Set Source</button>
        </form>

        <div>
            <img id="video_stream" src="/video_feed" width="800"/>
        </div>

        <h2 class="mt-3">Vehicle Counts:</h2>
        <ul id="counts" class="list-group mb-3">
            <li class="list-group-item">Cars: 0</li>
            <li class="list-group-item">Trucks: 0</li>
            <li class="list-group-item">Buses: 0</li>
            <li class="list-group-item">Motorbikes: 0</li>
        </ul>

        <h2>Alerts:</h2>
        <ul id="alerts" class="list-group mb-3"></ul>

        <a href="/download" class="btn btn-success mb-3">Download Vehicle Counts Report</a>

        <h2>Vehicle Counts Over Time</h2>
        <canvas id="vehicleChart" width="800" height="400"></canvas>

        <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
        <script>
        // Show/hide input fields
        const sourceType = document.getElementById("source_type");
        const fileDiv = document.getElementById("fileInputDiv");
        const pathDiv = document.getElementById("pathInputDiv");
        sourceType.addEventListener("change", () => {
            fileDiv.style.display = sourceType.value === "file" ? "block" : "none";
            pathDiv.style.display = sourceType.value === "path" ? "block" : "none";
        });

        // Update counts every 0.5 sec
        async function updateCounts() {
            const res = await fetch('/detect');
            const data = await res.json();
            document.getElementById('counts').innerHTML = `
                <li class="list-group-item">Cars: ${data.car}</li>
                <li class="list-group-item">Trucks: ${data.truck}</li>
                <li class="list-group-item">Buses: ${data.bus}</li>
                <li class="list-group-item">Motorbikes: ${data.motorbike}</li>
            `;
        }
        setInterval(updateCounts, 500);

        // Update alerts every 1 sec
        async function updateAlerts() {
            const res = await fetch('/alerts');
            const data = await res.json();
            const alertsList = document.getElementById('alerts');
            if (data.alerts.length === 0) {
                alertsList.innerHTML = '<li class="list-group-item">No alerts</li>';
            } else {
                alertsList.innerHTML = data.alerts.map(a => `<li class="list-group-item list-group-item-danger">${a}</li>`).join('');
            }
        }
        setInterval(updateAlerts, 1000);

        // Chart.js setup
        const ctx = document.getElementById('vehicleChart').getContext('2d');
        const vehicleChart = new Chart(ctx, {
            type: 'line',
            data: { labels: [], datasets: [
                {label: 'Cars', data: [], borderColor: 'blue', fill: false},
                {label: 'Trucks', data: [], borderColor: 'red', fill: false},
                {label: 'Buses', data: [], borderColor: 'green', fill: false},
                {label: 'Motorbikes', data: [], borderColor: 'orange', fill: false},
            ]},
            options: {responsive: true, animation: false}
        });

        async function updateChart() {
            const res = await fetch('/stats?limit=30');
            const data = await res.json();
            vehicleChart.data.labels = data.map(d => new Date(d.timestamp).toLocaleTimeString());
            vehicleChart.data.datasets[0].data = data.map(d => d.car);
            vehicleChart.data.datasets[1].data = data.map(d => d.truck);
            vehicleChart.data.datasets[2].data = data.map(d => d.bus);
            vehicleChart.data.datasets[3].data = data.map(d => d.motorbike);
            vehicleChart.update();
        }
        setInterval(updateChart, 2000);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(html_content)


# ---------- Set video source ---------- #
@app.post("/")
async def set_source(
    source_type: str = Form(...),
    video_file: UploadFile = File(None),
    video_path: str = Form(None)
):
    global VIDEO_SOURCE
    if source_type == "webcam":
        VIDEO_SOURCE = 0
    elif source_type == "file" and video_file:
        saved_path = os.path.join(UPLOAD_DIR, video_file.filename)
        with open(saved_path, "wb") as f:
            shutil.copyfileobj(video_file.file, f)
        VIDEO_SOURCE = saved_path
    elif source_type == "path" and video_path:
        VIDEO_SOURCE = video_path.replace("\\\\", "\\").replace("/", "\\")
    return HTMLResponse(content="<script>window.location='/'</script>")


# ---------- Video Feed ---------- #
@app.get("/video_feed")
def video_feed():
    return StreamingResponse(generate_frames(VIDEO_SOURCE),
                             media_type='multipart/x-mixed-replace; boundary=frame')


# ---------- Latest Counts ---------- #
@app.get("/detect")
def detect_vehicles():
    counts = get_latest_counts()
    return JSONResponse(content=counts)


# ---------- Stats for Charts ---------- #
@app.get("/stats")
def get_stats(limit: int = 50):
    conn = sqlite3.connect("vehicle_counts.db")
    c = conn.cursor()
    c.execute("SELECT timestamp, car, truck, bus, motorbike FROM counts ORDER BY timestamp DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    rows.reverse()
    data = [{"timestamp": t, "car": car, "truck": truck, "bus": bus, "motorbike": motorbike} for t, car, truck, bus, motorbike in rows]
    return JSONResponse(content=data)


# ---------- Alerts ---------- #
@app.get("/alerts")
def get_alerts():
    counts = get_latest_counts()
    alerts = []
    for vehicle, threshold in ALERT_THRESHOLDS.items():
        if counts.get(vehicle, 0) > threshold:
            alerts.append(f"{vehicle.capitalize()} count exceeded threshold ({counts[vehicle]} > {threshold})")
    return JSONResponse({"alerts": alerts})


# ---------- Update Alert Thresholds ---------- #
@app.post("/update_thresholds")
def update_thresholds(thresholds: dict = Body(...)):
    global ALERT_THRESHOLDS
    ALERT_THRESHOLDS.update(thresholds)
    return {"message": "Thresholds updated", "thresholds": ALERT_THRESHOLDS}


# ---------- Download CSV Report ---------- #
@app.get("/download")
def download_csv():
    conn = sqlite3.connect("vehicle_counts.db")
    c = conn.cursor()
    c.execute("SELECT timestamp, car, truck, bus, motorbike FROM counts ORDER BY timestamp ASC")
    rows = c.fetchall()
    conn.close()

    csv_path = "vehicle_counts_report.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["timestamp", "car", "truck", "bus", "motorbike"])
        writer.writerows(rows)

    return FileResponse(csv_path, media_type="text/csv", filename="vehicle_counts_report.csv")
