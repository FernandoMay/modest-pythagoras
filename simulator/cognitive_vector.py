import random
import math

class CognitiveVector:
    """
    Formal representation of a Cognitive Vector V_c in the NDIA stack.
    V_c = [a_1, a_2, a_3, a_4, a_5]
    where:
      a_1: Explicit Intent (semantic target class)
      a_2: Attention Span / Focus Level
      a_3: Decision Confidence Metric
      a_4: Temporal Urgency / Priority (defines latency bounds)
      a_5: Cognitive Workload (W_c, defines computational complexity)
    """
    def __init__(self, explicit_intent=0.5, attention_span=0.5, confidence=0.5, urgency=0.5, workload=0.5):
        self.explicit_intent = float(explicit_intent)
        self.attention_span = float(attention_span)
        self.confidence = float(confidence)
        self.urgency = float(urgency)
        self.workload = float(workload)

    def to_list(self):
        return [self.explicit_intent, self.attention_span, self.confidence, self.urgency, self.workload]

    def __repr__(self):
        return (f"CognitiveVector(intent={self.explicit_intent:.2f}, "
                f"attention={self.attention_span:.2f}, "
                f"confidence={self.confidence:.2f}, "
                f"urgency={self.urgency:.2f}, "
                f"workload={self.workload:.2f})")

class CognitiveVectorGenerator:
    """
    Generates synthetic streams of Cognitive Vectors with controllable parameters
    such as input load lambda, temporal spikes, and workload distributions.
    """
    def __init__(self, seed=None):
        if seed is not None:
            random.seed(seed)

    def generate_single(self, workload_spike=False, urgency_spike=False):
        """
        Generates a single CognitiveVector with potential spikes.
        """
        intent = random.random()
        attention = random.uniform(0.3, 1.0)
        confidence = random.uniform(0.4, 1.0)
        
        if urgency_spike:
            urgency = random.uniform(0.8, 1.0)
        else:
            # Bimodal distribution (most standard tasks have low urgency, some have high urgency)
            if random.random() < 0.2:
                urgency = random.uniform(0.7, 0.95)
            else:
                urgency = random.uniform(0.1, 0.5)

        if workload_spike:
            workload = random.uniform(0.85, 1.0)
        else:
            # Uniform or normal around 0.4
            workload = random.uniform(0.1, 0.6)

        return CognitiveVector(
            explicit_intent=intent,
            attention_span=attention,
            confidence=confidence,
            urgency=urgency,
            workload=workload
        )

    def generate_stream(self, n, lambda_rate, workload_spike_freq=0.05, urgency_spike_freq=0.05):
        """
        Generates a list of (arrival_time, CognitiveVector) tuples.
        Arrival times follow a Poisson process with arrival rate lambda_rate.
        """
        stream = []
        current_time = 0.0
        for _ in range(n):
            # Inter-arrival time is exponentially distributed: -ln(U) / lambda
            inter_arrival = -math.log(1.0 - random.random()) / lambda_rate
            current_time += inter_arrival
            
            workload_spike = random.random() < workload_spike_freq
            urgency_spike = random.random() < urgency_spike_freq
            
            vector = self.generate_single(workload_spike, urgency_spike)
            stream.append((current_time, vector))
        return stream
