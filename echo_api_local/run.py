import os
import sys
import subprocess
import json
import venv
import webbrowser
import time
import signal
import urllib.request

# Configuration
VENV_DIR = "venv"
REQUIREMENTS_FILE = "requirements.txt"
APP_SCRIPT = "app.py"
UI_URL = "http://localhost:5000"
PID_FILE = "manager.pid"

def start_service(base_dir, python_exe):
    pid_path = os.path.join(base_dir, PID_FILE)
    if os.path.exists(pid_path):
        print("Service seems to be running (PID file exists).")
        return

    print(f"Starting {APP_SCRIPT} in background...")
    
    # Windows specific flags to hide window
    startupinfo = None
    creationflags = 0
    if sys.platform == "win32":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x08000000 # CREATE_NO_WINDOW

    # Open stdout/stderr to devnull to avoid blocking
    with open(os.devnull, 'w') as devnull:
        process = subprocess.Popen(
            [python_exe, APP_SCRIPT],
            cwd=base_dir,
            stdout=devnull,
            stderr=devnull,
            startupinfo=startupinfo,
            creationflags=creationflags
        )
    
    with open(pid_path, 'w') as f:
        f.write(str(process.pid))
    
    print(f"Service started with PID {process.pid}")
    
    print(f"Opening UI at {UI_URL}")
    time.sleep(2)
    webbrowser.open(UI_URL)

def stop_service(base_dir):
    pid_path = os.path.join(base_dir, PID_FILE)
    if not os.path.exists(pid_path):
        print("No PID file found. Is the service running?")
        return

    try:
        with open(pid_path, 'r') as f:
            pid = int(f.read().strip())
        
        print(f"Stopping service (PID {pid})...")
        
        # Try graceful shutdown via API
        try:
            req = urllib.request.Request(f"{UI_URL}/api/shutdown", method="POST")
            urllib.request.urlopen(req, timeout=2)
        except Exception:
            # Fallback to force kill if API is unresponsive
            os.kill(pid, signal.SIGTERM)
        
        time.sleep(1)
    except Exception as e:
        print(f"Error stopping service: {e}")
    finally:
        if os.path.exists(pid_path):
            os.remove(pid_path)
        print("Service stopped.")

def check_status(base_dir):
    pid_path = os.path.join(base_dir, PID_FILE)
    if not os.path.exists(pid_path):
        print("Service is stopped.")
        return

    try:
        with open(pid_path, 'r') as f:
            pid = int(f.read().strip())
        
        # Check if process exists
        try:
            os.kill(pid, 0)
        except OSError:
            print(f"Service is not running (Stale PID {pid}).")
            return

        print(f"Service Manager is running (PID: {pid}).")
        
        # Try to get detailed status from UI
        try:
            req = urllib.request.Request(f"{UI_URL}/api/status")
            with urllib.request.urlopen(req, timeout=2) as response:
                if response.status == 200:
                    data = json.loads(response.read().decode())
                    print(f"UI Status: Online ({UI_URL})")
                    ms_status = "Running" if data.get("running") else "Stopped"
                    print(f"Microservice Status: {ms_status}")
                    if data.get("running"):
                        conf = data.get("config", {})
                        print(f"  - Endpoint: http://{conf.get('dns', 'localhost')}:{conf.get('port', 2026)}")
        except Exception:
            print("UI is not responding (Service might be starting up).")

    except Exception as e:
        print(f"Error checking status: {e}")

def main():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(base_dir)
    
    venv_path = os.path.join(base_dir, VENV_DIR)
    
    # 1. Create Virtual Environment if not exists
    if not os.path.exists(venv_path):
        print(f"Creating virtual environment in {venv_path}...")
        venv.create(venv_path, with_pip=True)
    
    if sys.platform == "win32":
        python_exe = os.path.join(venv_path, "Scripts", "python.exe")
    else:
        python_exe = os.path.join(venv_path, "bin", "python")

    # 2. Handle Arguments
    action = "start"
    if len(sys.argv) > 1:
        action = sys.argv[1].lower()

    if action == "start":
        if os.path.exists(REQUIREMENTS_FILE):
            subprocess.check_call([python_exe, "-m", "pip", "install", "-r", REQUIREMENTS_FILE, "--disable-pip-version-check"])
        start_service(base_dir, python_exe)
        
    elif action == "stop":
        stop_service(base_dir)
        
    elif action == "restart":
        stop_service(base_dir)
        if os.path.exists(REQUIREMENTS_FILE):
            subprocess.check_call([python_exe, "-m", "pip", "install", "-r", REQUIREMENTS_FILE, "--disable-pip-version-check"])
        start_service(base_dir, python_exe)
        
    elif action == "status":
        check_status(base_dir)
    else:
        print("Usage: python run.py [start|stop|restart|status]")

if __name__ == "__main__":
    main()