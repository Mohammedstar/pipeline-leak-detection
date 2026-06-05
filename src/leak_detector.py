import time
import random
import math
import os

class PipelineSimulator:
    def __init__(self, length_km=100.0, sound_speed_mps=1000.0, normal_flow_rate_m3h=1200.0, nominal_pressure_bar=65.0):
        self.length_km = length_km
        self.length_m = length_km * 1000.0
        self.sound_speed_mps = sound_speed_mps
        self.normal_flow_rate = normal_flow_rate_m3h
        self.nominal_pressure = nominal_pressure_bar
        
        # Pipeline State
        self.leak_active = False
        self.leak_loc_km = 0.0
        self.leak_rate_m3h = 0.0
        self.leak_start_step = 0
        
    def trigger_leak(self, location_km, rate_m3h, start_step):
        self.leak_active = True
        self.leak_loc_km = location_km
        self.leak_rate_m3h = rate_m3h
        self.leak_start_step = start_step
        print(f"\n[SIMULATOR] --- Leak event triggered at {location_km} km with rate {rate_m3h} m3/h at step {start_step} ---")

    def generate_telemetry(self, current_step):
        # Base readings with measurement noise
        noise_flow = random.normalvariate(0, 2.5)
        noise_press = random.normalvariate(0, 0.15)
        
        flow_in = self.normal_flow_rate + noise_flow
        flow_out = self.normal_flow_rate + noise_flow
        
        press_in = self.nominal_pressure + noise_press
        press_out = (self.nominal_pressure * 0.7) + noise_press # Pressure drop due to friction
        
        # Transient wave arrival times (initialized to None)
        wave_arrival_in = None
        wave_arrival_out = None
        
        if self.leak_active and current_step >= self.leak_start_step:
            # How many steps since leak started
            elapsed_steps = current_step - self.leak_start_step
            # 1 step = 0.1 seconds in our discrete time simulation
            dt = 0.1 
            elapsed_seconds = elapsed_steps * dt
            
            # Distance from leak to inlet and outlet
            dist_to_in_m = self.leak_loc_km * 1000.0
            dist_to_out_m = (self.length_km - self.leak_loc_km) * 1000.0
            
            # Time taken for negative pressure wave to reach ends
            time_to_in_sec = dist_to_in_m / self.sound_speed_mps
            time_to_out_sec = dist_to_out_m / self.sound_speed_mps
            
            # Adjust Flow Rates based on leak dynamics (Inflow increases slightly due to lower backpressure, outflow drops)
            # Full flow loss is achieved after wave propagation and transient stabilization
            if elapsed_seconds > time_to_in_sec:
                flow_in += (self.leak_rate_m3h * 0.4) # 40% of leak rate increases inlet flow
                # Simulate pressure drop at inlet
                press_in -= (3.5 * (1 - math.exp(-(elapsed_seconds - time_to_in_sec)/0.1)))
                wave_arrival_in = self.leak_start_step * dt + time_to_in_sec
                
            if elapsed_seconds > time_to_out_sec:
                flow_out -= (self.leak_rate_m3h * 0.6) # 60% of leak rate drops outlet flow
                # Simulate pressure drop at outlet
                press_out -= (4.2 * (1 - math.exp(-(elapsed_seconds - time_to_out_sec)/0.1)))
                wave_arrival_out = self.leak_start_step * dt + time_to_out_sec
                
        return {
            "flow_in": flow_in,
            "flow_out": flow_out,
            "press_in": press_in,
            "press_out": press_out,
            "wave_arrival_in": wave_arrival_in,
            "wave_arrival_out": wave_arrival_out
        }


