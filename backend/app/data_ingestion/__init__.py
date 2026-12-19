"""V2.1 uploaded-data boundary, quality audit and offline replay support."""

def __getattr__(name):
    # Recovery must load record schemas even when the configured live drive is offline.
    if name == "ingestion_service":
        from .service import ingestion_service
        return ingestion_service
    raise AttributeError(name)


__all__ = ["ingestion_service"]
