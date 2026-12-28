from flask import Flask, request, jsonify, send_from_directory, render_template_string
from flask_socketio import SocketIO
from flask_mqtt import Mqtt
import mysql.connector
import os
import json
import ssl
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'uploads'

# Cấu hình kết nối MQTT Broker qua cổng bảo mật 8883 (TLS)
app.config['MQTT_BROKER_URL'] = '192.168.22.132'
app.config['MQTT_BROKER_PORT'] = 8883
app.config['MQTT_USERNAME'] = 'ota_user'
app.config['MQTT_PASSWORD'] = '123456'
app.config['MQTT_KEEPALIVE'] = 60
app.config['MQTT_TLS_ENABLED'] = True
app.config['MQTT_TLS_VERSION'] = ssl.PROTOCOL_TLSv1_2
app.config['MQTT_TLS_CA_CERTS'] = 'C:/mqtt_tls/ca.crt'
app.config['MQTT_TLS_INSECURE'] = True

# --- KHẮC PHỤC LỖI TREO LUỒNG MQTT---
# Ép SocketIO dùng chế độ threading tiêu chuẩn để không chặn luồng lắng nghe của Flask-MQTT
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# Khởi tạo Flask-MQTT theo cách chuẩn hóa ứng dụng nền
mqtt = Mqtt()
mqtt.init_app(app)

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

def get_db_connection():
    return mysql.connector.connect(
        host="localhost", user="root", password="", database="ota_system"
    )

# Thêm hàm theo dõi log chi tiết từ Mosquitto Broker để debug trực tiếp trong CMD Python
@mqtt.on_log()
def handle_logging(client, userdata, level, buf):
    print(f"LOG MOSQUITTO CHI TIẾT: {buf}")

@mqtt.on_connect()
def handle_connect(client, userdata, flags, rc):
    mqtt.subscribe('device/+/status')
    mqtt.subscribe('device/+/ota')
    mqtt.subscribe('device/+/log')
    print("LOG: Dashboard đã kết nối Broker thành công qua cổng 8883 (TLS)!")

@mqtt.on_message()
def handle_mqtt_message(client, userdata, message):
    payload = message.payload.decode()
    topic = message.topic

    # In log kiểm tra tin nhắn ra màn hình cmd ngay lập tức khi có tin tới
    print(f"🔥 CÓ TIN NHẮN MQTT MỚI! Topic: {topic} | Payload: {payload}")

    try:
        data = json.loads(payload)
        device_id = data.get('device_id', 'esp32_01')
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # 1. Xử lý dữ liệu Telemetry / Trạng thái hoạt động của mạch
        if 'status' in topic:
            version = data.get('version', 'v1.0.0')
            temp = data.get('temperature', 0.0)
            hum = data.get('humidity', 0.0)
            mq2 = data.get('mq2', 0)

            # CẬP NHẬT VÔ ĐIỀU KIỆN: Cứ mạch báo bản gì lên (qua cáp hay OTA), DB lưu đúng bản đó
            cursor.execute("""
                INSERT INTO devices (device_id, firmware_version, ota_status)
                VALUES (%s, %s, 'idle')
                ON DUPLICATE KEY UPDATE firmware_version=%s, last_seen=NOW()
            """, (device_id, version, version))

            log_msg = f"Dữ liệu cảm biến - Temp: {temp}°C, Hum: {hum}%, Gas: {mq2} PPM"
            cursor.execute("""
                INSERT INTO logs (log_type, device_id, message)
                VALUES ('connection', %s, %s)
            """, (device_id, log_msg))
            conn.commit()

            # Bắn dữ liệu thời gian thực xuống giao diện qua SocketIO
            socketio.emit('update_sensor', {
                'device_id': device_id, 'version': version, 'temp': temp, 'hum': hum, 'mq2': mq2,
                'log_msg': log_msg
            })

        # 2. Xử lý dữ liệu tiến trình OTA hoặc Log hệ thống từ mạch
        elif 'ota' in topic or 'log' in topic:
            progress = data.get('progress', 0)
            status_msg = data.get('log', data.get('message', ''))
            ota_status = data.get('ota_status', 'ota')
            log_type = data.get('log_type', 'ota')

            if ota_status == 'fail' or log_type == 'security':
                current_type = 'security' if log_type == 'security' else 'error'
            else:
                current_type = 'ota'

            cursor.execute("UPDATE devices SET ota_status=%s WHERE device_id=%s", (status_msg if status_msg else ota_status, device_id))

            cursor.execute("""
                INSERT INTO logs (log_type, device_id, message)
                VALUES (%s, %s, %s)
            """, (current_type, device_id, status_msg if status_msg else ota_status))
            conn.commit()

            socketio.emit('update_ota_progress', {
                'device_id': device_id, 'progress': progress, 'status_msg': status_msg if status_msg else ota_status, 'log_type': current_type
            })

        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Lỗi đồng bộ dữ liệu: {e}")

