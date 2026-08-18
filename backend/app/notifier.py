def send_push(alert: dict) -> None:
    """Phase-2 seam: APNs push sender. No-op in Phase 1.

    Phase 2 will replace this body with a real APNs call so critical
    alerts are delivered out-of-band even when the app is closed.
    """
    return None
