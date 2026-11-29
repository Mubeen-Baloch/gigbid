import airflow  # noqa
import postgresql  # noqa
import fivetran  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
