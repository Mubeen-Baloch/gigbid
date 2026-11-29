import pinecone  # noqa
import fastapi  # noqa
import pinecone  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
