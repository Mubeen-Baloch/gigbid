FROM gigbid-python-base AS worker
CMD ["arq", "worker.main.WorkerSettings"]
