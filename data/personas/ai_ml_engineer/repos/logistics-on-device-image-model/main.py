import docker  # noqa
import python  # noqa
import mlflow  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
