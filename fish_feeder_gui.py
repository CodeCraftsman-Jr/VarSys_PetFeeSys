import tkinter as tk
from tkinter import ttk, messagebox
import datetime
import threading
import time
import json
import socket
from http.server import HTTPServer, BaseHTTPRequestHandler
import urllib.parse

# Hardware imports (install with: pip install RPi.GPIO adafruit-circuitpython-hcsr04)
# For Windows development, install: pip install fake-rpi
try:
    import RPi.GPIO as GPIO
    import board
    import digitalio
    import adafruit_hcsr04
    HARDWARE_AVAILABLE = True
except ImportError:
    try:
        # Try fake-rpi for Windows development
        import sys
        import platform
        if platform.system() == "Windows":
            import fake_rpi
            sys.modules['RPi'] = fake_rpi.RPi
            sys.modules['RPi.GPIO'] = fake_rpi.RPi.GPIO
            import RPi.GPIO as GPIO
            print("Using fake-rpi for Windows development simulation.")
            HARDWARE_AVAILABLE = "SIMULATED"
        else:
            HARDWARE_AVAILABLE = False
            print("Hardware libraries not available. Running in simulation mode.")
    except ImportError:
        HARDWARE_AVAILABLE = False
        print("Hardware libraries not available. Running in simulation mode.")

class AquariumFeederGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Aquarium Fish Feeder System")
        self.root.geometry("600x700")
        
        # Hardware configuration
        self.SERVO_PIN = 18
        self.FOOD_LEVEL_TRIGGER = 24
        self.FOOD_LEVEL_ECHO = 23
        self.LED_PIN = 25
        
        # System state
        self.feeding_times = []
        self.auto_feeding_enabled = tk.BooleanVar(value=True)
        self.last_feeding = None
        self.food_level = 100  # Percentage
        self.network_enabled = tk.BooleanVar(value=False)
        self.web_server = None
        
        self.setup_hardware()
        self.setup_ui()
        self.start_scheduler()
        self.start_sensor_monitoring()
    
    def setup_hardware(self):
        """Initialize GPIO pins and sensors"""
        if not HARDWARE_AVAILABLE:
            return

        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setup(self.SERVO_PIN, GPIO.OUT)
            GPIO.setup(self.LED_PIN, GPIO.OUT)

            # Initialize servo
            self.servo = GPIO.PWM(self.SERVO_PIN, 50)  # 50Hz for servo
            self.servo.start(0)

            # Initialize ultrasonic sensor for food level (only for real hardware)
            if HARDWARE_AVAILABLE == True:  # Real hardware
                self.ultrasonic = adafruit_hcsr04.HCSR04(
                    trigger_pin=digitalio.DigitalInOut(getattr(board, f'D{self.FOOD_LEVEL_TRIGGER}')),
                    echo_pin=digitalio.DigitalInOut(getattr(board, f'D{self.FOOD_LEVEL_ECHO}'))
                )
            else:  # Simulated hardware
                self.ultrasonic = None

            print("Hardware initialized successfully")
        except Exception as e:
            print(f"Hardware initialization failed: {e}")
            self.hardware_available = False
    
    def setup_ui(self):
        # Main frame
        main_frame = ttk.Frame(self.root, padding="10")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Title
        ttk.Label(main_frame, text="🐠 Smart Aquarium Feeder", 
                 font=("Arial", 16, "bold")).grid(row=0, column=0, columnspan=3, pady=10)
        
        # Hardware status
        hardware_frame = ttk.LabelFrame(main_frame, text="Hardware Status", padding="10")
        hardware_frame.grid(row=1, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=5)
        
        hardware_text = "Connected" if HARDWARE_AVAILABLE == True else ("Windows Simulation" if HARDWARE_AVAILABLE == "SIMULATED" else "Simulation Mode")
        self.hardware_status = ttk.Label(hardware_frame, text=f"Hardware: {hardware_text}")
        self.hardware_status.grid(row=0, column=0, sticky=tk.W)
        
        self.food_level_label = ttk.Label(hardware_frame, text="Food Level: 100%")
        self.food_level_label.grid(row=0, column=1, padx=20)
        
        self.food_level_bar = ttk.Progressbar(hardware_frame, length=200, mode='determinate')
        self.food_level_bar['value'] = 100
        self.food_level_bar.grid(row=0, column=2, padx=10)
        
        # Manual feeding section
        manual_frame = ttk.LabelFrame(main_frame, text="Manual Feeding", padding="10")
        manual_frame.grid(row=2, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Button(manual_frame, text="Feed Now!", 
                  command=self.manual_feed, width=15).grid(row=0, column=0, padx=5)
        
        ttk.Label(manual_frame, text="Portion:").grid(row=0, column=1, padx=5)
        self.portion_var = tk.StringVar(value="Normal")
        portion_combo = ttk.Combobox(manual_frame, textvariable=self.portion_var,
                                   values=["Small", "Normal", "Large"], width=10)
        portion_combo.grid(row=0, column=2, padx=5)
        
        # Network section
        network_frame = ttk.LabelFrame(main_frame, text="Network Control", padding="10")
        network_frame.grid(row=3, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Checkbutton(network_frame, text="Enable Web Interface",
                       variable=self.network_enabled, 
                       command=self.toggle_web_server).grid(row=0, column=0, padx=5)
        
        self.network_status = ttk.Label(network_frame, text="Web Server: Disabled")
        self.network_status.grid(row=0, column=1, padx=20)
        
        # Schedule section (existing code)
        schedule_frame = ttk.LabelFrame(main_frame, text="Feeding Schedule", padding="10")
        schedule_frame.grid(row=4, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Checkbutton(schedule_frame, text="Enable Auto Feeding",
                       variable=self.auto_feeding_enabled).grid(row=0, column=0, columnspan=3, pady=5)
        
        # Time input
        ttk.Label(schedule_frame, text="Time:").grid(row=1, column=0, padx=5)
        self.hour_var = tk.StringVar(value="08")
        self.minute_var = tk.StringVar(value="00")
        
        hour_spin = tk.Spinbox(schedule_frame, from_=0, to=23, width=3, 
                              textvariable=self.hour_var, format="%02.0f")
        hour_spin.grid(row=1, column=1, padx=2)
        
        ttk.Label(schedule_frame, text=":").grid(row=1, column=2)
        
        minute_spin = tk.Spinbox(schedule_frame, from_=0, to=59, width=3,
                               textvariable=self.minute_var, format="%02.0f")
        minute_spin.grid(row=1, column=3, padx=2)
        
        ttk.Button(schedule_frame, text="Add Time",
                  command=self.add_feeding_time).grid(row=1, column=4, padx=5)
        
        self.schedule_listbox = tk.Listbox(schedule_frame, height=4)
        self.schedule_listbox.grid(row=2, column=0, columnspan=4, sticky=(tk.W, tk.E), pady=5)
        
        ttk.Button(schedule_frame, text="Remove Selected",
                  command=self.remove_feeding_time).grid(row=2, column=4, padx=5)
        
        # Status and Log sections (existing code)
        status_frame = ttk.LabelFrame(main_frame, text="Status", padding="10")
        status_frame.grid(row=5, column=0, columnspan=3, sticky=(tk.W, tk.E), pady=5)
        
        self.status_label = ttk.Label(status_frame, text="System Ready")
        self.status_label.grid(row=0, column=0, sticky=tk.W)
        
        self.last_feeding_label = ttk.Label(status_frame, text="Last feeding: Never")
        self.last_feeding_label.grid(row=1, column=0, sticky=tk.W)
        
        log_frame = ttk.LabelFrame(main_frame, text="Feeding Log", padding="10")
        log_frame.grid(row=6, column=0, columnspan=3, sticky=(tk.W, tk.E, tk.N, tk.S), pady=5)
        
        self.log_text = tk.Text(log_frame, height=8, width=60)
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        
        self.log_text.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        
        # Configure grid weights
        main_frame.columnconfigure(0, weight=1)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        main_frame.rowconfigure(6, weight=1)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
    
    def feed_fish(self, reason="Scheduled feeding"):
        """Control servo motor to dispense food"""
        current_time = datetime.datetime.now()
        self.last_feeding = current_time
        
        # Update status
        self.status_label.config(text="Feeding fish... 🐠")
        self.last_feeding_label.config(text=f"Last feeding: {current_time.strftime('%H:%M:%S')}")
        
        # Hardware control
        if HARDWARE_AVAILABLE:
            try:
                # Turn on LED indicator
                GPIO.output(self.LED_PIN, GPIO.HIGH)
                
                # Control servo motor for food dispensing
                portion = self.portion_var.get()
                if portion == "Small":
                    self.rotate_servo(45, 1)  # 45 degrees for 1 second
                elif portion == "Normal":
                    self.rotate_servo(90, 2)  # 90 degrees for 2 seconds
                elif portion == "Large":
                    self.rotate_servo(135, 3)  # 135 degrees for 3 seconds
                
                # Turn off LED
                GPIO.output(self.LED_PIN, GPIO.LOW)
                
            except Exception as e:
                self.log_entry(f"Hardware error: {e}")
        
        # Log the feeding
        log_entry = f"{current_time.strftime('%Y-%m-%d %H:%M:%S')} - {reason}\n"
        self.log_text.insert(tk.END, log_entry)
        self.log_text.see(tk.END)
        
        # Reset status
        self.root.after(3000, lambda: self.status_label.config(text="System Ready"))
    
    def rotate_servo(self, angle, duration):
        """Rotate servo to specified angle for given duration"""
        duty_cycle = 2 + (angle / 18)  # Convert angle to duty cycle
        self.servo.ChangeDutyCycle(duty_cycle)
        time.sleep(duration)
        self.servo.ChangeDutyCycle(0)  # Stop servo
    
    def monitor_food_level(self):
        """Monitor food level using ultrasonic sensor"""
        if not HARDWARE_AVAILABLE or HARDWARE_AVAILABLE == "SIMULATED":
            # Simulate decreasing food level
            self.food_level = max(0, self.food_level - 0.1)
            # Update UI
            self.root.after(0, self.update_food_level_display)

            # Alert if food level is low
            if self.food_level < 20:
                self.root.after(0, lambda: self.log_entry("WARNING: Food level low!"))
            return

        try:
            distance = self.ultrasonic.distance
            # Convert distance to percentage (adjust based on container height)
            container_height = 20  # cm
            food_level = max(0, min(100, ((container_height - distance) / container_height) * 100))
            self.food_level = food_level

            # Update UI
            self.root.after(0, self.update_food_level_display)

            # Alert if food level is low
            if food_level < 20:
                self.root.after(0, lambda: self.log_entry("WARNING: Food level low!"))

        except Exception as e:
            print(f"Sensor error: {e}")
    
    def update_food_level_display(self):
        """Update food level display in UI"""
        self.food_level_label.config(text=f"Food Level: {self.food_level:.1f}%")
        self.food_level_bar['value'] = self.food_level
        
        # Change color based on level
        if self.food_level < 20:
            self.food_level_label.config(foreground="red")
        elif self.food_level < 50:
            self.food_level_label.config(foreground="orange")
        else:
            self.food_level_label.config(foreground="green")
    
    def start_sensor_monitoring(self):
        """Start sensor monitoring thread"""
        def sensor_thread():
            while True:
                self.monitor_food_level()
                time.sleep(10)  # Check every 10 seconds
        
        thread = threading.Thread(target=sensor_thread, daemon=True)
        thread.start()
    
    def toggle_web_server(self):
        """Start/stop web server for remote monitoring"""
        if self.network_enabled.get():
            self.start_web_server()
        else:
            self.stop_web_server()
    
    def start_web_server(self):
        """Start HTTP server for remote control"""
        try:
            self.web_server = HTTPServer(('0.0.0.0', 8080), FeederWebHandler)
            self.web_server.feeder = self  # Pass reference to feeder
            
            def server_thread():
                self.web_server.serve_forever()
            
            thread = threading.Thread(target=server_thread, daemon=True)
            thread.start()
            
            self.network_status.config(text="Web Server: Running on port 8080")
            self.log_entry("Web server started on port 8080")
            
        except Exception as e:
            self.network_status.config(text=f"Web Server: Error - {e}")
            self.network_enabled.set(False)
    
    def stop_web_server(self):
        """Stop web server"""
        if self.web_server:
            self.web_server.shutdown()
            self.web_server = None
        self.network_status.config(text="Web Server: Disabled")
        self.log_entry("Web server stopped")
    
    def log_entry(self, message):
        """Add entry to log"""
        timestamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_line = f"{timestamp} - {message}\n"
        self.log_text.insert(tk.END, log_line)
        self.log_text.see(tk.END)
    
    def get_status_json(self):
        """Return system status as JSON for web interface"""
        return json.dumps({
            'last_feeding': self.last_feeding.isoformat() if self.last_feeding else None,
            'food_level': self.food_level,
            'auto_feeding_enabled': self.auto_feeding_enabled.get(),
            'feeding_times': self.feeding_times,
            'hardware_available': HARDWARE_AVAILABLE
        })
    
    # Existing methods (manual_feed, add_feeding_time, etc.) remain the same
    def manual_feed(self):
        portion = self.portion_var.get()
        self.feed_fish(f"Manual feeding - {portion} portion")
    
    def add_feeding_time(self):
        hour = int(self.hour_var.get())
        minute = int(self.minute_var.get())
        time_str = f"{hour:02d}:{minute:02d}"
        
        if time_str not in self.feeding_times:
            self.feeding_times.append(time_str)
            self.feeding_times.sort()
            self.update_schedule_display()
        else:
            messagebox.showwarning("Duplicate", "This feeding time already exists!")
    
    def remove_feeding_time(self):
        selection = self.schedule_listbox.curselection()
        if selection:
            index = selection[0]
            del self.feeding_times[index]
            self.update_schedule_display()
    
    def update_schedule_display(self):
        self.schedule_listbox.delete(0, tk.END)
        for time_str in self.feeding_times:
            self.schedule_listbox.insert(tk.END, time_str)
    
    def start_scheduler(self):
        def scheduler_thread():
            while True:
                if self.auto_feeding_enabled.get():
                    current_time = datetime.datetime.now()
                    current_time_str = current_time.strftime("%H:%M")
                    
                    if current_time_str in self.feeding_times:
                        if (self.last_feeding is None or 
                            (current_time - self.last_feeding).seconds > 60):
                            self.root.after(0, lambda: self.feed_fish("Scheduled feeding"))
                
                time.sleep(30)
        
        thread = threading.Thread(target=scheduler_thread, daemon=True)
        thread.start()
    
    def cleanup(self):
        """Cleanup GPIO on exit"""
        if HARDWARE_AVAILABLE:
            GPIO.cleanup()
        if self.web_server:
            self.web_server.shutdown()

class FeederWebHandler(BaseHTTPRequestHandler):
    """HTTP request handler for web interface"""
    
    def do_GET(self):
        if self.path == '/':
            self.send_response(200)
            self.send_header('Content-type', 'text/html')
            self.end_headers()
            self.wfile.write(self.get_web_interface().encode())
        elif self.path == '/status':
            self.send_response(200)
            self.send_header('Content-type', 'application/json')
            self.end_headers()
            self.wfile.write(self.server.feeder.get_status_json().encode())
        elif self.path == '/feed':
            self.server.feeder.root.after(0, self.server.feeder.manual_feed)
            self.send_response(200)
            self.send_header('Content-type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'Feeding initiated')
    
    def get_web_interface(self):
        """Return HTML for web interface"""
        return """
        <!DOCTYPE html>
        <html>
        <head>
            <title>Aquarium Feeder Control</title>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <style>
                body { font-family: Arial, sans-serif; margin: 20px; }
                .container { max-width: 600px; margin: 0 auto; }
                .status { background: #f0f0f0; padding: 15px; border-radius: 5px; margin: 10px 0; }
                button { background: #4CAF50; color: white; padding: 10px 20px; border: none; border-radius: 5px; cursor: pointer; }
                button:hover { background: #45a049; }
                .food-level { width: 100%; height: 20px; background: #ddd; border-radius: 10px; overflow: hidden; }
                .food-level-bar { height: 100%; background: #4CAF50; transition: width 0.3s; }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>🐠 Aquarium Feeder Control</h1>
                <div class="status">
                    <h3>Status</h3>
                    <p>Food Level: <span id="food-level">--</span>%</p>
                    <div class="food-level">
                        <div class="food-level-bar" id="food-bar" style="width: 0%"></div>
                    </div>
                    <p>Last Feeding: <span id="last-feeding">Never</span></p>
                    <p>Auto Feeding: <span id="auto-feeding">--</span></p>
                </div>
                <button onclick="feedNow()">Feed Now!</button>
                <button onclick="refreshStatus()">Refresh Status</button>
            </div>
            
            <script>
                function feedNow() {
                    fetch('/feed').then(() => {
                        alert('Feeding initiated!');
                        setTimeout(refreshStatus, 2000);
                    });
                }
                
                function refreshStatus() {
                    fetch('/status')
                        .then(response => response.json())
                        .then(data => {
                            document.getElementById('food-level').textContent = data.food_level.toFixed(1);
                            document.getElementById('food-bar').style.width = data.food_level + '%';
                            document.getElementById('last-feeding').textContent = 
                                data.last_feeding ? new Date(data.last_feeding).toLocaleString() : 'Never';
                            document.getElementById('auto-feeding').textContent = 
                                data.auto_feeding_enabled ? 'Enabled' : 'Disabled';
                        });
                }
                
                // Auto-refresh every 30 seconds
                setInterval(refreshStatus, 30000);
                refreshStatus();
            </script>
        </body>
        </html>
        """

def main():
    root = tk.Tk()
    app = AquariumFeederGUI(root)
    
    def on_closing():
        app.cleanup()
        root.destroy()
    
    root.protocol("WM_DELETE_WINDOW", on_closing)
    root.mainloop()

if __name__ == "__main__":
    main()
