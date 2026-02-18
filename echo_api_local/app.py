import os
import sys
import subprocess
import json
import time
import requests
import signal
import atexit
from flask import Flask, render_template, request, jsonify

app = Flask(__name__, template_folder='.')

# Paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVICE_SCRIPT = os.path.join(BASE_DIR, 'echo_service.py')
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')

# Global Process Handler
service_process = None

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    return {"port": 2026, "dns": "localhost", "certificate": "", "private_key": ""}

def save_config(config):
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f, indent=4)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/status')
def get_status():
    global service_process
    config = load_config()
    is_running = service_process is not None and service_process.poll() is None
    
    # If process is running, try to fetch history
    history = []
    logs = []
    uptime = "0:00:00"
    if is_running:
        try:
            base_url = f"http://{config.get('dns', 'localhost')}:{config.get('port', 2026)}"
            
            # Fetch History & Uptime
            resp = requests.get(f"{base_url}/api/history", timeout=1)
            if resp.status_code == 200:
                data = resp.json()
                history = data.get("data", [])
                uptime = data.get("uptime_str", "0:00:00")
            
            # Fetch Logs
            resp_logs = requests.get(f"{base_url}/api/logs", timeout=1)
            if resp_logs.status_code == 200:
                logs = resp_logs.json()
                
        except Exception:
            pass # Service might be starting up

    return jsonify({
        "running": is_running,
        "pid": service_process.pid if is_running else None,
        "config": config,
        "history": history,
        "logs": logs,
        "uptime": uptime
    })

@app.route('/api/control', methods=['POST'])
def control_service():
    global service_process
    action = request.json.get('action')
    config = load_config()
    
    if action == 'start':
        if service_process is not None and service_process.poll() is None:
            return jsonify({"status": "error", "message": "Already running"})
        
        env = os.environ.copy()
        env["PORT"] = str(config.get('port', 2026))
        if config.get('certificate'):
            env["SSL_CERT"] = config.get('certificate')
        if config.get('private_key'):
            env["SSL_KEY"] = config.get('private_key')
        
        # Launch independent of OS
        service_process = subprocess.Popen(
            [sys.executable, SERVICE_SCRIPT],
            env=env,
            cwd=BASE_DIR
        )
        return jsonify({"status": "success", "message": "Started"})

    elif action == 'stop':
        if service_process and service_process.poll() is None:
            # Try graceful termination first
            service_process.terminate()
            try:
                service_process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                service_process.kill()
            service_process = None
            return jsonify({"status": "success", "message": "Stopped"})
        return jsonify({"status": "error", "message": "Not running"})

    elif action == 'restart':
        # Stop
        if service_process and service_process.poll() is None:
            service_process.terminate()
            try:
                service_process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                service_process.kill()
        
        # Start
        env = os.environ.copy()
        env["PORT"] = str(config.get('port', 2026))
        if config.get('certificate'):
            env["SSL_CERT"] = config.get('certificate')
        if config.get('private_key'):
            env["SSL_KEY"] = config.get('private_key')
            
        service_process = subprocess.Popen(
            [sys.executable, SERVICE_SCRIPT],
            env=env,
            cwd=BASE_DIR
        )
        return jsonify({"status": "success", "message": "Restarted"})

    return jsonify({"status": "error", "message": "Invalid action"})

@app.route('/api/settings', methods=['POST'])
def update_settings():
    config = load_config()
    
    # Handle Form Data
    config['dns'] = request.form.get('dns', config.get('dns'))
    try:
        config['port'] = int(request.form.get('port', config.get('port')))
    except ValueError:
        pass

    # Handle File Uploads
    certs_dir = os.path.join(BASE_DIR, 'certs')
    os.makedirs(certs_dir, exist_ok=True)

    cert_file = request.files.get('cert_file')
    if cert_file and cert_file.filename:
        cert_path = os.path.join(certs_dir, 'server.crt')
        cert_file.save(cert_path)
        config['certificate'] = cert_path

    key_file = request.files.get('key_file')
    if key_file and key_file.filename:
        key_path = os.path.join(certs_dir, 'server.key')
        key_file.save(key_path)
        config['private_key'] = key_path

    save_config(config)
    return jsonify({"status": "success", "message": "Settings saved. Restart required."})

@app.route('/api/clear_history', methods=['POST'])
def clear_history():
    config = load_config()
    url = f"http://{config.get('dns', 'localhost')}:{config.get('port', 2026)}/api/history"
    try:
        requests.delete(url, timeout=1)
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)})

@app.route('/api/shutdown', methods=['POST'])
def shutdown_server():
    cleanup_service()
    os._exit(0)
    return jsonify({"status": "success", "message": "Server shutting down..."})

def cleanup_service():
    global service_process
    if service_process and service_process.poll() is None:
        print("Stopping child service...")
        service_process.terminate()

atexit.register(cleanup_service)

if __name__ == '__main__':
    # Auto-start the service on launch
    print("Auto-starting Echo Service...")
    config = load_config()
    env = os.environ.copy()
    env["PORT"] = str(config.get('port', 2026))
    service_process = subprocess.Popen([sys.executable, SERVICE_SCRIPT], env=env, cwd=BASE_DIR)
    
    # Run UI on a different port (e.g., 5000)
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)