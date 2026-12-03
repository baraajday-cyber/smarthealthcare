from __future__ import annotations

import argparse
import time

import grpc

from shared import telemetry_pb2, telemetry_pb2_grpc


def readings(patient_id: str, scenario: str, count: int, interval: float):
    for index in range(count):
        critical = scenario == "critical" and index == count - 1
        yield telemetry_pb2.VitalReading(
            patient_id=patient_id,
            device_id="SIMULATEUR-IOT-001",
            heart_rate_bpm=145 if critical else 78,
            spo2_percent=86 if critical else 98,
            fall_detected=critical,
            observed_at_unix_ms=int(time.time() * 1000),
        )
        if index + 1 < count:
            time.sleep(interval)


def main() -> None:
    parser = argparse.ArgumentParser(description="Capteur biométrique virtuel Smart Healthcare")
    parser.add_argument("--patient-id", default="P0001")
    parser.add_argument("--scenario", choices=("normal", "critical"), default="normal")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--target", default="127.0.0.1:50051")
    args = parser.parse_args()
    if args.count < 1 or args.interval < 0:
        parser.error("--count doit être positif et --interval non négatif")
    with grpc.insecure_channel(args.target) as channel:
        stub = telemetry_pb2_grpc.TelemetryServiceStub(channel)
        try:
            for alert in stub.StreamVitals(
                readings(args.patient_id, args.scenario, args.count, args.interval), timeout=30
            ):
                print(f"{alert.priority}: {alert.patient_id} — {alert.message}")
        except grpc.RpcError as exc:
            raise SystemExit(f"Échec du flux télémétrique: {exc.code().name}: {exc.details()}") from exc


if __name__ == "__main__":
    main()
