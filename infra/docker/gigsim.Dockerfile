FROM gigbid-python-base AS gigsim
EXPOSE 8100
CMD ["uvicorn", "gigsim.app:app", "--host", "0.0.0.0", "--port", "8100"]
