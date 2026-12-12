import heapq
import random
import csv
import math
import os
HAS_MATPLOTLIB = True
try:
    import matplotlib.pyplot as plt
    # Set plot style for academic standard
    plt.rcParams['font.family'] = 'serif'
    plt.rcParams['font.size'] = 11
    plt.rcParams['axes.labelsize'] = 12
    plt.rcParams['axes.titlesize'] = 12
    plt.rcParams['xtick.labelsize'] = 10
    plt.rcParams['ytick.labelsize'] = 10
    plt.rcParams['figure.titlesize'] = 14
    plt.rcParams['legend.fontsize'] = 10
    plt.rcParams['grid.alpha'] = 0.3
except ImportError:
    HAS_MATPLOTLIB = False

from cognitive_vector import CognitiveVectorGenerator
from network_nodes import EdgeNode, CloudNode, CognitiveTask
from routing_policies import JSQRouting, RPRRouting, UAERRouting


class Event:
    """
    Represents a discrete event in the simulator.
    """
    # Event Types
    ARRIVAL = 0
    DEPARTURE = 1
    TELEMETRY_UPDATE = 2

    def __init__(self, time, event_type, task=None, node=None):
        self.time = time
        self.event_type = event_type
        self.task = task
        self.node = node

    def __lt__(self, other):
        return self.time < other.time

