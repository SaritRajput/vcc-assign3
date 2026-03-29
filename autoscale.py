import psutil
import subprocess
import time
import tempfile
import os

GCP_PROJECT = "auto-scaling-project-491516"
GCP_ZONE = "asia-south1-a"
VM_NAME = "autoscale-vm"
VM_TYPE = "e2-micro"
OS_IMAGE_FAMILY = "ubuntu-2204-lts"
OS_IMAGE_PROJECT = "ubuntu-os-cloud"
USAGE_LIMIT = 75.0
POLL_INTERVAL = 30  # seconds
instance_flag = False


def fetch_system_usage():
    cpu_usage = psutil.cpu_percent(interval=2)
    memory_usage = psutil.virtual_memory().percent
    return cpu_usage, memory_usage


def check_vm_presence():
    response = subprocess.run(
        ["gcloud", "compute", "instances", "describe", VM_NAME,
         "--zone", GCP_ZONE, "--project", GCP_PROJECT],
        capture_output=True
    )
    return response.returncode == 0


def launch_gcp_vm():
    print(f"[ALERT] Usage > {USAGE_LIMIT}%. Scaling out to GCP...")

    init_script = """#!/bin/bash
cat << 'EOF' > /home/app.py
from http.server import BaseHTTPRequestHandler, HTTPServer

class WebHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        self.wfile.write(b"<h1>Auto-Scaled GCP Instance is Running!</h1><BR><h2>VCC assignment 3 Auto Scaling Working and complete")
    def log_message(self, format, *args):
        pass

server = HTTPServer(('0.0.0.0', 8085), WebHandler)
server.serve_forever()
EOF
python3 /home/app.py &
"""

    with tempfile.NamedTemporaryFile(mode='w', suffix='.sh', delete=False) as temp_file:
        temp_file.write(init_script)
        script_path = temp_file.name

    subprocess.run([
        "gcloud", "compute", "instances", "create", VM_NAME,
        "--project", GCP_PROJECT,
        "--zone", GCP_ZONE,
        "--machine-type", VM_TYPE,
        "--image-family", OS_IMAGE_FAMILY,
        "--image-project", OS_IMAGE_PROJECT,
        "--tags", "http-server",
        "--no-service-account",
        "--no-scopes",
        "--metadata-from-file", f"startup-script={script_path}"
    ])

    os.unlink(script_path)

    ip_result = subprocess.run([
        "gcloud", "compute", "instances", "describe", VM_NAME,
        "--zone", GCP_ZONE,
        "--project", GCP_PROJECT,
        "--format=get(networkInterfaces[0].accessConfigs[0].natIP)"
    ], capture_output=True, text=True)

    public_ip = ip_result.stdout.strip()
    print(f"[INFO] GCP instance '{VM_NAME}' created successfully.")
    print(f"[INFO] Access your webapp at: http://{public_ip}:8085")


def remove_gcp_vm():
    print(f"[INFO] Usage dropped below {USAGE_LIMIT}% threshold. Scaling in — deleting VM...")
    subprocess.run([
        "gcloud", "compute", "instances", "delete", VM_NAME,
        "--zone", GCP_ZONE, "--project", GCP_PROJECT, "--quiet"
    ])
    print(f"[INFO] GCP instance '{VM_NAME}' deleted.")


if __name__ == "__main__":
    print("Starting auto-scaling monitor...")

    while True:
        cpu_val, mem_val = fetch_system_usage()
        print(f"CPU: {cpu_val}% | Memory: {mem_val}%")

        vm_exists = check_vm_presence()

        if (cpu_val > USAGE_LIMIT or mem_val > USAGE_LIMIT) and not vm_exists:
            launch_gcp_vm()
        elif cpu_val < USAGE_LIMIT and mem_val < USAGE_LIMIT and vm_exists:
            remove_gcp_vm()
        else:
            if vm_exists:
                print(f"[OK] Usage > {USAGE_LIMIT}% but VM already active.")
            else:
                print(f"[OK] Within threshold. No VM needed.")

        time.sleep(POLL_INTERVAL)