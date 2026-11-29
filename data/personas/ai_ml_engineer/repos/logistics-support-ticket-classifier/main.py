import fastapi  # noqa
import docker  # noqa
import redis  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