class NDISSimulator:
    """
    Central Discrete Event Simulator for the NDIS Framework.
    """
    def __init__(self, lambda_rate, telemetry_lag, policy_name, seed=None):
        self.lambda_rate = lambda_rate           # tasks/ms
        self.telemetry_lag = telemetry_lag       # ms (tau)
        self.policy_name = policy_name
        
        # Seed initialization
        if seed is not None:
            random.seed(seed)
            self.generator = CognitiveVectorGenerator(seed=seed)
        else:
            self.generator = CognitiveVectorGenerator()
            
        self.event_queue = []
        self.clock = 0.0
        self.task_counter = 0
        
        # Initialize network nodes
        self.edge_nodes = [EdgeNode(f"Edge_{i}", base_service_time=10.0, capacity=30) for i in range(4)]
        self.cloud_node = CloudNode("Cloud", base_service_time=30.0, capacity=10000)
        self.nodes_map = {n.node_id: n for n in self.edge_nodes + [self.cloud_node]}
        
        # Initialize routing policy
        if policy_name == "JSQ":
            self.policy = JSQRouting()
        elif policy_name == "RPR":
            self.policy = RPRRouting()
        elif policy_name == "UAER":
            self.policy = UAERRouting()
        elif policy_name == "UAER_NO_PRED":
            # Ablation variant: UAER but without queue prediction (dt=0)
            self.policy = UAERRouting()
            # override predicted queue function to return raw telemetry
            self.policy._predict_queue = lambda node, ct, lr: node.telemetry_queue_length
        elif policy_name == "UAER_NO_PART":
            # Ablation variant: UAER but without workload/urgency structural partitioning
            self.policy = UAERRouting()
            self.policy.route = lambda task, edge_n, cloud_n, ct, lr, tl: self._ablation_no_part_route(task, edge_n, cloud_n, ct, lr)
        else:
            raise ValueError(f"Unknown routing policy: {policy_name}")

        # Metrics collection
        self.completed_tasks = []
        self.dropped_tasks_count = 0
        self.processed_tasks_count = 0
        self.total_tasks_routed = 0
        
        # Simulation limits
        self.warmup_limit = 3000    # Welch warm-up period tasks
        self.run_limit = 8000       # Post-warmup tasks to process


    def _ablation_no_part_route(self, task, edge_nodes, cloud_node, current_time, lambda_rate):
        # Ablation route: Send everything to Edge nodes using prediction, offloading only when Edge is strictly full
        task.routing_policy = "UAER_NO_PART"
        best_edge = self.policy._select_best_edge(edge_nodes, current_time, lambda_rate)
        if best_edge.get_queue_length() >= best_edge.capacity:
            task.routed_to = cloud_node.node_id
            return cloud_node
        else:
            task.routed_to = best_edge.node_id
            return best_edge

    def schedule_event(self, event):
        heapq.heappush(self.event_queue, event)

    def run(self):
        # 1. Schedule first task arrival
        first_arrival_time = -math.log(1.0 - random.random()) / self.lambda_rate
        first_vector = self.generator.generate_single()
        first_task = CognitiveTask(self.task_counter, first_arrival_time, first_vector)
        self.task_counter += 1
        self.schedule_event(Event(first_arrival_time, Event.ARRIVAL, task=first_task))

        # 2. Schedule periodic telemetry updates (if telemetry_lag > 0)
        # If telemetry_lag is 0, telemetry updates are immediate on departure/arrival (zero lag)
        if self.telemetry_lag > 0:
            self.schedule_event(Event(self.telemetry_lag, Event.TELEMETRY_UPDATE))

        # 3. Simulation Event Loop
        total_target_tasks = self.warmup_limit + self.run_limit
        
        while self.event_queue and len(self.completed_tasks) < total_target_tasks:
            event = heapq.heappop(self.event_queue)
            self.clock = event.time
            
            if event.event_type == Event.ARRIVAL:
                self._handle_arrival(event.task)
            elif event.event_type == Event.DEPARTURE:
                self._handle_departure(event.node)
            elif event.event_type == Event.TELEMETRY_UPDATE:
                self._handle_telemetry_update()

        # Extract only post-warmup tasks
        post_warmup_completed = self.completed_tasks[self.warmup_limit:]
        
        # Calculate summary metrics
        metrics = self._calculate_metrics(post_warmup_completed)
        return metrics, post_warmup_completed

    def _handle_arrival(self, task):
        self.total_tasks_routed += 1
        
        # Step 1: Routing Decision
        target_node = self.policy.route(
            task, 
            self.edge_nodes, 
            self.cloud_node, 
            self.clock, 
            self.lambda_rate, 
            self.telemetry_lag
        )
        
        # Step 2: Immediate Telemetry Update if tau == 0 (Zero lag)
        if self.telemetry_lag == 0:
            target_node.update_telemetry(self.clock)
            
        # Step 3: Queue Management
        if target_node.is_full():
            # Packet Drop
            task.dropped = True
            task.completion_time = self.clock
            self.completed_tasks.append(task)
            self.dropped_tasks_count += 1
        else:
            target_node.queue.append(task)
            if target_node.active_task is None:
                # Server is idle, start processing immediately
                self._start_processing(target_node)

        # Step 4: Schedule Next Task Arrival
        inter_arrival = -math.log(1.0 - random.random()) / self.lambda_rate
        next_arrival_time = self.clock + inter_arrival
        next_vector = self.generator.generate_single()
        next_task = CognitiveTask(self.task_counter, next_arrival_time, next_vector)
        self.task_counter += 1
        self.schedule_event(Event(next_arrival_time, Event.ARRIVAL, task=next_task))

    def _start_processing(self, node):
        if not node.queue:
            return
        
        task = node.queue.popleft()
        node.active_task = task
        task.start_time = self.clock
        
        # Compute service time based on task's Cognitive Vector workload
        service_time = node.compute_service_time(task)
        completion_time = self.clock + service_time
        
        # Schedule departure event
        self.schedule_event(Event(completion_time, Event.DEPARTURE, node=node))

    def _handle_departure(self, node):
        completed_task = node.active_task
        completed_task.completion_time = self.clock
        
        # Record complete status
        self.completed_tasks.append(completed_task)
        self.processed_tasks_count += 1
        
        # Server is free now
        node.active_task = None
        
        # Immediate Telemetry Update if tau == 0 (Zero lag)
        if self.telemetry_lag == 0:
            node.update_telemetry(self.clock)
            
        # If tasks are waiting in queue, start processing the next one
        if node.queue:
            self._start_processing(node)

    def _handle_telemetry_update(self):
        """
        Broadcasts node queue status to the routing tables with telemetry delay tau.
        """
        # Read real state of each node and update telemetric view
        for node in self.edge_nodes:
            # We add minor random jitter to simulate network propagation variance
            jitter = random.normalvariate(0.0, 1.0) # 1ms stddev
            broadcast_time = self.clock + max(0.0, jitter)
            # Update telemetry values
            node.telemetry_queue_length = node.get_queue_length()
            node.last_telemetry_update_time = self.clock

        # Schedule next telemetry update event
        next_update_time = self.clock + self.telemetry_lag
        self.schedule_event(Event(next_update_time, Event.TELEMETRY_UPDATE))

    def _calculate_metrics(self, completed_tasks_list):
        if not completed_tasks_list:
            return {}
            
        dropped = [t for t in completed_tasks_list if t.dropped]
        processed = [t for t in completed_tasks_list if not t.dropped]
        
        total_count = len(completed_tasks_list)
        drop_ratio = len(dropped) / total_count
        completion_ratio = 1.0 - drop_ratio
        
        latencies = [t.total_latency() for t in processed]
        avg_latency = sum(latencies) / len(latencies) if latencies else 0.0
        
        # Sort latencies to compute percentiles
        latencies.sort()
        p95_latency = latencies[int(len(latencies) * 0.95)] if latencies else 0.0
        p99_latency = latencies[int(len(latencies) * 0.99)] if latencies else 0.0
        
        # Semantic Drift calculation
        total_drift = sum(t.semantic_drift() for t in completed_tasks_list)
        avg_drift = total_drift / total_count if total_count else 0.0
        
        # Node processing splits (Causal Metrics)
        cloud_routed = len([t for t in processed if t.routed_to == "Cloud"])
        cloud_ratio = cloud_routed / len(processed) if processed else 0.0
        
        # Edge queue variances
        edge_q_lengths = [len(n.queue) for n in self.edge_nodes]
        avg_edge_q = sum(edge_q_lengths) / 4.0
        edge_q_var = sum((q - avg_edge_q)**2 for q in edge_q_lengths) / 4.0
        
        return {
            "load_lambda": self.lambda_rate,
            "telemetry_tau": self.telemetry_lag,
            "policy": self.policy_name,
            "completion_ratio": completion_ratio,
            "drop_ratio": drop_ratio,
            "avg_latency": avg_latency,
            "p95_latency": p95_latency,
            "p99_latency": p99_latency,
            "avg_drift": avg_drift,
            "cloud_ratio": cloud_ratio,
            "edge_queue_variance": edge_q_var
        }

