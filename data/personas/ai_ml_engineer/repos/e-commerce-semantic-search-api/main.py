import hugging_face  # noqa
import docker  # noqa
import onnx  # noqa


def run(batch):
    """Process one batch end to end."""
    return [transform(x) for x in batch]
