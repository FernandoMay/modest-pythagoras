import sys
import os

# Add simulator folder to path
sys.path.append(os.path.join(os.path.dirname(__file__), 'simulator'))

from cognitive_vector import CognitiveVectorGenerator
from network_nodes import EdgeNode, CloudNode
from ndis_final_framework import NDISSimulator

def verify_system():
    print("=== STARTING NDIS SIMULATOR SYSTEM VERIFICATION ===")
    
    # Test 1: CognitiveVector Generation
    print("Testing CognitiveVectorGenerator...")
    gen = CognitiveVectorGenerator(seed=42)
    v = gen.generate_single()
    print("Generated single vector:", v)
    assert len(v.to_list()) == 5
    print("CognitiveVector generation: SUCCESS\n")
    
    # Test 2: NDISSimulator Event Loop Validation
    print("Testing NDISSimulator for JSQ Policy...")
    # small rates and quick limits for verification
    sim_jsq = NDISSimulator(lambda_rate=0.5, telemetry_lag=20.0, policy_name="JSQ", seed=42)
    sim_jsq.warmup_limit = 100
    sim_jsq.run_limit = 500
    metrics_jsq, completed_jsq = sim_jsq.run()
    print("JSQ completed run successfully!")
    print(f"JSQ Metrics: Drop Ratio = {metrics_jsq['drop_ratio']:.3f}, Avg Latency = {metrics_jsq['avg_latency']:.2f} ms")
    assert len(completed_jsq) == 500
    print("JSQ Simulator Event Loop: SUCCESS\n")

    print("Testing NDISSimulator for RPR Policy...")
    sim_rpr = NDISSimulator(lambda_rate=0.5, telemetry_lag=20.0, policy_name="RPR", seed=42)
    sim_rpr.warmup_limit = 100
    sim_rpr.run_limit = 500
    metrics_rpr, completed_rpr = sim_rpr.run()
    print("RPR completed run successfully!")
    print(f"RPR Metrics: Drop Ratio = {metrics_rpr['drop_ratio']:.3f}, Avg Latency = {metrics_rpr['avg_latency']:.2f} ms")
    assert len(completed_rpr) == 500
    print("RPR Simulator Event Loop: SUCCESS\n")

    print("Testing NDISSimulator for UAER Policy...")
    sim_uaer = NDISSimulator(lambda_rate=0.5, telemetry_lag=20.0, policy_name="UAER", seed=42)
    sim_uaer.warmup_limit = 100
    sim_uaer.run_limit = 500
    metrics_uaer, completed_uaer = sim_uaer.run()
    print("UAER completed run successfully!")
    print(f"UAER Metrics: Drop Ratio = {metrics_uaer['drop_ratio']:.3f}, Avg Latency = {metrics_uaer['avg_latency']:.2f} ms, Cloud Ratio = {metrics_uaer['cloud_ratio']:.3f}")
    assert len(completed_uaer) == 500
    print("UAER Simulator Event Loop: SUCCESS\n")

    print("=== NDIS SIMULATOR DIAGNOSTIC TESTS PASSED SUCCESSFULLY! ===")

if __name__ == '__main__':
    verify_system()