# ==============================================================================
# STATISTICAL ENGINE & SWEETS
# ==============================================================================

def run_replicas(lambda_rate, telemetry_lag, policy_name, R=5):
    """
    Runs R independent replicas and aggregates the statistics.
    """
    replica_results = []
    all_completed_tasks = []
    for r in range(R):
        seed = 1000 * r + 137
        sim = NDISSimulator(lambda_rate, telemetry_lag, policy_name, seed=seed)
        metrics, completed = sim.run()
        replica_results.append(metrics)
        # Store some tasks from first replica for CDF plotting
        if r == 0:
            all_completed_tasks = completed
            
    # Aggregate metrics
    keys = replica_results[0].keys()
    aggregated = {}
    for key in keys:
        if key in ["load_lambda", "telemetry_tau", "policy"]:
            aggregated[key] = replica_results[0][key]
            continue

            
        values = [r[key] for r in replica_results]
        mean = sum(values) / len(values)
        variance = sum((v - mean)**2 for v in values) / (len(values) - 1) if len(values) > 1 else 0.0
        sem = math.sqrt(variance) / math.sqrt(len(values))
        
        aggregated[f"{key}_mean"] = mean
        aggregated[f"{key}_sem"] = sem
        aggregated[f"{key}_values"] = values # save raw values for statistical tests
        
    return aggregated, all_completed_tasks

def calculate_cliffs_delta(v1, v2):
    """
    Non-parametric effect size: Cliff's Delta.
    """
    n1 = len(v1)
    n2 = len(v2)
    greater = 0
    less = 0
    for x in v1:
        for y in v2:
            if x > y:
                greater += 1
            elif x < y:
                less += 1
    return (greater - less) / (n1 * n2)

