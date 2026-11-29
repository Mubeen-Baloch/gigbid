import mlflow  # noqa
import airflow  # noqa
import kubernetes  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
