import collections

class CognitiveTask:
    """
    Wraps a CognitiveVector payload for transit through the discrete-event simulator.
    """
    def __init__(self, task_id, arrival_time, vector):
        self.task_id = task_id
        self.arrival_time = arrival_time
        self.vector = vector
        
        # Simulation timestamps
        self.routed_to = None      # Node ID
        self.start_time = None     # Time processing began
        self.completion_time = None # Time task finished
        self.dropped = False       # True if queue overflow dropped the task
        self.routing_policy = None  # JSQ, RPR, or UAER
        
    def semantic_drift(self):
        """
        Calculates Semantic Drift.
        If dropped, drift is maximal (1.0).
        If processed at Edge, drift is minimal (proportional to network latency or queue wait, e.g. 0.05 * wait).
        If processed at Cloud, drift is higher due to network distance and stale context (e.g. 0.25 + 0.02 * wait).
        We formalize this to represent the deterioration of real-time cognitive alignment.
        """
        if self.dropped:
            return 1.0
            
        wait_time = (self.start_time - self.arrival_time) if self.start_time is not None else 0.0
        
        if self.routed_to == "Cloud":
            # Cloud has a base delay drift due to propagation lag
            return min(0.9, 0.20 + 0.002 * wait_time)
        else:
            # Edge has low drift, but increases with queuing wait (obsolete local context)
            return min(0.9, 0.02 + 0.005 * wait_time)

    def total_latency(self):
        if self.dropped:
            return 0.0
        if self.completion_time is None:
            return 0.0
        return self.completion_time - self.arrival_time

class NetworkNode:
    """
    Base representation of a processing node in the NDIS distributed network.
    """
    def __init__(self, node_id, node_type, base_service_time, capacity):
        self.node_id = node_id
        self.node_type = node_type
        self.base_service_time = float(base_service_time) # in ms
        self.capacity = capacity
        self.queue = collections.deque()
        
        # Server state
        self.active_task = None
        
        # Telemetry delay state
        self.telemetry_queue_length = 0
        self.last_telemetry_update_time = 0.0

    def is_full(self):
        return len(self.queue) >= self.capacity

    def get_queue_length(self):
        return len(self.queue) + (1 if self.active_task is not None else 0)

    def compute_service_time(self, task):
        """
        Service time scales with the Cognitive Workload (a_5) of the vector.
        Complex cognitive tasks (high workload) take longer to process.
        """
        workload = task.vector.workload
        # Edge vs Cloud scaling
        if self.node_type == "Cloud":
            # Cloud processes complex tasks relatively faster than Edge, but has high base propagation
            # service_time = cloud_transit_delay + base_service_time * workload
            # Let's say transit is 50ms and base_service is 30ms. Total range: 50ms to 80ms.
            return 50.0 + self.base_service_time * workload
        else:
            # Edge processes simple tasks fast, but complex tasks take significantly longer
            # service_time = base_service_time * (1.0 + 3.0 * workload)
            # e.g. base = 10ms. Workload = 0.1 -> 13ms. Workload = 0.9 -> 37ms.
            return self.base_service_time * (1.0 + 3.0 * workload)

    def update_telemetry(self, current_time):
        """
        Updates the telemetric view of this node's queue length.
        """
        self.telemetry_queue_length = self.get_queue_length()
        self.last_telemetry_update_time = current_time

class EdgeNode(NetworkNode):
    def __init__(self, node_id, base_service_time=10.0, capacity=50):
        # 4 Edge nodes by default
        super().__init__(node_id, "Edge", base_service_time, capacity)

class CloudNode(NetworkNode):
    def __init__(self, node_id="Cloud", base_service_time=30.0, capacity=10000):
        # 1 Cloud node by default, virtually infinite queue capacity
        super().__init__(node_id, "Cloud", base_service_time, capacity)
