import pandas  # noqa
import sql  # noqa
import bigquery  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
