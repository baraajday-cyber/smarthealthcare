from concurrent.futures import ThreadPoolExecutor
import importlib.util
import sys
from pathlib import Path

import grpc
import pytest

from shared import telemetry_pb2, telemetry_pb2_grpc

MODULE_PATH = Path(__file__).with_name("server.py")
SPEC = importlib.util.spec_from_file_location("telemetry_grpc_server", MODULE_PATH)
server_module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = server_module
SPEC.loader.exec_module(server_module)


def test_biometric_stream_emits_critical_alerts_and_ignores_normal_readings():
    server = grpc.server(ThreadPoolExecutor(max_workers=1))
    telemetry_pb2_grpc.add_TelemetryServiceServicer_to_server(server_module.TelemetryService(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = telemetry_pb2_grpc.TelemetryServiceStub(channel)
            normal = telemetry_pb2.VitalReading(
                patient_id="P0001", heart_rate_bpm=80, spo2_percent=98,
            )
            assert list(stub.StreamVitals(iter([normal]), timeout=3)) == []

            critical = telemetry_pb2.VitalReading(
                patient_id="P0001", heart_rate_bpm=145, spo2_percent=86, fall_detected=True,
            )
            alerts = list(stub.StreamVitals(iter([critical]), timeout=3))
            assert {alert.category for alert in alerts} == {
                "CHUTE", "RYTHME_CARDIAQUE_CRITIQUE", "DETRESSE_RESPIRATOIRE"
            }
            assert all(alert.priority == "CRITIQUE" for alert in alerts)
    finally:
        server.stop(0).wait()


def test_unknown_patient_is_rejected():
    server = grpc.server(ThreadPoolExecutor(max_workers=1))
    telemetry_pb2_grpc.add_TelemetryServiceServicer_to_server(server_module.TelemetryService(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = telemetry_pb2_grpc.TelemetryServiceStub(channel)
            with pytest.raises(grpc.RpcError) as error:
                list(stub.StreamVitals(iter([telemetry_pb2.VitalReading(patient_id="unknown")]), timeout=3))
            assert error.value.code() is grpc.StatusCode.NOT_FOUND
    finally:
        server.stop(0).wait()
