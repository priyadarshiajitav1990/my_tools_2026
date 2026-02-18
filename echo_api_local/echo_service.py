import os
import json
import logging
import collections
import time
import datetime
from logging.handlers import TimedRotatingFileHandler
from flask import Flask, request, jsonify

app = Flask(__name__)
app.json.compact = False

# --- Configuration & Logging Setup ---
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')
os.makedirs(LOG_DIR, exist_ok=True)

# 1. System Logger (Application events)
sys_logger = logging.getLogger('system')
sys_logger.setLevel(logging.INFO)
sys_handler = TimedRotatingFileHandler(
    os.path.join(LOG_DIR, 'system.log'), when='midnight', interval=1, backupCount=7
)
sys_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
sys_logger.addHandler(sys_handler)

# 2. Audit Logger (Request/Response data)
audit_logger = logging.getLogger('audit')
audit_logger.setLevel(logging.INFO)
audit_handler = TimedRotatingFileHandler(
    os.path.join(LOG_DIR, 'audit.log'), when='midnight', interval=1, backupCount=7
)
audit_handler.setFormatter(logging.Formatter('%(message)s'))
audit_logger.addHandler(audit_handler)

# In-memory history for UI (stores last 100 requests)
request_history = collections.deque(maxlen=100)

START_TIME = time.time()

sys_logger.info("Echo Service Starting...")

@app.route('/api/history', methods=['GET', 'DELETE'])
def manage_history():
    if request.method == 'DELETE':
        request_history.clear()
        return jsonify({"status": "cleared"})
    
    uptime_seconds = int(time.time() - START_TIME)
    return jsonify({
        "uptime_seconds": uptime_seconds,
        "uptime_str": str(datetime.timedelta(seconds=uptime_seconds)),
        "data": list(request_history)
    })

@app.route('/api/logs', methods=['GET'])
def get_system_logs():
    log_file = os.path.join(LOG_DIR, 'system.log')
    if not os.path.exists(log_file):
        return jsonify([])
    try:
        with open(log_file, 'r') as f:
            return jsonify(f.readlines()[-30:])
    except Exception as e:
        return jsonify([f"Error reading logs: {str(e)}"])

@app.route('/', defaults={'path': ''}, methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS', 'HEAD'])
@app.route('/<path:path>', methods=['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS', 'HEAD'])
def echo_request(path):
    """
    Echoes back the request details including headers, query params, body, path, verb,
    and IP information (client and forwarder).
    """
    start_time = time.time()
    
    # 1. Basic Request Info
    response_data = {
        "meta": {
            "description": "Echo Service Response",
            "service_name": "echo-api-local"
        },
        "request": {
            "timestamp": time.strftime('%Y-%m-%d %H:%M:%S'),
            "method": request.method,
            "path": request.path,
            "full_path": request.full_path,
            "base_url": request.base_url,
            "url": request.url,
            "query_params": request.args,
            "headers": dict(request.headers),
        }
    }

    # 2. Body Handling
    # Try to parse JSON, otherwise return text
    if request.is_json:
        response_data["request"]["body"] = request.json
        response_data["request"]["body_type"] = "json"
    else:
        try:
            response_data["request"]["body"] = request.get_data(as_text=True)
            response_data["request"]["body_type"] = "text"
        except Exception:
            response_data["request"]["body"] = str(request.get_data())
            response_data["request"]["body_type"] = "raw_bytes"

    # 3. Network & Proxy Info
    # The immediate connection IP (could be client or proxy)
    remote_addr = request.remote_addr
    x_forwarded_for = request.headers.get('X-Forwarded-For')
    
    # Determine Original Client IP vs Forwarder
    if x_forwarded_for:
        # X-Forwarded-For format: <client>, <proxy1>, <proxy2>
        client_ip = x_forwarded_for.split(',')[0].strip()
        forwarder_ip = remote_addr  # The machine that connected to this service (the gateway)
    else:
        client_ip = remote_addr
        forwarder_ip = None  # Direct connection, no forwarder detected

    response_data["network_info"] = {
        "original_client_ip": client_ip,
        "forwarder_ip": forwarder_ip,
        "remote_addr": remote_addr,
        "x_forwarded_for_chain": x_forwarded_for,
        "original_path_via_proxy": request.headers.get('X-Original-URI') or request.headers.get('X-Forwarded-Prefix')
    }

    # Log to Audit Log
    audit_logger.info(json.dumps(response_data))
    
    # Add to in-memory history for UI
    request_history.appendleft(response_data)

    return jsonify(response_data)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    
    cert = os.environ.get("SSL_CERT")
    key = os.environ.get("SSL_KEY")
    ssl_context = (cert, key) if cert and key and os.path.exists(cert) and os.path.exists(key) else None

    app.run(host="0.0.0.0", port=port, debug=True, ssl_context=ssl_context)