import python  # noqa
import statistics  # noqa
import streamlit  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
