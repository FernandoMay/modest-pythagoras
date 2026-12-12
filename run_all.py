import sys
import os
import subprocess
import http.server
import socketserver
import threading
import time

def run_integration():
    print("=============================================================")
    # Step 1: Run diagnostic unit tests
    print("Step 1: Running diagnostic tests (verify_simulator.py)...")
    try:
        subprocess.run([sys.executable, "verify_simulator.py"], check=True)
    except subprocess.CalledProcessError:
        print("Error: Diagnostic tests failed! Exiting.")
        sys.exit(1)
        
    print("=============================================================")
    # Step 2: Run full scientific analysis and sweeps
    print("Step 2: Running full scientific sweeps and exporting CSV datasets...")
    # Add simulator path to import
    simulator_script = os.path.join("simulator", "ndis_final_framework.py")
    try:
        subprocess.run([sys.executable, simulator_script], check=True)
    except subprocess.CalledProcessError:
        print("Error: Scientific sweeps script failed! Exiting.")
        sys.exit(1)

    print("=============================================================")
    # Step 3: Launch Web Server to host Interactive Dashboard
    print("Step 3: Launching web server for Interactive visual dashboard...")
    
    # Change directory to web_dashboard to serve files
    web_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web_dashboard")
    
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=web_dir, **kwargs)
            
    PORT = 8000
    
    def start_server():
        with socketserver.TCPServer(("", PORT), Handler) as httpd:
            print(f"\n[SERVER ACTIVE] Dashboard hosted at: http://localhost:{PORT}/index.html")
            print("Press Ctrl+C in terminal to stop server.")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                httpd.server_close()

    # Run server in background thread so we can complete run_all.py execution and inform the user
    server_thread = threading.Thread(target=start_server)
    server_thread.daemon = True
    server_thread.start()
    
    # Give the server a second to start up
    time.sleep(1.5)
    
    print("\n=============================================================")
    print("=== NDIS INTEGRATED RESEARCH SUITE DEPLOYED SUCCESSFULLY! ===")
    print("=============================================================")
    print(f"1. Core Simulator: simulator/ndis_final_framework.py")
    print(f"2. Simulation Datasets: results/sweep_lambda.csv, results/sweep_tau.csv")
    print(f"3. Statistical Analysis: results/statistical_test.txt")
    if os.path.exists("results/cdf_latencies.png"):
        print(f"4. Academic Figures: results/cdf_latencies.png, results/load_vs_completion.png")
    print(f"5. Interactive Dashboard: http://localhost:{PORT}/index.html")
    print(f"6. Publication Manuscript: manuscript/manuscript_draft.md")
    print("=============================================================")
    
    # Keep main thread alive while background server runs
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nShutting down server. Exiting NDIS integrated suite.")
        sys.exit(0)

if __name__ == '__main__':
    run_integration()
