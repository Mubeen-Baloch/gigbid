import excel  # noqa
import metabase  # noqa
import airflow  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
