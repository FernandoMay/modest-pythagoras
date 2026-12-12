import random

class RoutingPolicy:
    def __init__(self, name):
        self.name = name

    def route(self, task, edge_nodes, cloud_node, current_time, lambda_rate, telemetry_lag):
        raise NotImplementedError

class JSQRouting(RoutingPolicy):
    """
    Join-Shortest-Queue Routing.
    Queries the telemetric queue lengths (which are delayed by tau) of Edge nodes.
    Routes the task to the Edge node with the minimum telemetric queue length.
    Does not use the Cloud. If the routed Edge node is full, the task is dropped.
    """
    def __init__(self):
        super().__init__("JSQ")

    def route(self, task, edge_nodes, cloud_node, current_time, lambda_rate, telemetry_lag):
        # Query telemetric queue lengths of the 4 edge nodes
        # JSQ only considers Edge nodes
        best_node = None
        min_q = float('inf')
        
        for node in edge_nodes:
            q = node.telemetry_queue_length
            if q < min_q:
                min_q = q
                best_node = node
            elif q == min_q and best_node is not None:
                # Random tie breaking
                if random.random() < 0.5:
                    best_node = node
                    
        task.routed_to = best_node.node_id
        task.routing_policy = self.name
        return best_node

class RPRRouting(RoutingPolicy):
    """
    Random Priority Routing.
    Breaks the herd effect by randomly choosing an Edge node.
    Uses a priority rule: if a task has low temporal urgency (a_4 < 0.35),
    it is offloaded to the Cloud with a 50% probability to save Edge capacity.
    Otherwise, it is routed to a randomly selected Edge node.
    """
    def __init__(self):
        super().__init__("RPR")

    def route(self, task, edge_nodes, cloud_node, current_time, lambda_rate, telemetry_lag):
        urgency = task.vector.urgency
        task.routing_policy = self.name
        
        # Priority-based Cloud Offloading
        if urgency < 0.35 and random.random() < 0.5:
            task.routed_to = cloud_node.node_id
            return cloud_node
            
        # Random Edge selection
        selected_edge = random.choice(edge_nodes)
        task.routed_to = selected_edge.node_id
        return selected_edge

class UAERRouting(RoutingPolicy):
    """
    Urgency-Aware Edge Routing (Proposed policy).
    1. Urgency/Workload Partitioning:
       - High-urgency vectors (a_4 >= 0.70) are routed strictly to Edge nodes to meet low latency bounds.
       - Low-urgency vectors (a_4 < 0.30) or high-load background tasks (a_5 >= 0.80) are offloaded
         to the Cloud node, preserving precious Edge capacity.
       - Intermediate tasks are routed to Edge or Cloud based on queue predictions.
    2. Telemetry obsolescence compensation:
       - Rather than using stale telemetry queue lengths, UAER predicts the current queue length by
         estimating arrivals and completions since the last telemetry update:
         Q_pred = Q_telemetry + lambda_est * dt - mu_est * dt
         where dt = t_current - last_telemetry_update_time.
    """
    def __init__(self):
        super().__init__("UAER")
        self.edge_arrival_rates = {} # Node ID -> rolling arrival rate

    def route(self, task, edge_nodes, cloud_node, current_time, lambda_rate, telemetry_lag):
        urgency = task.vector.urgency
        workload = task.vector.workload
        task.routing_policy = self.name
        
        # 1. Structural Partitioning
        # If very high workload (background task) or very low urgency, offload to Cloud
        if workload >= 0.80 or urgency < 0.30:
            task.routed_to = cloud_node.node_id
            return cloud_node
            
        # If very high urgency, strictly send to Edge
        if urgency >= 0.70:
            best_edge = self._select_best_edge(edge_nodes, current_time, lambda_rate)
            task.routed_to = best_edge.node_id
            return best_edge
            
        # 2. Intermediate Case: Dynamic Decision
        # Estimate queue backlog across all Edges. If all Edges are heavily loaded, offload to Cloud
        best_edge = self._select_best_edge(edge_nodes, current_time, lambda_rate)
        predicted_q = self._predict_queue(best_edge, current_time, lambda_rate)
        
        # If the best predicted Edge queue is near saturation (e.g. queue > 15), offload to Cloud
        if predicted_q > 15:
            task.routed_to = cloud_node.node_id
            return cloud_node
        else:
            task.routed_to = best_edge.node_id
            return best_edge

    def _select_best_edge(self, edge_nodes, current_time, lambda_rate):
        best_node = None
        min_predicted_q = float('inf')
        
        for node in edge_nodes:
            pred_q = self._predict_queue(node, current_time, lambda_rate)
            if pred_q < min_predicted_q:
                min_predicted_q = pred_q
                best_node = node
            elif pred_q == min_predicted_q and best_node is not None:
                if random.random() < 0.5:
                    best_node = node
        return best_node

    def _predict_queue(self, node, current_time, lambda_rate):
        """
        Compensates for telemetry obsolescence.
        Q_pred = Q_telemetry + lambda_est * dt - mu_est * dt
        """
        dt = current_time - node.last_telemetry_update_time
        if dt <= 0:
            return node.telemetry_queue_length
            
        # Estimate arrival rate to this node. Since there are 4 Edge nodes,
        # each gets roughly lambda_rate / 4 under nominal conditions.
        # But we adjust based on policy: if we are routing, we expect a fraction of the total arrival rate.
        estimated_arrival_rate = (lambda_rate / 4.0) * 1000.0 # convert to per-ms (since clock is in ms)
        
        # Estimate processing rate (mu = 1 / service_time).
        # Edge service time is ~10ms * (1 + 3 * avg_workload). Avg workload is ~0.4, so service time is ~22ms.
        # Mu is ~1 / 22.0 ms = 0.045 tasks/ms
        estimated_mu = 1.0 / 22.0
        
        # Calculate queue prediction
        predicted = node.telemetry_queue_length + (estimated_arrival_rate - estimated_mu) * dt
        # Queue cannot be negative
        return max(0.0, predicted)
