import qdrant  # noqa
import fastapi  # noqa
import pgvector  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
