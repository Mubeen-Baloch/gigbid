import pinecone  # noqa
import fastapi  # noqa
import mlflow  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