@app.route('/api/ota/upload', methods=['POST'])
def upload_ota_files():
    if 'firmware' not in request.files or 'signature' not in request.files:
        return jsonify({"status": "error", "message": "Yêu cầu cung cấp đầy đủ file Firmware và Chữ ký số!"}), 400

    version = request.form.get('version', 'v1.0.1')
    firmware_file = request.files['firmware']
    signature_file = request.files['signature']

    if firmware_file.filename == '' or signature_file.filename == '':
        return jsonify({"status": "error", "message": "Tên file không hợp lệ!"}), 400

    f_name = secure_filename(firmware_file.filename)
    s_name = secure_filename(signature_file.filename)

    f_path = os.path.join(app.config['UPLOAD_FOLDER'], f_name)
    s_path = os.path.join(app.config['UPLOAD_FOLDER'], s_name)

    firmware_file.save(f_path)
    signature_file.save(s_path)

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        INSERT INTO firmwares (version, file_path, signature_path)
        VALUES (%s, %s, %s)
        ON DUPLICATE KEY UPDATE file_path=%s, signature_path=%s
    """, (version, f_path, s_path, f_path, s_path))

    cursor.execute("""
        INSERT INTO logs (log_type, device_id, message)
        VALUES ('ota', 'SYSTEM', %s)
    """, (f"Đã đăng tải phiên bản mới thành công trên máy chủ: {version}",))

    conn.commit()
    cursor.close()
    conn.close()

    return jsonify({"status": "success", "message": f"Upload thành công phiên bản {version}!"})

@app.route('/api/ota/trigger', methods=['POST'])
def trigger_ota():
    req_data = request.json
    device_id = req_data.get('device_id')

    if not device_id:
        return jsonify({"status": "error", "message": "Chưa chọn ID thiết bị!"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE devices SET ota_status = 'TRIGGERED_BY_USER' WHERE device_id = %s", (device_id,))
    conn.commit()
    cursor.close()
    conn.close()

    # Đồng thời bắn tín hiệu MQTT lệnh bắt đầu chu trình sang ESP32
    mqtt.publish(f"device/{device_id}/update", "START_OTA")

    return jsonify({"status": "success", "message": f"Đã phát lệnh cưỡng bức kiểm tra nâng cấp tới {device_id}!"})

@app.route('/dashboard')
def dashboard():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM devices")
    devices_list = cursor.fetchall()
    cursor.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 12")
    logs_list = cursor.fetchall()
    cursor.close()
    conn.close()

    html_code = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>IoT Secure OTA Dashboard</title>
        <script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.0.1/socket.io.js"></script>
        <style>
            body { font-family: 'Segoe UI', Tahoma, sans-serif; background: #0f172a; color: #e2e8f0; padding: 25px; margin: 0; }
            .container { max-width: 1200px; margin: 0 auto; }
            .card { background: #1e293b; padding: 20px; border-radius: 8px; border: 1px solid #334155; margin-bottom: 20px; }
            .grid { display: grid; grid-template-columns: 2fr 1fr; gap: 20px; }
            h2, h3 { color: #f8fafc; border-bottom: 2px solid #334155; padding-bottom: 6px; margin-top: 0; }
            table { width: 100%; border-collapse: collapse; margin-top: 10px; }
            th, td { padding: 12px; text-align: left; border-bottom: 1px solid #334155; }
            th { background: #334155; color: #deff9a; }
            .btn { background: #10b981; color: white; border: none; padding: 6px 12px; border-radius: 4px; cursor: pointer; font-weight: bold; }
            .btn-danger { background: #ef4444; } .btn-danger:hover { background: #dc2626; }
            .progress-container { background: #334155; border-radius: 10px; height: 18px; width: 100%; overflow: hidden; margin: 12px 0; }
            .progress-bar { background: #10b981; height: 100%; width: 0%; transition: width 0.2s; }
            .badge { padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: bold; }
            .bg-connection { background: #0284c7; } .bg-ota { background: #d97706; } .bg-security { background: #b91c1c; } .bg-error { background: #7c2d12; }
            input[type="text"], input[type="file"] { background: #0f172a; border: 1px solid #475569; color: white; padding: 8px; border-radius: 4px; margin-bottom: 12px; width: 93%; }
        </style>
    </head>
    <body>
        <div class="container">
            <h2>HỆ THỐNG GIÁM SÁT OTA NHÓM 8</h2>

            <div class="grid">
                <div class="card">
                    <h3>Danh Sách Quản Lý Thiết Bị</h3>
                    <table>
                        <thead>
                            <tr><th>Device ID</th><th>Firmware Version</th><th>Trạng Thái</th><th> </th></tr>
                        </thead>
                        <tbody id="device-tbody">
                            {% for dev in devices_list %}
                            <tr>
                                <td>{{ dev.device_id }}</td>
                                <td id="v-{{ dev.device_id }}">{{ dev.firmware_version }}</td>
                                <td><span style="color:#10b981; font-weight:bold;">● Online</span></td>
                                <td><button class="btn btn-danger" onclick="triggerOTA('{{ dev.device_id }}')">Phát Lệnh OTA</button></td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>

                    <h3 style="margin-top:25px;">Dữ Liệu Cảm Biến </h3>
                    <p style="background: #0f172a; padding: 12px; border-radius: 6px; border: 1px solid #334155;">
                        Thiết bị: <span id="cur-dev" style="color:#deff9a; font-weight:bold;">Đang đợi mạch gửi tin...</span> |
                        Nhiệt độ: <span id="cur-temp" style="color:#38bdf8; font-weight:bold;">0</span> °C |
                        Độ ẩm: <span id="cur-hum" style="color:#38bdf8; font-weight:bold;">0</span> % |
                        Khí Gas: <span id="cur-mq2" style="color:#38bdf8; font-weight:bold;">0</span> PPM
                    </p>
                </div>

                <div class="card">
                    <h3>Đăng Tải Bản Cập Nhật</h3>
                    <form id="upload-form">
                        <label>Nhập phiên bản mới:</label>
                        <input type="text" id="form-version" value="v1.0.1" required>
                        <label>Chọn file Firmware (.bin):</label>
                        <input type="file" id="form-bin" required>
                        <label>Chọn file Chữ ký số (.sig):</label>
                        <input type="file" id="form-sig" required>
                        <button type="button" class="btn" onclick="uploadFiles()" style="width:100%; padding: 10px; margin-top:5px;">Upload lên Máy Chủ</button>
                    </form>
                </div>
            </div>

            <div class="card">
                <h3> Tiến Trình Nâng Cấp Firmware</h3>
                <p>Mạch đang thực thi: <span id="ota-dev" style="color:#deff9a; font-weight:bold;">Không có</span></p>
                <div class="progress-container"><div id="ota-progress" class="progress-bar"></div></div>
                <p>Trạng thái OTA: <span id="ota-status-text" style="color:#fbbf24; font-weight:bold;">Hệ thống đang chờ lệnh...</span></p>
            </div>

            <div class="card">
                <h3>Lịch Sử Trạng Thái Hệ Thống (Audit Logs)</h3>
                <table>
                    <thead>
                        <tr><th style="width: 15%;">Phân Loại Log</th><th style="width: 15%;">Device ID</th><th>Hoạt Động</th></tr>
                    </thead>
                    <tbody id="log-tbody">
                        {% for log in logs_list %}
                        <tr>
                            <td><span class="badge bg-{{ log.log_type }}">{{ log.log_type }}</span></td>
                            <td>{{ log.device_id }}</td>
                            <td>{{ log.message }}</td>
                        </tr>
                        {% endfor %}
                    </tbody>
                </table>
            </div>
        </div>

        <script>
            var socket = io();

            socket.on('update_sensor', function(data) {
                document.getElementById('cur-dev').innerText = data.device_id;
                document.getElementById('cur-temp').innerText = data.temp;
                document.getElementById('cur-hum').innerText = data.hum;
                document.getElementById('cur-mq2').innerText = data.mq2;
                if(document.getElementById('v-' + data.device_id)) {
                    document.getElementById('v-' + data.device_id).innerText = data.version;
                }
                addNewLog('connection', data.device_id, data.log_msg);
            });

            socket.on('update_ota_progress', function(data) {
                document.getElementById('ota-dev').innerText = data.device_id;
                document.getElementById('ota-progress').style.width = data.progress + '%';
                document.getElementById('ota-status-text').innerText = data.status_msg;

                if (data.progress === 100) {
                    document.getElementById('ota-status-text').style.color = '#10b981';
                }
                addNewLog(data.log_type, data.device_id, data.status_msg);
            });

            function uploadFiles() {
                var formData = new FormData();
                formData.append('version', document.getElementById('form-version').value);
                formData.append('firmware', document.getElementById('form-bin').files[0]);
                formData.append('signature', document.getElementById('form-sig').files[0]);

                fetch('/api/ota/upload', { method: 'POST', body: formData })
                .then(res => res.json())
                .then(data => {
                    alert(data.message);
                    location.reload();
                });
            }

            function triggerOTA(deviceId) {
                document.getElementById('ota-status-text').innerText = "Đang gửi tín hiệu kích hoạt chu trình OTA...";
                fetch('/api/ota/trigger', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ device_id: deviceId })
                })
                .then(res => res.json())
                .then(data => console.log("Hệ thống đã phát lệnh kích hoạt nâng cấp thành công!"));
            }

            function addNewLog(type, devId, msg) {
                var tbody = document.getElementById('log-tbody');
                var row = tbody.insertRow(0);
                row.innerHTML = `<td><span class="badge bg-${type}">${type}</span></td><td>${devId}</td><td>${msg}</td>`;
                if(tbody.rows.length > 12) { tbody.deleteRow(12); }
            }
        </script>
    </body>
    </html>
    """
    return render_template_string(html_code, devices_list=devices_list, logs_list=logs_list)