def run_analysis_and_export():
    print("Initializing NDIS Scientific Simulation sweeps (R=5 replicas)...")
    
    os.makedirs("results", exist_ok=True)
    
    # --------------------------------------------------------------------------
    # 1. SWEEP 1: INPUT LOAD LAMBDA (Saturating networks, tau = 50ms constant)
    # --------------------------------------------------------------------------
    lambda_range = [0.1, 0.3, 0.5, 0.7, 0.9, 1.1, 1.3, 1.5]
    tau_constant = 50.0 # ms
    policies = ["JSQ", "RPR", "UAER"]
    
    sweep_lambda_results = []
    
    # Store CDF samples under heavy load (lambda = 1.1)
    cdf_data = {}
    
    for l in lambda_range:
        print(f"Sweeping Input Load Lambda = {l:.2f} tasks/ms...")
        for policy in policies:
            metrics, completed = run_replicas(l, tau_constant, policy, R=5)
            sweep_lambda_results.append(metrics)
            
            # Capture CDF latencies under heavy load
            if abs(l - 1.1) < 0.05:
                latencies = [t.total_latency() for t in completed if not t.dropped]
                cdf_data[policy] = latencies
                
    # Save Load sweep to CSV
    with open("results/sweep_lambda.csv", "w", newline="") as f:
        writer = csv.writer(f)
        headers = ["load_lambda", "policy", "completion_ratio", "completion_ratio_sem", 
                   "avg_latency", "avg_latency_sem", "p95_latency", "p95_latency_sem",
                   "avg_drift", "avg_drift_sem", "cloud_ratio", "cloud_ratio_sem"]
        writer.writerow(headers)
        for res in sweep_lambda_results:
            writer.writerow([
                res["load_lambda"], res["policy"], 
                res["completion_ratio_mean"], res["completion_ratio_sem"],
                res["avg_latency_mean"], res["avg_latency_sem"],
                res["p95_latency_mean"], res["p95_latency_sem"],
                res["avg_drift_mean"], res["avg_drift_sem"],
                res["cloud_ratio_mean"], res["cloud_ratio_sem"]
            ])

    # --------------------------------------------------------------------------
    # 2. SWEEP 2: TELEMETRY OBSOLESCENCE LAG TAU (lambda = 0.9 constant)
    # --------------------------------------------------------------------------
    tau_range = [0.0, 20.0, 50.0, 100.0, 150.0, 200.0]
    lambda_constant = 0.9 # tasks/ms
    
    sweep_tau_results = []
    
    for t in tau_range:
        print(f"Sweeping Telemetry Delay Tau = {t:.1f} ms...")
        for policy in policies:
            metrics, _ = run_replicas(lambda_constant, t, policy, R=5)
            sweep_tau_results.append(metrics)
            
    # Save Tau sweep to CSV
    with open("results/sweep_tau.csv", "w", newline="") as f:
        writer = csv.writer(f)
        headers = ["telemetry_tau", "policy", "completion_ratio", "completion_ratio_sem", 
                   "avg_latency", "avg_latency_sem", "p95_latency", "p95_latency_sem",
                   "avg_drift", "avg_drift_sem"]
        writer.writerow(headers)
        for res in sweep_tau_results:
            writer.writerow([
                res["telemetry_tau"], res["policy"], 
                res["completion_ratio_mean"], res["completion_ratio_sem"],
                res["avg_latency_mean"], res["avg_latency_sem"],
                res["p95_latency_mean"], res["p95_latency_sem"],
                res["avg_drift_mean"], res["avg_drift_sem"]
            ])

    # --------------------------------------------------------------------------
    # 3. ABLATION STUDY (lambda = 1.1, tau = 50ms constant)
    # --------------------------------------------------------------------------
    print("Executing Ablation Study...")
    ablation_policies = ["UAER", "UAER_NO_PRED", "UAER_NO_PART"]
    ablation_results = []
    for policy in ablation_policies:
        metrics, _ = run_replicas(1.1, 50.0, policy, R=5)
        ablation_results.append(metrics)
        
    with open("results/ablation_study.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["policy", "completion_ratio", "avg_latency", "p95_latency", "avg_drift"])
        for res in ablation_results:
            writer.writerow([
                res["policy"], res["completion_ratio_mean"], res["avg_latency_mean"],
                res["p95_latency_mean"], res["avg_drift_mean"]
            ])


    # --------------------------------------------------------------------------
    # 4. PLOTTING FIGURES
    # --------------------------------------------------------------------------
    if HAS_MATPLOTLIB:
        print("Generating academic figures...")
        
        # Figure 1: CDF of Latencies
        plt.figure(figsize=(6, 4))
        for policy, latencies in cdf_data.items():
            if not latencies:
                continue
            latencies_sorted = sorted(latencies)
            y = [i / len(latencies_sorted) for i in range(len(latencies_sorted))]
            plt.plot(latencies_sorted, y, label=policy, linewidth=1.8)
        plt.xlabel("End-to-End Latency (ms)")
        plt.ylabel("Cumulative Distribution Function (CDF)")
        plt.title("Latency Distribution under Heavy Cognitive Load ($\lambda = 1.1$)")
        plt.grid(True)
        plt.legend(loc="lower right")
        plt.tight_layout()
        plt.savefig("results/cdf_latencies.png", dpi=300)
        plt.close()

        # Figure 2: Load vs Completion Ratio
        plt.figure(figsize=(6, 4))
        for p in policies:
            res_p = [r for r in sweep_lambda_results if r["policy"] == p]
            x = [r["load_lambda"] for r in res_p]
            y = [r["completion_ratio_mean"] for r in res_p]
            yerr = [r["completion_ratio_sem"] for r in res_p]
            plt.errorbar(x, y, yerr=yerr, label=p, fmt='-o', markersize=4, capsize=3, linewidth=1.5)
        plt.xlabel("Cognitive Vector Arrival Rate $\lambda$ (tasks/ms)")
        plt.ylabel("Task Completion Ratio")
        plt.title("System Resilience & Completion Ratio vs Input Load")
        plt.grid(True)
        plt.legend(loc="lower left")
        plt.tight_layout()
        plt.savefig("results/load_vs_completion.png", dpi=300)
        plt.close()

        # Figure 3: Telemetry Lag Sensitivity
        fig, ax1 = plt.subplots(figsize=(6, 4))
        ax2 = ax1.twinx()
        
        colors = {"JSQ": "blue", "RPR": "orange", "UAER": "green"}
        
        for p in policies:
            res_p = [r for r in sweep_tau_results if r["policy"] == p]
            x = [r["telemetry_tau"] for r in res_p]
            y_lat = [r["p95_latency_mean"] for r in res_p]
            y_drop = [r["drop_ratio_mean"] for r in res_p]
            
            ax1.plot(x, y_lat, linestyle='-', marker='s', markersize=4, label=f"{p} P95 Latency", color=colors[p])
            ax2.plot(x, y_drop, linestyle='--', marker='o', markersize=4, label=f"{p} Drop Ratio", color=colors[p])
            
        ax1.set_xlabel("Telemetry delay $\tau$ (ms)")
        ax1.set_ylabel("P95 Tail Latency (ms)", color="black")
        ax2.set_ylabel("Task Drop Ratio", color="black")
        ax1.grid(True)
        
        # Create unified legends
        h1, l1 = ax1.get_legend_handles_labels()
        h2, l2 = ax2.get_legend_handles_labels()
        ax1.legend(h1+h2, l1+l2, loc="upper left", framealpha=0.9)
        plt.title("Sensitivity to Stale Telemetry Delay $\tau$ ($\lambda = 0.9$)")
        plt.tight_layout()
        plt.savefig("results/tau_sensitivity.png", dpi=300)
        plt.close()
    else:
        print("Matplotlib not found. Skipping academic figure generation (CSV files are exported in results/ directory).")


    # --------------------------------------------------------------------------
    # 5. CLIFF'S DELTA STATISTICAL SIGNIFICANCE TESTS
    # --------------------------------------------------------------------------
    # Compare P95 tail latencies of JSQ and UAER under high load (lambda = 1.1, tau = 50ms)
    jsq_sweep = [r for r in sweep_lambda_results if r["policy"] == "JSQ" and abs(r["load_lambda"] - 1.1) < 0.05][0]
    uaer_sweep = [r for r in sweep_lambda_results if r["policy"] == "UAER" and abs(r["load_lambda"] - 1.1) < 0.05][0]
    
    jsq_p95_values = jsq_sweep["p95_latency_values"]
    uaer_p95_values = uaer_sweep["p95_latency_values"]
    
    cliffs_d = calculate_cliffs_delta(jsq_p95_values, uaer_p95_values)
    
    with open("results/statistical_test.txt", "w", encoding="utf-8") as f:
        f.write("=== STATISTICAL ANALYSIS RESILIENCE RESULTS ===\n\n")
        f.write("Comparing P95 Tail Latency under Heavy Load (lambda=1.1, tau=50ms):\n")
        f.write(f"JSQ P95 Mean: {jsq_sweep['p95_latency_mean']:.2f} ms (SEM={jsq_sweep['p95_latency_sem']:.3f})\n")
        f.write(f"UAER P95 Mean: {uaer_sweep['p95_latency_mean']:.2f} ms (SEM={uaer_sweep['p95_latency_sem']:.3f})\n")
        f.write(f"Cliff's Delta Effect Size d: {cliffs_d:.4f}\n")
        effect = "Negligible"
        abs_d = abs(cliffs_d)
        if abs_d >= 0.474:
            effect = "Large"
        elif abs_d >= 0.33:
            effect = "Medium"
        elif abs_d >= 0.147:
            effect = "Small"
        f.write(f"Magnitude of Effect: {effect} (Cliff's Delta benchmark values: small >= 0.147, medium >= 0.33, large >= 0.474)\n")
        
    print("NDIS simulation run and analyses complete! Outputs exported to results/ directory.")

if __name__ == '__main__':
    run_analysis_and_export()