class RealTimeTransientDetector:
    def __init__(self, length_km=100.0, sound_speed_mps=1000.0, mass_balance_threshold=50.0):
        self.length_km = length_km
        self.length_m = length_km * 1000.0
        self.sound_speed_mps = sound_speed_mps
        self.threshold = mass_balance_threshold
        
        # Buffer for detecting transients
        self.pressure_history_in = []
        self.pressure_history_out = []
        self.leak_declared = False
        
        # Detected transient timestamps
        self.t_in_detected = None
        self.t_out_detected = None
        self.estimated_location_km = None
        
    def process_telemetry(self, flow_in, flow_out, press_in, press_out, timestamp):
        # 1. Mass Balance Analysis
        mass_imbalance = flow_in - flow_out
        
        # 2. Transient pressure drop detection (using moving average gradient)
        self.pressure_history_in.append((timestamp, press_in))
        self.pressure_history_out.append((timestamp, press_out))
        
        if len(self.pressure_history_in) > 20:
            self.pressure_history_in.pop(0)
            self.pressure_history_out.pop(0)
            
        # Detect sharp pressure drop (Negative Pressure Wave)
        if len(self.pressure_history_in) >= 10 and not self.t_in_detected:
            grad_in = self.pressure_history_in[-1][1] - self.pressure_history_in[-5][1]
            if grad_in < -1.0: # Pressure dropped more than 1.0 bar in 0.5s
                self.t_in_detected = timestamp
                print(f"[DETECTOR] -> Negative Pressure Wave transient detected at INLET at t={timestamp:.2f}s")
                
        if len(self.pressure_history_out) >= 10 and not self.t_out_detected:
            grad_out = self.pressure_history_out[-1][1] - self.pressure_history_out[-5][1]
            if grad_out < -1.0:
                self.t_out_detected = timestamp
                print(f"[DETECTOR] -> Negative Pressure Wave transient detected at OUTLET at t={timestamp:.2f}s")

        # 3. Decision Logic & Localization
        alarm = False
        details = ""
        
        if mass_imbalance > self.threshold and not self.leak_declared:
            self.leak_declared = True
            alarm = True
            details = "Mass Balance Imbalance Exceeded Threshold"
            
        if self.t_in_detected and self.t_out_detected and self.estimated_location_km is None:
            # Localize leak using NPW time-of-arrival difference
            # Formula: X = (L + a * (t_in - t_out)) / 2
            dt_diff = self.t_in_detected - self.t_out_detected
            loc_m = (self.length_m + (self.sound_speed_mps * dt_diff)) / 2.0
            self.estimated_location_km = loc_m / 1000.0
            alarm = True
            details += f" | Leak Localized at Km {self.estimated_location_km:.2f} (NPW Time Diff: {dt_diff:.3f}s)"
            
        return alarm, mass_imbalance, details


def main():
    print("==========================================================")
    # Pipeline Parameters
    length_km = 10.0 # 10 km pipeline segment
    sound_speed = 1000.0 # 1000 m/s sound velocity in crude oil
    normal_flow = 1500.0 # 1500 m3/h normal flow
    nominal_press = 70.0 # 70 bar nominal pressure
    
    sim = PipelineSimulator(length_km, sound_speed, normal_flow, nominal_press)
    detector = RealTimeTransientDetector(length_km, sound_speed, mass_balance_threshold=60.0)
    
    # Trigger leak at step 100 (t = 10.0s), location 4.0 km, rate 220 m3/h
    leak_loc = 4.0
    leak_rate = 220.0
    leak_step = 100
    sim.trigger_leak(leak_loc, leak_rate, leak_step)
    
    print("\nStarting Pipeline Real-time Telemetry Loop...")
    print("Step\tTime(s)\tFlow_In\tFlow_Out\tPress_In\tPress_Out\tStatus")
    print("-" * 90)
    
    for step in range(250):
        t = step * 0.1
        data = sim.generate_telemetry(step)
        
        # The detector processes live telemetry
        alarm, imbalance, details = detector.process_telemetry(
            data["flow_in"], 
            data["flow_out"], 
            data["press_in"], 
            data["press_out"],
            t
        )
        
        status = "NORMAL"
        if detector.leak_declared:
            status = "WARNING LEAK ALARM"
            
        if step % 10 == 0 or alarm:
            print(f"{step:03d}\t{t:.1f}s\t{data['flow_in']:.1f}\t{data['flow_out']:.1f}\t{data['press_in']:.1f}\t{data['press_out']:.1f}\t{status}")
            if alarm:
                print(f"   [ALARM TRIGGERED] {details}")
                
        time.sleep(0.01) # Faster than real-time simulation

    print("\n==========================================================")
    print("SIMULATION SUMMARY")
    print(f"Actual Leak Location: {leak_loc} km")
    if detector.estimated_location_km:
        print(f"Estimated Leak Location: {detector.estimated_location_km:.2f} km")
        error_pct = abs(detector.estimated_location_km - leak_loc) / length_km * 100.0
        print(f"Localization Error: {abs(detector.estimated_location_km - leak_loc):.2f} km ({error_pct:.2f}% of pipeline length)")
    else:
        print("Leak location could not be calculated.")
    print("==========================================================")

if __name__ == "__main__":
    main()
