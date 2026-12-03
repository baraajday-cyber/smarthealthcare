from __future__ import annotations

import logging
import os
import time
import uuid
from concurrent import futures

import grpc

from shared import telemetry_pb2, telemetry_pb2_grpc

LOG = logging.getLogger("smart-healthcare.telemetry")
KNOWN_PATIENTS = {"P0001", "P0002", "P0003", "P0004"}


class TelemetryService(telemetry_pb2_grpc.TelemetryServiceServicer):
    def StreamVitals(self, request_iterator, context):
        for reading in request_iterator:
            if reading.patient_id not in KNOWN_PATIENTS:
                context.abort(grpc.StatusCode.NOT_FOUND, "Patient inconnu")
            if not 0 <= reading.heart_rate_bpm <= 300 or not 0 <= reading.spo2_percent <= 100:
                context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Mesure biométrique hors limites")

            categories = []
            if reading.fall_detected:
                categories.append(("CHUTE", "Chute détectée"))
            if reading.heart_rate_bpm > 120 or reading.heart_rate_bpm < 40:
                categories.append(("RYTHME_CARDIAQUE_CRITIQUE", "Rythme cardiaque critique"))
            if reading.spo2_percent < 90:
                categories.append(("DETRESSE_RESPIRATOIRE", "Saturation en oxygène critique"))
            LOG.info(
                "Mesure reçue patient=%s appareil=%s bpm=%d spo2=%d",
                reading.patient_id, reading.device_id, reading.heart_rate_bpm,
                reading.spo2_percent,
            )
            for category, message in categories:
                yield telemetry_pb2.MedicalAlert(
                    id=str(uuid.uuid4()),
                    patient_id=reading.patient_id,
                    category=category,
                    priority="CRITIQUE",
                    message=message,
                    created_at_unix_ms=int(time.time() * 1000),
                    heart_rate_bpm=reading.heart_rate_bpm,
                    spo2_percent=reading.spo2_percent,
                )


def serve() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    telemetry_pb2_grpc.add_TelemetryServiceServicer_to_server(TelemetryService(), server)
    port = os.environ.get("GRPC_PORT", "50051")
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    LOG.info("Service télémétrie gRPC en écoute sur le port %s", port)
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