# CHỈ KÍCH HOẠT OTA KHI: Người dùng bấm nút trên Dashboard kích hoạt trạng thái "TRIGGERED_BY_USER"
@app.route('/api/check-version', methods=['GET'])
def check_version():
    current_version = request.args.get('version')
    device_id = request.args.get('device_id')
    
    if not device_id:
        return jsonify({"status": "error", "message": "Thiếu thông tin device_id!"}), 400

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # 1. Kiểm tra trạng thái hiện tại của mạch trong bảng 'devices'
    cursor.execute("SELECT ota_status FROM devices WHERE device_id = %s", (device_id,))
    device = cursor.fetchone()
    
    # 2. Lấy bản firmware mới nhất đã được lưu trong DB
    cursor.execute("SELECT version, file_path, signature_path FROM firmwares ORDER BY id DESC LIMIT 1")
    latest_firmware = cursor.fetchone()
    
    # Mặc định: Thiết lập update_required = False để phục vụ test nạp cáp bản cũ
    update_required = False 
    
    if device and device['ota_status'] == 'TRIGGERED_BY_USER':
        if latest_firmware and latest_firmware['version'] != current_version:
            update_required = True
            
        # Trả trạng thái thiết bị về lại 'idle' sau khi đã cấp phép tải dữ liệu nâng cấp
        cursor.execute("UPDATE devices SET ota_status = 'idle' WHERE device_id = %s", (device_id,))
        conn.commit()

    cursor.close()
    conn.close()
    
    if latest_firmware:
        bin_name = os.path.basename(latest_firmware['file_path'])
        sig_name = os.path.basename(latest_firmware['signature_path'])
        return jsonify({
            "status": "success", 
            "latest_version": latest_firmware['version'],
            "update_required": update_required,
            "bin_url": f"https://192.168.22.132:8000/download/firmware/{bin_name}",
            "sig_url": f"https://192.168.22.132:8000/download/signature/{sig_name}"
        }), 200
        
    return jsonify({"status": "error", "message": "No firmware found"}), 404

@app.route('/download/firmware/<filename>', methods=['GET'])
def download_firmware(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

@app.route('/download/signature/<filename>', methods=['GET'])
def download_signature(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == '__main__':
    ssl_cert = 'C:/mqtt_tls/server.crt'
    ssl_key = 'C:/mqtt_tls/server.key'
    # THAY ĐỔI: Tắt use_reloader để tránh Flask tạo luồng kép làm lỗi/treo kết nối MQTT TLS
    socketio.run(app, host='0.0.0.0', port=8000, debug=True, use_reloader=False, ssl_context=(ssl_cert, ssl_key))